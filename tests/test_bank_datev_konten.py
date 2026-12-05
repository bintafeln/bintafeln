"""Kontenliste, Vorschläge und Lernen für den DATEV-Export (ADR 0243). Erfundene Konten und
Daten – kein echter Kontenplan."""

import datetime as dt
import itertools
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.bank import datev, datev_konten, datev_lernen
from apps.bank.forms_datev import DatevEinstellungenForm, DatevZuordnungForm
from apps.bank.models import (
    Bankkonto,
    Bankzugang,
    DatevEinstellungen,
    DatevKonto,
    Kategorie,
    Umsatz,
)
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
_n = itertools.count(1)

KONTEN = """Konto;Beschriftung
18100;Musterbank Giro
16000;Kasse
13720;Geldtransit
40401;Geldspenden
40000;Dauerspenden
40500;Mitgliedsbeiträge
60500;Telefon und Internet
61000;Versicherungen
69990;Ungeklärte Posten
"""


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def kasse():
    return Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=D("0"),
                                    stand_von_hand_am=dt.date(2026, 1, 1))  # fmt: skip


@pytest.fixture
def bank(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678",
                                       anmeldename="muster")  # fmt: skip
    return Bankkonto.objects.create(zugang=zugang, nummer="9", bezeichnung="Musterbank Giro",
                                    aq_id="1")  # fmt: skip


@pytest.fixture
def liste():
    return datev_konten.uebernehmen(datev_konten.lesen("konten.csv", KONTEN.encode("utf-8")))


def _umsatz(konto, betrag, **mehr):
    mehr.setdefault("stand", Umsatz.Stand.UEBERGANGEN)
    return Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"k{next(_n)}",
                                 datum=dt.date(2026, 3, 4), betrag=D(betrag), **mehr)  # fmt: skip


# --- Liste einlesen ---


def test_nummer_mit_abgesetzter_ziffer():
    assert datev_konten.nummer("4040 1") == "40401"
    assert datev_konten.nummer(" 16000 ") == "16000"
    assert datev_konten.nummer("Summe") == ""


def test_lesen_tabelle_und_eine_zelle():
    assert ("40401", "Geldspenden") in datev_konten.lesen("k.csv", KONTEN.encode("utf-8"))
    # je Zeile „Nummer Bezeichnung“ in einer Zelle, mit abgesetzter Ziffer und Summenzeile
    text = "4040 1 Geldspenden\n1600 0 Kasse\nSumme Klasse 4\n"
    assert datev_konten.lesen("k.csv", text.encode("utf-8")) == [
        ("16000", "Kasse"),
        ("40401", "Geldspenden"),
    ]
    # Kopfzeile des DATEV-Formats (Kontenbeschriftungen) wird übersprungen
    extf = '"EXTF";700;20;"Kontenbeschriftungen";3\nKonto;Kontenbeschriftung\n'
    extf += "61000;Versicherungen\n"
    assert datev_konten.lesen("k.csv", extf.encode("cp1252")) == [("61000", "Versicherungen")]
    with pytest.raises(datev_konten.KontenFehler):
        datev_konten.lesen("leer.csv", b"Name;Ort\nErika;Musterstadt\n")


def test_uebernehmen_loescht_nie_und_hebt_die_laenge(liste):
    assert liste.neu == 9 and liste.laenge == 5
    assert DatevEinstellungen.laden().sachkontenlaenge == 5
    erneut = datev_konten.uebernehmen([("16000", "Barkasse"), ("70000", "Neu")])
    assert (erneut.neu, erneut.geaendert, erneut.laenge) == (1, 1, None)
    assert DatevKonto.objects.count() == 10
    assert DatevKonto.objects.get(nummer="16000").bezeichnung == "Barkasse"


def test_auswahl_behaelt_unbekannte_nummern(liste):
    wahl = dict(datev_konten.auswahl("12345"))
    assert wahl["40401"] == "40401 Geldspenden"
    assert wahl["12345"] == "12345 (nicht in der Kontenliste)"


# --- Vorschläge ---


def test_vorschlaege_und_anwenden(liste, kasse, bank):
    Kategorie.objects.create(name="Telefon")
    Kategorie.objects.create(name="Versicherung")
    v = {x.kennung: x.konto for x in datev_konten.vorschlaege()}
    assert v["e:konto_spenden"] == "40401"
    assert v["e:konto_dauerspenden"] == "40000"
    assert v["e:konto_beitraege"] == "40500"
    assert v["e:konto_geldtransit"] == "13720"
    assert v["e:konto_ungeklaert"] == "69990"
    assert v[f"b:{kasse.pk}"] == "16000"
    assert v[f"b:{bank.pk}"] == "18100"
    tel = Kategorie.objects.get(name="Telefon")
    assert v[f"k:{tel.pk}"] == "60500"
    assert v[f"k:{Kategorie.objects.get(name='Versicherung').pk}"] == "61000"
    assert datev_konten.anwenden("e:konto_spenden", "40401")
    assert datev_konten.anwenden(f"b:{kasse.pk}", "16000")
    assert datev_konten.anwenden(f"k:{tel.pk}", "60500")
    assert datev_konten.anwenden("a:Fahrtkosten", "61000")
    assert not datev_konten.anwenden("e:berater", "1234")  # kein Kontofeld
    assert not datev_konten.anwenden("b:999999", "16000")
    e = DatevEinstellungen.laden()
    assert e.konto_spenden == "40401" and e.art_konten == {"Fahrtkosten": "61000"}
    kasse.refresh_from_db()
    tel.refresh_from_db()
    assert kasse.datev_konto == "16000" and tel.datev_konto == "60500"
    # Belegtes wird nicht mehr vorgeschlagen
    v = {x.kennung for x in datev_konten.vorschlaege()}
    assert "e:konto_spenden" not in v and f"b:{kasse.pk}" not in v


def test_dauerspenden_eigenes_gegenkonto(bank):
    from apps.adressen.models import Adresse
    from apps.bank.models import Sammelteil
    from apps.spenden.models import Spende

    e = DatevEinstellungen.laden()
    e.konto_spenden = "40401"
    e.save()
    u = _umsatz(bank, "30.00", stand=Umsatz.Stand.SPENDE)
    spende = Spende.objects.create(adresse=Adresse.objects.create(nachname="Beispiel"),
                                   datum=dt.date(2026, 3, 4), betrag=30)  # fmt: skip
    Sammelteil.objects.create(umsatz=u, spende=spende, name="Beispiel", betrag=D("30.00"))
    (z,) = datev.fuer_umsatz(u)
    assert z.gegenkonto == "40401"  # ohne eigenes Konto wie Geldspenden
    e.konto_dauerspenden = "40000"
    e.save()
    (z,) = datev.fuer_umsatz(u)
    assert (z.gegenkonto, z.quelle) == ("40000", "e:konto_dauerspenden")


def test_formulare_mit_auswahlmenue(liste, kasse):
    assert (
        DatevEinstellungenForm(instance=DatevEinstellungen.laden())
        .fields["konto_spenden"]
        .widget.input_type
        == "select"
    )
    kasse.datev_konto = "11111"  # nicht in der Liste – bleibt wählbar
    kasse.save()
    form = DatevZuordnungForm()
    wahl = dict(form.fields[f"konto_{kasse.pk}"].widget.choices)
    assert "11111" in wahl and wahl["16000"] == "16000 Kasse"


def test_formular_ohne_liste_bleibt_eingabefeld():
    assert (
        DatevEinstellungenForm(instance=DatevEinstellungen.laden())
        .fields["konto_spenden"]
        .widget.input_type
        == "text"
    )


# --- Lernen an der Buchung ---


def test_konto_setzen_legt_kategorie_an_und_zieht_gleiche_mit(liste, bank):
    e = DatevEinstellungen.laden()
    e.konto_ungeklaert = "69990"
    e.save()
    u = _umsatz(bank, "-19.99", name="Telefonanbieter Muster")
    gleich = _umsatz(bank, "-19.99", name="Telefonanbieter Muster")
    (z,) = datev.fuer_umsatz(u)
    assert z.gegenkonto == "69990" and datev_lernen.waehlbar(z)
    g = datev_lernen.konto_setzen(u, "60500", "kasse")
    assert g.gleiche == 1 and g.kategorie.name == "Telefon und Internet"
    gleich.refresh_from_db()
    assert gleich.kategorie == g.kategorie
    assert datev.fuer_umsatz(gleich)[0].gegenkonto == "60500"
    # das nächste Mal: vorhandene Kategorie mit diesem Konto, keine neue
    dritter = _umsatz(bank, "-5.00", name="Anderer Muster")
    g = datev_lernen.konto_setzen(dritter, "60500", "kasse")
    assert not g.neu_angelegt and Kategorie.objects.filter(datev_konto="60500").count() == 1
    # Konto ohne gleichnamige Kategorie: sie entsteht
    g = datev_lernen.konto_setzen(_umsatz(bank, "-3.00", name="Dritter Muster"), "13720", "kasse")
    assert g.neu_angelegt and g.kategorie.name == "Geldtransit"


def test_konto_setzen_an_kategorie_ohne_konto(liste, bank):
    kat = Kategorie.objects.create(name="Telefon")
    u = _umsatz(bank, "-19.99", kategorie=kat)
    g = datev_lernen.konto_setzen(u, "60500", "kasse")
    kat.refresh_from_db()
    assert g.kategorie_geaendert and kat.datev_konto == "60500"


def test_konto_setzen_nicht_bei_spenden(liste, bank):
    with pytest.raises(datev_lernen.LernFehler):
        datev_lernen.konto_setzen(_umsatz(bank, "10.00", stand=Umsatz.Stand.SPENDE), "60500", "x")
    with pytest.raises(datev_lernen.LernFehler):
        datev_lernen.konto_setzen(_umsatz(bank, "-10.00"), "abc", "x")


# --- Rückmeldung vom Steuerbüro ---


def test_buchungsstapel_vom_steuerbuero(liste, bank, kasse):
    e = DatevEinstellungen.laden()
    e.berater, e.mandant = 1234567, 12345
    e.konto_spenden, e.konto_ungeklaert = "40401", "69990"
    e.save()
    bank.datev_konto = "18100"
    bank.save()
    kat = Kategorie.objects.create(name="Büro Muster", datev_konto="61000")
    a = _umsatz(bank, "-10.00", kategorie=kat)
    b = _umsatz(bank, "-12.00", kategorie=kat)
    offen = _umsatz(bank, "-7.00", name="Händler Muster")
    spende = _umsatz(bank, "50.00", stand=Umsatz.Stand.SPENDE)
    inhalt = datev.datei(datev.zusammenstellen(dt.date(2026, 3, 1), dt.date(2026, 3, 31)), "x")
    # das Steuerbüro bucht die Kategorie und den offenen Umsatz um, die Spende bleibt
    text = inhalt.decode("cp1252")
    text = text.replace(f'"U{a.pk}"', f'"U{a.pk}"').replace(";18100;61000;", ";18100;60500;")
    text = text.replace(";18100;69990;", ";18100;60500;")
    text += '-1,00;H;"EUR";;;;18100;60500;;0101;"X9";;;"fremd"\r\n'
    gebucht = datev_lernen.lesen("stapel.csv", text.encode("cp1252"))
    assert {g.beleg for g in gebucht} >= {f"U{a.pk}", f"U{b.pk}", f"U{spende.pk}"}
    erg = datev_lernen.auswerten(gebucht)
    assert erg.gefunden == 4 and erg.gleich == 1 and erg.unbekannt == 1
    v = {x.kennung: x.konto for x in erg.vorschlaege}
    assert v == {f"k:{kat.pk}": "60500", f"u:{offen.pk}": "60500"}
    assert datev_lernen.anwenden(f"k:{kat.pk}", "60500", "x")
    assert datev_lernen.anwenden(f"u:{offen.pk}", "60500", "x")
    kat.refresh_from_db()
    offen.refresh_from_db()
    assert kat.datev_konto == "60500" and offen.kategorie.datev_konto == "60500"


def test_stapel_ohne_passende_spalten():
    with pytest.raises(datev_lernen.LernFehler):
        datev_lernen.lesen("x.csv", b"Name;Ort\nErika;Musterstadt\n")


# --- Seiten ---


def test_seite_einlesen_vorschlagen_entfernen(admin_client, kasse):
    seite = reverse("bank:datev_konten")
    assert "Noch keine Konten" in admin_client.get(seite).content.decode()
    datei = SimpleUploadedFile("konten.csv", KONTEN.encode("utf-8"))
    admin_client.post(seite, {"teil": "hochladen", "datei": datei})
    assert DatevKonto.objects.count() == 9
    admin_client.post(seite, {"teil": "neu", "nummer": "7000 1", "bezeichnung": "Muster"})
    assert DatevKonto.objects.filter(nummer="70001").exists()
    html = admin_client.get(seite).content.decode()
    assert "Zuordnung vorschlagen" in html and "Geldspenden" in html
    vorschlaege = datev_konten.vorschlaege()
    i = next(n for n, v in enumerate(vorschlaege) if v.kennung == f"b:{kasse.pk}")
    admin_client.post(
        seite,
        {
            "teil": "anwenden",
            "wahl": [str(i)],
            f"kennung_{i}": f"b:{kasse.pk}",
            f"konto_{i}": "16000",
        },
    )
    kasse.refresh_from_db()
    assert kasse.datev_konto == "16000"
    weg = DatevKonto.objects.get(nummer="70001")
    admin_client.post(seite, {"teil": "entfernen", "konto": [str(weg.pk)]})
    assert not DatevKonto.objects.filter(nummer="70001").exists()
    assert PapierkorbEintrag.objects.filter(art="DATEV-Konten").exists()


def test_seite_buchungsstapel(admin_client, liste, bank):
    seite = reverse("bank:datev_konten")
    datei = SimpleUploadedFile("stapel.csv", b"Name;Ort\n")
    antwort = admin_client.post(seite, {"teil": "stapel", "datei": datei}, follow=True)
    assert "kein DATEV-Buchungsstapel" in antwort.content.decode()
    e = DatevEinstellungen.laden()
    e.konto_ungeklaert = "69990"
    e.save()
    bank.datev_konto = "18100"
    bank.save()
    u = _umsatz(bank, "-7.00", name="Händler Muster")
    zeile = f'7,00;H;"EUR";;;;18100;60500;;0403;"U{u.pk}";;;"Händler"\r\n'
    kopf = (
        "Umsatz (ohne Soll/Haben-Kz);Soll/Haben-Kennzeichen;WKZ Umsatz;Kurs;Basis-Umsatz;"
        "WKZ Basis-Umsatz;Konto;Gegenkonto (ohne BU-Schlüssel);BU-Schlüssel;Belegdatum;"
        "Belegfeld 1;Belegfeld 2;Skonto;Buchungstext\r\n"
    )
    datei = SimpleUploadedFile("stapel.csv", (kopf + zeile).encode("cp1252"))
    html = admin_client.post(seite, {"teil": "stapel", "datei": datei}, follow=True)
    assert "1 Buchungen wiedergefunden" in html.content.decode()
    admin_client.post(
        seite,
        {"teil": "stapel_anwenden", "wahl": ["0"], "kennung_0": f"u:{u.pk}", "konto_0": "60500"},
    )
    u.refresh_from_db()
    assert u.kategorie.datev_konto == "60500"
    assert "bank_datev_stapel" not in admin_client.session


def test_buchungsseite_konto_waehlen(admin_client, liste, bank):
    u = _umsatz(bank, "-7.00", name="Händler Muster")
    seite = reverse("bank:umsatz_aendern", args=[u.pk])
    html = admin_client.get(seite).content.decode()
    assert 'id="datev-konto-setzen"' in html and "60500 Telefon und Internet" in html
    antwort = admin_client.post(reverse("bank:datev_konto_setzen", args=[u.pk]),
                                {"konto": "60500", "zurueck": seite})  # fmt: skip
    assert antwort.url.startswith(seite) and antwort.url.endswith("#datev")
    u.refresh_from_db()
    assert u.kategorie.datev_konto == "60500"
    # fremde Adresse als Rücksprung wird nicht befolgt
    antwort = admin_client.post(
        reverse("bank:datev_konto_setzen", args=[u.pk]),
        {"konto": "60500", "zurueck": "https://example.org/"},
    )
    assert antwort.url == "/#datev"
    # Spende: keine Wahl
    s = _umsatz(bank, "9.00", stand=Umsatz.Stand.SPENDE)
    html = admin_client.get(reverse("bank:umsatz_aendern", args=[s.pk])).content.decode()
    assert 'id="datev-konto-setzen"' not in html


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, liste, bank):
    u = _umsatz(bank, "-7.00")
    anmelden(client, benutzer_mit_rolle("kasse", rollen.BUERO))
    recht_geben(rollen.BUERO, "bank.umsaetze")
    assert client.get(reverse("bank:datev_konten")).status_code == 403
    assert (
        client.post(reverse("bank:datev_konto_setzen", args=[u.pk]), {"konto": "60500"}).status_code
        == 403
    )
    html = client.get(reverse("bank:umsatz_aendern", args=[u.pk])).content.decode()
    assert 'id="datev-konto-setzen"' not in html
    recht_geben(rollen.BUERO, "bank.datev")
    assert client.get(reverse("bank:datev_konten")).status_code == 200
    assert (
        client.post(
            reverse("bank:datev_konto_setzen", args=[u.pk]), {"konto": "60500", "zurueck": "/"}
        ).status_code
        == 302
    )
