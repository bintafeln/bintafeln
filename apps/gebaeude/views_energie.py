"""Seite „Energie“ (ADR 0232): Stromzähler – Leistung jetzt, Verbrauch, Phasen, Verläufe."""

import datetime as dt

from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.gebaeude import ablauf, energie
from apps.gebaeude.models import GebaeudeEinstellungen
from apps.konten import rollen
from apps.statistik import diagramme

WOCHENTAGE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def _kw(watt):
    return None if watt is None else watt / 1000


def _tag_name(tag: dt.date, heute: dt.date) -> str:
    if tag == heute:
        return "Heute"
    if tag == heute - dt.timedelta(days=1):
        return "Gestern"
    return f"{WOCHENTAGE[tag.weekday()]} {tag:%d.%m.}"


def _gewaehlter_tag(request, heute: dt.date, tage: int = energie.LEISTUNG_TAGE) -> dt.date:
    try:
        tag = dt.date.fromisoformat(request.GET.get("tag", ""))
    except ValueError:
        return heute
    return tag if heute - dt.timedelta(days=tage - 1) <= tag <= heute else heute


def _legende(reihen):
    return [{"name": r.name, "farbe": r.farbe, "gestrichelt": r.gestrichelt} for r in reihen]


ANSICHTEN = {"gesamt": "Gesamt", "phasen": "Je Phase"}


def _verlauf(tag: dt.date, ansicht: str = "gesamt"):
    """Leistung über den Tag: entweder nur gesamt (ruhige Fläche) oder nur die Phasen als
    Linien – alle vier übereinander sind nicht zu lesen. Ohne Gesamtwert gibt es nur die Phasen,
    ohne Phasen nur gesamt."""
    zeiten, reihen = energie.tagesverlauf(tag)
    gesamt = [r for r in reihen if r.farbe == "gesamt"]
    phasen = [r for r in reihen if r.farbe != "gesamt"]
    if gesamt and phasen:
        pass  # beides da: die gewählte Ansicht
    elif gesamt or phasen:
        ansicht = "gesamt" if gesamt else "phasen"
    # ohne Werte an diesem Tag bleibt die gewählte Ansicht (für die Links der anderen Tage)
    reihen = phasen if ansicht == "phasen" else gesamt
    for r in reihen:
        r.werte = [_kw(w) for w in r.werte]
    namen = [f"{z:%H:%M}" for z in zeiten]
    # beschriftet alle drei Stunden; die Tabelle zeigt Stundenmittel
    jede = 180 // energie.RASTER_MINUTEN
    svg = diagramme.verlauf(
        namen, reihen, "Leistung über den Tag", " kW", jede=jede, einheit_achse=True
    )
    je_stunde = 60 // energie.RASTER_MINUTEN
    zeilen = []
    for stunde in range(24):
        werte = []
        for r in reihen:
            stueck = [w for w in r.werte[stunde * je_stunde:(stunde + 1) * je_stunde]
                      if w is not None]  # fmt: skip
            werte.append(_zahl(sum(stueck) / len(stueck), 2) if stueck else "–")
        if any(w != "–" for w in werte):
            zeilen.append([f"{stunde:02d}–{stunde + 1:02d} Uhr", *werte])
    return {"svg": svg, "legende": _legende(reihen) if len(reihen) > 1 else [],
            "kopf": ["Stunde", *(f"{r.name} (kW)" for r in reihen)], "zeilen": zeilen,
            "ansicht": ansicht, "mit_phasen": bool(phasen) and bool(gesamt)}  # fmt: skip


def _tagesverbrauch(tag: dt.date, heute: dt.date):
    """Der aufgelaufene Verbrauch des gewählten Tages über dem Verlauf – heute „bisher“."""
    kwh = energie.tagesverbrauch(tag)
    if kwh is None:
        return None
    name = _tag_name(tag, heute)
    wann = "heute bisher" if tag == heute else ("gestern" if name == "Gestern" else f"am {name}")
    return {"wann": wann, "kwh": _zahl(kwh, 1)}


def _ab_erstem(anzahl: int, hat_wert, mindestens: int) -> int:
    """Ab welcher Stelle eine Zeitreihe gezeigt wird: ab dem ersten Wert, damit vor dem Beginn
    der Erfassung keine leeren Tage oder Monate stehen – aber mindestens ``mindestens``."""
    erster = next((i for i in range(anzahl) if hat_wert(i)), anzahl)
    return max(0, min(erster, anzahl - mindestens))


def _tage(heute: dt.date):
    tage, reihen = energie.letzte_tage(heute)
    ab = _ab_erstem(len(tage), lambda i: any(r.werte[i] for r in reihen), 7)
    tage = tage[ab:]
    for r in reihen:
        r.werte = r.werte[ab:]
    namen = [f"{t:%d.%m.}" for t in tage]
    svg = diagramme.saeulen_gestapelt(
        namen, reihen, "Verbrauch je Tag", " kWh", jede=max(1, len(tage) // 6)
    )
    zeilen = [[f"{WOCHENTAGE[t.weekday()]} {t:%d.%m.%Y}",
               *(_zahl(r.werte[i], 1) for r in reihen),
               _zahl(sum(r.werte[i] for r in reihen), 1)]
              for i, t in reversed(list(enumerate(tage)))]  # fmt: skip
    return {"svg": svg, "legende": _legende(reihen) if len(reihen) > 1 else [],
            "kopf": ["Tag", *(f"{r.name} (kWh)" for r in reihen), "Zusammen (kWh)"],
            "zeilen": zeilen}  # fmt: skip


def _monate(heute: dt.date):
    reihen = energie.monate(heute.year)
    bis = heute.month
    ab = _ab_erstem(bis, lambda i: any(r.werte[i] for r in reihen), 1)
    for r in reihen:
        r.werte = r.werte[ab:bis]
    monate = list(energie.MONATE[ab:bis])
    svg = diagramme.balken_gruppen(monate, reihen, "Verbrauch je Monat", " kWh")
    zeilen = [[m, *(_zahl(r.werte[i], 0) for r in reihen)] for i, m in enumerate(monate)]
    return {"svg": svg, "legende": _legende(reihen) if len(reihen) > 1 else [],
            "kopf": ["Monat", *(f"{r.name} (kWh)" for r in reihen)], "zeilen": zeilen}  # fmt: skip


def _zahl(wert, nachkomma=1):
    return diagramme._zahl(wert, nachkomma)


def _vergleich(jetzt, vorher):
    """„+12 %“ / „−5 %“ gegenüber dem Vergleichswert; None ohne Vergleich."""
    if vorher is None or vorher <= 0:
        return None
    prozent = round(100 * (jetzt - vorher) / vorher)
    if prozent == 0:
        return {"text": "±0 %", "art": "gleich"}
    zeichen, art = ("+", "mehr") if prozent > 0 else ("−", "weniger")
    return {"text": f"{zeichen}{abs(prozent)} %", "art": art}


@never_cache
@rollen.recht_erforderlich("gebaeude.sehen")
def energie_seite(request):
    """Stromzähler auf einen Blick; erneuert sich alle 30 Sekunden (die Kacheln oben)."""
    if not energie.eingerichtet():
        raise Http404
    heute = timezone.localdate()
    tag = _gewaehlter_tag(request, heute)
    ansicht = request.GET.get("ansicht") if request.GET.get("ansicht") in ANSICHTEN else "gesamt"
    stand = energie.stand(heute)
    kontext = {
        "s": stand,
        "kw": _kw(stand.watt),
        "phasen": [{"p": p, "kw": _kw(p.watt)} for p in stand.phasen],
        "vergleich_jahr": _vergleich(stand.jahr, stand.vorjahr_bis_heute),
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf_einrichten": rollen.hat_recht(request.user, "gebaeude.einrichten"),
    }
    if request.headers.get("HX-Request"):
        return render(request, "gebaeude/_energie_jetzt.html", kontext)
    kontext.update({
        "tag": tag,
        "tage": [{"datum": t, "name": _tag_name(t, heute)}
                 for t in energie.tage_mit_verlauf(heute)],
        "verlauf": _verlauf(tag, ansicht),
        "tagesverbrauch": _tagesverbrauch(tag, heute),
        "ansichten": ANSICHTEN,
        "raster": energie.RASTER_MINUTEN,
        "letzte": _tage(heute),
        "monate": _monate(heute),
    })  # fmt: skip
    return render(request, "gebaeude/energie.html", kontext)
