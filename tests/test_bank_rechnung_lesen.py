"""Rechnungen lesen und Buchungen vorschlagen (ADR 0273, Nachtrag) – nur erfundene Daten."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.bank import rechnung_lesen, rechnungen
from apps.bank.models import Beleg, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db

IBAN = "DE02120300000000202051"
TEXT = """Musterhandel GmbH
Rechnung
Rechnungsnummer: RE-2026-0815      Datum: 03.11.2026
Kundennummer 440012
Position 1   Kisten            40,00
Position 2   Lieferung          9,90
Gesamtbetrag                   49,90 EUR
Bitte überweisen Sie auf IBAN DE02 1203 0000 0000 2020 51
"""


@pytest.fixture(autouse=True)
def _modul():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def _pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas

    puffer = io.BytesIO()
    seite = canvas.Canvas(puffer)
    for nummer, zeile in enumerate(text.splitlines()):
        seite.drawString(72, 760 - 16 * nummer, zeile)
    seite.save()
    return puffer.getvalue()


def _hochladen(name: str, daten: bytes) -> Beleg:
    e = rechnungen.hochladen([SimpleUploadedFile(name, daten)], "Test")
    assert not e.fehler
    return e.belege[0]


def _umsatz(schluessel, betrag, zweck="", iban="", tag=10, name="Musterhandel GmbH") -> Umsatz:
    return Umsatz.objects.create(schluessel=schluessel, datum=dt.date(2026, 11, tag),
                                 betrag=Decimal(betrag), name=name, zweck=zweck,
                                 iban=iban)  # fmt: skip


def test_merkmale_aus_dem_text():
    m = rechnung_lesen.merkmale(TEXT, "scan_20261103.pdf")
    assert m["nummern"][:2] == ["RE20260815", "440012"]
    assert m["gesamt"] == ["49.90"] and set(m["betraege"]) == {"40.00", "9.90", "49.90"}
    assert m["ibans"] == [IBAN] and m["datum"] == "2026-11-03"
    assert "20261103" in m["weitere"]  # aus dem Dateinamen
    assert rechnung_lesen.merkmale("", "foto.jpg") == {
        "nummern": [], "weitere": [], "betraege": [], "gesamt": [], "ibans": [], "datum": "",
    }  # fmt: skip


def test_eindeutig_nur_mit_betrag_und_nummer_oder_iban():
    beleg = _hochladen("rechnung.pdf", _pdf(TEXT))
    richtig = _umsatz("a", "-49.90", "RE 2026 0815 Kd 440012")
    _umsatz("b", "-49.90", "Dauerauftrag Miete", name="Wohnbau Beispiel")  # nur der Betrag
    assert rechnung_lesen.ungelesene().count() == 1
    assert rechnung_lesen.naechste_lesen() == 0
    beleg.refresh_from_db()
    assert beleg.gelesen_am and beleg.erkannt["nummern"][0] == "RE20260815"
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.haken and v.gewaehlt == richtig.pk and len(v.kandidaten) == 2
    assert (
        v.kandidaten[0].text
        == "Nummer RE20260815 im Verwendungszweck, Betrag stimmt (Gesamtbetrag)"
    )
    assert "RE20260815" in v.erkannt and "49,90" in v.erkannt
    # zwei Buchungen mit Betrag und Nummer: nicht mehr eindeutig
    _umsatz("c", "-49.90", "Rechnung RE-2026-0815")
    assert not rechnung_lesen.vorschlagen(beleg).haken
    # hat die richtige schon einen Beleg, zählt sie nicht als sicher
    Umsatz.objects.filter(schluessel="c").delete()
    rechnungen.zuordnen(_hochladen("anderes.pdf", _pdf("Beleg")), richtig)
    v = rechnung_lesen.vorschlagen(beleg)
    assert not v.haken and any("hat schon einen Beleg" in k.text for k in v.kandidaten)


def test_iban_statt_nummer_und_nur_betrag():
    beleg = _hochladen("rechnung.pdf", _pdf(TEXT))
    rechnung_lesen.lesen(beleg)
    nur_betrag = _umsatz("a", "-49.90", "Danke")
    v = rechnung_lesen.vorschlagen(beleg)
    assert not v.haken and v.gewaehlt == nur_betrag.pk  # vorn, aber ohne Haken
    mit_iban = _umsatz("b", "-49.90", "Lieferung November", iban=IBAN)
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.haken and v.gewaehlt == mit_iban.pk
    # nur der Betrag und zeitlich weit weg: kein Vorschlag
    Umsatz.objects.all().delete()
    Umsatz.objects.create(schluessel="alt", datum=dt.date(2024, 1, 5), betrag=Decimal("-49.90"))
    assert rechnung_lesen.vorschlagen(beleg).kandidaten == []


def test_foto_ueber_die_texterkennung(monkeypatch):
    puffer = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(puffer, "JPEG")
    beleg = _hochladen("foto.jpg", puffer.getvalue())
    # ohne Texterkennung: gelesen, aber nichts erkannt
    monkeypatch.setattr(rechnung_lesen, "texterkennung_vorhanden", lambda: False)
    assert rechnung_lesen.lesen(beleg)["nummern"] == []
    monkeypatch.setattr(rechnung_lesen, "texterkennung_vorhanden", lambda: True)
    monkeypatch.setattr(rechnung_lesen, "_ocr", lambda bild: TEXT)
    assert rechnung_lesen.lesen(beleg)["gesamt"] == ["49.90"]
    # ein eingescanntes PDF ohne Text geht denselben Weg
    scan = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(scan, "PDF")
    assert rechnung_lesen.text(scan.getvalue(), "application/pdf").count("RE-2026-0815") == 1
    # eine kaputte Datei ist kein Fehler
    assert rechnung_lesen.text(b"%PDF-kaputt", "application/pdf") == ""


def test_seite_lesen_ansehen_zuordnen(anmelden, client, recht_geben, recht_nehmen,
                                      benutzer_mit_rolle):  # fmt: skip
    seite = reverse("bank:rechnungen_vorschlaege")
    buero = benutzer_mit_rolle("karla", rollen.BUERO)
    recht_nehmen(rollen.BUERO, "bank.umsaetze")
    anmelden(client, buero)
    assert client.get(seite).status_code == 403
    recht_geben(rollen.BUERO, "bank.umsaetze")
    eins = _hochladen("eins.pdf", _pdf(TEXT))
    zwei = _hochladen("zwei.pdf", _pdf("Quittung ohne Angaben"))
    ziel = _umsatz("a", "-49.90", "RE-2026-0815")
    anderer = _umsatz("b", "-12.00", "Porto", name="Post Beispiel")
    assert "Buchungen vorschlagen" in client.get(reverse("bank:rechnungen")).content.decode()
    text = client.get(seite).content.decode()
    assert "<strong>2</strong> Rechnungen noch nicht gelesen" in text and "Rechnungen lesen" in text
    assert client.post(seite, {"aktion": "lesen"}).status_code == 302
    antwort = client.get(seite)
    text = antwort.content.decode()
    assert antwort.context["angehakt"] == 1 and antwort.context["ohne"] == 1
    assert f'name="beleg" value="{eins.pk}"' in text and "eindeutig" in text
    assert f'name="beleg" value="{zwei.pk}"' not in text and "Keine passende Buchung" in text
    # ohne Haken passiert nichts
    client.post(seite, {f"umsatz_{eins.pk}": str(ziel.pk)})
    eins.refresh_from_db()
    assert eins.umsatz_id is None
    # angehakt: zugeordnet – auch einer von Hand gewählten anderen Buchung
    client.post(seite, {"beleg": [str(eins.pk)], f"umsatz_{eins.pk}": str(anderer.pk)})
    eins.refresh_from_db()
    assert eins.umsatz_id == anderer.pk
    assert Beleg.objects.filter(umsatz__isnull=True).count() == 1


def test_zwei_rechnungen_bekommen_nie_dieselbe_buchung_angehakt():
    for name in ("a.pdf", "b.pdf"):
        rechnung_lesen.lesen(_hochladen(name, _pdf(TEXT)))
    _umsatz("a", "-49.90", "RE-2026-0815")
    liste = rechnung_lesen.vorschlaege()
    assert len(liste) == 2 and not any(v.haken for v in liste)
