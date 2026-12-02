"""Neuer Spender aus einem Kontoumsatz: Anrede und E-Mail-Adresse stehen im Formular, die
E-Mail-Adresse ist aus dem Umsatz vorbelegt (PayPal liefert sie mit, sonst aus dem
Verwendungszweck)."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import ablauf
from apps.bank import spenden as bankspenden
from apps.bank.models import Bankkonto, Bankzugang, Umsatz
from apps.core.models import TafelEinstellungen
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def paypal(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, art="paypal", name="PayPal",
                                       anmeldename="erfundene-id", stand="fertig")  # fmt: skip
    return Bankkonto.objects.create(zugang=zugang, aq_id="1", nummer="PayPal",
                                    bezeichnung="PayPal")  # fmt: skip


def _zeile(email="erika.neu@example.org", zweck="Spende · PayPal ERFUNDEN0007"):
    zeile = {"datum": "20.11.2026", "betrag": "25.00", "name": "Erika Neu", "iban": "",
             "zweck": zweck}  # fmt: skip
    return zeile | ({"email": email} if email is not None else {})


@pytest.mark.parametrize(("text", "email"), [
    ("Spende von Erika.Neu@Example.org, danke", "erika.neu@example.org"),
    ("bitte an max+spende@mail.example.org.", "max+spende@mail.example.org"),
    ("Spende November", ""), ("erika@", ""), ("@example.org", ""), ("", ""), (None, ""),
])  # fmt: skip
def test_email_im_text(text, email):
    assert bankspenden.email_im_text(text) == email


def test_einlesen_merkt_die_email_und_traegt_sie_nach(paypal):
    # früher abgeholt, als es die Angabe noch nicht gab
    assert ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": [_zeile(email=None)]}}) == (1, 0)
    umsatz = Umsatz.objects.get()
    assert umsatz.email == ""
    # derselbe Umsatz kommt beim nächsten Abruf mit E-Mail: kein zweiter Umsatz, nur nachgetragen
    assert ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": [_zeile()]}}) == (0, 1)
    umsatz.refresh_from_db()
    assert Umsatz.objects.count() == 1 and umsatz.email == "erika.neu@example.org"
    # was nicht wie eine E-Mail-Adresse aussieht, wird nicht gespeichert; Vorhandenes bleibt
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": [_zeile(email="kaputt <x>")]}})
    umsatz.refresh_from_db()
    assert umsatz.email == "erika.neu@example.org"
    neu = _zeile(email="Unsinn", zweck="Spende · PayPal ERFUNDEN0008")
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": [neu]}})
    assert Umsatz.objects.get(zweck__endswith="0008").email == ""


def test_vorschlag_erst_der_dienst_dann_der_zweck():
    u = Umsatz(email="", zweck="Spende, Bescheinigung an max@example.org")
    assert bankspenden.email_vorschlag(u) == "max@example.org"
    u.email = "erika@example.org"
    assert bankspenden.email_vorschlag(u) == "erika@example.org"
    assert bankspenden.email_vorschlag(Umsatz(zweck="Spende November")) == ""


def test_formular_mit_anrede_und_vorbelegter_email(admin_client, paypal):
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": [_zeile()]}})
    umsatz = Umsatz.objects.get()
    seite = reverse("bank:spende", args=[umsatz.pk])
    html = admin_client.get(seite).content.decode()
    # niemand im Adressbuch: „Neuen Spender anlegen“ ist gleich aufgeklappt
    assert "<details open>" in html.replace("  ", " ")
    for feld in ("art", "anrede", "organisation", "vorname", "nachname", "strasse", "plz", "ort",
                 "email"):  # fmt: skip
        assert f'name="{feld}"' in html, feld
    assert 'value="erika.neu@example.org"' in html and 'value="Erika"' in html
    antwort = admin_client.post(seite, {
        "aktion": "neu", "art": "person", "anrede": "Frau", "vorname": "Erika",
        "nachname": "Neu", "strasse": "Musterweg 3", "plz": "12345", "ort": "Musterstadt",
        "email": "erika.neu@example.org",
    })  # fmt: skip
    assert antwort.status_code == 302
    adresse = Adresse.objects.get(nachname="Neu")
    assert (adresse.anrede, adresse.email) == ("Frau", "erika.neu@example.org")
    assert Spende.objects.get(adresse=adresse).betrag == D("25.00")


def test_email_aus_dem_zweck_und_falsche_eingabe(admin_client):
    umsatz = Umsatz.objects.create(schluessel="z1", datum=TAG, betrag=D("30.00"),
                                   name="MUSTER, MAX", konto_name="Girokonto",
                                   zweck="Spende, bitte an Max.Muster@example.org")  # fmt: skip
    seite = reverse("bank:spende", args=[umsatz.pk])
    assert 'value="max.muster@example.org"' in admin_client.get(seite).content.decode()
    html = admin_client.post(seite, {"aktion": "neu", "art": "person", "nachname": "Muster",
                                     "email": "keine-adresse"}).content.decode()  # fmt: skip
    assert "gültige E-Mail-Adresse" in html and not Adresse.objects.filter(nachname="Muster")
    assert "<details open>" in html.replace("  ", " ")


def test_mit_vorschlag_bleibt_neu_anlegen_zugeklappt(admin_client):
    Adresse.objects.create(art="person", vorname="Erika", nachname="Neu")
    umsatz = Umsatz.objects.create(schluessel="v1", datum=TAG, betrag=D("30.00"),
                                   name="Erika Neu", zweck="Spende",
                                   konto_name="Girokonto")  # fmt: skip
    html = admin_client.get(reverse("bank:spende", args=[umsatz.pk])).content.decode()
    assert 'id="bank-vorschlaege"' in html and "<details open>" not in html.replace("  ", " ")
