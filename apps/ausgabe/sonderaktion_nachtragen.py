"""Teilnahmen an einer Sonderaktion nachtragen (ADR 0241): wer an einem Tag abgeholt hat oder zu
einer Ausgabestelle bzw. Kundengruppe gehört, anhaken und auf einmal eintragen.

Eingetragen wird nur über ``sonderaktionen.eintragen()``; wer nicht teilnehmen darf
(``hinderungsgrund()``, darin ``ausgeschlossen()``), steht mit Grund in der Liste, lässt sich aber
nicht anhaken. Wer schon eingetragen ist, wird nie ein zweites Mal eingetragen.
"""

import datetime as dt
from dataclasses import dataclass

from django.utils import timezone

from apps.ausgabe import sonderaktionen
from apps.ausgabe.models import Sonderaktion, Teilnahme
from apps.kunden import zugang
from apps.kunden.models import Abholung, Haushalt, KundenEinstellungen

ABGEHOLT = "abgeholt"
ALLE = "alle"
WER = ((ABGEHOLT, "am Tag abgeholt"), (ALLE, "alle Haushalte"))

# Vorgabe: nur, wer fehlt – nicht eingetragen (auch nicht an einem früheren Tag der Aktion) und
# hätte teilnehmen dürfen. Genau die wurden am Einlass vergessen.
FEHLT = "fehlt"
ZEIGEN = ((FEHLT, "nur wer fehlt"), (ALLE, "alle mit Hinweis"))


def nur_fehlende(zeilen: list) -> list:
    """Nur die Zeilen, die sich eintragen lassen (``Zeile.waehlbar``)."""
    return [z for z in zeilen if z.waehlbar]


@dataclass
class Zeile:
    h: Haushalt
    menge: int
    ort: object  # Ausgabestelle, an der die Teilnahme zählt
    grund: str = ""
    schon: Teilnahme | None = None

    @property
    def hauptperson(self):
        return next((p for p in self.h.personen.all() if p.ist_hauptperson), None)

    @property
    def waehlbar(self) -> bool:
        return not self.schon and not self.grund


def tage(aktion, heute: dt.date | None = None) -> tuple[dt.date, dt.date] | None:
    """Erster und letzter Tag, für den sich nachtragen lässt; None, wenn die Aktion noch nicht
    begonnen hat."""
    heute = heute or timezone.localdate()
    if aktion.von > heute:
        return None
    return aktion.von, min(aktion.bis, heute)


def tag_waehlen(aktion, text: str, heute: dt.date | None = None) -> dt.date | None:
    """Gewählter Tag, in den Zeitraum der Aktion gerückt; Vorgabe der letzte mögliche Tag."""
    grenzen = tage(aktion, heute)
    if grenzen is None:
        return None
    try:
        tag = dt.date.fromisoformat(text or "")
    except ValueError:
        return grenzen[1]
    return min(max(tag, grenzen[0]), grenzen[1])


def _haushalte():
    return Haushalt.objects.select_related("kundengruppe__ausgabestelle").prefetch_related(
        "personen", "sperren", "ausnahmen", "abholungen__ausgabestelle")  # fmt: skip


def zeile(aktion, h, tag: dt.date, ort, kind_bis: int, schon=None) -> Zeile:
    erwachsene, kinder = h.groesse(kind_bis, tag)
    ort = sonderaktionen.stelle_fuer(h, ort)
    grund = "" if schon else sonderaktionen.hinderungsgrund(aktion, h, tag, erwachsene, kinder, ort)
    return Zeile(h=h, menge=sonderaktionen.menge(aktion, erwachsene, kinder), ort=ort,
                 grund=grund, schon=schon)  # fmt: skip


def _abgeholt_bei(h, tag: dt.date, stelle):
    """Wo der Haushalt an dem Tag abgeholt hat (bei gewählter Stelle diese)."""
    if stelle is not None:
        return stelle
    return next((a.ausgabestelle for a in h.abholungen.all()
                 if a.datum == tag and a.ausgabestelle), None)  # fmt: skip


def liste(benutzer, aktion, tag: dt.date, *, wer=ABGEHOLT, stelle=None, gruppe=None) -> list[Zeile]:
    """Haushalte für die Liste: am Tag abgeholt (an der Stelle, in der Kundengruppe) oder alle
    aktiven Haushalte der Stelle bzw. Kundengruppe. Ohne Stelle und Kundengruppe bei „alle“ bleibt
    die Liste leer – sonst stünde der ganze Kundenstamm da."""
    haushalte = _haushalte()
    if wer == ABGEHOLT:
        abholungen = Abholung.objects.filter(datum=tag)
        if stelle is not None:
            abholungen = abholungen.filter(ausgabestelle=stelle)
        haushalte = haushalte.filter(pk__in=abholungen.values("haushalt_id"))
    elif stelle is None and gruppe is None:
        return []
    else:
        haushalte = haushalte.filter(status=Haushalt.Status.AKTIV)
        if stelle is not None:
            haushalte = haushalte.filter(kundengruppe__ausgabestelle=stelle)
    if gruppe is not None:
        haushalte = haushalte.filter(kundengruppe=gruppe)
    haushalte = zugang.filtern(haushalte, benutzer).order_by("kundennummer")
    schon = {t.kundennummer: t for t in Teilnahme.objects.filter(aktion=aktion)}
    kind_bis = KundenEinstellungen.laden().kind_bis_alter
    zeilen = []
    for h in haushalte:
        ort = _abgeholt_bei(h, tag, stelle) if wer == ABGEHOLT else stelle
        zeilen.append(zeile(aktion, h, tag, ort, kind_bis, schon.get(h.kundennummer)))
    return zeilen


# Auf der Kundenseite stehen außer den Teilnahmen auch Aktionen ohne Teilnahme: laufende und
# solche, die noch nicht länger als so viele Tage vorbei sind.
AM_KUNDEN_TAGE = 90


@dataclass
class AmKunden:
    """Eine Zeile der Karte „Sonderaktionen“ auf der Kundenseite."""

    aktion: object
    teilnahme: Teilnahme | None = None
    grenzen: tuple[dt.date, dt.date] | None = None  # Tage, für die sich nachtragen lässt
    grund: str = ""  # warum es am letzten möglichen Tag nicht ginge
    auswahl: tuple = ()

    @property
    def laeuft(self) -> bool:
        return self.aktion.laeuft(timezone.localdate())


def am_kunden(h, heute: dt.date | None = None) -> list[AmKunden]:
    """Sonderaktionen dieses Haushalts für die Kundenseite: jede gespeicherte Teilnahme, dazu
    begonnene Aktionen seiner Ausgabestelle ohne Teilnahme (laufend oder seit höchstens
    ``AM_KUNDEN_TAGE`` vorbei) – die lassen sich dort einzeln nachtragen."""
    heute = heute or timezone.localdate()
    teilnahmen = {
        t.aktion_id: t
        for t in Teilnahme.objects.filter(kundennummer=h.kundennummer)
        .select_related("aktion", "auswahl", "ausgabestelle")
    }  # fmt: skip
    zeilen = [AmKunden(aktion=t.aktion, teilnahme=t) for t in teilnahmen.values()]
    ort = sonderaktionen.stelle_fuer(h)
    kind_bis = KundenEinstellungen.laden().kind_bis_alter
    offene = Sonderaktion.objects.filter(
        von__lte=heute, bis__gte=heute - dt.timedelta(days=AM_KUNDEN_TAGE)
    ).exclude(pk__in=teilnahmen).prefetch_related("auswahl", "ausgabestellen")  # fmt: skip
    for a in offene:
        if not a.gilt_an(ort):
            continue
        grenzen = tage(a, heute)
        z = zeile(a, h, grenzen[1], None, kind_bis)
        zeilen.append(AmKunden(aktion=a, grenzen=grenzen, grund=z.grund,
                               auswahl=tuple(a.auswahl.all())))  # fmt: skip
    return sorted(zeilen, key=lambda z: (z.aktion.bis, z.aktion.pk), reverse=True)


def eintragen(benutzer, aktion, nummern, tag: dt.date, *, wer, stelle, auswahl, von):
    """Trägt die angehakten Haushalte ein. Rückgabe: (eingetragen, Fehler je Kundennummer).
    Jeder Haushalt wird über ``zugang`` geladen; Schon-Eingetragene werden übersprungen."""
    from django.core.exceptions import PermissionDenied
    from django.http import Http404

    kind_bis = KundenEinstellungen.laden().kind_bis_alter
    schon = set(Teilnahme.objects.filter(aktion=aktion).values_list("kundennummer", flat=True))
    eingetragen, fehler = 0, []
    for nummer in dict.fromkeys(nummern):
        if nummer in schon:
            continue
        try:
            h = zugang.haushalt(benutzer, nummer, _haushalte())
        except (Http404, PermissionDenied):
            fehler.append(f"{nummer}: keinen Kunden mit dieser Nummer gefunden")
            continue
        erwachsene, kinder = h.groesse(kind_bis, tag)
        ort = _abgeholt_bei(h, tag, stelle) if wer == ABGEHOLT else stelle
        try:
            sonderaktionen.eintragen(
                aktion, h, auswahl=auswahl, erwachsene=erwachsene, kinder=kinder,
                stelle=sonderaktionen.stelle_fuer(h, ort), von=von, heute=tag,
            )  # fmt: skip
        except sonderaktionen.SonderaktionFehler as f:
            fehler.append(f"{nummer}: {f}")
        else:
            eingetragen += 1
            schon.add(nummer)
    return eingetragen, fehler
