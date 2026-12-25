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


# --- Versammlung durchführen (ADR 0287) ----------------------------------------------------------

OFFEN, AKTUELL, ERLEDIGT = "offen", "aktuell", "erledigt"


def _lauf(jahr: int):
    from apps.mitglieder.models import Versammlungslauf

    return Versammlungslauf.objects.get_or_create(jahr=jahr)[0]


def stand(jahr: int) -> list[dict]:
    """Die Tagesordnung mit dem Zustand je Punkt: erledigt (alles vor dem laufenden Punkt, am Ende
    alles), aktuell, offen."""
    from apps.mitglieder.models import Versammlungslauf

    punkte = tagesordnung(jahr)
    lauf = Versammlungslauf.objects.filter(jahr=jahr).first()
    aktuell = lauf.punkt_id if lauf else None
    fertig = bool(lauf and lauf.fertig)
    stelle = next((i for i, p in enumerate(punkte) if p.pk == aktuell), None)
    zeilen = []
    for i, p in enumerate(punkte):
        if fertig or (stelle is not None and i < stelle):
            zustand = ERLEDIGT
        else:
            zustand = AKTUELL if i == stelle else OFFEN
        zeilen.append({"punkt": p, "nr": i + 1, "zustand": zustand})
    return zeilen


def schritt(jahr: int, aktion: str, punkt_pk: int | None = None) -> None:
    """Weiter, zurück, von vorn oder zu einem bestimmten Punkt. „Weiter“ nach dem letzten Punkt
    beendet die Versammlung (alles erledigt), „zurück“ vom ersten führt vor den Beginn."""
    punkte = tagesordnung(jahr)
    lauf = _lauf(jahr)
    stelle = next((i for i, p in enumerate(punkte) if p.pk == lauf.punkt_id), None)
    if aktion == "vorn" or not punkte:
        neu, fertig = None, False
    elif aktion == "punkt":
        neu = next((p for p in punkte if p.pk == punkt_pk), None)
        if neu is None:
            return
        fertig = False
    elif aktion == "weiter":
        if lauf.fertig:
            return
        nach = 0 if stelle is None else stelle + 1
        neu, fertig = (punkte[nach], False) if nach < len(punkte) else (None, True)
    elif aktion == "zurueck":
        if lauf.fertig:
            neu, fertig = punkte[-1], False
        elif stelle is None:
            return
        else:
            neu, fertig = (punkte[stelle - 1] if stelle else None), False
    else:
        return
    lauf.punkt, lauf.fertig = neu, fertig
    lauf.save()
