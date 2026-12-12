"""Rechnungen und Belege zu Kontoumsätzen (ADR 0273): hochladen, verkleinern, zuordnen."""

import datetime as dt
import io
import random
import zipfile
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.bank import rechnungen
from apps.bank.models import BankEinstellungen, Beleg, Umsatz
from apps.konten import rollen


def _foto(breite=400, hoehe=300) -> bytes:
    puffer = io.BytesIO()
    Image.new("RGB", (breite, hoehe), (200, 30, 30)).save(puffer, "JPEG")
    return puffer.getvalue()


def _scan(seiten=2) -> bytes:
    """Ein „eingescanntes“ PDF: jede Seite ein großes, verrauschtes Bild ohne Text."""
    zufall = random.Random(7)  # noqa: S311 – nur Testbild
    bilder = [
        Image.frombytes("RGB", (1240, 1754), zufall.randbytes(1240 * 1754 * 3))
        for _ in range(seiten)
    ]
    puffer = io.BytesIO()
    bilder[0].save(puffer, "PDF", save_all=True, append_images=bilder[1:], resolution=300,
                   quality=95)  # fmt: skip
    return puffer.getvalue()


def _text_pdf() -> bytes:
    from reportlab.pdfgen import canvas

    puffer = io.BytesIO()
    seite = canvas.Canvas(puffer)
    seite.drawString(72, 720, "Rechnung RE-2026-0815 Musterhandel GmbH, Betrag 49,90 EUR")
    seite.save()
    return puffer.getvalue()


def _datei(name, daten, typ="application/octet-stream"):
    return SimpleUploadedFile(name, daten, content_type=typ)


def _umsatz(schluessel="u1", betrag="-49.90", name="MUSTERHANDEL GMBH", zweck="RE-2026-0815"):
    return Umsatz.objects.create(schluessel=schluessel, datum=dt.date(2026, 11, 3),
                                 betrag=Decimal(betrag), name=name, zweck=zweck)  # fmt: skip


@pytest.fixture(autouse=True)
def modul_an(db):
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def buero(benutzer_mit_rolle, recht_geben, anmelden, client):
    recht_geben(rollen.BUERO, "bank.umsaetze")
    benutzer = benutzer_mit_rolle("karla", rollen.BUERO)
    anmelden(client, benutzer)
    client.benutzer = benutzer
    return client


def test_eingescanntes_pdf_wird_kleiner_und_bleibt_ein_pdf(db):
    scan = _scan()
    klein = rechnungen.pdf_verkleinern(scan, 100)
    assert klein.startswith(b"%PDF") and len(klein) < len(scan) / 2
    from pypdf import PdfReader

    assert len(PdfReader(io.BytesIO(klein)).pages) == 2
    # ausgeschaltet: unverändert
    assert rechnungen.pdf_verkleinern(scan, 0) == scan


def test_pdf_mit_text_und_kaputtes_pdf_bleiben(db):
    text = _text_pdf()
    assert rechnungen.pdf_verkleinern(text, 100) == text
    kaputt = b"%PDF-1.4 das ist kein PDF"
    assert rechnungen.pdf_verkleinern(kaputt, 100) == kaputt


def test_hochladen_legt_verschluesselt_ab_und_merkt_groessen(db):
    from apps.core import privatdateien

    e = rechnungen.hochladen([_datei("Scan März.pdf", _scan(1)), _datei("quittung.JPG", _foto())],
                             "Karla Beispiel")  # fmt: skip
    assert not e.fehler and len(e.belege) == 2
    scan, foto = e.belege
    assert scan.umsatz is None and scan.dateiname == "Scan März.pdf"
    assert scan.datei_typ == "application/pdf" and 0 < scan.groesse < scan.groesse_vorher
    assert foto.datei_typ == "image/jpeg" and foto.hochgeladen_von_name == "Karla Beispiel"
    inhalt = privatdateien.lesen(Beleg.ORDNER, scan.datei)
    assert inhalt.startswith(b"%PDF") and len(inhalt) == scan.groesse
    # auf der Platte steht es nicht im Klartext
    assert not privatdateien.pfad(Beleg.ORDNER, scan.datei).read_bytes().startswith(b"%PDF")
    assert list(rechnungen.offene()) == [foto, scan] or set(rechnungen.offene()) == {foto, scan}


def test_einstellung_nicht_verkleinern(db):
    e = BankEinstellungen.laden()
    e.beleg_dpi = 0
    e.save()
    scan = _scan(1)
    (beleg,) = rechnungen.hochladen([_datei("scan.pdf", scan)], "Test").belege
    assert beleg.groesse == beleg.groesse_vorher == len(scan)


def test_zip_wird_ausgepackt_und_falsches_gemeldet(db):
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as archiv:
        archiv.writestr("2026/rechnung-1.pdf", _text_pdf())
        archiv.writestr("2026/foto.png", _png())
        archiv.writestr("liesmich.txt", "kein Beleg")
        archiv.writestr("getarnt.pdf", "kein PDF")
        archiv.writestr("__MACOSX/._rechnung-1.pdf", "Müll")
    e = rechnungen.hochladen([_datei("belege.zip", puffer.getvalue())], "Test")
    # das PDF mit Text ist schon gelesen und umbenannt; der hochgeladene Name bleibt gemerkt
    vorher = sorted((b.erkannt or {}).get("name_vorher", b.dateiname) for b in e.belege)
    assert vorher == ["foto.png", "rechnung-1.pdf"]
    assert len(e.fehler) == 2
    assert any("liesmich.txt" in f for f in e.fehler)
    assert any("getarnt.pdf" in f and "passt nicht" in f for f in e.fehler)
    # keine ZIP-Datei
    e = rechnungen.hochladen([_datei("kaputt.zip", b"nichts")], "Test")
    assert not e.belege and "keine lesbare ZIP-Datei" in e.fehler[0]


def _png() -> bytes:
    puffer = io.BytesIO()
    Image.new("RGB", (50, 50), (0, 90, 0)).save(puffer, "PNG")
    return puffer.getvalue()


def test_zu_grosse_datei_und_zu_viele_belege(db, monkeypatch):
    monkeypatch.setattr(rechnungen, "MB", 0)
    e = rechnungen.hochladen([_datei("gross.pdf", _text_pdf())], "Test")
    assert not e.belege and "größer als 0 MB" in e.fehler[0]
    monkeypatch.setattr(rechnungen, "MB", 20)
    monkeypatch.setattr(rechnungen, "BELEGE_HOECHSTENS", 1)
    u = _umsatz()
    e = rechnungen.hochladen([_datei("a.pdf", _text_pdf()), _datei("b.pdf", _text_pdf())],
                             "Test", u)  # fmt: skip
    assert len(e.belege) == 1 and "höchstens 1 Belege" in e.fehler[0]
    frei = rechnungen.hochladen([_datei("c.pdf", _text_pdf())], "Test").belege[0]
    with pytest.raises(rechnungen.BankFehler):
        rechnungen.zuordnen(frei, u)


def test_seiten_hochladen_zuordnen_loesen_entfernen(buero):
    from apps.core.models import PapierkorbEintrag

    ausgang = _umsatz()
    eingang = _umsatz("u2", "120.00", "ERIKA BEISPIEL", "Erstattung Kaution")
    seite = reverse("bank:rechnungen")
    antwort = buero.get(seite)
    assert antwort.status_code == 200 and "Noch nicht zugeordnet (0)" in antwort.content.decode()
    # ohne Datei
    antwort = buero.post(seite, follow=True)
    assert "Bitte mindestens eine Datei wählen." in antwort.content.decode()
    dateien = [_datei("RE-2026-0815.pdf", _text_pdf()), _datei("kaution.jpg", _foto()),
               _datei("notiz.txt", b"nein")]  # fmt: skip
    antwort = buero.post(seite, {"dateien": dateien}, follow=True)
    text = antwort.content.decode()
    assert "2 Dateien abgelegt." in text and "Nicht abgelegt – notiz.txt" in text
    assert "Noch nicht zugeordnet (2)" in text and "RE-2026-0815.pdf" in text
    rechnung = Beleg.objects.get(erkannt__name_vorher="RE-2026-0815.pdf")
    foto = Beleg.objects.get(dateiname="kaution.jpg")
    # ansehen, auch ohne Buchung
    antwort = buero.get(reverse("bank:beleg", args=[rechnung.pk]))
    assert antwort.status_code == 200 and antwort["Content-Type"] == "application/pdf"
    # Buchung suchen: Rechnungsnummer im Verwendungszweck, Betrag beim Eingang
    zuordnen = reverse("bank:rechnung_zuordnen", args=[rechnung.pk])
    antwort = buero.get(zuordnen, {"q": "2026-0815"})
    assert [u.pk for u in antwort.context["treffer"]] == [ausgang.pk]
    assert buero.get(zuordnen).context["treffer"] == []
    assert buero.post(zuordnen, {"umsatz": ausgang.pk}).status_code == 302
    antwort = buero.get(reverse("bank:rechnung_zuordnen", args=[foto.pk]), {"q": "120,00"})
    assert [u.pk for u in antwort.context["treffer"]] == [eingang.pk]
    buero.post(reverse("bank:rechnung_zuordnen", args=[foto.pk]), {"umsatz": eingang.pk})
    assert ausgang.belege.get() == rechnung and eingang.belege.get() == foto
    assert not rechnungen.offene().exists()
    # Liste der Kontoumsätze: Büroklammer und Filter
    liste = reverse("bank:umsaetze")
    text = buero.get(liste, {"stand": "alle"}).content.decode()
    assert f"📎 Beleg: {rechnung.dateiname}" in text and "📎 Beleg: kaution.jpg" in text
    ohne = _umsatz("u3", "-5.00", "OHNE BELEG", "Porto")
    assert {u.pk for u in buero.get(liste, {"beleg": "ohne"}).context["seite"]} == {ohne.pk}
    assert {u.pk for u in buero.get(liste, {"beleg": "mit"}).context["seite"]} == {
        ausgang.pk, eingang.pk}  # fmt: skip
    # Ändern-Seite: zeigt die Rechnung, lädt eine weitere dazu
    aendern = reverse("bank:umsatz_aendern", args=[ausgang.pk])
    text = buero.get(aendern).content.decode()
    assert "Rechnungen und Belege" in text and rechnung.dateiname in text
    antwort = buero.post(seite, {"umsatz": ausgang.pk, "zurueck": aendern + "#belege",
                                 "dateien": [_datei("lieferschein.png", _png())]})  # fmt: skip
    assert antwort.status_code == 302 and antwort["Location"] == aendern + "#belege"
    assert ausgang.belege.count() == 2
    # eine fremde Adresse als Rückweg zählt nicht
    antwort = buero.post(reverse("bank:rechnung_loesen", args=[rechnung.pk]),
                         {"zurueck": "//example.org/"})  # fmt: skip
    assert antwort["Location"] == seite
    rechnung.refresh_from_db()
    assert rechnung.umsatz is None and list(rechnungen.offene()) == [rechnung]
    # entfernen: in den Papierkorb
    buero.post(reverse("bank:rechnung_entfernen", args=[rechnung.pk]))
    assert not Beleg.objects.filter(pk=rechnung.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Beleg zur Buchung").count() == 1
    buero.post(reverse("bank:rechnung_entfernen", args=[foto.pk]), {"zurueck": aendern})
    assert PapierkorbEintrag.objects.filter(art="Beleg zur Buchung").count() == 2


def test_ohne_recht_keine_rechnungen(benutzer_mit_rolle, anmelden, client):
    anmelden(client, benutzer_mit_rolle("ohne", rollen.BUERO))
    beleg = rechnungen.hochladen([_datei("a.pdf", _text_pdf())], "Test").belege[0]
    assert client.get(reverse("bank:rechnungen")).status_code == 403
    assert client.get(reverse("bank:rechnung_zuordnen", args=[beleg.pk])).status_code == 403
    assert client.post(reverse("bank:rechnung_entfernen", args=[beleg.pk])).status_code == 403
    assert Beleg.objects.filter(pk=beleg.pk).exists()
