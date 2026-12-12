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
    assert m["nummern"] == ["RE20260815"] and m["dauer"] == ["440012"]  # Kundennummer
    assert m["gesamt"] == ["49.90"] and set(m["betraege"]) == {"40.00", "9.90", "49.90"}
    assert m["ibans"] == [IBAN] and m["datum"] == "2026-11-03"
    assert "20261103" in m["weitere"]  # aus dem Dateinamen
    assert rechnung_lesen.merkmale("", "foto.jpg") == {
        "nummern": [], "dauer": [], "weitere": [], "betraege": [], "gesamt": [], "ibans": [],
        "datum": "",
        "stand": rechnung_lesen.STAND,
    }  # fmt: skip


def test_hinter_der_nummer_haengt_kein_wort():
    m = rechnung_lesen.merkmale("Rechnungsnr.: RG262336 Rechnungsdatum 31.05.2026\nSumme 357,00")
    assert m["nummern"] == ["RG262336"] and m["datum"] == "2026-05-31"
    assert rechnung_lesen.merkmale("Rechnung Nr. RE 2026 0815 vom 03.11.2026")["nummern"] == [
        "RE20260815"
    ]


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
        == "Nummer RE20260815 im Verwendungszweck, Kundennummer 440012 im Verwendungszweck, "
        "Rechnungsbetrag stimmt, Name stimmt, nah am Rechnungsdatum"
    )
    assert beleg.erkannt["namen"] == ["musterhandel"]  # nur, was auch eine Buchung so nennt
    assert "RE20260815" in v.erkannt and "49,90" in v.erkannt
    # zwei Buchungen mit Betrag, Nummer und Namen: nicht mehr eindeutig
    _umsatz("c", "-49.90", "Rechnung RE-2026-0815")
    assert not rechnung_lesen.vorschlagen(beleg).haken
    # hat die richtige schon einen Beleg, zählt sie nicht als sicher
    Umsatz.objects.filter(schluessel="c").delete()
    rechnungen.zuordnen(_hochladen("anderes.pdf", _pdf("Beleg")), richtig)
    v = rechnung_lesen.vorschlagen(beleg)
    # … und wird nicht noch einmal angeboten
    assert not v.haken and richtig not in [k.umsatz for k in v.kandidaten]


def test_iban_statt_nummer_und_nur_betrag():
    beleg = _hochladen("rechnung.pdf", _pdf(TEXT))
    rechnung_lesen.lesen(beleg)
    nur_betrag = _umsatz("a", "-49.90", "Danke")
    v = rechnung_lesen.vorschlagen(beleg)
    # die einzige mit dem Betrag nah am Datum (der Name war beim Lesen noch unbekannt):
    # vorgewählt, aber ohne Haken
    assert not v.haken and v.gewaehlt == nur_betrag.pk
    assert v.kandidaten[0].text == "Rechnungsbetrag stimmt, nah am Rechnungsdatum"
    # dazu der Name: eindeutig
    rechnung_lesen.lesen(beleg)
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.haken and v.gewaehlt == nur_betrag.pk
    # eine zweite, die auch noch die IBAN hat: Sie ist klar die beste
    mit_iban = _umsatz("b", "-49.90", "Lieferung November", iban=IBAN)
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.haken and v.gewaehlt == mit_iban.pk and len(v.kandidaten) == 2
    # dieselbe Zahlung doppelt gebucht: gleich gut – die nächste am Rechnungsdatum ist
    # vorgewählt, aber ohne Haken
    _umsatz("c", "-49.90", "Lieferung November", iban=IBAN, tag=5)
    v = rechnung_lesen.vorschlagen(beleg)
    assert not v.haken and v.mehrere and v.kandidaten[0].umsatz.schluessel == "c"
    assert v.gewaehlt == v.kandidaten[0].umsatz.pk
    # ein Stück der Rechnungsnummer im Zweck genügt nah am Datum ebenfalls
    Umsatz.objects.all().delete()
    stueck = _umsatz("t", "-49.90", "RG 20260815 Kisten", name="Clara Beispiel")
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.haken and v.gewaehlt == stueck.pk
    assert "Teil der Nummer RE20260815 im Verwendungszweck" in v.kandidaten[0].text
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


RECHNUNG = """Versicherung Beispiel AG
Rechnungsdatum: 01.09.2026      Vertrag gültig ab 01.01.2025
Beitrag Verkehr              19,00
Beitrag Gebäude             614,48
Nettobetrag                 532,34
Gesamtbetrag                633,48 EUR
"""


def _am(schluessel, betrag, datum, name="", zweck="") -> Umsatz:
    return Umsatz.objects.create(schluessel=schluessel, datum=datum, betrag=Decimal(betrag),
                                 name=name, zweck=zweck)  # fmt: skip


def test_nur_der_rechnungsbetrag_und_nah_am_rechnungsdatum():
    """Ein einzelner Posten oder der Nettobetrag passt zufällig zu irgendeiner Buchung – das ist
    kein Vorschlag. Und stimmt nur der Betrag, muss die Buchung bei der Rechnung liegen."""
    m = rechnung_lesen.merkmale(RECHNUNG)
    assert m["gesamt"] == ["633.48"] and m["datum"] == "2026-09-01"  # nicht „gültig ab“
    _am("posten", "-19.00", dt.date(2026, 9, 21), "Clara Beispiel")
    _am("netto", "-532.34", dt.date(2026, 9, 5), "Max Probe")
    beleg = _hochladen("police.pdf", _pdf(RECHNUNG))
    rechnung_lesen.lesen(beleg)
    assert rechnung_lesen.vorschlagen(beleg).kandidaten == []
    # der Rechnungsbetrag, aber zwei Monate später: kein Vorschlag – auch nicht mit dem Namen
    _am("spaet", "-633.48", dt.date(2026, 11, 6), "Versicherung Beispiel AG")
    rechnung_lesen.lesen(beleg)
    assert rechnung_lesen.vorschlagen(beleg).kandidaten == []
    # die einzige im Zeitraum, ohne Namen: vorgewählt, aber ohne Haken
    nah = _am("nah", "-633.48", dt.date(2026, 9, 28), "Nora Neu")
    v = rechnung_lesen.vorschlagen(beleg)
    assert [k.umsatz for k in v.kandidaten] == [nah] and v.gewaehlt == nah.pk and not v.haken
    # eine zweite im Zeitraum: nichts vorgewählt
    zweite = _am("zweite", "-633.48", dt.date(2026, 9, 10), "Paul Pause")
    assert rechnung_lesen.vorschlagen(beleg).gewaehlt is None
    zweite.delete()
    # mit dem Namen aus der Rechnung: eindeutig; sie steht vorn
    richtig = _am("richtig", "-633.48", dt.date(2026, 9, 3), "VERSICHERUNG BEISPIEL AG")
    rechnung_lesen.lesen(beleg)
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.gewaehlt == richtig.pk and v.haken
    assert v.kandidaten[0].text == "Rechnungsbetrag stimmt, Name stimmt, nah am Rechnungsdatum"
    # zwei mit Betrag, Namen und Zeitraum: nicht mehr eindeutig, die nähere ist vorgewählt
    _am("dritte", "-633.48", dt.date(2026, 9, 10), "Versicherung Beispiel")
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.gewaehlt == richtig.pk and v.mehrere and not v.haken


def test_name_aus_dem_dateinamen_und_nie_der_der_tafel():
    t = TafelEinstellungen.laden()
    t.name = "Tafel Musterstadt"
    t.save()
    beleg = _hochladen("20261103_Musterhandel Kisten.pdf", _pdf("Summe 49,90\n03.11.2026"))
    rechnung_lesen.lesen(beleg)
    eigen = _umsatz("eigen", "-49.90", "Umbuchung", name="Tafel Musterstadt", tag=4)
    haendler = _umsatz("h", "-49.90", "Danke", name="MUSTERHANDEL GMBH", tag=6)
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.gewaehlt == haendler.pk and v.haken
    assert {k.umsatz.pk: k.text for k in v.kandidaten}[eigen.pk] == (
        "Rechnungsbetrag stimmt, nah am Rechnungsdatum"
    )


def test_mit_alter_fassung_gelesene_werden_neu_gelesen():
    beleg = _hochladen("rechnung.pdf", _pdf(TEXT))
    rechnung_lesen.lesen(beleg)
    assert rechnung_lesen.ungelesene().count() == 0 and len(rechnung_lesen.vorschlaege()) == 1
    alt = dict(beleg.erkannt)
    del alt["stand"]
    Beleg.objects.filter(pk=beleg.pk).update(erkannt=alt)
    assert rechnung_lesen.ungelesene().count() == 1 and rechnung_lesen.vorschlaege() == []
    assert rechnung_lesen.naechste_lesen() == 0 and len(rechnung_lesen.vorschlaege()) == 1


def test_dieselbe_datei_nicht_zweimal():
    """Gleicher Name und beim Hochladen auf das Byte gleich groß: dieselbe Datei."""
    daten = _pdf(TEXT)
    erste = _hochladen("rechnung.pdf", daten)
    e = rechnungen.hochladen([SimpleUploadedFile("rechnung.pdf", daten)], "Test")
    assert (
        not e.belege and "schon hochgeladen" in e.fehler[0] and "noch keiner Buchung" in e.fehler[0]
    )
    # gleicher Name, anderer Inhalt: eine andere Rechnung
    assert not rechnungen.hochladen(
        [SimpleUploadedFile("rechnung.pdf", _pdf("Summe 5,00"))], "T"
    ).fehler
    ziel = _umsatz("a", "-49.90", "RE-2026-0815")
    rechnungen.zuordnen(erste, ziel)
    e = rechnungen.hochladen([SimpleUploadedFile("rechnung.pdf", daten)], "Test")
    assert "hängt an der Buchung vom 10.11.2026" in e.fehler[0]


def test_frueher_doppelt_hochgeladene_stehen_als_doppelt_da(anmelden, client, benutzer_mit_rolle,
                                                            recht_geben):  # fmt: skip
    """Was vor dieser Prüfung doppelt hineinkam, bekommt keinen Vorschlag, sondern den Hinweis
    und den Knopf zum Entfernen."""
    eins = _hochladen("rechnung.pdf", _pdf(TEXT))
    zwei = Beleg.objects.create(
        datei=eins.datei, datei_typ=eins.datei_typ, dateiname=eins.dateiname,
        groesse=eins.groesse, groesse_vorher=eins.groesse_vorher,
    )  # fmt: skip
    ziel = _umsatz("a", "-49.90", "RE-2026-0815")
    for beleg in (eins, zwei):
        rechnung_lesen.lesen(beleg)
    liste = {v.beleg.pk: v for v in rechnung_lesen.vorschlaege()}
    assert liste[eins.pk].haken and liste[eins.pk].doppelt is None
    assert liste[zwei.pk].doppelt == eins and liste[zwei.pk].kandidaten == []
    rechnungen.zuordnen(eins, ziel)
    (v,) = rechnung_lesen.vorschlaege()
    assert v.doppelt == eins and v.kandidaten == []
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    seite = reverse("bank:rechnungen_vorschlaege")
    text = client.get(seite).content.decode()
    assert "hängt schon an der Buchung vom 10.11.2026" in text and "Doppelte entfernen" in text
    assert "<strong>1</strong> doppelt hochgeladen" in text and "selbst suchen" not in text
    antwort = client.post(reverse("bank:rechnung_entfernen", args=[zwei.pk]) + f"?zurueck={seite}")
    assert antwort.status_code == 302 and antwort.url == seite
    assert (
        not Beleg.objects.filter(pk=zwei.pk).exists() and Beleg.objects.filter(pk=eins.pk).exists()
    )


def test_ohne_den_rechnungsbetrag_kein_vorschlag():
    """Die Kundennummer steht in jeder Zahlung an denselben Empfänger – eine Buchung über einen
    anderen Betrag gehört trotzdem nicht zu dieser Rechnung."""
    beleg = _hochladen("rechnung.pdf", _pdf(TEXT))
    _umsatz("a", "-512.30", "RE-2026-0815 Kd 440012", iban=IBAN)
    _umsatz("b", "-9.90", "Kd 440012")  # ein einzelner Posten
    rechnung_lesen.lesen(beleg)
    assert rechnung_lesen.vorschlagen(beleg).kandidaten == []


def test_bestellnummer_steht_eins_zu_eins_im_verwendungszweck():
    """Bei Bestellungen im Versandhandel steht die Bestellnummer mit Bindestrichen im
    Verwendungszweck: Betrag und Nummer genügen, auch Wochen nach der Rechnung."""
    text = "Musterhandel GmbH\nBestellnummer 123-4567890-1234567\nGesamtpreis 34,26 EUR\n"
    beleg = _hochladen("Druckerpapier.pdf", _pdf(text + "Rechnungsdatum 02.08.2026"))
    rechnung_lesen.lesen(beleg)
    _am("andere", "-34.26", dt.date(2026, 8, 4), "Versand", "999-0000000-0000000 Versand DE")
    richtig = _am(
        "best", "-34.26", dt.date(2026, 10, 30), "Versand", "123-4567890-1234567 Versand DE"
    )
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.gewaehlt == richtig.pk and v.haken


def test_steuersatz_neben_dem_preis_ist_kein_tausender():
    """In der Tabelle steht der Steuersatz „19“ in der Spalte vor dem Preis „419,33“: Das sind zwei
    Angaben, nicht 19.419,33. Gezeigt und verglichen wird der Gesamtbetrag."""
    text = (
        "Musterhandel GmbH\nRechnungsnr.: K1000R123456\nRechnungsdatum 13.01.2026\n"
        "1  334243  Kühlschrank Beispiel   19    419,33    419,33\n"
        "Zwischensumme: 419,33\nLieferung per Spedition: 41,97\nSumme, netto: 461,30\n"
        "zzgl. MwSt. 19%: 87,65\nGesamtbetrag EUR: 548,95\nSkonto bei 1.234,56"
    )
    m = rechnung_lesen.merkmale(text)
    assert "19419.33" not in m["betraege"] and "419.33" in m["betraege"]
    assert "1234.56" in m["betraege"]  # der Punkt bleibt Tausendertrenner
    assert "548.95" in m["gesamt"]
    assert "548,95 €" in rechnung_lesen._beschreiben({**m, "betraege": [*m["betraege"], "999.00"]})


def test_kundennummer_macht_keine_buchung_eindeutig():
    """Die Kundennummer steht in jeder Zahlung an denselben Empfänger: Bei monatlich gleichen
    Rechnungen entscheidet die Rechnungsnummer, sonst das Rechnungsdatum – nie die Kundennummer."""
    text = (
        "Musterhandel GmbH\nKundennummer: 10042\nRechnungsnummer: 565001\n"
        "Rechnungsdatum: 17.07.2026\nGesamtbetrag 105,91 EUR\n"
    )
    m = rechnung_lesen.merkmale(text)
    assert m["nummern"] == ["565001"] and m["dauer"] == ["10042"]
    beleg = _hochladen("juli.pdf", _pdf(text))
    rechnung_lesen.lesen(beleg)
    name = "Musterhandel GmbH"
    _am("maerz", "-105.91", dt.date(2026, 3, 3), name, "Kd 10042 Rechnung 564100")
    juni = _am("juni", "-105.91", dt.date(2026, 6, 22), name, "Kd 10042 Rechnung 564900")
    # nur die Kundennummer, weit weg vom Rechnungsdatum: kein Vorschlag
    assert rechnung_lesen.vorschlagen(beleg).kandidaten == []
    # die Rechnungsnummer im Verwendungszweck: eindeutig, auch neben einer näheren Buchung
    nah = _am("nah", "-105.91", dt.date(2026, 7, 20), name, "Kd 10042 Rechnung 565002")
    richtig = _am("juli", "-105.91", dt.date(2026, 8, 3), name, "Kd 10042 Rechnung 565001")
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.gewaehlt == richtig.pk and v.haken
    assert "Kundennummer 10042 im Verwendungszweck" in v.kandidaten[0].gruende
    # ohne Rechnungsnummer im Zweck: die Buchung beim Rechnungsdatum, mit der Kundennummer
    richtig.delete()
    v = rechnung_lesen.vorschlagen(beleg)
    assert v.gewaehlt == nah.pk and v.haken and juni.pk not in [k.umsatz.pk for k in v.kandidaten]


def _bestellung(name, nummer, betrag, tag):
    text = (
        f"Versandhaus Beispiel\nBestellnummer {nummer}\nRechnungsdatum {tag:02d}.03.2026\n"
        f"Gesamtpreis {betrag} EUR\n"
    )
    beleg = _hochladen(name, _pdf(text))
    rechnung_lesen.lesen(beleg)
    return beleg


def test_mehrere_rechnungen_ergeben_zusammen_eine_buchung():
    """Bestellungen im Versandhandel werden zusammen abgebucht, zu jeder gibt es eine Rechnung:
    Ergeben Rechnungen aus wenigen Tagen genau den Betrag einer Buchung, wird sie allen
    vorgeschlagen – aber nur, wenn jede auch nach Name oder Nummer zu der Buchung gehört."""
    a = _bestellung("Papier.pdf", "111-1111111-1111111", "12,40", 3)
    b = _bestellung("Toner.pdf", "222-2222222-2222222", "30,15", 4)
    c = _bestellung("Ordner.pdf", "333-3333333-3333333", "7,99", 5)
    spaet = _bestellung("Spaeter.pdf", "444-4444444-4444444", "9,00", 25)
    # die Summe geht auf, aber die Buchung hat mit dem Absender nichts zu tun: kein Vorschlag
    sammel = _am("sammel", "42.55", dt.date(2026, 3, 6), "Versicherung Beispiel AG", "Erstattung")
    liste = {v.beleg.pk: v for v in rechnung_lesen.vorschlaege()}
    assert not any(liste[x.pk].zusammen or liste[x.pk].kandidaten for x in (a, b, c, spaet))
    # mit dem Namen in der Buchung: beide vorgewählt und angehakt
    sammel.name, sammel.betrag = "VERSANDHAUS BEISPIEL", Decimal("-42.55")
    sammel.save()
    for beleg in (a, b, c, spaet):
        rechnung_lesen.lesen(beleg)
    liste = {v.beleg.pk: v for v in rechnung_lesen.vorschlaege()}
    for beleg in (a, b):  # 12,40 + 30,15 = 42,55 – die dritte gehört nicht dazu
        v = liste[beleg.pk]
        assert v.gewaehlt == sammel.pk and v.haken and v.summe == Decimal("42.55")
    assert [x.pk for x in liste[a.pk].zusammen] == [b.pk]
    assert not liste[c.pk].zusammen and not liste[spaet.pk].zusammen
    # passt eine zweite Zusammenstellung zu derselben Buchung, wird nichts vorgeschlagen
    d = _bestellung("Stifte.pdf", "555-5555555-5555555", "34,56", 5)  # 34,56 + 7,99 = 42,55
    liste = {v.beleg.pk: v for v in rechnung_lesen.vorschlaege()}
    assert not any(liste[x.pk].zusammen for x in (a, b, c, d))


def test_nummer_einer_rechnung_und_gleicher_absender_genuegen_fuer_die_gruppe():
    """Im Verwendungszweck steht oft nur die Nummer einer der Bestellungen, der Name der Buchung
    ist ein Kürzel: Die andere Rechnung desselben Absenders gehört dazu, eine fremde nicht."""
    _am("sammel", "-42.55", dt.date(2026, 3, 6), "VSH Mktp", "111-1111111-1111111 VSH")
    a = _bestellung("Versandhaus Papier.pdf", "111-1111111-1111111", "12,40", 3)
    b = _bestellung("Versandhaus Toner.pdf", "222-2222222-2222222", "30,15", 4)
    liste = {v.beleg.pk: v for v in rechnung_lesen.vorschlaege()}
    assert liste[a.pk].haken and liste[b.pk].haken
    assert [x.pk for x in liste[b.pk].zusammen] == [a.pk]
    # dieselbe Summe mit der Rechnung eines anderen Absenders: gehört nicht dazu
    _am("anders", "-20.39", dt.date(2026, 3, 6), "VSH Mktp", "111-1111111-1111111 VSH")
    fremd = _hochladen(
        "Werkstatt.pdf",
        _pdf("Werkstatt Beispiel\nRechnungsdatum 04.03.2026\nGesamtbetrag 7,99 EUR\n"),
    )
    rechnung_lesen.lesen(fremd)
    liste = {v.beleg.pk: v for v in rechnung_lesen.vorschlaege()}
    assert not liste[fremd.pk].zusammen


def test_gesamtbetrag_mit_steuer_und_anzeige_des_gebuchten_betrags():
    """„Gesamtbetrag inkl. MwSt.“ ist der Rechnungsbetrag, nicht ein Teil davon. Angezeigt wird
    der Betrag, der zur vorgewählten Buchung passt. Ein Wort hinter der Nummer zählt nicht mit."""
    text = (
        "Musterhandel GmbH\nRechnungsdatum 02.03.2026\nGesamt netto 100,00\n"
        "Gesamtbetrag inkl. 19 % MwSt. 119,00\n"
    )
    assert rechnung_lesen.merkmale(text)["gesamt"] == ["119.00"]  # netto ist ein Teil davon
    beleg = _hochladen("Handel.pdf", _pdf(text))
    rechnung_lesen.lesen(beleg)
    (v,) = rechnung_lesen.vorschlaege()
    assert "119,00" in v.erkannt and "100,00" not in v.erkannt
    # zwei Gesamtbeträge auf der Rechnung: angezeigt wird der, den die Buchung trägt
    zwei = _hochladen("Zwei.pdf", _pdf(text.replace("Gesamt netto", "Gesamtbetrag")))
    rechnung_lesen.lesen(zwei)
    _am("klein", "-100.00", dt.date(2026, 3, 4), "Musterhandel GmbH")
    rechnung_lesen.lesen(zwei)
    v = next(x for x in rechnung_lesen.vorschlaege() if x.beleg.pk == zwei.pk)
    assert v.gewaehlt and "100,00" in v.erkannt
    assert rechnung_lesen.merkmale("Auftragsnr.: 135378-Musterstr. 5")["nummern"] == ["135378"]


def test_zusammen_vorgeschlagene_lassen_sich_gemeinsam_zuordnen(anmelden, client, recht_geben,
                                                                benutzer_mit_rolle):  # fmt: skip
    sammel = _am("sammel", "-42.55", dt.date(2026, 3, 6), "Versandhaus Beispiel", "Sammel")
    a = _bestellung("Papier.pdf", "111-1111111-1111111", "12,40", 3)
    b = _bestellung("Toner.pdf", "222-2222222-2222222", "30,15", 4)
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    seite = reverse("bank:rechnungen_vorschlaege")
    text = client.get(seite).content.decode()
    assert "zusammen eindeutig" in text and "42,55" in text
    daten = {"beleg": [a.pk, b.pk], f"umsatz_{a.pk}": sammel.pk, f"umsatz_{b.pk}": sammel.pk}
    client.post(seite, daten)
    assert set(sammel.belege.all()) == {a, b}


def test_ein_jahre_altes_datum_ist_nicht_das_rechnungsdatum():
    """Ohne „Rechnungsdatum“ zählt das früheste Datum – aber nicht ein Vertragsbeginn von vor
    Jahren: nur Daten aus dem Jahr vor dem jüngsten der Rechnung."""
    text = "Musterhandel GmbH\nKunde seit 05.06.2021\nLeistung 01.06.2026 bis 30.06.2026\n"
    assert rechnung_lesen.merkmale(text + "Beleg vom 26.06.2026\nSumme 105,91")["datum"] == (
        "2026-06-01"
    )
    assert rechnung_lesen.merkmale("Rechnungsdatum 05.06.2021\nheute 01.06.2026")["datum"] == (
        "2021-06-05"  # ausdrücklich genannt: gilt
    )


def test_gleiche_rechnung_als_andere_datei_ist_vermutlich_doppelt(anmelden, client, recht_geben,
                                                                  benutzer_mit_rolle):  # fmt: skip
    """Dieselbe Rechnung noch einmal als andere Datei (Scan statt PDF, anderer Name): Die Buchung,
    zu der sie sicher passt, hat schon einen Beleg – das steht da, statt „keine Buchung“."""
    u = _am("handel", "-119.00", dt.date(2026, 3, 4), "Musterhandel GmbH", "RG 565001")
    text = "Musterhandel GmbH\nRechnungsnummer 565001\nRechnungsdatum 02.03.2026\nSumme 119,00\n"
    erste = _hochladen("Handel.pdf", _pdf(text))
    rechnung_lesen.lesen(erste)
    assert rechnung_lesen.vorschlagen(erste).haken
    rechnungen.zuordnen(erste, u)
    zweite = _hochladen("Scan 0815.pdf", _pdf(text + "Vielen Dank\n"))
    rechnung_lesen.lesen(zweite)
    (v,) = rechnung_lesen.vorschlaege()
    assert v.belegt == u and v.gewaehlt is None and not v.haken and not v.kandidaten
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    seite = client.get(reverse("bank:rechnungen_vorschlaege")).content.decode()
    assert "Vermutlich doppelt" in seite and "Handel.pdf" in seite
    assert "Keine passende Buchung" not in seite
    # eine zweite, freie Zahlung mit derselben Nummer: dann ist es keine Doppelte
    frei = _am("handel2", "-119.00", dt.date(2026, 3, 9), "Musterhandel GmbH", "RG 565001")
    v = rechnung_lesen.vorschlagen(zweite)
    assert v.belegt is None and v.gewaehlt == frei.pk and v.haken
