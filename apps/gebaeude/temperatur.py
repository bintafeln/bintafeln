"""Temperaturverlauf einer Heizung: Klick auf den Namen auf der Seite „Heizung“.

Bei jeder Meldung hält ``erfassen()`` je Heizung höchstens alle ``ABSTAND`` die Temperatur im Raum
und die gewünschte Temperatur als ``Temperaturwert`` fest; nach ``TAGE`` Tagen werden sie gelöscht
(``fristen_anwenden()``). ``tagesverlauf()`` liefert einen Tag als Mittel je ``RASTER_MINUTEN``.
"""

import datetime as dt
from dataclasses import dataclass

from django.utils import timezone

from apps.gebaeude.models import Geraet, Temperaturwert

ABSTAND = dt.timedelta(minutes=5)  # je Heizung höchstens so oft speichern
TAGE = 8  # so lange bleibt der Verlauf
RASTER_MINUTEN = 15  # Tagesverlauf: Mittel über so viele Minuten


@dataclass
class Reihe:
    name: str
    werte: list
    farbe: int | str
    gestrichelt: bool = False


def erfassen(jetzt: dt.datetime | None = None) -> int:
    """Nach jeder Meldung: Temperaturen aller Heizungen festhalten, die gerade Werte haben und
    zuletzt vor mindestens ``ABSTAND`` festgehalten wurden. Gibt die Zahl der neuen Werte zurück."""
    jetzt = jetzt or timezone.now()
    kuerzlich = set(
        Temperaturwert.objects.filter(zeit__gt=jetzt - ABSTAND).values_list("geraet_id", flat=True)
    )
    neu = []
    for g in Geraet.objects.filter(art=Geraet.Art.HEIZUNG).only("pk", "werte"):
        if g.pk in kuerzlich:
            continue
        ist, soll = _zahl(g.werte.get("ist")), _zahl(g.werte.get("soll"))
        if ist is None and soll is None:
            continue
        neu.append(Temperaturwert(geraet=g, zeit=jetzt, ist=ist, soll=soll))
    Temperaturwert.objects.bulk_create(neu)
    return len(neu)


def _zahl(wert) -> float | None:
    try:
        return None if wert in (None, "") else float(wert)
    except (TypeError, ValueError):
        return None


def fristen_anwenden(jetzt: dt.datetime | None = None) -> int:
    grenze = (jetzt or timezone.now()) - dt.timedelta(days=TAGE)
    return Temperaturwert.objects.filter(zeit__lt=grenze).delete()[0]


def tage(heute: dt.date) -> list[dt.date]:
    """Die Tage, für die es einen Verlauf geben kann (heute zuerst)."""
    return [heute - dt.timedelta(days=i) for i in range(TAGE)]


def tagesverlauf(geraet: Geraet, tag: dt.date) -> tuple[list[dt.time], list[Reihe]]:
    """Temperatur im Raum und gewünschte Temperatur eines Tages als Mittel je ``RASTER_MINUTEN``.
    Lücken (keine Meldung) bleiben None, damit die Linie dort unterbricht."""
    anfang = timezone.make_aware(dt.datetime.combine(tag, dt.time.min))
    ende = anfang + dt.timedelta(days=1)
    felder = 24 * 60 // RASTER_MINUTEN
    summen = {"ist": [0.0] * felder, "soll": [0.0] * felder}
    anzahl = {"ist": [0] * felder, "soll": [0] * felder}
    werte = Temperaturwert.objects.filter(geraet=geraet, zeit__gte=anfang, zeit__lt=ende)
    for w in werte.iterator():
        ort = timezone.localtime(w.zeit)
        i = (ort.hour * 60 + ort.minute) // RASTER_MINUTEN
        for teil in ("ist", "soll"):
            wert = getattr(w, teil)
            if wert is not None:
                summen[teil][i] += wert
                anzahl[teil][i] += 1
    zeiten = [dt.time(m // 60, m % 60) for m in range(0, 24 * 60, RASTER_MINUTEN)]
    reihen = []
    for teil, name, farbe in (("ist", "Im Raum", 0), ("soll", "Gewünscht", 1)):
        if any(anzahl[teil]):
            reihen.append(Reihe(name, [summen[teil][i] / anzahl[teil][i] if anzahl[teil][i]
                                       else None for i in range(felder)], farbe))  # fmt: skip
    return zeiten, reihen
