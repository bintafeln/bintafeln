"""Umsätze aus einer Datei in ein gewähltes Konto einlesen, ohne doppelte Buchungen (ADR 0264):
Erkennen der Spalten, Abgleich mit vorhandenen Umsätzen, Übernehmen, Zurücknehmen, und was
passiert, wenn die Bank einen eingelesenen Umsatz später selbst liefert. Alle Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.bank import ablauf, datei, kasse, konten
from apps.bank.dienst import BankFehler
from apps.bank.models import Bankkonto, Bankzugang, Einlesung, Kategorie, Umsatz
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db

# so sieht die Datei aus dem anderen Programm aus (Spaltennamen wie dort)
DATEI = (
    "Wertstellung;Empfänger/Auftraggeber;Verwendungszweck;Kategorie;Betrag;Stand\n"
    "05.08.2022;;Eröffnungssaldo, automatisch erzeugt;Keine;;1.000,00\n"
    "08.08.2022;Erika Beispiel;spende;;200,00;\n"
    "10.08.2022;Max Probe;Mitgliedsbeitrag  2022;;60,00;\n"
    "12.08.2022;Stadtwerke Musterstadt;Abschlag Strom;Strom (Datei);-80,00;\n"
    "15.08.2022;Clara Muster;Spende Sommerfest;;50,00;1.230,00\n"
)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def giro(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678")
    return Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Girokonto",
                                    iban="DE00123456780000000001", saldo=Decimal("1230.00"),
                                    saldo_am=dt.date(2022, 8, 31))  # fmt: skip


def _umsatz(konto, nr, tag, betrag, name, zweck, **mehr):
    return Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"t-{nr}",
                                 datum=tag, betrag=Decimal(betrag), name=name, zweck=zweck,
                                 **mehr)  # fmt: skip


def test_datei_aus_anderem_programm_lesen():
    Kategorie.objects.create(name="Strom (Datei)")
    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    assert not v.fehler
    assert v.anfangsbestand == "1000.00"  # aus der Spalte „Stand“ der Eröffnungszeile
    assert [z["name"] for z in v.zeilen][:2] == ["Erika Beispiel", "Max Probe"]
    assert v.zeilen[0]["datum"] == "2022-08-08" and v.zeilen[0]["kategorie"] == ""
    assert v.zeilen[2]["kategorie"] == "Strom (Datei)"
    assert (v.stand_ende, v.stand_ende_am) == ("1230.00", "2022-08-15")
    assert not v.unbekannte_kategorien  # „Keine“ heißt: ohne Kategorie


def test_abgleich_vorhanden_fast_neu(giro):
    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    # die Bank schreibt Namen anders herum und groß, den Zweck mit anderen Leerzeichen
    probe = _umsatz(giro, 1, dt.date(2022, 8, 12), "60.00", "PROBE, MAX", "MITGLIEDSBEITRAG 2022")
    strom = _umsatz(giro, 2, dt.date(2022, 8, 12), "-80.00", "Stadtwerke", "Rechnung 4711")
    _umsatz(giro, 3, dt.date(2022, 8, 20), "50.00", "Clara Muster", "Spende Sommerfest")  # zu spät
    treffer = datei.abgleichen(giro, v.zeilen)
    assert [t.art for t in treffer] == [datei.NEU, datei.VORHANDEN, datei.FAST, datei.NEU]
    assert treffer[1].umsatz == probe and treffer[2].umsatz == strom
    assert datei.abgleichen(giro, []) == []


def test_jeder_umsatz_zaehlt_nur_einmal(giro):
    zeilen = [{"datum": "2022-09-01", "betrag": "10.00", "name": "Erika Beispiel",
               "zweck": "Spende", "kategorie": ""}] * 2  # fmt: skip
    _umsatz(giro, 1, dt.date(2022, 9, 1), "10.00", "Erika Beispiel", "Spende")
    assert [t.art for t in datei.abgleichen(giro, zeilen)] == [datei.VORHANDEN, datei.NEU]


def test_uebernehmen_ins_bankkonto_und_nicht_doppelt(giro):
    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    strom = _umsatz(giro, 2, dt.date(2022, 8, 12), "-80.00", "Stadtwerke", "Rechnung 4711")
    e = datei.uebernehmen(giro, v.zeilen, "Test", "umsaetze.csv", anfang=Decimal("1000"))
    assert (e.neu, e.vorhanden, e.fast_ausgelassen) == (3, 0, 1)
    assert e.einlesung.anzahl == 3 and not e.einlesung.anfang_gesetzt  # Bankkonto: kein Bestand
    eingelesen = Umsatz.objects.filter(einlesung=e.einlesung)
    assert eingelesen.count() == 3 and not eingelesen.filter(von_hand=True).exists()
    assert eingelesen.get(name="Erika Beispiel").stand == Umsatz.Stand.OFFEN
    # dieselbe Datei noch einmal: alles schon vorhanden; die fast gleiche angehakt
    e = datei.uebernehmen(giro, v.zeilen, "Test", "umsaetze.csv", nehmen={2})
    assert (e.neu, e.vorhanden, e.fast_ausgelassen) == (1, 3, 0)
    assert Umsatz.objects.filter(konto=giro, betrag=Decimal("-80")).exclude(pk=strom.pk).exists()
    e = datei.uebernehmen(giro, v.zeilen, "Test", "umsaetze.csv")
    assert (e.einlesung, e.neu, e.vorhanden) == (None, 0, 4)
    # Kontostand am letzten Tag der Datei: aus dem Saldo der Bank zurückgerechnet
    vergleich = datei.stand_vergleich(giro, v.stand_ende, v.stand_ende_am)
    assert vergleich["errechnet"] == konten.stand_am(giro, dt.date(2022, 8, 15))
    assert datei.stand_vergleich(giro, "", "") is None


def test_zuruecknehmen(giro, admin_user):
    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    e = datei.uebernehmen(giro, v.zeilen, "Test", "umsaetze.csv")
    assert list(datei.letzte(giro)) == [e.einlesung]
    assert datei.zuruecknehmen(e.einlesung, admin_user) == 4
    assert not Umsatz.objects.exists() and not Einlesung.objects.exists()
    eintrag = PapierkorbEintrag.objects.get()
    assert "umsaetze.csv" in eintrag.bezeichnung and eintrag.recht == "bank.kasse"


def test_zuruecknehmen_nicht_mit_zuordnung(giro, admin_user):
    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende

    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    e = datei.uebernehmen(giro, v.zeilen, "Test", "umsaetze.csv")
    u = Umsatz.objects.get(name="Erika Beispiel")
    adresse = Adresse.objects.create(vorname="Erika", nachname="Beispiel")
    u.spende = Spende.objects.create(adresse=adresse, datum=u.datum, betrag=u.betrag)
    u.save()
    with pytest.raises(BankFehler, match="08.08.2022"):
        datei.zuruecknehmen(e.einlesung, admin_user)
    assert Umsatz.objects.count() == 4


def test_konto_ohne_bank_bestand_und_zuruecknehmen(admin_user):
    kasse_konto = Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=Decimal("5"),
                                           stand_von_hand_am=dt.date(2020, 1, 1))  # fmt: skip
    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    e = datei.uebernehmen(kasse_konto, v.zeilen, "Test", "kasse.csv", anfang=Decimal("1000"))
    kasse_konto.refresh_from_db()
    assert kasse_konto.stand_von_hand_am == dt.date(2022, 8, 7)
    assert konten.stand_am(kasse_konto, dt.date(2022, 8, 15)) == Decimal("1230.00")
    assert Umsatz.objects.filter(von_hand=True).count() == 4
    datei.zuruecknehmen(e.einlesung, admin_user)
    kasse_konto.refresh_from_db()
    assert (kasse_konto.stand_von_hand, kasse_konto.stand_von_hand_am) == (
        Decimal("5"), dt.date(2020, 1, 1))  # fmt: skip


def test_bank_liefert_eingelesenen_umsatz(giro):
    kategorie = Kategorie.objects.create(name="Beiträge (Test)")
    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    datei.uebernehmen(giro, v.zeilen, "Test", "umsaetze.csv")
    beitrag = Umsatz.objects.get(name="Max Probe")
    beitrag.kategorie = kategorie
    beitrag.save()
    ergebnis = {"umsaetze": {"1": [
        {"datum": "11.08.2022", "betrag": "60.00", "name": "PROBE, MAX",
         "iban": "DE00999999990000000002", "zweck": "Mitgliedsbeitrag 2022"},
        {"datum": "11.08.2022", "betrag": "7.00", "name": "Anna Abel", "iban": "", "zweck": "x"},
    ]}}  # fmt: skip
    neu, doppelt = ablauf.einlesen(giro.zugang, ergebnis)
    assert (neu, doppelt) == (1, 1)
    beitrag.refresh_from_db()
    assert beitrag.einlesung is None and beitrag.iban == "DE00999999990000000002"
    assert beitrag.datum == dt.date(2022, 8, 11) and beitrag.kategorie == kategorie
    # noch einmal abgerufen: bleibt einer
    assert ablauf.einlesen(giro.zugang, ergebnis) == (0, 2)
    assert Umsatz.objects.filter(betrag=Decimal("60")).count() == 1


def test_seite_mit_kontowahl_vorschau_und_zuruecknehmen(admin_client, giro):
    _umsatz(giro, 2, dt.date(2022, 8, 12), "-80.00", "Stadtwerke", "Rechnung 4711")
    assert admin_client.get(reverse("bank:einlesen")).url == reverse("bank:kasse_import",
                                                                     args=[giro.pk])  # fmt: skip
    assert admin_client.get(reverse("bank:einlesen"), {"konto": "999"}).status_code == 302
    url = reverse("bank:kasse_import", args=[giro.pk])
    assert "Ansehen" in admin_client.get(url).content.decode()
    admin_client.post(url, {"datei": SimpleUploadedFile("umsaetze.csv", DATEI.encode())})
    html = admin_client.get(url).content.decode()
    assert "fast gleich" in html and "Rechnung 4711" in html and 'name="nehmen"' in html
    assert "anfangsbestand" not in html  # Bankkonto: den Stand liefert die Bank
    antwort = admin_client.post(url, {"uebernehmen": "1", "nehmen": ["2", "x"]}, follow=True)
    text = antwort.content.decode()
    assert "4 Umsätze eingelesen" in text and "Kontostand am 15.08.2022" in text
    einlesung = Einlesung.objects.get()
    html = admin_client.get(url).content.decode()
    assert reverse("bank:einlesung_zuruecknehmen", args=[einlesung.pk]) in html
    liste = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert "aus Datei eingelesen" in liste
    antwort = admin_client.post(reverse("bank:einlesung_zuruecknehmen", args=[einlesung.pk]))
    assert antwort.url == url and Umsatz.objects.count() == 1
    # ohne Vorschau nichts zu übernehmen
    assert admin_client.post(url, {"uebernehmen": "1"}).url == url


def test_seite_meldet_fehler_beim_zuruecknehmen(admin_client, giro):
    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende

    v = kasse.lesen("umsaetze.csv", DATEI.encode())
    e = datei.uebernehmen(giro, v.zeilen, "Test", "umsaetze.csv")
    u = Umsatz.objects.get(name="Erika Beispiel")
    u.spende = Spende.objects.create(adresse=Adresse.objects.create(nachname="Beispiel"),
                                     datum=u.datum, betrag=u.betrag)  # fmt: skip
    u.save()
    antwort = admin_client.post(reverse("bank:einlesung_zuruecknehmen", args=[e.einlesung.pk]),
                                follow=True)  # fmt: skip
    assert "Zuordnung" in antwort.content.decode() and Umsatz.objects.count() == 4


def test_ohne_konto_und_ohne_recht(admin_client, client, benutzer_mit_rolle, anmelden,
                                   recht_geben):  # fmt: skip
    assert admin_client.get(reverse("bank:einlesen")).url == reverse("bank:umsaetze")
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    assert client.get(reverse("bank:einlesen")).status_code == 403
    assert client.post(reverse("bank:einlesung_zuruecknehmen", args=[1])).status_code == 403


def test_grosse_datei_wird_ganz_gelesen(admin_client, giro):
    """Eine Datei seit Kontoeröffnung hat schnell mehr als 5000 Zeilen: alle werden gelesen und
    geprüft, auch die jüngsten, die schon von der Bank kamen."""
    kopf = "Wertstellung;Empfänger/Auftraggeber;Verwendungszweck;Betrag\n"
    tag = dt.date(2022, 1, 1)
    zeilen = [f"{tag + dt.timedelta(days=i // 10):%d.%m.%Y};Max Probe;Spende {i};1,00"
              for i in range(6000)]  # fmt: skip
    letzter = tag + dt.timedelta(days=5999 // 10)
    _umsatz(giro, 1, letzter, "1.00", "PROBE, MAX", "SPENDE 5999")
    v = kasse.lesen("gross.csv", (kopf + "\n".join(zeilen)).encode())
    assert len(v.zeilen) == 6000 and not v.fehler
    url = reverse("bank:kasse_import", args=[giro.pk])
    inhalt = (kopf + "\n".join(zeilen)).encode()
    admin_client.post(url, {"datei": SimpleUploadedFile("gross.csv", inhalt)})
    html = admin_client.get(url).content.decode()
    assert "6000 Buchungen in der Datei" in html and 'id="einlesen-jahre"' in html
    assert "schon vorhanden</span> <strong>1</strong>" in html


def test_zu_grosse_datei_wird_gemeldet(monkeypatch):
    monkeypatch.setattr(kasse, "HOECHSTENS", 2)
    text = "Datum;Betrag\n01.01.2024;1,00\n02.01.2024;2,00\n03.01.2024;3,00\n"
    v = kasse.lesen("kasse.csv", text.encode())
    assert len(v.zeilen) == 2 and "mehr als 2 Zeilen" in v.fehler[0]
