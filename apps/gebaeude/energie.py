"""Seite „Energie“ (ADR 0232): Stromzähler aus Home Assistant – Leistung jetzt, Verbrauch je Tag,
Monat und Jahr, gesamt und je Phase.

Welcher gemeldete Sensor welcher Wert ist, ordnet die Tafel in den Einstellungen zu
(``GebaeudeEinstellungen.energie_*``/``leistung_*``); nichts ist fest im Code. Bei jeder Meldung
hält ``erfassen()`` fest:

- die Leistung höchstens alle ``ABSTAND`` als ``Leistungswert`` (für den Tagesverlauf, nach
  ``LEISTUNG_TAGE`` gelöscht),
- den Verbrauch des Tages in ``Energietag``: aufaddiert aus der Differenz der Zählerstände. Ein
  Zähler, der zurückspringt (getauscht, neu gestartet), oder ein unglaubwürdiger Sprung zählt nicht
  als Verbrauch – es gilt einfach der neue Stand.
"""

import datetime as dt
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from apps.gebaeude.models import Energietag, GebaeudeEinstellungen, Geraet, Leistungswert

TEILE = ("gesamt", "l1", "l2", "l3")
PHASEN = ("l1", "l2", "l3")
NAMEN = {"gesamt": "Gesamt", "l1": "L1", "l2": "L2", "l3": "L3"}
FARBEN = {"l1": 0, "l2": 1, "l3": 2}  # feste Farbe je Phase (reihe-0…2), nie nach Rang
ABSTAND = dt.timedelta(seconds=30)  # Leistung höchstens so oft speichern
LEISTUNG_TAGE = 8  # so lange bleibt der Leistungsverlauf
SPRUNG_KWH = 200  # mehr zwischen zwei Meldungen ist kein Verbrauch, sondern ein neuer Zähler
VERALTET = dt.timedelta(minutes=15)  # älter gemeldete Werte gelten nicht mehr als „jetzt“
RASTER_MINUTEN = 15  # Tagesverlauf: Mittel über so viele Minuten (kürzer zappelt die Linie)

_ENERGIE = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0}
_LEISTUNG = {"w": 1.0, "kw": 1000.0, "mw": 1_000_000.0}


def _zahl(geraet: Geraet | None, faktoren: dict) -> float | None:
    """Wert eines Sensors in der Grundeinheit; None ohne Wert oder mit fremder Einheit."""
    if geraet is None:
        return None
    einheit = str((geraet.werte or {}).get("einheit") or "").strip().lower()
    faktor = faktoren.get(einheit)
    if faktor is None:
        return None
    try:
        wert = float(str(geraet.zustand).strip().replace(",", "."))
    except ValueError:
        return None
    if wert != wert or wert in (float("inf"), float("-inf")):  # nan, unendlich
        return None
    return wert * faktor


def kwh(geraet: Geraet | None) -> float | None:
    """Zählerstand in kWh (gemeldet in Wh, kWh oder MWh)."""
    return _zahl(geraet, _ENERGIE)


def watt(geraet: Geraet | None) -> float | None:
    """Leistung in Watt (gemeldet in W, kW oder MW)."""
    return _zahl(geraet, _LEISTUNG)


def _sensoren(e: GebaeudeEinstellungen) -> tuple[dict, dict]:
    """(Energie-Sensoren, Leistungs-Sensoren) je Teil, nur die zugeordneten."""
    ids = {
        feld: getattr(e, f"{feld}_id")
        for feld in (*e.ENERGIE_FELDER, *e.LEISTUNG_FELDER)
        if getattr(e, f"{feld}_id")
    }
    geraete = Geraet.objects.in_bulk(ids.values())
    energie = {teil: geraete.get(ids.get(feld)) for feld, teil in e.ENERGIE_FELDER.items()}
    leistung = {teil: geraete.get(ids.get(feld)) for feld, teil in e.LEISTUNG_FELDER.items()}
    return ({t: g for t, g in energie.items() if g}, {t: g for t, g in leistung.items() if g})


def eingerichtet(e: GebaeudeEinstellungen | None = None) -> bool:
    """Die Seite gibt es, sobald Energie oder Leistung gesamt zugeordnet ist."""
    e = e or GebaeudeEinstellungen.laden()
    return bool(e.energie_gesamt_id or e.leistung_gesamt_id)


def erfassen(jetzt: dt.datetime | None = None) -> None:
    """Nach jeder Meldung: Leistung und Verbrauch festhalten (siehe oben)."""
    e = GebaeudeEinstellungen.laden()
    if not eingerichtet(e):
        return
    jetzt = jetzt or timezone.now()
    energie, leistung = _sensoren(e)
    _leistung_merken(jetzt, {t: watt(g) for t, g in leistung.items()})
    _verbrauch_merken(timezone.localdate(jetzt), {t: kwh(g) for t, g in energie.items()})


def _leistung_merken(jetzt, werte: dict) -> None:
    werte = {t: w for t, w in werte.items() if w is not None}
    if not werte:
        return
    if "gesamt" not in werte and all(p in werte for p in PHASEN):
        werte["gesamt"] = sum(werte[p] for p in PHASEN)
    if Leistungswert.objects.filter(zeit__gt=jetzt - ABSTAND).exists():
        return
    Leistungswert.objects.create(zeit=jetzt, **werte)


def _verbrauch_merken(datum: dt.date, staende: dict) -> None:
    staende = {t: s for t, s in staende.items() if s is not None}
    if not staende:
        return
    with transaction.atomic():
        tag, _ = Energietag.objects.select_for_update().get_or_create(datum=datum)
        vorher = None
        for teil, stand in staende.items():
            alt = getattr(tag, f"stand_{teil}")
            if alt is None:  # erster Stand heute: an den letzten Stand der Vortage anschließen
                if vorher is None:
                    vorher = {t: None for t in TEILE}
                    for frueher in Energietag.objects.filter(datum__lt=datum).order_by("-datum")[
                        :7
                    ]:
                        for t in TEILE:
                            if vorher[t] is None:
                                vorher[t] = getattr(frueher, f"stand_{t}")
                alt = vorher[teil]
            if alt is not None and 0 < stand - alt <= SPRUNG_KWH:
                setattr(tag, teil, getattr(tag, teil) + (stand - alt))
            setattr(tag, f"stand_{teil}", stand)
        tag.save()


def fristen_anwenden(jetzt: dt.datetime | None = None) -> int:
    """Leistungsverlauf älter als ``LEISTUNG_TAGE`` löschen; der Verbrauch je Tag bleibt."""
    grenze = (jetzt or timezone.now()) - dt.timedelta(days=LEISTUNG_TAGE)
    return Leistungswert.objects.filter(zeit__lt=grenze).delete()[0]


# --- Für die Seite --------------------------------------------------------------------------


@dataclass
class Phase:
    teil: str
    name: str
    farbe: int
    watt: float | None = None
    heute: float | None = None  # kWh
    stand: float | None = None  # Zählerstand kWh
    anteil: float | None = None  # Anteil an der Leistung jetzt in %


@dataclass
class Stand:
    """Alles, was die Kacheln oben zeigen."""

    watt: float | None = None
    stand: float | None = None
    gemeldet_am: dt.datetime | None = None
    heute: float = 0
    gestern: float | None = None
    monat: float = 0
    vormonat: float | None = None
    jahr: float = 0
    vorjahr_bis_heute: float | None = None
    phasen: list[Phase] = field(default_factory=list)
    mit_energie: bool = False
    mit_leistung: bool = False


def _frisch(geraet, jetzt) -> bool:
    return bool(geraet and geraet.gemeldet_am and jetzt - geraet.gemeldet_am < VERALTET)


def _summe(von: dt.date, bis: dt.date, teil: str = "gesamt") -> float:
    """Verbrauch von … bis einschließlich in kWh."""
    return sum(getattr(t, teil) for t in Energietag.objects.filter(datum__gte=von, datum__lte=bis))


def _hat_tage(von: dt.date, bis: dt.date) -> bool:
    return Energietag.objects.filter(datum__gte=von, datum__lte=bis).exists()


def stand(heute: dt.date | None = None, jetzt: dt.datetime | None = None) -> Stand:
    e = GebaeudeEinstellungen.laden()
    jetzt = jetzt or timezone.now()
    heute = heute or timezone.localdate(jetzt)
    energie, leistung = _sensoren(e)
    s = Stand(mit_energie=bool(energie), mit_leistung=bool(leistung))
    g = leistung.get("gesamt")
    if _frisch(g, jetzt):
        s.watt, s.gemeldet_am = watt(g), g.gemeldet_am
    elif all(_frisch(leistung.get(p), jetzt) for p in PHASEN):  # ohne Gesamt: Summe der Phasen
        s.watt = sum(watt(leistung[p]) or 0 for p in PHASEN)
    if energie.get("gesamt"):
        s.stand = kwh(energie["gesamt"])
        s.gemeldet_am = s.gemeldet_am or energie["gesamt"].gemeldet_am
    tag = Energietag.objects.filter(datum=heute).first()
    s.heute = tag.gesamt if tag else 0
    gestern = heute - dt.timedelta(days=1)
    s.gestern = _summe(gestern, gestern) if _hat_tage(gestern, gestern) else None
    monatsanfang = heute.replace(day=1)
    s.monat = _summe(monatsanfang, heute)
    vormonat_ende = monatsanfang - dt.timedelta(days=1)
    vormonat_anfang = vormonat_ende.replace(day=1)
    if _hat_tage(vormonat_anfang, vormonat_ende):
        s.vormonat = _summe(vormonat_anfang, vormonat_ende)
    s.jahr = _summe(heute.replace(month=1, day=1), heute)
    # Vergleich nur, wenn das Vorjahr ab dem 1. Januar erfasst ist – sonst wäre es zu niedrig
    vorjahr_heute = _vorjahr(heute)
    vorjahr_anfang = vorjahr_heute.replace(month=1, day=1)
    erster = Energietag.objects.order_by("datum").values_list("datum", flat=True).first()
    if erster and erster <= vorjahr_anfang:
        s.vorjahr_bis_heute = _summe(vorjahr_anfang, vorjahr_heute)
    for p in PHASEN:
        if p not in energie and p not in leistung:
            continue
        phase = Phase(p, NAMEN[p], FARBEN[p])
        if _frisch(leistung.get(p), jetzt):
            phase.watt = watt(leistung[p])
        if p in energie:
            phase.stand = kwh(energie[p])
            phase.heute = getattr(tag, p) if tag else 0
        s.phasen.append(phase)
    summe = sum(ph.watt or 0 for ph in s.phasen)
    for ph in s.phasen:
        if ph.watt is not None and summe > 0:
            ph.anteil = 100 * max(ph.watt, 0) / summe
    return s


def _vorjahr(tag: dt.date) -> dt.date:
    try:
        return tag.replace(year=tag.year - 1)
    except ValueError:  # 29. Februar
        return tag.replace(year=tag.year - 1, day=28)


@dataclass
class Reihe:
    """Eine Reihe für die Diagramme (wie in der Statistik)."""

    name: str
    werte: list
    farbe: int | str
    gestrichelt: bool = False


def tagesverbrauch(tag: dt.date) -> float | None:
    """Verbrauch dieses einen Tages in kWh; None, wenn für den Tag nichts erfasst ist."""
    return _summe(tag, tag) if _hat_tage(tag, tag) else None


def tagesverlauf(tag: dt.date) -> tuple[list[dt.time], list[Reihe]]:
    """Leistung eines Tages als Mittel je ``RASTER_MINUTEN`` – Zeitpunkte und Reihen in Watt.
    Lücken (keine Meldung) bleiben None, damit die Linie dort unterbricht."""
    anfang = timezone.make_aware(dt.datetime.combine(tag, dt.time.min))
    ende = anfang + dt.timedelta(days=1)
    felder = len(range(0, 24 * 60, RASTER_MINUTEN))
    summen = {t: [0.0] * felder for t in TEILE}
    anzahl = {t: [0] * felder for t in TEILE}
    for w in Leistungswert.objects.filter(zeit__gte=anfang, zeit__lt=ende).iterator():
        ort = timezone.localtime(w.zeit)
        i = (ort.hour * 60 + ort.minute) // RASTER_MINUTEN
        for t in TEILE:
            wert = getattr(w, t)
            if wert is not None:
                summen[t][i] += wert
                anzahl[t][i] += 1
    zeiten = [dt.time(m // 60, m % 60) for m in range(0, 24 * 60, RASTER_MINUTEN)]
    reihen = []
    for t in TEILE:
        if not any(anzahl[t]):
            continue
        werte = [summen[t][i] / anzahl[t][i] if anzahl[t][i] else None for i in range(felder)]
        reihen.append(Reihe(NAMEN[t], werte, "gesamt" if t == "gesamt" else FARBEN[t]))
    return zeiten, reihen


def tage_mit_verlauf(heute: dt.date) -> list[dt.date]:
    """Die Tage, für die es einen Leistungsverlauf gibt (heute zuerst)."""
    return [heute - dt.timedelta(days=i) for i in range(LEISTUNG_TAGE)]


def letzte_tage(heute: dt.date, anzahl: int = 30) -> tuple[list[dt.date], list[Reihe]]:
    """Verbrauch der letzten Tage in kWh: je Phase (gestapelt), ohne Phasen nur gesamt."""
    tage = [heute - dt.timedelta(days=i) for i in range(anzahl - 1, -1, -1)]
    daten = {t.datum: t for t in Energietag.objects.filter(datum__gte=tage[0], datum__lte=heute)}
    phasen = [p for p in PHASEN if any(getattr(t, p) for t in daten.values())]
    teile = phasen or ["gesamt"]
    reihen = [
        Reihe(
            NAMEN[p], [getattr(daten[d], p) if d in daten else 0 for d in tage], FARBEN.get(p, 0)
        )  # fmt: skip
        for p in teile
    ]
    if phasen:  # was die Phasen nicht erklären (Rundung, eine Phase ohne Zähler)
        rest = [
            max(0.0, (daten[d].gesamt if d in daten else 0) - sum(r.werte[i] for r in reihen))
            for i, d in enumerate(tage)
        ]
        if any(w > 0.05 for w in rest):
            reihen.append(Reihe("übrige", rest, 3))
    return tage, reihen


MONATE = ("Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez")


def monate(jahr: int) -> list[Reihe]:
    """Verbrauch je Monat in kWh: dieses Jahr und – wenn es Daten gibt – das Vorjahr."""
    reihen = []
    for j, farbe, gestrichelt in ((jahr - 1, 6, True), (jahr, 0, False)):
        werte = [0.0] * 12
        for t in Energietag.objects.filter(datum__year=j):
            werte[t.datum.month - 1] += t.gesamt
        if j == jahr or any(werte):
            reihen.append(Reihe(str(j), werte, farbe, gestrichelt))
    return reihen
