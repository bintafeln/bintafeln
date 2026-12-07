"""Raum vorheizen (ADR 0252): Zu einer Uhrzeit soll ein Raum warm sein. Je kälter es draußen ist,
desto früher geht es los. Geprüft wird bei jeder Meldung von Home Assistant (``ablauf.melden()``),
also etwa alle 30 Sekunden; geschaltet wird über die gewöhnlichen Aufträge (``ablauf.schalten()``).
"""

import datetime as dt
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.gebaeude import ablauf
from apps.gebaeude.models import GebaeudeEinstellungen, Geraet, Vorheizen

AUSSEN_FRISCH = dt.timedelta(hours=2)  # ältere Werte des Außenfühlers zählen nicht


def vorlauf(aussen: float | None, e: GebaeudeEinstellungen | None = None) -> int:
    """Minuten vor der Ankunft, ab denen geheizt wird. Ohne Außentemperatur der längste Vorlauf,
    damit es eher zu früh als zu spät warm wird."""
    e = e or GebaeudeEinstellungen.laden()
    if aussen is None:
        return laengster(e)
    if aussen >= e.grenze_warm:
        return e.vorlauf_warm
    if aussen >= e.grenze_mild:
        return e.vorlauf_mild
    return e.vorlauf_kalt


def laengster(e: GebaeudeEinstellungen | None = None) -> int:
    e = e or GebaeudeEinstellungen.laden()
    return max(e.vorlauf_kalt, e.vorlauf_mild, e.vorlauf_warm)


def _vom_fuehler(jetzt: dt.datetime, e: GebaeudeEinstellungen) -> float | None:
    g = e.aussen_fuehler
    if g is None or g.gemeldet_am is None or jetzt - g.gemeldet_am > AUSSEN_FRISCH:
        return None
    try:
        wert = Decimal(str(g.zustand).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return float(wert) if wert.is_finite() else None


def _vom_wetter() -> tuple[float, str] | None:
    """Die Außentemperatur aus der Kopfzeile (Modul Wetter, falls eingeschaltet)."""
    from apps.core import module

    if not module.aktiv("wetter"):
        return None
    from apps.wetter import wetter

    return wetter.aussentemperatur()


def messung(jetzt: dt.datetime | None = None, e: GebaeudeEinstellungen | None = None):
    """(Außentemperatur in °C, woher sie kommt) – vom zugeordneten Außenfühler, wenn er sich vor
    Kurzem gemeldet hat, sonst die Außentemperatur aus der Kopfzeile (Wetter). Ohne beides
    (None, "")."""
    e = e or GebaeudeEinstellungen.laden()
    jetzt = jetzt or timezone.now()
    wert = _vom_fuehler(jetzt, e)
    if wert is not None:
        return wert, f"Außenfühler „{e.aussen_fuehler.name}“"
    wetter = _vom_wetter()
    if wetter is not None:
        return wetter[0], f"Wetter in {wetter[1]}"
    return None, ""


def aussen(jetzt: dt.datetime | None = None, e: GebaeudeEinstellungen | None = None):
    """Außentemperatur in °C (siehe ``messung()``) oder None."""
    return messung(jetzt, e)[0]


def naechste_ankunft(plan: Vorheizen, jetzt: dt.datetime) -> dt.datetime | None:
    """Die nächste Ankunft, die noch bevorsteht und noch nicht vorgeheizt wurde."""
    heute = timezone.localdate(jetzt)
    if plan.wiederkehrend:
        tage = [heute + dt.timedelta(days=i) for i in range(8)]
        tage = [t for t in tage if t.weekday() in plan.tage]
    else:
        tage = [plan.datum] if plan.datum else []
    for tag in tage:
        zeit = timezone.make_aware(dt.datetime.combine(tag, plan.ankunft))
        if zeit > jetzt and zeit != plan.erledigt_fuer:
            return zeit
    return None


def start(plan: Vorheizen, ankunft: dt.datetime, minuten: int) -> dt.datetime:
    return ankunft - dt.timedelta(minutes=minuten)


def _wer(plan: Vorheizen, ankunft: dt.datetime) -> str:
    von = plan.angelegt_von
    name = (von.get_full_name() or von.get_username()) if von else "unbekannt"
    return f"Vorheizen für {timezone.localtime(ankunft):%H:%M} Uhr (geplant von {name})"


def schalten(plan: Vorheizen, ankunft: dt.datetime) -> list[str]:
    """Legt die Aufträge an; liefert, was nicht ging (z. B. nicht mehr freigegeben)."""
    wer, fehler = _wer(plan, ankunft), []
    auftraege = []
    if plan.grad is not None:
        auftraege += [(g, "setzen") for g in plan.heizkoerper.all()]
    for g in plan.schalter.all():
        auftraege.append((g, "druecken" if g.art == Geraet.Art.TASTE else "an"))
    for g, aktion in auftraege:
        try:
            ablauf.schalten(g, aktion, wer, grad=plan.grad if aktion == "setzen" else None)
        except ablauf.GebaeudeFehler as f:
            fehler.append(f"{g.name}: {f}")
    return fehler


def pruefen(jetzt: dt.datetime | None = None) -> int:
    """Startet, was jetzt fällig ist. Ergebnis: Zahl der gestarteten Vorheizungen."""
    jetzt = jetzt or timezone.now()
    if not Vorheizen.objects.filter(aktiv=True).exists():
        return 0  # nichts geplant: auch kein Wetter abrufen
    e = GebaeudeEinstellungen.laden()
    temperatur = aussen(jetzt, e)
    minuten = vorlauf(temperatur, e)
    gestartet = 0
    with transaction.atomic():
        for plan in Vorheizen.objects.select_for_update().filter(aktiv=True):
            ankunft = naechste_ankunft(plan, jetzt)
            if ankunft is None or jetzt < start(plan, ankunft, minuten):
                continue
            fehler = schalten(plan, ankunft)
            plan.erledigt_fuer, plan.gestartet_am, plan.aussen = ankunft, jetzt, temperatur
            plan.meldung = "; ".join(fehler)[:300]
            felder = ["erledigt_fuer", "gestartet_am", "aussen", "meldung"]
            if not plan.wiederkehrend:
                plan.aktiv = False
                felder.append("aktiv")
            plan.save(update_fields=felder)
            gestartet += 1
    return gestartet


def stand(plan: Vorheizen, jetzt: dt.datetime | None = None, minuten: int | None = None) -> dict:
    """Für die Liste: nächste Ankunft, voraussichtlicher Start und ob es gerade läuft."""
    jetzt = jetzt or timezone.now()
    minuten = vorlauf(aussen(jetzt)) if minuten is None else minuten
    ankunft = naechste_ankunft(plan, jetzt) if plan.aktiv else None
    return {
        "ankunft": ankunft,
        "start": start(plan, ankunft, minuten) if ankunft else None,
        "laeuft": bool(
            plan.erledigt_fuer
            and plan.gestartet_am
            and plan.gestartet_am <= jetzt < plan.erledigt_fuer
        ),  # fmt: skip
    }


def heizkoerper():
    """Zur Wahl: Heizkörper, die auf der Seite stehen und geschaltet werden dürfen."""
    return Geraet.objects.filter(art=Geraet.Art.HEIZUNG, anzeigen=True,
                                 schaltbar=True).order_by("raum", "name")  # fmt: skip


def komfortschalter():
    """Zur Wahl: Schalter und Tasten der Seite „Heizung“, z. B. die Komfortschaltung."""
    return Geraet.objects.filter(
        schalterseite=Geraet.Schalterseite.HEIZUNG,
        art__in=(Geraet.Art.LICHT, Geraet.Art.TASTE),
        anzeigen=True,
        schaltbar=True,
    ).order_by("raum", "name")


def eingerichtet() -> bool:
    return heizkoerper().exists() or komfortschalter().exists()
