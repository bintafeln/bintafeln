"""Sonderaktionen am Einlass (ADR 0032): wer darf teilnehmen, wie viel, eintragen, Fristen."""

import datetime as dt

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ausgabe.models import Sonderaktion, Teilnahme, stelle_von
from apps.kunden.models import abholfrist_beginn


class SonderaktionFehler(ValueError):
    pass


def menge(aktion: Sonderaktion, erwachsene: int, kinder: int) -> int:
    if aktion.menge == Sonderaktion.Menge.JE_KIND:
        return kinder
    if aktion.menge == Sonderaktion.Menge.JE_PERSON:
        return erwachsene + kinder
    return 1


def stelle_fuer(h, stelle=None):
    """An welcher Ausgabestelle die Aktion zählt: die am Einlass gewählte, sonst die der
    Kundengruppe des Haushalts."""
    return stelle_von(h, stelle)


def ausgeschlossen(h, heute: dt.date, stelle=None) -> str:
    """Grund, warum der Haushalt heute an keiner Sonderaktion teilnehmen darf, sonst "".

    Teilnehmen darf nur, wer einen gültigen Ausweis hat und dessen Ampel am Einlass grün oder
    gelb ist – bei Rot nie. Die Ampel zählt so, wie sie beim Kommen stand: die heutige Abholung
    selbst macht sie nicht rot, weil die Sonderaktion oft erst danach eingetragen wird."""
    from apps.ausgabe import ampel
    from apps.ausgabe.models import AusgabeEinstellungen

    ausweis = h.ausweis_gueltig_bis
    if ausweis is None:
        return "Nur mit gültigem Ausweis: kein Ablaufdatum des Ausweises hinterlegt."
    if ausweis < heute:
        return f"Nur mit gültigem Ausweis: abgelaufen am {ausweis:%d.%m.%Y}."
    bewertung = ampel.bewerten(h, heute, stelle, AusgabeEinstellungen.laden(), vor_abholung=True)
    if bewertung.farbe == ampel.ROT:
        return "Nicht bei roter Ampel."
    return ""


def fuer_haushalt(h, heute: dt.date, erwachsene: int, kinder: int, stelle=None) -> list[dict]:
    """Heute an dieser Ausgabestelle laufende Aktionen mit Teilnahme (falls schon eingetragen)
    und Berechtigung. ``stelle``: die am Einlass gewählte Ausgabestelle."""
    ort = stelle_fuer(h, stelle)
    laufende = Sonderaktion.objects.filter(von__lte=heute, bis__gte=heute).prefetch_related(
        "auswahl", "ausgabestellen"
    )
    aktionen = [a for a in laufende if a.gilt_an(ort)]
    teilnahmen = {
        t.aktion_id: t
        for t in Teilnahme.objects.filter(kundennummer=h.kundennummer, aktion__in=aktionen)
        .select_related("auswahl")
    }  # fmt: skip
    ergebnis = []
    sperre = ausgeschlossen(h, heute, stelle) if aktionen else ""
    for a in aktionen:
        anzahl = menge(a, erwachsene, kinder)
        grund = ""
        if sperre:
            grund = sperre
        elif a.nur_mit_kindern and not kinder:
            grund = "Nur für Haushalte mit Kindern."
        elif anzahl < 1:
            grund = "Keine Personen, für die es etwas gibt."
        ergebnis.append({"aktion": a, "auswahl": list(a.auswahl.all()), "menge": anzahl,
                         "teilnahme": teilnahmen.get(a.pk), "grund": grund})  # fmt: skip
    return ergebnis


def hinderungsgrund(aktion, h, heute: dt.date, erwachsene: int, kinder: int, stelle=None) -> str:
    """Warum der Haushalt an diesem Tag nicht an der Aktion teilnehmen kann, sonst ""."""
    if not aktion.laeuft(heute):
        return f"„{aktion}“ läuft heute nicht."
    if not aktion.gilt_an(stelle_fuer(h, stelle)):
        return f"„{aktion}“ gibt es an dieser Ausgabestelle nicht."
    if sperre := ausgeschlossen(h, heute, stelle):
        return sperre
    if aktion.nur_mit_kindern and not kinder:
        return f"„{aktion}“ gibt es nur für Haushalte mit Kindern."
    if menge(aktion, erwachsene, kinder) < 1:
        return f"Bei „{aktion}“ bekommt dieser Haushalt nichts."
    return ""


def eintragen(aktion, h, *, auswahl, erwachsene, kinder, stelle, von, heute=None) -> Teilnahme:
    heute = heute or timezone.localdate()
    if grund := hinderungsgrund(aktion, h, heute, erwachsene, kinder, stelle):
        raise SonderaktionFehler(grund)
    anzahl = menge(aktion, erwachsene, kinder)
    optionen = list(aktion.auswahl.all())
    if optionen and auswahl not in optionen:
        raise SonderaktionFehler("Bitte eine Auswahl treffen.")
    try:
        with transaction.atomic():
            return Teilnahme.objects.create(
                aktion=aktion, kundennummer=h.kundennummer, auswahl=auswahl, menge=anzahl,
                ausgabestelle=stelle, eingetragen_von=von[:100],
            )  # fmt: skip
    except IntegrityError:
        raise SonderaktionFehler(f"„{aktion}“ ist für diesen Haushalt schon eingetragen.") from None


def fristen_anwenden(heute: dt.date | None = None) -> int:
    """Teilnahmen werden so lange aufbewahrt wie Abholungen."""
    grenze = timezone.make_aware(dt.datetime.combine(abholfrist_beginn(heute), dt.time()))
    return Teilnahme.objects.filter(zeitpunkt__lt=grenze).delete()[0]
