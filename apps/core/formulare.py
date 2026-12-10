"""Formulare zum Ausdrucken (ADR 0267): Vordrucke, die man öfter braucht, an einer Stelle –
„Post und Formulare → Formulare“.

Jedes Formular braucht das Recht ``formulare.drucken``; ein Formular, das nicht jeder drucken
soll, nennt zusätzlich ein eigenes ``recht``. Gedruckt wird wie überall nur über PDFs
(``apps.core.pdf``). Neue Formulare hier in ``FORMULARE`` eintragen.
"""

import io
from collections.abc import Callable
from dataclasses import dataclass

from django.utils import timezone
from PIL import Image as PilImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from apps.core import privatdateien, zeichen
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

RECHT = "formulare.drucken"


@dataclass(frozen=True)
class Formular:
    kennung: str
    titel: str
    beschreibung: str
    erzeugen: Callable[[], bytes]
    recht: str = ""  # zusätzlich zu ``RECHT``; leer = alle, die Formulare drucken dürfen


def _logo(tafel):
    """Das Logo der Tafel fürs PDF – oder ``None`` (dann steht dort nur der Name)."""
    if not tafel.logo:
        return None
    try:
        with tafel.logo.open("rb") as datei:
            bild = PilImage.open(io.BytesIO(datei.read()))
            bild.load()
    except (OSError, ValueError):
        return None
    puffer = io.BytesIO()
    bild.convert("RGBA").save(puffer, format="PNG")
    puffer.seek(0)
    return ImageReader(puffer)


# „Karte vergessen“: drei gleiche Zettel auf einer A4-Seite, zum Abschneiden
ZETTEL = 3
RAND = 10 * mm
ZEILEN = [
    ("Datum", "Kundennummer"),
    ("Personen gesamt", "Erwachsene", "Kinder"),
    ("Kürzel Einlass",),
]


def _zettel(leinwand, oben: float, hoehe: float, tafel, logo) -> None:
    breite = A4[0] - 2 * RAND
    links = RAND
    y = oben - 10 * mm
    name = zeichen.bereinigen(tafel.name or "")
    if logo:
        leinwand.drawImage(logo, links, y - 3 * mm, width=26 * mm, height=13 * mm,
                           preserveAspectRatio=True, anchor="w", mask="auto")  # fmt: skip
        text_links = links + 29 * mm
    else:
        text_links = links
    leinwand.setFont("Helvetica-Bold", 18)
    leinwand.drawString(text_links, y, "Karte vergessen")
    leinwand.setFont("Helvetica", 11)
    if name:
        leinwand.drawRightString(links + breite, y, name)
    leinwand.setFont("Helvetica", 10)
    leinwand.setFillColor(colors.grey)
    leinwand.drawString(text_links, y - 6 * mm,
                        "Vom Einlass ausgefüllt – bitte bei der Ausgabe vorzeigen.")  # fmt: skip
    leinwand.setFillColor(colors.black)
    abstand = (hoehe - 29 * mm) / len(ZEILEN)
    y -= 10 * mm
    leinwand.setFont("Helvetica", 13)
    leinwand.setStrokeColor(colors.black)
    for felder in ZEILEN:
        y -= abstand
        spalte = breite / len(felder)
        for i, beschriftung in enumerate(felder):
            x = links + i * spalte
            ende = x + spalte - (6 * mm if i < len(felder) - 1 else 0)
            leinwand.drawString(x, y, f"{beschriftung}:")
            start = x + leinwand.stringWidth(f"{beschriftung}: ", "Helvetica", 13)
            leinwand.line(start, y - 1, ende, y - 1)


def karte_vergessen() -> bytes:
    tafel = TafelEinstellungen.laden()
    logo = _logo(tafel)
    puffer = io.BytesIO()
    leinwand = canvas.Canvas(puffer, pagesize=A4)
    leinwand.setTitle("Karte vergessen")
    leinwand.setAuthor(tafel.name or "bintafeln")
    leinwand.setCreator("bintafeln")
    hoehe = (A4[1] - 2 * RAND) / ZETTEL
    for i in range(ZETTEL):
        oben = A4[1] - RAND - i * hoehe
        _zettel(leinwand, oben, hoehe, tafel, logo)
        if i < ZETTEL - 1:  # Schnittlinie
            leinwand.saveState()
            leinwand.setStrokeColor(colors.grey)
            leinwand.setDash(3, 3)
            leinwand.line(RAND / 2, oben - hoehe, A4[0] - RAND / 2, oben - hoehe)
            leinwand.setFont("Helvetica", 7)
            leinwand.setFillColor(colors.grey)
            leinwand.drawRightString(A4[0] - RAND / 2, oben - hoehe - 3 * mm, "hier abschneiden")
            leinwand.restoreState()
    leinwand.showPage()
    leinwand.save()
    return puffer.getvalue()


FORMULARE = [
    Formular(
        "karte-vergessen", "Karte vergessen",
        "Zettel für den Einlass, wenn jemand den Kundenausweis vergessen hat: Kundennummer, "
        "Personen, Erwachsene und Kinder eintragen – der Kunde zeigt ihn bei der Ausgabe vor. "
        "Drei große Zettel auf einer A4-Seite.",
        karte_vergessen,
    ),
]  # fmt: skip


def darf(benutzer, formular: Formular) -> bool:
    return rollen.hat_recht(benutzer, RECHT) and (
        not formular.recht or rollen.hat_recht(benutzer, formular.recht)
    )


def sichtbare(benutzer) -> list[Formular]:
    return [f for f in FORMULARE if darf(benutzer, f)]


def finden(kennung: str) -> Formular | None:
    return next((f for f in FORMULARE if f.kennung == kennung), None)


# --- Hochgeladene Formulare (ADR 0268) ------------------------------------------------------

VERWALTEN = "formulare.verwalten"
MAX_MB = 20
WEITERE = "Weitere Formulare"  # Überschrift für Formulare ohne eigene
EINGEBAUT = "Von bintafeln erstellt"
# erlaubte Dateien: Endung → Medientyp (der Typ des Browsers ist nicht verlässlich)
ENDUNGEN = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
}


def endung(dateiname: str) -> str:
    return dateiname.rsplit(".", 1)[-1].lower() if "." in dateiname else ""


def darf_datei(benutzer, datei) -> bool:
    """Herunterladen: Recht „Formulare ausdrucken“ und – wenn Rollen angehakt sind – eine davon
    (Admin immer). Wer Formulare pflegt, sieht alle."""
    if not rollen.hat_recht(benutzer, RECHT):
        return False
    if rollen.hat_recht(benutzer, VERWALTEN):
        return True
    fuer = {g.name for g in datei.rollen.all()}
    meine = rollen.rollen_von(benutzer)
    return not fuer or rollen.ADMIN in meine or bool(fuer & meine)


def hochgeladene(benutzer) -> list[tuple[str, list]]:
    """[(Überschrift, Formulare)] für ``benutzer``, Überschriften alphabetisch, „Weitere
    Formulare“ zuletzt."""
    from apps.core.models import FormularDatei

    gruppen: dict[str, list] = {}
    for datei in FormularDatei.objects.prefetch_related("rollen"):
        if darf_datei(benutzer, datei):
            gruppen.setdefault(datei.gruppe or WEITERE, []).append(datei)
    return sorted(gruppen.items(), key=lambda g: (g[0] == WEITERE, g[0].casefold()))


def ueberschriften() -> list[str]:
    """Schon vergebene Überschriften als Vorschlag beim Hochladen."""
    from apps.core.models import FormularDatei

    werte = FormularDatei.objects.exclude(gruppe="").values_list("gruppe", flat=True)
    return sorted(set(werte), key=str.casefold)


def datei_ablegen(datei, hochgeladen, von: str) -> None:
    """Legt die hochgeladene Datei verschlüsselt ab (ersetzt eine vorhandene) und füllt die
    Angaben dazu; gespeichert wird ``datei`` danach vom Aufrufer."""
    from apps.core.models import FormularDatei

    alt = datei.datei
    datei.datei = privatdateien.ablegen(FormularDatei.ORDNER, hochgeladen.read())
    datei.dateiname = hochgeladen.name[-200:]
    datei.typ = ENDUNGEN[endung(hochgeladen.name)]
    datei.groesse = hochgeladen.size
    datei.hochgeladen_am = timezone.now()
    datei.hochgeladen_von = von[:150]
    if alt:
        privatdateien.loeschen(FormularDatei.ORDNER, alt)
