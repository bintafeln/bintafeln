"""Betriebsanleitung als PDF (ADR 0213): für die Person, die eine Installation betreut oder
übernimmt.

Teil A ist der Text aus ``docs/betriebsanleitung.md`` (gilt für jede Tafel, wird mit dem Programm
gepflegt). Teil B trägt bintafeln selbst zusammen: was in dieser Installation eingerichtet ist –
nie Passwörter, PINs oder Schlüssel. Teil C sind die Übergabe-Notizen der Tafel.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape
from pathlib import Path

from django.conf import settings
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, Preformatted

from apps.core import zeichen
from apps.core.pdf import TEXT, TITEL, UEBERSCHRIFT, Pdf

QUELLE = Path(settings.BASE_DIR) / "docs" / "betriebsanleitung.md"
KAPITEL = ParagraphStyle("kapitel", parent=TITEL, fontSize=14, leading=18, spaceBefore=2 * mm)
PUNKT = ParagraphStyle("punkt", parent=TEXT, leftIndent=6 * mm, bulletIndent=1.5 * mm,
                       spaceAfter=1 * mm)  # fmt: skip
ABSATZ = ParagraphStyle("absatz", parent=TEXT, spaceAfter=2 * mm)
BEFEHL = ParagraphStyle("befehl", parent=TEXT, fontName="Courier", fontSize=8.5, leading=11,
                        leftIndent=6 * mm, spaceAfter=2 * mm)  # fmt: skip
VERZEICHNIS = ParagraphStyle("verzeichnis", parent=TEXT, leftIndent=4 * mm, leading=14)


@dataclass
class Block:
    art: str  # kapitel, absatz, punkt, nummer, befehl
    text: str
    nummer: str = ""


def bloecke(text: str) -> list[Block]:
    """Liest die einfache Auszeichnung der Anleitung: „# Kapitel“, Absätze, „- “ Aufzählung,
    „1. “ nummerierte Schritte, vier Leerzeichen = Befehl. Mehr gibt es absichtlich nicht."""
    liste: list[Block] = []
    absatz: list[str] = []

    def absatz_ende():
        if absatz:
            liste.append(Block("absatz", " ".join(absatz)))
            absatz.clear()

    for zeile in text.splitlines():
        if zeile.startswith("    ") and zeile.strip():
            absatz_ende()
            if liste and liste[-1].art == "befehl":
                liste[-1].text += "\n" + zeile[4:]
            else:
                liste.append(Block("befehl", zeile[4:]))
        elif zeile.startswith("# "):
            absatz_ende()
            liste.append(Block("kapitel", zeile[2:].strip()))
        elif zeile.startswith("- "):
            absatz_ende()
            liste.append(Block("punkt", zeile[2:].strip()))
        elif treffer := re.match(r"(\d+)\. (.*)", zeile):
            absatz_ende()
            liste.append(Block("nummer", treffer.group(2).strip(), treffer.group(1)))
        elif not zeile.strip():
            absatz_ende()
        else:
            absatz.append(zeile.strip())
    absatz_ende()
    return liste


def _satz(text: str) -> str:
    """Text für ReportLab: maskiert, dann **fett** und `Befehl` umgesetzt."""
    sicher = escape(zeichen.bereinigen(text))
    sicher = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", sicher)
    return re.sub(r"`(.+?)`", r'<font face="Courier">\1</font>', sicher)


def kapitel_titel() -> list[str]:
    return [b.text for b in bloecke(QUELLE.read_text(encoding="utf-8")) if b.art == "kapitel"]


def installation(request) -> list[tuple[str, list[tuple[str, str]]]]:
    """Teil B: was hier eingerichtet ist. Nur Angaben, die kein Geheimnis sind."""
    from apps.core import mail, module
    from apps.core.models import MailEinstellungen, TafelEinstellungen
    from bintafeln import version

    tafel = TafelEinstellungen.laden()
    an = module.eingeschaltet()
    grund = [
        ("Name der Tafel", tafel.name),
        ("Anschrift", tafel.anschrift),
        ("E-Mail der Tafel", tafel.email),
        ("Adresse dieser Installation", request.build_absolute_uri("/")),
        ("Installierte Version", version.version()),
        ("Eingeschaltete Module",
         ", ".join(m.titel for m in module.alle() if m.kennung in an) or "keine"),
    ]  # fmt: skip
    m = MailEinstellungen.laden()
    post = [
        ("Mailversand", "eingerichtet" if mail.eingerichtet() else "nicht eingerichtet"),
        ("Server zum Senden", f"{m.server}:{m.port}" if m.server else ""),
        ("Benutzername", m.benutzer),
        ("Absender", m.absender),
        ("Passwort", "verschlüsselt gespeichert, steht nicht in dieser Anleitung"),
    ]
    teile = [("Tafel und Programm", grund), ("E-Mail", post)]
    for mod in module.alle():
        if mod.kennung in an and mod.anleitung:
            teile += [(titel, zeilen) for titel, zeilen in mod.anleitung(request) if zeilen]
    return teile


def pdf(request) -> bytes:
    from apps.core.models import UebergabeNotiz
    from bintafeln import version

    untertitel = (f"bintafeln {version.version()} – für die Person, die diese Installation "
                  "betreut oder übernimmt")  # fmt: skip
    dokument = Pdf("Betriebsanleitung", untertitel)
    alle = bloecke(QUELLE.read_text(encoding="utf-8"))
    titel = [b.text for b in alle if b.art == "kapitel"]
    dokument.element(Paragraph("Inhalt", UEBERSCHRIFT))
    for nr, name in enumerate(titel, 1):
        dokument.element(Paragraph(f"A{nr}&nbsp;&nbsp;{_satz(name)}", VERZEICHNIS))
    dokument.element(Paragraph("B&nbsp;&nbsp;Diese Installation", VERZEICHNIS))
    dokument.element(Paragraph("C&nbsp;&nbsp;Übergabe-Notizen der Tafel", VERZEICHNIS))
    nr = 0
    for b in alle:
        if b.art == "kapitel":
            nr += 1
            dokument.element(PageBreak())
            dokument.element(Paragraph(f"A{nr}&nbsp;&nbsp;{_satz(b.text)}", KAPITEL))
        elif b.art == "absatz":
            dokument.element(Paragraph(_satz(b.text), ABSATZ))
        elif b.art == "punkt":
            dokument.element(Paragraph(_satz(b.text), PUNKT, bulletText="•"))
        elif b.art == "nummer":
            dokument.element(Paragraph(_satz(b.text), PUNKT, bulletText=f"{b.nummer}."))
        else:
            dokument.element(Preformatted(zeichen.bereinigen(b.text), BEFEHL))
    dokument.element(PageBreak())
    dokument.element(Paragraph("B&nbsp;&nbsp;Diese Installation", KAPITEL))
    dokument.absatz("Von bintafeln beim Erzeugen dieses PDFs zusammengetragen. Passwörter, PINs "
                    "und Schlüssel stehen hier nie.")  # fmt: skip
    for ueberschrift, zeilen in installation(request):
        dokument.ueberschrift(ueberschrift)
        dokument.angaben([(k, v or "–") for k, v in zeilen])
    dokument.element(PageBreak())
    dokument.element(Paragraph("C&nbsp;&nbsp;Übergabe-Notizen der Tafel", KAPITEL))
    notizen = list(UebergabeNotiz.objects.all())
    if not notizen:
        dokument.absatz("Noch keine Übergabe-Notizen eingetragen. Sie werden in bintafeln unter "
                        "„Einstellungen → Systemsteuerung → Betriebsanleitung und Übergabe“ "
                        "gepflegt.")  # fmt: skip
    for n in notizen:
        dokument.ueberschrift(n.titel)
        dokument.absatz(n.text or "–")
        dokument.absatz(f"Stand {n.geaendert_am:%d.%m.%Y}, {n.geaendert_von or '–'}", klein=True)
    return dokument.erzeugen()
