"""Sonderaktionen am Einlass (ADR 0032): wer darf teilnehmen, wie viel, eintragen, Fristen."""

import datetime as dt
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.db.models import Q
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


# --- Rückfrage beim Eintragen der Abholung -----------------------------------------------------
# Wer am Einlass „Abholung eintragen“ drückt, obwohl der Kunde eine laufende Sonderaktion noch
# bekommen könnte, wird gefragt (großes Fenster, roter Pfeil) – jedes Mal, bis im Fenster
# entschieden ist. Nur wo das Fenster nicht erscheinen kann (Browser ohne Skripte), geht das zweite
# Mal ohne Frage weiter; das merkt sich der gemeinsame Cache (ADR 0093), nicht die Datenbank.

FRAGE_STUNDEN = 24


def offene(liste: list[dict]) -> list[dict]:
    """Aus ``fuer_haushalt()``: Aktionen, die der Haushalt jetzt noch bekommen kann."""
    return [s for s in liste if not s["teilnahme"] and not s["grund"]]


def _frage_schluessel(kundennummer: str, heute: dt.date) -> str:
    return f"einlass-sonderaktion-gefragt:{heute:%Y-%m-%d}:{kundennummer}"


def schon_gefragt(kundennummer: str, heute: dt.date) -> bool:
    from django.core.cache import cache

    return bool(cache.get(_frage_schluessel(kundennummer, heute)))


def gefragt(kundennummer: str, heute: dt.date) -> None:
    from django.core.cache import cache

    cache.set(_frage_schluessel(kundennummer, heute), True, FRAGE_STUNDEN * 3600)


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


# --- Übersicht nach Ausgabestellen ------------------------------------------------------------


@dataclass
class StellenZeile:
    """Eine Zeile der Übersicht: Ist-Haushalte der Ausgabestelle, wie viele davon teilgenommen
    haben und wie viel ausgegeben wurde."""

    name: str
    ist: int | None = 0  # None = keine Ausgabestelle, also kein Bestand
    haushalte: int = 0
    stueck: int = 0

    @property
    def anteil(self) -> int | None:
        """Wie viele der Ist-Haushalte teilgenommen haben, in Prozent."""
        return round(100 * self.haushalte / self.ist) if self.ist else None


def nach_stellen(aktion: Sonderaktion, heute: dt.date | None = None):
    """Je Ausgabestelle untereinander: Ist-Haushalte (aktive Haushalte ihrer Kundengruppen, bei
    „nur mit Kindern“ nur die mit Kindern), teilgenommene Haushalte und ausgegebene Stück
    (z. B. Gutscheine). Gezeigt werden die Ausgabestellen der Aktion (ohne Auswahl alle aktiven)
    und jede, an der jemand teilgenommen hat. Liefert (Zeilen, Summe)."""
    from collections import Counter

    from django.db.models import Count, Sum

    from apps.kunden.models import Ausgabestelle, Haushalt, KundenEinstellungen

    heute = heute or timezone.localdate()
    aktive = Haushalt.objects.filter(status=Haushalt.Status.AKTIV,
                                     kundengruppe__ausgabestelle__isnull=False)  # fmt: skip
    if aktion.nur_mit_kindern:
        kind_bis = KundenEinstellungen.laden().kind_bis_alter
        ist = Counter(h.kundengruppe.ausgabestelle_id
                      for h in aktive.select_related("kundengruppe").prefetch_related("personen")
                      if h.groesse(kind_bis, heute)[1])  # fmt: skip
    else:
        je_stelle = aktive.order_by().values("kundengruppe__ausgabestelle").annotate(n=Count("pk"))
        ist = Counter({r["kundengruppe__ausgabestelle"]: r["n"] for r in je_stelle})
    teil = {r["ausgabestelle"]: (r["n"], r["m"] or 0)
            for r in aktion.teilnahmen.order_by().values("ausgabestelle")
            .annotate(n=Count("pk"), m=Sum("menge"))}  # fmt: skip
    gewaehlt = set(aktion.ausgabestellen.values_list("pk", flat=True))
    stellen = Ausgabestelle.objects.filter(
        Q(pk__in=gewaehlt) if gewaehlt else Q(aktiv=True)
    ) | Ausgabestelle.objects.filter(pk__in=[s for s in teil if s])
    zeilen = []
    for s in stellen.distinct().order_by("name"):
        n, m = teil.get(s.pk, (0, 0))
        zeilen.append(StellenZeile(s.name, ist.get(s.pk, 0), n, m))
    if None in teil:
        n, m = teil[None]
        zeilen.append(StellenZeile("ohne Ausgabestelle", None, n, m))
    summe = StellenZeile("Zusammen", sum(z.ist or 0 for z in zeilen),
                         sum(z.haushalte for z in zeilen),
                         sum(z.stueck for z in zeilen))  # fmt: skip
    return zeilen, summe


def uebersicht_pdf(aktion: Sonderaktion, heute: dt.date | None = None, vorlage=None) -> bytes:
    """Die Übersicht der Aktion nach Ausgabestellen als PDF zum Ausdrucken. ``vorlage``: eine
    Serienbrief-Vorlage, deren Text (z. B. ein Anschreiben) über der Übersicht steht."""
    from apps.core.models import TafelEinstellungen
    from apps.core.pdf import RAND, Pdf

    heute = heute or timezone.localdate()
    zeilen, summe = nach_stellen(aktion, heute)
    tafel = TafelEinstellungen.laden().name
    zeitraum = f"{aktion.von:%d.%m.%Y} – {aktion.bis:%d.%m.%Y}"
    doc = Pdf(str(aktion), " · ".join(filter(None, [tafel, zeitraum, f"Stand {heute:%d.%m.%Y}"])))
    angaben = [("Wie viel", aktion.get_menge_display()
                + (", nur Haushalte mit Kindern" if aktion.nur_mit_kindern else ""))]  # fmt: skip
    doc.angaben(angaben)
    doc.abstand()
    if vorlage is not None:
        _brieftext(doc, vorlage, heute, doc.seitengroesse[0] - 2 * RAND)
    doc.ueberschrift("Nach Ausgabestellen")
    doc.tabelle(
        ["Ausgabestelle", ist_titel(aktion), "Teilgenommen", "Anteil", "Ausgegeben"],
        [[z.name, "–" if z.ist is None else z.ist, z.haushalte,
          "–" if z.anteil is None else f"{z.anteil} %", z.stueck]
         for z in [*zeilen, summe]],
        breiten=[0.36, 0.17, 0.17, 0.13, 0.17], rechts=(1, 2, 3, 4), summe=True, gitter=True,
    )  # fmt: skip
    doc.absatz(f"{ist_titel(aktion)}: aktive Haushalte in den Kundengruppen der Ausgabestelle am "
               f"{heute:%d.%m.%Y}. Ausgegeben: Stück laut Teilnahmen.", klein=True)  # fmt: skip
    return doc.erzeugen()


def _brieftext(doc, vorlage, heute: dt.date, breite: float) -> None:
    """Betreff und Text einer Serienbrief-Vorlage – ohne Empfänger, mit neutraler Anrede; die
    allgemeinen Platzhalter (Datum, Jahr, Tafel) sind eingesetzt."""
    from apps.serienbriefe import empfaenger as emp
    from apps.serienbriefe import gestaltung

    betreff, html = gestaltung.brief(vorlage, emp.ohne_empfaenger()[0], emp.allgemein(heute.year))
    if betreff:
        doc.ueberschrift(betreff)
    for teil in gestaltung.flowables(html, breite):
        doc.element(teil)
    doc.abstand()


def ist_titel(aktion: Sonderaktion) -> str:
    return "Ist-Haushalte mit Kindern" if aktion.nur_mit_kindern else "Ist-Haushalte"
