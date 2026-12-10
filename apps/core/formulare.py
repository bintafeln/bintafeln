"""Formulare zum Ausdrucken (ADR 0267): Vordrucke, die man öfter braucht, an einer Stelle –
„Post und Formulare → Formulare“.

Jedes Formular braucht das Recht ``formulare.drucken``; ein Formular, das nicht jeder drucken
soll, nennt zusätzlich ein eigenes ``recht``. Gedruckt wird wie überall nur über PDFs
(``apps.core.pdf``). Neue Formulare hier in ``FORMULARE`` eintragen.
"""

import io
from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image as PilImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from apps.core import zeichen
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
    ("Datum", "Ausgabestelle"),
    ("Kundennummer", ""),
    ("Personen gesamt", ""),
    ("davon Erwachsene", "davon Kinder"),
    ("Kürzel Einlass", ""),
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
    halbe = breite / 2
    leinwand.setFont("Helvetica", 13)
    leinwand.setStrokeColor(colors.black)
    for links_text, rechts_text in ZEILEN:
        y -= abstand
        teile = [(links, links_text, halbe - 6 * mm if rechts_text else breite)]
        if rechts_text:
            teile.append((links + halbe, rechts_text, halbe))
        for x, beschriftung, spalte in teile:
            leinwand.drawString(x, y, f"{beschriftung}:")
            start = x + leinwand.stringWidth(f"{beschriftung}: ", "Helvetica", 13)
            leinwand.line(start, y - 1, x + spalte, y - 1)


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
