"""Einen Kontoumsatz auf mehrere Kategorien aufteilen (ADR 0247). Alle Daten erfunden."""

import csv
import datetime as dt
import io
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import aufteilen, datev, kategorien, umbuchungen
from apps.bank.dienst import BankFehler
from apps.bank.models import (
    Bankkonto,
    DatevEinstellungen,
    Kategorie,
    Kategorieteil,
    Umsatz,
)
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 3, 12)
_n = iter(range(1, 10_000))


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def buero(benutzer_mit_rolle, recht_geben, anmelden, client):
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    return client


@pytest.fixture
def kat():
    essen = Kategorie.objects.create(name="Lebensmittel (Test)", datev_konto="4900")
    putzen = Kategorie.objects.create(name="Reinigung (Test)", datev_konto="4250")
    unter = Kategorie.objects.create(name="Seife (Test)", ober=putzen)
    return essen, putzen, unter


@pytest.fixture
def konto():
    return Bankkonto.objects.create(bezeichnung="Barkasse", datev_konto="1000")


def _umsatz(konto, betrag="-393.60", **mehr):
    mehr.setdefault("stand", Umsatz.Stand.UEBERGANGEN)
    return Umsatz.objects.create(konto=konto, konto_name="Barkasse", schluessel=f"s{next(_n)}",
                                 datum=TAG, betrag=D(betrag), name="Musterladen GmbH",
                                 zweck="Rechnung 4711", **mehr)  # fmt: skip


def test_aufteilen_und_aufheben(konto, kat):
    essen, putzen, _ = kat
    u = _umsatz(konto, kategorie=essen)
    aufteilen.aufteilen(u, [(essen.pk, D("100")), (putzen.pk, D("293.60"))], "Karla")
    u.refresh_from_db()
    # die Kategorie des größten Teils; die Teile mit dem Vorzeichen des Umsatzes
    assert u.kategorie == putzen and not u.kategorie_gelernt
    assert [(t.kategorie, t.betrag) for t in aufteilen.teile(u)] == [
        (essen, D("-100")), (putzen, D("-293.60"))]  # fmt: skip
    assert aufteilen.text(u) == "Lebensmittel (Test) 100,00; Reinigung (Test) 293,60"
    # noch einmal: ersetzt die alte Aufteilung
    aufteilen.aufteilen(u, [(essen.pk, D("300")), (putzen.pk, D("93.60"))], "Karla")
    u.refresh_from_db()
    assert u.kategorie == essen and Kategorieteil.objects.count() == 2
    aufteilen.aufheben(u)
    u.refresh_from_db()
    assert u.kategorie == essen and not Kategorieteil.objects.exists()


@pytest.mark.parametrize(("zeilen", "meldung"), [
    ([("e", "100"), ("p", "200")], "ergeben 300,00 €"),  # Summe stimmt nicht
    ([("e", "300"), ("e", "93.60")], "zwei verschiedene"),  # nur eine Kategorie
    ([("e", "393.60"), (0, "0")], "Kategorie wählen"),  # Betrag ohne Kategorie
    ([("e", "400"), ("p", "-6.40")], "größer als 0"),
])  # fmt: skip
def test_was_nicht_geht(konto, kat, zeilen, meldung):
    essen, putzen, _ = kat
    pk = {"e": essen.pk, "p": putzen.pk, 0: 0}
    u = _umsatz(konto)
    with pytest.raises(BankFehler, match=meldung):
        aufteilen.aufteilen(u, [(pk[k], D(b)) for k, b in zeilen], "Karla")
    assert not Kategorieteil.objects.exists()


def test_nicht_bei_spende_und_umbuchung(konto, kat):
    essen, putzen, _ = kat
    spende = _umsatz(konto, "50.00", stand=Umsatz.Stand.SPENDE)
    umbuchung = _umsatz(konto, "-50.00", umbuchung=True)
    for u in (spende, umbuchung):
        assert not aufteilen.aufteilbar(u)
        with pytest.raises(BankFehler, match="nicht nach Kategorien"):
            aufteilen.aufteilen(u, [(essen.pk, D("25")), (putzen.pk, D("25"))], "Karla")


def test_eine_kategorie_oder_umbuchung_hebt_die_aufteilung_auf(konto, kat):
    essen, putzen, _ = kat
    u = _umsatz(konto)
    aufteilen.aufteilen(u, [(essen.pk, D("100")), (putzen.pk, D("293.60"))], "Karla")
    kategorien.setzen(u, essen, "Karla")
    assert not u.kategorieteile.exists() and u.kategorie == essen
    aufteilen.aufteilen(u, [(essen.pk, D("100")), (putzen.pk, D("293.60"))], "Karla")
    umbuchungen.setzen(u, "Karla")
    assert not u.kategorieteile.exists()


def test_summen_filter_und_export(buero, konto, kat):
    essen, putzen, unter = kat
    geteilt = _umsatz(konto)
    aufteilen.aufteilen(geteilt, [(essen.pk, D("300")), (unter.pk, D("93.60"))], "Karla")
    _umsatz(konto, "-20.00", kategorie=essen)
    summen = {z["name"]: z["summe"] for z in kategorien.summen(Umsatz.objects.all())}
    assert summen == {"Lebensmittel (Test)": D("-320.00"),
                      "Reinigung (Test) › Seife (Test)": D("-93.60")}  # fmt: skip
    # Filter nach der übergeordneten Kategorie findet den Teil in der Unterkategorie
    antwort = buero.get(reverse("bank:umsaetze"), {"kategorie": putzen.pk, "stand": "alle"})
    assert [u.pk for u in antwort.context["seite"]] == [geteilt.pk]
    html = antwort.content.decode()
    assert "aufgeteilt" in html and "Seife (Test)" in html
    # schon aufgeteilt: kein Knopf „aufteilen“ mehr – ändern geht über „ändern“
    assert "aufteilen=1" not in html
    antwort = buero.get(reverse("bank:umsaetze"), {"kategorie": essen.pk, "stand": "alle"})
    assert len(antwort.context["seite"]) == 2
    # Export: alle Teile in der Spalte Kategorie
    antwort = buero.get(reverse("bank:umsaetze"), {"stand": "alle", "export": "csv"})
    zeilen = list(csv.reader(io.StringIO(antwort.content.decode("utf-8-sig")), delimiter=";"))
    spalte = zeilen[0].index("Kategorie")
    assert "Lebensmittel (Test) 300,00; Reinigung (Test) › Seife (Test) 93,60" in [
        z[spalte] for z in zeilen[1:]]  # fmt: skip


def test_datev_eine_buchung_je_teil(konto, kat):
    essen, putzen, unter = kat
    e = DatevEinstellungen.laden()
    e.berater, e.mandant = 1234567, 12345
    e.save()
    u = _umsatz(konto)
    aufteilen.aufteilen(u, [(essen.pk, D("300")), (unter.pk, D("93.60"))], "Karla")
    zeilen = datev.zusammenstellen(TAG, TAG).zeilen
    assert [(z.betrag, z.gegenkonto, z.beleg) for z in zeilen] == [
        (D("-300.00"), "4900", f"U{u.pk}-1"), (D("-93.60"), "4250", f"U{u.pk}-2")]  # fmt: skip
    assert "Aufgeteilt" in zeilen[1].grund and "Seife" in zeilen[1].grund


def test_maske(buero, konto, kat):
    essen, putzen, _ = kat
    u = _umsatz(konto, kategorie=essen)
    adresse = reverse("bank:kategorien_aufteilen", args=[u.pk])
    liste = reverse("bank:umsaetze") + "?stand=alle"
    antwort = buero.get(adresse, {"zurueck": liste})
    html = antwort.content.decode()
    # die bisherige Kategorie mit dem ganzen Betrag, der Rechner rechnet mit
    assert antwort.context["a"]["zeilen"][0] == (essen.pk, D("393.60"), None)
    assert "data-aufteilen" in html and "data-auto" in html and "aufteilen_rechner.js" in html
    # Summe stimmt nicht: Meldung, die Eingaben bleiben
    antwort = buero.post(adresse, {"zurueck": liste, "kategorie_0": essen.pk, "betrag_0": "300",
                                   "kategorie_1": putzen.pk, "betrag_1": "90"})  # fmt: skip
    assert antwort.status_code == 200 and "ergeben 390,00 €" in antwort.content.decode()
    antwort = buero.post(adresse, {"zurueck": liste, "kategorie_0": essen.pk, "betrag_0": "300",
                                   "kategorie_1": putzen.pk, "betrag_1": "93,60"})  # fmt: skip
    assert antwort.status_code == 302 and antwort.url == liste
    assert u.kategorieteile.count() == 2
    # gespeichert: die Teile stehen da, nichts rechnet vor
    antwort = buero.get(adresse)
    assert not antwort.context["a"]["auto"]
    assert antwort.context["a"]["zeilen"][:2] == [
        (essen.pk, D("300"), None), (putzen.pk, D("93.60"), None)]  # fmt: skip
    # die Seite „ändern“ enthält das Formular mit den gespeicherten Teilen
    aendern = reverse("bank:umsatz_aendern", args=[u.pk])
    antwort = buero.get(aendern, {"zurueck": liste})
    html = antwort.content.decode()
    assert "Aufgeteilt auf 2 Kategorien" in html and "data-aufteilen" in html
    assert antwort.context["a"]["zeilen"][:2] == [
        (essen.pk, D("300"), None), (putzen.pk, D("93.60"), None)]  # fmt: skip
    assert "aufteilen_rechner.js" in html
    # Speichern von dort führt dorthin zurück
    zurueck = antwort.context["a"]["zurueck"]
    assert zurueck.startswith(aendern + "?")
    antwort = buero.post(adresse, {"zurueck": zurueck, "kategorie_0": essen.pk, "betrag_0": "200",
                                   "kategorie_1": putzen.pk, "betrag_1": "193,60"})  # fmt: skip
    assert antwort.status_code == 302 and antwort.url == zurueck
    # Rücksprung nur in die Liste, nie anderswohin
    antwort = buero.post(adresse, {"zurueck": "https://example.org/", "aufheben": "1"})
    assert antwort.url == reverse("bank:umsaetze") and not u.kategorieteile.exists()


def test_barkasse_betrag_aendern_hebt_auf(konto, kat):
    from apps.bank import kasse

    essen, putzen, _ = kat
    u = _umsatz(konto, von_hand=True)
    aufteilen.aufteilen(u, [(essen.pk, D("100")), (putzen.pk, D("293.60"))], "Karla")
    u.refresh_from_db()
    kasse.aendern(u, TAG, u.betrag, "Neuer Name", u.zweck, "Karla", kategorie=u.kategorie)
    assert u.kategorieteile.count() == 2  # nur der Name: bleibt aufgeteilt
    kasse.aendern(u, TAG, D("-400"), "Neuer Name", u.zweck, "Karla", kategorie=u.kategorie)
    assert not u.kategorieteile.exists()


def test_barkasse_aendern_enthaelt_das_formular(admin, anmelden, kat):
    from django.test import Client

    essen, putzen, _ = kat
    konto = Bankkonto.objects.create(bezeichnung="Kasse (Test)", datev_konto="1000")
    u = _umsatz(konto, von_hand=True, kategorie=essen)
    chefin = anmelden(Client(), admin)
    seite = reverse("bank:kasse_buchung_aendern", args=[u.pk])
    antwort = chefin.get(seite)
    html = antwort.content.decode()
    assert "Auf mehrere Kategorien oder Spender aufteilen" in html
    assert "aufteilen_rechner.js" in html
    assert antwort.context["a"]["auto"] and antwort.context["a"]["zurueck"] == seite
    antwort = chefin.post(reverse("bank:kategorien_aufteilen", args=[u.pk]), {
        "zurueck": seite, "kategorie_0": essen.pk, "betrag_0": "300",
        "kategorie_1": putzen.pk, "betrag_1": "93,60"})  # fmt: skip
    assert antwort.url == seite and u.kategorieteile.count() == 2
    assert "Aufgeteilt auf 2 Kategorien" in chefin.get(seite).content.decode()


def test_knopf_aufteilen_in_der_liste(buero, konto, kat):
    """Der Knopf steht nur bei Umsätzen, die sich aufteilen lassen, und klappt die Stelle auf."""
    essen, _putzen, _unter = kat
    offen = _umsatz(konto, kategorie=essen)
    umbuchung = _umsatz(konto, "-50.00", umbuchung=True)
    html = buero.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    ziel = reverse("bank:umsatz_aendern", args=[offen.pk])
    assert f'href="{ziel}?zurueck=' in html and "aufteilen=1#aufteilen" in html
    assert html.count("aufteilen=1#aufteilen") == 1
    assert reverse("bank:umsatz_aendern", args=[umbuchung.pk]) + "?zurueck=" in html  # „ändern“
    # über den Knopf ist die Stelle aufgeklappt, über „ändern“ nicht
    assert 'id="aufteilen" open' in buero.get(ziel, {"aufteilen": "1"}).content.decode()
    assert 'id="aufteilen">' in buero.get(ziel).content.decode()
