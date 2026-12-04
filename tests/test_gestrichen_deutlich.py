"""„Tour gestrichen“ fällt auf: rot, fett und größer – im PDF des Fahrerplans und auf den Seiten."""

from pathlib import Path

from django.conf import settings
from reportlab.platypus import Paragraph

from apps.core.pdf import ZELLE


def test_pdf_zelle_rot_fett_und_groesser(monkeypatch):
    from apps.fahrdienst import pdf

    gesehen = []
    echt = pdf.Paragraph

    def merken(inhalt, stil):
        gesehen.append((inhalt, stil.fontSize))
        return echt(inhalt, stil)

    monkeypatch.setattr(pdf, "Paragraph", merken)

    class Platz:
        streichung = object()

    class Tour:
        name = "Nordtour"

    import datetime

    pdf._tabelle([(datetime.date(2026, 12, 7), [(None, [Platz()])])], [Tour()], 12, 500)
    inhalt = next(i for i, _ in gesehen if "Tour gestrichen" in i)
    assert 'color="#b3261e"' in inhalt and "<b>" in inhalt
    assert 'size="14"' in inhalt  # zwei Punkt größer als die Zelle
    Paragraph(inhalt, ZELLE)  # ReportLab kann das Markup lesen


def test_css_rot_und_groesser():
    css = (Path(settings.BASE_DIR) / "static/css/bintafeln.css").read_text()
    regel = css.split(".fd-gestrichen {")[1].split("}")[0]
    assert "#b3261e" in regel and "font-weight: 700" in regel and "font-size: 1.1em" in regel
    assert ":root[data-nacht] .fd-gestrichen" in css
