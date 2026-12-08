"""Konten ohne Bank, z. B. die Barkasse (ADR 0204): anlegen, von Hand buchen, ändern, löschen,
Kassensturz, Umbuchung und Einlesen aus einer Tabelle."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.bank import kasse, kategorien, konten
from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.models import Bankkonto, Bankzugang, Kategorie, Umsatz
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
HEUTE = timezone.localdate()
GESTERN = HEUTE - dt.timedelta(days=1)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def barkasse():
    return Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=Decimal("100"),
                                    stand_von_hand_am=HEUTE - dt.timedelta(days=30))  # fmt: skip


def _buchung(**mehr):
    return {"datum": GESTERN.strftime("%d.%m.%Y"), "richtung": "ein", "betrag": "25,50",
            "name": "Ausgabestelle Musterstadt", "zweck": "Einnahmen Ausgabe"} | mehr  # fmt: skip


def test_konto_anlegen_und_in_der_liste(admin_client):
    seite = reverse("bank:kassen")
    assert "Noch kein Konto ohne Bank" in admin_client.get(seite).content.decode()
    tag = GESTERN.strftime("%d.%m.%Y")
    antwort = admin_client.post(seite, {"bezeichnung": "Barkasse", "stand_von_hand": "120,00",
                                        "stand_von_hand_am": tag})  # fmt: skip
    assert antwort.status_code == 302
    konto = Bankkonto.objects.get()
    assert konto.ohne_bank and konto.stand_von_hand == Decimal("120")
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert "Barkasse" in html and konten.OHNE_BANK in html
    # das Konto einzeln gewählt: Knöpfe zum Buchen
    html = admin_client.get(reverse("bank:umsaetze"),
                            {"stand": "alle", "konto": konto.pk}).content.decode()  # fmt: skip
    assert reverse("bank:kasse_buchung", args=[konto.pk]) in html
    assert "Kontostand von Hand eintragen" not in html


def test_konto_braucht_namen_und_bestand(admin_client):
    antwort = admin_client.post(reverse("bank:kassen"), {"bezeichnung": "", "stand_von_hand": ""})
    assert antwort.status_code == 200 and not Bankkonto.objects.exists()
    morgen = (HEUTE + dt.timedelta(days=1)).strftime("%d.%m.%Y")
    admin_client.post(reverse("bank:kassen"), {"bezeichnung": "Kasse", "stand_von_hand": "0",
                                               "stand_von_hand_am": morgen})  # fmt: skip
    assert not Bankkonto.objects.exists()


def test_buchen_aendert_den_stand(admin_client, barkasse):
    url = reverse("bank:kasse_buchung", args=[barkasse.pk])
    assert admin_client.get(url).status_code == 200
    antwort = admin_client.post(url, _buchung())
    assert antwort.url.endswith(f"konto={barkasse.pk}")
    antwort = admin_client.post(url, _buchung(richtung="aus", betrag="10", name="Baumarkt",
                                              zweck="Schrauben", weitere="1"))  # fmt: skip
    assert antwort.url == url
    ein, aus = Umsatz.objects.order_by("-betrag")
    assert (ein.betrag, aus.betrag) == (Decimal("25.50"), Decimal("-10"))
    assert ein.von_hand and ein.eingetragen_von and ein.konto_name == "Barkasse"
    assert ein.stand == Umsatz.Stand.OFFEN and aus.stand == Umsatz.Stand.UEBERGANGEN
    assert konten.stand_am(barkasse, HEUTE) == Decimal("115.50")
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert "von Hand eingetragen" in html
    assert reverse("bank:kasse_buchung_aendern", args=[ein.pk]) in html


def test_buchung_ohne_text_oder_in_der_zukunft(admin_client, barkasse):
    url = reverse("bank:kasse_buchung", args=[barkasse.pk])
    assert admin_client.post(url, _buchung(name="", zweck="")).status_code == 200
    morgen = (HEUTE + dt.timedelta(days=1)).strftime("%d.%m.%Y")
    antwort = admin_client.post(url, _buchung(datum=morgen))
    assert "Zukunft" in antwort.content.decode()
    assert not Umsatz.objects.exists()


def test_nie_in_ein_bankkonto_buchen(admin_client, admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678")
    konto = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Giro")
    assert admin_client.get(reverse("bank:kasse_buchung", args=[konto.pk])).status_code == 404
    # Einlesen aus einer Datei geht auch ins Bankkonto (mit Abgleich, ADR 0264)
    assert admin_client.get(reverse("bank:kasse_import", args=[konto.pk])).status_code == 200
    with pytest.raises(BankFehler):
        kasse.buchen(konto, GESTERN, Decimal("5"), "x", "y", "Test")
    with pytest.raises(BankFehler):
        kasse.uebernehmen(konto, [], "Test")
    with pytest.raises(BankFehler):
        kasse.entfernen(konto, admin_user)
    abgerufen = Umsatz.objects.create(schluessel="a", konto=konto, datum=GESTERN,
                                      betrag=Decimal("5"))  # fmt: skip
    assert admin_client.get(
        reverse("bank:kasse_buchung_aendern", args=[abgerufen.pk])).status_code == 404  # fmt: skip
    with pytest.raises(BankFehler):
        kasse.aendern(abgerufen, GESTERN, Decimal("6"), "x", "y", "Test")
    # die Seite für den Kontostand der Bank bleibt, wie sie war
    html = admin_client.get(reverse("bank:konto_stand", args=[konto.pk])).content.decode()
    assert "Musterbank" in html and "Kassensturz" not in html


def test_buchung_aendern(admin_client, barkasse):
    kat = Kategorie.objects.create(name="Bürobedarf")
    u = kasse.buchen(barkasse, GESTERN, Decimal("-10"), "Baumarkt", "Schrauben", "Test")
    url = reverse("bank:kasse_buchung_aendern", args=[u.pk])
    assert 'value="10,00"' in admin_client.get(url).content.decode()
    admin_client.post(url, _buchung(richtung="aus", betrag="12,30", name="Baumarkt",
                                    zweck="Schrauben und Dübel", kategorie=kat.pk))  # fmt: skip
    u.refresh_from_db()
    assert (u.betrag, u.zweck, u.kategorie) == (Decimal("-12.30"), "Schrauben und Dübel", kat)
    assert u.bearbeitet_von


def test_mit_spende_bleiben_datum_und_betrag(admin_client, barkasse):
    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende

    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    u = kasse.buchen(barkasse, GESTERN, Decimal("50"), "Erika Beispiel", "Spende bar", "Test")
    u.spende = Spende.objects.create(art="geld", adresse=a, datum=GESTERN, betrag=Decimal("50"))
    u.stand = Umsatz.Stand.SPENDE
    u.save()
    url = reverse("bank:kasse_buchung_aendern", args=[u.pk])
    antwort = admin_client.post(url, _buchung(betrag="60", name="Erika Beispiel", zweck="Spende"))
    assert "hängt eine Spende" in antwort.content.decode()
    admin_client.post(url, _buchung(betrag="50", name="E. Beispiel", zweck="Spende bar"))
    u.refresh_from_db()
    assert (u.betrag, u.name, u.stand) == (Decimal("50"), "E. Beispiel", Umsatz.Stand.SPENDE)


def test_umbuchung_ist_weder_spende_noch_ausgabe(admin_client, barkasse):
    kat = Kategorie.objects.create(name="Einkauf")
    admin_client.post(reverse("bank:kasse_buchung", args=[barkasse.pk]),
                      _buchung(richtung="ein", betrag="200", name="Bank", zweck="Spende abgehoben",
                               umbuchung="on"))  # fmt: skip
    u = Umsatz.objects.get()
    assert u.umbuchung and u.stand == Umsatz.Stand.UEBERGANGEN
    assert bankspenden.umbuchung(u)
    kasse.buchen(barkasse, GESTERN, Decimal("-30"), "Markt", "Einkauf", "Test", kat)
    summen = kategorien.summen(Umsatz.objects.all())
    assert sum(z["summe"] for z in summen) == Decimal("-30")
    assert konten.stand_am(barkasse, HEUTE) == Decimal("270")  # im Bestand zählt sie mit
    assert "Umbuchung" in admin_client.get(reverse("bank:umsaetze"),
                                           {"stand": "alle"}).content.decode()  # fmt: skip


def test_kassensturz_zeigt_die_differenz(admin_client, barkasse):
    kasse.buchen(barkasse, GESTERN, Decimal("20"), "Ausgabe", "Einnahmen", "Test")
    url = reverse("bank:konto_stand", args=[barkasse.pk])
    daten = {"bezeichnung": "Barkasse", "stand_von_hand": "100,00",
             "stand_von_hand_am": barkasse.stand_von_hand_am.strftime("%d.%m.%Y")}  # fmt: skip
    antwort = admin_client.post(url, daten | {"gezaehlt": "115,00", "gezaehlt_am": ""})
    assert "zusammen angeben" in antwort.content.decode()
    admin_client.post(url, daten | {"gezaehlt": "115,00",
                                    "gezaehlt_am": HEUTE.strftime("%d.%m.%Y")})  # fmt: skip
    barkasse.refresh_from_db()
    assert konten.differenz(barkasse) == Decimal("-5")
    assert "fehlen 5,00" in admin_client.get(url).content.decode()
    assert "Differenz" in admin_client.get(reverse("bank:kassen")).content.decode()
    barkasse.gezaehlt = Decimal("125")
    barkasse.save()
    assert "5,00 € mehr als gebucht" in admin_client.get(url).content.decode()
    barkasse.gezaehlt = Decimal("120")
    barkasse.save()
    assert "Die Kasse stimmt" in admin_client.get(url).content.decode()
    assert "stimmt" in admin_client.get(reverse("bank:kassen")).content.decode()


def test_differenz_ohne_zaehlung_oder_bezug():
    konto = Bankkonto.objects.create(bezeichnung="Kasse")
    assert konten.differenz(konto) is None
    konto.gezaehlt, konto.gezaehlt_am = Decimal("5"), HEUTE
    assert konten.differenz(konto) is None  # kein Bestand eingetragen


def test_buchung_loeschen_und_konto_loeschen(admin_client, barkasse):
    u = kasse.buchen(barkasse, GESTERN, Decimal("20"), "Ausgabe", "Einnahmen", "Test")
    admin_client.post(reverse("bank:kassen"), {"loeschen": barkasse.pk})
    assert Bankkonto.objects.filter(pk=barkasse.pk).exists()  # es stehen Buchungen darin
    admin_client.post(reverse("bank:umsatz_loeschen", args=[u.pk]))
    assert not Umsatz.objects.exists()
    admin_client.post(reverse("bank:kassen"), {"loeschen": barkasse.pk})
    assert not Bankkonto.objects.exists()
    assert PapierkorbEintrag.objects.count() == 2


CSV = (
    "Datum;Von/An;Verwendungszweck;Kategorie;Betrag\n"
    "01.01.2026;;Anfangsbestand;;150,00\n"
    "03.01.2026;Ausgabestelle Musterstadt;Einnahmen Ausgabetag;Einnahmen Ausgabe;42,50\n"
    "05.01.2026;Baumarkt;Schrauben;Gibt es nicht;-12,30\n"
    "05.01.2026;Baumarkt;Schrauben;;-12,30\n"
    "kein Datum;Irgendwer;Unlesbar;;5,00\n"
)


def test_tabelle_lesen():
    Kategorie.objects.create(name="Einnahmen Ausgabe")
    v = kasse.lesen("kasse.csv", CSV.encode())
    assert len(v.zeilen) == 3 and v.summe == Decimal("17.90")
    assert (v.anfangsbestand, v.anfang_am) == ("150.00", "2025-12-31")
    assert v.zeilen[0]["kategorie"] == "Einnahmen Ausgabe" and v.zeilen[1]["kategorie"] == ""
    assert v.unbekannte_kategorien == ["Gibt es nicht (1 ×)"]
    assert len(v.fehler) == 1 and "Zeile 6" in v.fehler[0]


def test_tabelle_mit_einnahme_und_ausgabe_und_fehlern():
    morgen = (HEUTE + dt.timedelta(days=1)).strftime("%d.%m.%Y")
    text = ("Datum;Text;Einnahme;Ausgabe\n02.01.2026;Verkauf;10,00;\n03.01.2026;Porto;;3,50\n"
            f"{morgen};Zukunft;1,00;\n04.01.2026;Unsinn;abc;\n")  # fmt: skip
    v = kasse.lesen("kasse.csv", text.encode())
    assert [z["betrag"] for z in v.zeilen] == ["10.00", "-3.50"]
    assert len(v.fehler) == 2
    assert kasse.lesen("kasse.csv", b"Name;Ort\nA;B\n").fehler
    assert kasse.lesen("kasse.pdf", b"%PDF").fehler


def test_einlesen_ueber_die_seite(admin_client, barkasse):
    url = reverse("bank:kasse_import", args=[barkasse.pk])
    assert "Ansehen" in admin_client.get(url).content.decode()
    antwort = admin_client.post(url, {"datei": SimpleUploadedFile("kasse.csv", CSV.encode())})
    assert antwort.status_code == 302 and not Umsatz.objects.exists()
    html = admin_client.get(url).content.decode()
    assert "3 Buchungen" in html and 'value="150,00"' in html and "Gibt es nicht" in html
    antwort = admin_client.post(url, {"uebernehmen": "1", "anfangsbestand": "150,00"})
    assert antwort.url.endswith(f"konto={barkasse.pk}")
    assert Umsatz.objects.filter(von_hand=True, konto=barkasse).count() == 3
    barkasse.refresh_from_db()
    assert barkasse.stand_von_hand_am == dt.date(2026, 1, 2)
    assert konten.stand_am(barkasse, HEUTE) == Decimal("167.90")
    # dieselbe Datei noch einmal: nichts doppelt; ohne Bestand bleibt der eingetragene
    admin_client.post(url, {"datei": SimpleUploadedFile("kasse.csv", CSV.encode())})
    admin_client.post(url, {"uebernehmen": "1", "anfangsbestand": ""})
    assert Umsatz.objects.count() == 3
    # ohne Vorschau oder mit unlesbarem Bestand wird nichts übernommen
    assert admin_client.post(url, {"uebernehmen": "1"}).url == url
    admin_client.post(url, {"datei": SimpleUploadedFile("kasse.csv", CSV.encode())})
    assert admin_client.post(url, {"uebernehmen": "1", "anfangsbestand": "viel"}).url == url
    assert "Ansehen" in admin_client.get(url, {"neu": "1"}).content.decode()


def test_leere_datei_und_zu_grosse_datei(admin_client, barkasse):
    url = reverse("bank:kasse_import", args=[barkasse.pk])
    admin_client.post(url, {"datei": SimpleUploadedFile("kasse.csv", b"Datum;Betrag\n")})
    assert "keine Buchung" in admin_client.get(url).content.decode()
    gross = SimpleUploadedFile("kasse.csv", b"x" * (5 * 1024 * 1024 + 1))
    assert "größer als 5 MB" in admin_client.post(url, {"datei": gross}).content.decode()
    kasse.anfang_setzen(barkasse, Decimal("1"), [])  # ohne Buchungen bleibt der Bestand
    barkasse.refresh_from_db()
    assert barkasse.stand_von_hand == Decimal("100")


def test_filter_ohne_bank(admin_client, admin_user, barkasse):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678")
    giro = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Giro")
    Umsatz.objects.create(schluessel="g", konto=giro, datum=GESTERN, betrag=Decimal("7"),
                          zweck="Überweisung Giro")  # fmt: skip
    kasse.buchen(barkasse, GESTERN, Decimal("-3"), "Post", "Briefmarken bar", "Test")
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle", "bank": "ohne"})
    html = html.content.decode()
    assert "Briefmarken bar" in html and "Überweisung Giro" not in html
    html = admin_client.get(reverse("bank:umsaetze"),
                            {"stand": "alle", "bank": zugang.pk}).content.decode()  # fmt: skip
    assert "Briefmarken bar" not in html and "Überweisung Giro" in html


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, recht_geben, barkasse):
    u = kasse.buchen(barkasse, GESTERN, Decimal("-3"), "Post", "Briefmarken", "Test")
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    seiten = [reverse("bank:kassen"), reverse("bank:kasse_buchung", args=[barkasse.pk]),
              reverse("bank:kasse_import", args=[barkasse.pk]),
              reverse("bank:kasse_buchung_aendern", args=[u.pk]),
              reverse("bank:konto_stand", args=[barkasse.pk])]  # fmt: skip
    for seite in seiten:
        assert client.get(seite).status_code == 403, seite
    assert client.post(reverse("bank:umsatz_loeschen", args=[u.pk])).status_code == 403
    html = client.get(reverse("bank:umsaetze"),
                      {"stand": "alle", "konto": barkasse.pk}).content.decode()  # fmt: skip
    assert "Briefmarken" in html  # sehen ja, ändern nein
    assert "Buchung eintragen" not in html and "ändern</a>" not in html
    assert reverse("bank:umsatz_loeschen", args=[u.pk]) not in html
    recht_geben(rollen.BUERO, "bank.kasse")
    for seite in seiten:
        assert client.get(seite).status_code == 200, seite


def test_buchung_aendern_speichert_sofort(admin_client, barkasse):
    """ADR 0145: Eine vorhandene Buchung ändert sich ohne Knopf; die Seite bleibt stehen."""
    u = kasse.buchen(barkasse, GESTERN, Decimal("-10"), "Baumarkt", "Schrauben", "Test")
    url = reverse("bank:kasse_buchung_aendern", args=[u.pk])
    seite = admin_client.get(url).content.decode()
    assert "data-autosave>" in seite and "data-autosave-spaet" in seite
    assert "Zurück zu den Buchungen" in seite and 'id="beleg-liste"' in seite
    antwort = admin_client.post(url, _buchung(richtung="aus", betrag="11", name="Baumarkt"))
    assert antwort.url == url
    neu = admin_client.get(reverse("bank:kasse_buchung", args=[barkasse.pk])).content.decode()
    assert "data-autosave>" not in neu and "Eintragen" in neu
    stand = admin_client.get(reverse("bank:konto_stand", args=[barkasse.pk])).content.decode()
    assert '<form method="post" data-autosave>' in stand and 'id="kassensturz-stand"' in stand
