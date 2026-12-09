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


# PayPal: Die Datei des anderen Programms hält fest, was ankam (Betrag nach Gebühr) und hängt die
# Gebühr an den Zweck; PayPal liefert den vollen Betrag, die Gebühr extra und die Nummer im Zweck.
PAYPAL_DATEI = (
    "Wertstellung;Empfänger/Auftraggeber;Verwendungszweck;Betrag\n"
    "05.12.2026;Erika Beispiel;Frohe Weihnachten, Erika BeispielGebühr: 1,85 EUR;98,15\n"
    "05.12.2026;Max Probe;Gebühr: 1,85 EUR;98,15\n"
    "06.12.2026;Clara Muster;Gebühr: 0,60 EUR;19,40\n"
)


def _paypal_zahlung(konto, nr, name, zweck, nummer):
    zahlung = _umsatz(konto, nr, dt.date(2026, 12, 5), "100.00", name,
                      " · ".join(t for t in (zweck, f"PayPal {nummer}") if t))  # fmt: skip
    _umsatz(konto, f"{nr}g", dt.date(2026, 12, 5), "-1.85", "PayPal", f"Gebühr zu PayPal {nummer}",
            gebuehr_zu=zahlung)  # fmt: skip
    return zahlung


def test_paypal_zahlung_mit_gebuehr_ist_schon_vorhanden(giro):
    erika = _paypal_zahlung(giro, 1, "Erika Beispiel", "Frohe Weihnachten, Erika Beispiel",
                            "1AB23456CD789012E")  # fmt: skip
    max_ = _paypal_zahlung(giro, 2, "Max Probe", "", "9ZY87654XW321098V")
    v = kasse.lesen("paypal.csv", PAYPAL_DATEI.encode())
    treffer = datei.abgleichen(giro, v.zeilen)
    assert [t.art for t in treffer] == [datei.VORHANDEN, datei.VORHANDEN, datei.NEU]
    assert (treffer[0].umsatz, treffer[1].umsatz) == (erika, max_)


def test_doppelt_eingelesene_entfernen(admin_client, giro, admin_user):
    erika = _paypal_zahlung(giro, 1, "Erika Beispiel", "Frohe Weihnachten, Erika Beispiel",
                            "1AB23456CD789012E")  # fmt: skip
    v = kasse.lesen("paypal.csv", PAYPAL_DATEI.encode())
    # so kam es früher hinein: alles als neu, weil Betrag und Zweck nicht erkannt wurden
    e = datei.uebernehmen(giro, v.zeilen, "Test", "paypal.csv")
    Umsatz.objects.filter(einlesung=e.einlesung).delete()
    einlesung = Einlesung.objects.create(konto=giro, konto_name="Girokonto", datei="paypal.csv")
    for i, z in enumerate(v.zeilen):
        _umsatz(giro, f"d{i}", dt.date.fromisoformat(z["datum"]), z["betrag"], z["name"],
                z["zweck"], einlesung=einlesung)  # fmt: skip
    gesperrt = Umsatz.objects.get(einlesung=einlesung, name="Clara Muster")
    assert [(u.name, da) for u, da in datei.doppelte(einlesung)] == [("Erika Beispiel", erika)]
    html = admin_client.get(reverse("bank:kasse_import", args=[giro.pk])).content.decode()
    adresse = reverse("bank:einlesung_pruefen", args=[einlesung.pk])
    assert adresse in html
    # erst ansehen: Anzahl und Liste, nichts geändert
    seite = admin_client.get(adresse).content.decode()
    assert "Doppelt im Konto: 1" in seite and "Gebühr im Verwendungszweck: 3" in seite
    assert Umsatz.objects.filter(einlesung=einlesung).count() == 3
    # nichts angehakt: nichts entfernt
    admin_client.post(adresse, {"aktion": "doppelte"})
    assert Umsatz.objects.filter(einlesung=einlesung).count() == 3
    doppelt = Umsatz.objects.get(einlesung=einlesung, name="Erika Beispiel")
    antwort = admin_client.post(adresse, {"aktion": "doppelte", "umsatz": [doppelt.pk]},
                                follow=True)  # fmt: skip
    assert "1 doppelt eingelesene Umsätze liegen im Papierkorb" in antwort.content.decode()
    assert Umsatz.objects.filter(pk=erika.pk).exists() and gesperrt.einlesung_id == einlesung.pk
    assert Umsatz.objects.filter(einlesung=einlesung).count() == 2
    assert PapierkorbEintrag.objects.filter(bezeichnung__contains="Doppelt eingelesen").exists()
    assert "Kein Umsatz dieses Einlesens steht doppelt" in antwort.content.decode()


def test_doppelte_mit_zuordnung_bleiben(giro, admin_user, monkeypatch):
    _paypal_zahlung(giro, 1, "Max Probe", "", "9ZY87654XW321098V")
    einlesung = Einlesung.objects.create(konto=giro, konto_name="Girokonto", datei="paypal.csv")
    _umsatz(giro, "d", dt.date(2026, 12, 6), "98.15", "Max Probe", "Gebühr: 1,85 EUR",
            einlesung=einlesung)  # fmt: skip
    monkeypatch.setattr(ablauf, "loeschbar", lambda u: False)
    assert datei.doppelte_entfernen(einlesung, admin_user) == (0, 1)
    assert datei.doppelte_entfernen(einlesung, admin_user, nur=set()) == (0, 0)
    assert Umsatz.objects.filter(einlesung=einlesung).count() == 1
    einlesung.konto = None
    assert datei.doppelte(einlesung) == []


def test_paypal_liefert_eingelesene_zahlung(giro):
    v = kasse.lesen("paypal.csv", PAYPAL_DATEI.encode())
    datei.uebernehmen(giro, v.zeilen, "Test", "paypal.csv")
    ergebnis = {"umsaetze": {"1": [
        {"datum": "05.12.2026", "betrag": "100.00", "name": "Erika Beispiel", "iban": "",
         "zweck": "Frohe Weihnachten, Erika Beispiel · PayPal 1AB23456CD789012E"},
        {"datum": "05.12.2026", "betrag": "-1.85", "name": "PayPal", "iban": "",
         "zweck": "Gebühr zu PayPal 1AB23456CD789012E"},
    ]}}  # fmt: skip
    # Zahlung und die eingelesene Gebühr werden zu den abgerufenen
    assert ablauf.einlesen(giro.zugang, ergebnis) == (0, 2)
    erika = Umsatz.objects.get(name="Erika Beispiel")
    assert erika.einlesung is None and erika.betrag == Decimal("100.00")
    assert "PayPal 1AB23456CD789012E" in erika.zweck


def test_gebuehr_im_zweck_wird_abgetrennt(giro):
    assert datei.gebuehr_im_zweck("Tafel e.V.Gebühr: 0,43 EUR") == Decimal("0.43")
    assert datei.gebuehr_im_zweck("Gebuehr 1.234,50 €") == Decimal("1234.50")
    assert datei.gebuehr_im_zweck("Gebühr: 0,00 EUR") is None
    assert datei.gebuehr_im_zweck("Spende") is None
    Kategorie.objects.get_or_create(kennung="paypal_gebuehr", defaults={"name": "Gebühren"})
    v = kasse.lesen("paypal.csv", PAYPAL_DATEI.encode())
    datei.uebernehmen(giro, v.zeilen, "Test", "paypal.csv")
    clara = Umsatz.objects.get(name="Clara Muster")
    assert clara.betrag == Decimal("20.00")  # voller Betrag: 19,40 + 0,60
    gebuehr = Umsatz.objects.get(gebuehr_zu=clara)
    assert gebuehr.betrag == Decimal("-0.60") and gebuehr.kategorie.kennung == "paypal_gebuehr"
    assert gebuehr.einlesung_id == clara.einlesung_id
    # der Kontostand ändert sich dadurch nicht: dieselbe Datei ist danach ganz vorhanden
    treffer = datei.abgleichen(giro, v.zeilen)
    assert {t.art for t in treffer} == {datei.VORHANDEN}


def test_gebuehren_nachtragen(admin_client, giro):
    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende, Zuwendungsbestaetigung

    einlesung = Einlesung.objects.create(konto=giro, konto_name="Girokonto", datei="alt.csv")
    tag = dt.date(2022, 1, 21)
    a = Adresse.objects.create(vorname="Anna", nachname="Abel")
    offen = _umsatz(giro, "a", tag, "4.57", "Anna Abel", "Tafel e.V.Gebühr: 0,43 EUR",
                    einlesung=einlesung)  # fmt: skip
    offen.spende = Spende.objects.create(adresse=a, datum=tag, betrag=Decimal("4.57"))
    offen.save()
    bestaetigt = _umsatz(giro, "b", tag, "14.42", "Max Probe", "Spende Gebühr: 0,58 EUR",
                         einlesung=einlesung)  # fmt: skip
    b = Zuwendungsbestaetigung.objects.create(
        nummer=3, art="geld", adresse=a, ausgestellt_am=tag, betrag=Decimal("14.42")
    )
    bestaetigt.spende = Spende.objects.create(adresse=a, datum=tag, betrag=Decimal("14.42"),
                                              bestaetigung=b)  # fmt: skip
    bestaetigt.save()
    anders = _umsatz(
        giro, "c", tag, "9.00", "Clara Muster", "Gebühr: 1,00 EUR", einlesung=einlesung
    )
    anders.spende = Spende.objects.create(adresse=a, datum=tag, betrag=Decimal("5"))
    anders.save()
    ohne = _umsatz(giro, "d", tag, "1.00", "Erika Beispiel", "Gebühr: 0,10 EUR",
                   einlesung=einlesung)  # fmt: skip
    faelle = {f.umsatz.name: f for f in datei.gebuehren_offen(einlesung)}
    assert set(faelle) == {"Anna Abel", "Max Probe", "Clara Muster", "Erika Beispiel"}
    assert "Nr. 3" in faelle["Max Probe"].hindernis and faelle["Clara Muster"].hindernis
    adresse = reverse("bank:einlesung_pruefen", args=[einlesung.pk])
    seite = admin_client.get(adresse).content.decode()
    assert "Gebühr im Verwendungszweck: 4" in seite and "5,00 €" in seite
    antwort = admin_client.post(adresse, {"aktion": "gebuehren",
                                          "umsatz": [offen.pk, bestaetigt.pk, anders.pk]},
                                follow=True)  # fmt: skip
    assert "Bei 1 Zahlungen ist die Gebühr jetzt abgetrennt" in antwort.content.decode()
    offen.refresh_from_db()
    offen.spende.refresh_from_db()
    assert offen.betrag == Decimal("5.00") and offen.spende.betrag == Decimal("5.00")
    assert Umsatz.objects.get(gebuehr_zu=offen).betrag == Decimal("-0.43")
    bestaetigt.refresh_from_db()
    assert bestaetigt.betrag == Decimal("14.42")  # bestätigt: bleibt
    ohne.refresh_from_db()
    assert ohne.betrag == Decimal("1.00")  # nicht angehakt
    assert [f.umsatz.name for f in datei.gebuehren_offen(einlesung)] == [
        "Max Probe", "Clara Muster", "Erika Beispiel"]  # fmt: skip


def test_paypal_liefert_eingelesene_zahlung_mit_gebuehr(giro):
    v = kasse.lesen("paypal.csv", PAYPAL_DATEI.encode())
    datei.uebernehmen(giro, v.zeilen, "Test", "paypal.csv")
    erika = Umsatz.objects.get(name="Erika Beispiel")
    assert erika.betrag == Decimal("100.00")
    ergebnis = {"umsaetze": {"1": [
        {"datum": "05.12.2026", "betrag": "100.00", "name": "Erika Beispiel", "iban": "",
         "zweck": "Frohe Weihnachten, Erika Beispiel · PayPal 1AB23456CD789012E"},
        {"datum": "05.12.2026", "betrag": "-1.85", "name": "PayPal", "iban": "",
         "zweck": "Gebühr zu PayPal 1AB23456CD789012E"},
    ]}}  # fmt: skip
    assert ablauf.einlesen(giro.zugang, ergebnis) == (0, 2)
    erika.refresh_from_db()
    gebuehr = Umsatz.objects.get(gebuehr_zu=erika)
    assert erika.einlesung is None and gebuehr.einlesung is None
    assert gebuehr.zweck == "Gebühr zu PayPal 1AB23456CD789012E"
    assert Umsatz.objects.filter(zweck__startswith="Gebühr zu PayPal").count() == 1
    assert ablauf.einlesen(giro.zugang, ergebnis) == (0, 2)
