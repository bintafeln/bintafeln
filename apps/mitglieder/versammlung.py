"""Jahreshauptversammlung vorbereiten (ADR 0262): Einladung über den Serienbrief, Teilnehmerliste
der Mitglieder zum Unterschreiben und Abschnitte der Module (z. B. Finanzbericht).

Die Teilnehmerliste zeigt Anschrift und E-Mail, damit jedes Mitglied seine Angaben prüfen kann;
daneben ist Platz für Änderungen (oder eine fehlende E-Mail-Adresse) und die Unterschrift."""

import datetime as dt

from django.db.models import Q
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from apps.core.pdf import Pdf
from apps.mitglieder.models import Mitglied

KOPF = ["Nr.", "Name", "Anschrift", "E-Mail", "Änderungen (Anschrift, E-Mail)", "Unterschrift"]
BREITEN = [0.06, 0.17, 0.21, 0.19, 0.20, 0.17]
HINWEIS = (
    "Bitte prüfen Sie Ihre Anschrift und Ihre E-Mail-Adresse. Stimmt etwas nicht mehr oder fehlt "
    "Ihre E-Mail-Adresse, tragen Sie sie bitte in der Spalte „Änderungen“ ein. Mit Ihrer "
    "Unterschrift bestätigen Sie Ihre Teilnahme."
)


def mitglieder_am(tag: dt.date):
    """Wer am Tag der Versammlung Mitglied ist, nach Name sortiert."""
    return sorted(
        Mitglied.objects.select_related("adresse", "adresse__konto").filter(
            Q(austritt__isnull=True) | Q(austritt__gte=tag), eintritt__lte=tag
        ),
        key=lambda m: (
            (m.adresse.nachname or m.adresse.organisation or m.adresse.name).lower(),
            (m.adresse.vorname or "").lower(),
        ),
    )


def _name(m: Mitglied) -> str:
    a = m.adresse
    if a.art == a.Art.ORGANISATION:
        return a.name
    teile = [a.nachname, a.vorname]
    return ", ".join(t for t in teile if t) or a.name


def _anschrift(m: Mitglied) -> str:
    a = m.adresse
    ort = " ".join(t for t in (a.plz, a.ort) if t)
    return ", ".join(t for t in (a.zusatz, a.strasse, ort) if t)


def zeilen(tag: dt.date) -> list[list[str]]:
    """Je Mitglied Nummer, Name, Anschrift, E-Mail und zwei leere Felder zum Schreiben."""
    return [[m.nummer, _name(m), _anschrift(m), m.adresse.mail, "", ""] for m in mitglieder_am(tag)]


def _frei():
    # Wirklich leer (ein leerer Text würde im PDF als „–“ erscheinen) und hoch genug zum Schreiben
    return Spacer(1, 9 * mm)


def teilnehmerliste_pdf(tag: dt.date) -> bytes:
    """Teilnehmerliste im Querformat mit Gitter und Platz zum Schreiben."""
    pdf = Pdf(f"Jahreshauptversammlung am {tag:%d.%m.%Y}", "Teilnehmerliste der Mitglieder",
              seitengroesse=landscape(A4))  # fmt: skip
    pdf.absatz(HINWEIS)
    pdf.abstand()
    daten = [[w if w else _frei() for w in z] for z in zeilen(tag)]
    pdf.tabelle(KOPF, daten, breiten=BREITEN, gitter=True, luft=True)
    return pdf.erzeugen()


def tagesordnung(jahr: int) -> list:
    """Die Punkte der Tagesordnung dieses Jahres in ihrer Reihenfolge."""
    from apps.mitglieder.models import Tagesordnungspunkt

    return list(Tagesordnungspunkt.objects.filter(jahr=jahr).order_by("reihenfolge", "pk"))


def tagesordnung_text(jahr: int) -> str:
    """Die Tagesordnung als nummerierte Liste, je Zeile ein Punkt, Unterpunkte als a), b) …
    darunter – für den Platzhalter ``{tagesordnung}`` der Einladung. Ohne Punkte leer."""
    zeilen = []
    for nr, punkt in enumerate(tagesordnung(jahr), start=1):
        zeilen.append(f"{nr}. {punkt.titel}")
        zeilen += [f"{buchstabe(i)}) {u}" for i, u in enumerate(punkt.unterpunkt_liste)]
    return "\n".join(zeilen)


def buchstabe(i: int) -> str:
    """a, b, … z, aa, ab … für die Unterpunkte."""
    return (buchstabe(i // 26 - 1) if i >= 26 else "") + chr(97 + i % 26)
