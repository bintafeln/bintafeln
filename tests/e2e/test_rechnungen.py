"""Rechnungen und Belege (ADR 0273) im Browser: hochladen, Buchung suchen, zuordnen – und das
Bild fürs Handbuch (nur erfundene Daten)."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from django.urls import reverse
from PIL import Image
from playwright.sync_api import expect

from apps.bank.models import Bankkonto, Beleg, Umsatz
from apps.core.models import TafelEinstellungen
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

pytestmark = pytest.mark.e2e


def _foto() -> bytes:
    puffer = io.BytesIO()
    Image.new("RGB", (300, 200), (30, 120, 200)).save(puffer, "JPEG")
    return puffer.getvalue()


def _pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas

    puffer = io.BytesIO()
    seite = canvas.Canvas(puffer)
    seite.drawString(72, 720, text)
    seite.save()
    return puffer.getvalue()


def test_hilfe_bild_rechnungen_hochladen_und_zuordnen(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    konto = Bankkonto.objects.create(bezeichnung="Girokonto Beispiel",
                                     stand_von_hand=Decimal("0"),
                                     stand_von_hand_am=dt.date(2026, 10, 31))  # fmt: skip
    buchung = Umsatz.objects.create(
        konto=konto, konto_name="Girokonto Beispiel", schluessel="re-1", datum=dt.date(2026, 11, 3),
        betrag=Decimal("-49.90"), name="MUSTERHANDEL GMBH", zweck="RE-2026-0815 Druckerpapier",
        stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("bank:rechnungen"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    seite.locator("#dateien").set_input_files([
        {"name": "RE-2026-0815.pdf", "mimeType": "application/pdf",
         "buffer": _pdf("Rechnung RE-2026-0815, Musterhandel GmbH, 49,90 EUR")},
        {"name": "quittung-porto.jpg", "mimeType": "image/jpeg", "buffer": _foto()},
    ])  # fmt: skip
    seite.get_by_role("button", name="Hochladen").click()
    expect(seite.locator("#rechnungen-offen tbody tr")).to_have_count(2)
    expect(seite.get_by_text("2 Dateien abgelegt.")).to_be_visible()
    aufnehmen(
        seite, "rechnungen", seite.locator("section.karte"),
        Marke(seite.locator("#rechnungen-hochladen"), "rahmen", 1),
        Marke(seite.locator("#rechnungen-offen tbody tr").first, "rahmen", 2),
        Marke(seite.locator("#rechnungen-offen").get_by_role("link", name="Buchung zuordnen").first,
              "pfeil", 3, von="oben"),
    )  # fmt: skip
    zeile = seite.locator("#rechnungen-offen tbody tr").filter(has_text="RE-2026-0815.pdf")
    zeile.get_by_role("link", name="Buchung zuordnen").click()
    seite.locator("#q").fill("2026-0815")  # sucht beim Tippen
    expect(seite.locator("#rechnung-treffer tbody tr")).to_have_count(1)
    seite.get_by_role("button", name="Dieser Buchung zuordnen").click()
    expect(seite.locator("#rechnungen-offen tbody tr")).to_have_count(1)
    assert Beleg.objects.get(dateiname="RE-2026-0815.pdf").umsatz == buchung
    # in der Liste der Kontoumsätze steht die Büroklammer
    seite.goto(seite.url.split("/bank/")[0] + reverse("bank:umsaetze") + "?beleg=mit")
    expect(seite.get_by_role("link", name="📎 Beleg")).to_have_count(1)


def test_hilfe_bild_buchungen_vorschlagen(angemeldet, admin, muster, monkeypatch):
    """Rechnungen lesen, Vorschlag ansehen, „alle“ abwählen und wieder anhaken, zuordnen."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.bank import rechnung_lesen, rechnungen

    # die Texterkennung gibt es im Testumfeld nicht; die PDFs hier haben Text
    monkeypatch.setattr(rechnung_lesen, "texterkennung_vorhanden", lambda: True)
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    konto = Bankkonto.objects.create(bezeichnung="Girokonto Beispiel",
                                     stand_von_hand=Decimal("0"),
                                     stand_von_hand_am=dt.date(2026, 10, 31))  # fmt: skip
    for schluessel, betrag, name, zweck in (
        ("v-1", "-49.90", "MUSTERHANDEL GMBH", "RE-2026-0815 Druckerpapier"),
        ("v-2", "-118.00", "WERKSTATT BEISPIEL", "Rechnung 77120 Inspektion"),
        ("v-3", "-118.00", "WERKSTATT BEISPIEL", "Reifenwechsel"),
    ):
        Umsatz.objects.create(konto=konto, konto_name="Girokonto Beispiel", schluessel=schluessel,
                              datum=dt.date(2026, 11, 5), betrag=Decimal(betrag), name=name,
                              zweck=zweck, stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip
    rechnungen.hochladen([
        SimpleUploadedFile("RE-2026-0815.pdf", _pdf(
            "Rechnungsnummer: RE-2026-0815 Datum 03.11.2026 Gesamtbetrag 49,90 EUR")),
        SimpleUploadedFile("werkstatt.pdf", _pdf("Werkstatt Beispiel 03.11.2026 Summe 118,00 EUR")),
    ], "Erika Beispiel")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("bank:rechnungen"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    seite.get_by_role("link", name="Buchungen vorschlagen").click()
    seite.get_by_role("button", name="Rechnungen lesen").click()
    zeilen = seite.locator("#rechnungen-zuordnen tbody tr")
    expect(zeilen).to_have_count(2)
    eindeutig = zeilen.filter(has_text="RE-2026-0815.pdf")
    expect(eindeutig.locator("input[name=beleg]")).to_be_checked()
    expect(zeilen.filter(has_text="werkstatt.pdf").locator("input[name=beleg]")).not_to_be_checked()
    aufnehmen(
        seite, "rechnungen-vorschlaege", seite.locator("section.karte"),
        Marke(eindeutig.locator("td").nth(2), "rahmen", 1),
        Marke(eindeutig.locator("select"), "rahmen", 2),
        Marke(seite.get_by_role("button", name="Angehakte zuordnen"), "pfeil", 3, von="rechts"),
    )  # fmt: skip
    # der Haken im Tabellenkopf setzt und entfernt alle
    kopf = seite.locator("#rechnungen-zuordnen thead input[type=checkbox]")
    kopf.check()
    expect(zeilen.filter(has_text="werkstatt.pdf").locator("input[name=beleg]")).to_be_checked()
    kopf.uncheck()
    expect(eindeutig.locator("input[name=beleg]")).not_to_be_checked()
    eindeutig.locator("input[name=beleg]").check()
    seite.get_by_role("button", name="Angehakte zuordnen").click()
    expect(seite.get_by_text("Eine Rechnung zugeordnet.")).to_be_visible()
    expect(seite.locator("#rechnungen-zuordnen tbody tr")).to_have_count(1)
    assert Beleg.objects.get(dateiname="RE-2026-0815.pdf").umsatz.schluessel == "v-1"
