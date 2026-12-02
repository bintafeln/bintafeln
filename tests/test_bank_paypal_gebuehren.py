"""PayPal-Gebühren (ADR 0209): hängen an ihrer Zahlung, sind von selbst eingeordnet und stehen in
der Liste nicht als eigene Zeile. Dazu Unterkategorien."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import ablauf, gebuehren, kategorien, konten
from apps.bank.forms import KategorieForm
from apps.bank.models import Bankkonto, Bankzugang, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def paypal(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, art="paypal", name="PayPal",
                                       anmeldename="erfundene-id", stand="fertig")  # fmt: skip
    return Bankkonto.objects.create(zugang=zugang, aq_id="1", nummer="PayPal",
                                    bezeichnung="PayPal")  # fmt: skip


def _ergebnis(*zeilen):
    return {"umsaetze": {"1": [
        {"datum": "20.11.2026", "betrag": betrag, "name": name, "iban": "", "zweck": zweck}
        for betrag, name, zweck in zeilen]}}  # fmt: skip


SPENDE = ("500.00", "Erika Beispiel", "Spende · PayPal ERFUNDEN0001")
GEBUEHR = ("-7.84", "PayPal", "Gebühr zu PayPal ERFUNDEN0001")


def test_kategorie_ist_unterkategorie_von_bankgebuehren():
    kat = gebuehren.kategorie()
    assert kat.name == "PayPal-Gebühren" and kat.ober.name == "Bankgebühren"
    assert str(kat) == "Bankgebühren › PayPal-Gebühren"
    kat.name = "Gebühren PayPal"  # umbenannt wird sie weiter gefunden
    kat.save()
    assert gebuehren.kategorie() == kat


def test_gebuehr_haengt_nach_dem_abruf_an_der_zahlung(paypal):
    ablauf.einlesen(paypal.zugang, _ergebnis(SPENDE, GEBUEHR))
    spende, gebuehr = Umsatz.objects.order_by("-betrag")
    assert gebuehr.gebuehr_zu == spende and gebuehr.kategorie == gebuehren.kategorie()
    assert spende.betrag == D("500.00") and spende.stand == Umsatz.Stand.OFFEN  # voller Betrag
    assert gebuehr.stand == Umsatz.Stand.UEBERGANGEN
    assert gebuehren.zuordnen() == 0  # nichts doppelt


def test_gebuehr_ohne_zahlung_und_von_hand_eingeordnet(paypal):
    eigene = Kategorie.objects.create(name="Kosten Spendenportal")
    allein = Umsatz.objects.create(schluessel="a", konto=paypal, datum=TAG, betrag=D("-1"),
                                   name="PayPal", zweck="Gebühr zu PayPal FEHLT")  # fmt: skip
    Umsatz.objects.create(schluessel="b", konto=paypal, datum=TAG, betrag=D("20"),
                          zweck="Spende · PayPal X2")  # fmt: skip
    hand = Umsatz.objects.create(schluessel="c", konto=paypal, datum=TAG, betrag=D("-0.5"),
                                 zweck="Gebühr zu PayPal X2", kategorie=eigene)  # fmt: skip
    assert gebuehren.zuordnen(paypal) == 1
    allein.refresh_from_db()
    hand.refresh_from_db()
    assert allein.gebuehr_zu is None and allein.kategorie is None
    assert hand.gebuehr_zu is not None and hand.kategorie == eigene
    gebuehren.kategorie().delete()  # ohne die Kategorie wird trotzdem angehängt
    hand.gebuehr_zu = None
    hand.kategorie = None
    hand.save()
    assert gebuehren.zuordnen() == 1


def test_nur_bei_paypal(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678")
    giro = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Giro")
    Umsatz.objects.create(schluessel="a", konto=giro, datum=TAG, betrag=D("9"),
                          zweck="Erstattung PayPal X9")  # fmt: skip
    Umsatz.objects.create(schluessel="b", konto=giro, datum=TAG, betrag=D("-1"),
                          zweck="Gebühr zu PayPal X9")  # fmt: skip
    assert gebuehren.zuordnen() == 0


def test_liste_zeigt_die_gebuehr_bei_der_zahlung(admin_client, paypal):
    paypal.stand_von_hand, paypal.stand_von_hand_am = D("0"), TAG - dt.timedelta(days=1)
    paypal.save()
    ablauf.einlesen(paypal.zugang, _ergebnis(SPENDE, GEBUEHR))
    liste = reverse("bank:umsaetze")
    html = admin_client.get(liste, {"stand": "alle"}).content.decode()
    assert "1 Umsätze" in html and "PayPal-Gebühr -7,84" in html
    assert "Gebühr zu PayPal ERFUNDEN0001" not in html  # keine eigene Zeile
    assert "492,16" in html  # Summe und Kontostand rechnen die Gebühr mit
    assert konten.stand_am(paypal, TAG) == D("492.16")
    zeilen = {z["name"]: z["summe"] for z in kategorien.summen(Umsatz.objects.all())}
    assert zeilen["Bankgebühren › PayPal-Gebühren"] == D("-7.84")
    # wer gezielt sucht, sieht die Gebühr als Zeile: Ausgänge, Kategorie (auch die obere), Suche
    ober = Kategorie.objects.get(name="Bankgebühren")
    for filter_ in ({"richtung": "aus"}, {"kategorie": gebuehren.kategorie().pk},
                    {"kategorie": ober.pk}, {"q": "Gebühr"}):  # fmt: skip
        html = admin_client.get(liste, {"stand": "alle"} | filter_).content.decode()
        assert "Gebühr zu PayPal ERFUNDEN0001" in html, filter_
        assert "gehört zur Zahlung vom 20.11.2026" in html
    csv = admin_client.get(liste, {"stand": "alle", "export": "csv"}).content.decode()
    assert "Gebühr zu PayPal ERFUNDEN0001" in csv and "Bankgebühren › PayPal-Gebühren" in csv


def test_unterkategorie_anlegen_und_nur_eine_ebene(admin_client):
    ober = Kategorie.objects.get(name="Bankgebühren")
    admin_client.post(reverse("bank:kategorien"), {"name": "Kontoführung", "ober": ober.pk,
                                                   "reihenfolge": 5, "aktiv": "on"})  # fmt: skip
    neu = Kategorie.objects.get(name="Kontoführung")
    assert neu.ober == ober
    html = admin_client.get(reverse("bank:kategorien")).content.decode()
    assert "Bankgebühren › Kontoführung" in html
    # zur Wahl stehen nur Kategorien ohne eigene Oberkategorie, nie die Kategorie selbst
    wahl = KategorieForm(instance=ober).fields["ober"].queryset
    assert neu not in wahl and ober not in wahl
    miete = Kategorie.objects.get(name="Miete")
    form = KategorieForm({"name": "Bankgebühren", "reihenfolge": 1, "aktiv": "on",
                          "ober": miete.pk}, instance=ober)  # fmt: skip
    assert not form.is_valid() and "Unterkategorien" in str(form.errors)
