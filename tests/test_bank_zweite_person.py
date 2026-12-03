"""Kleinigkeiten bei den Kontoumsätzen: Ein neuer Spender aus einem Umsatz kann eine zweite Person
haben (Ehepaar mit gemeinsamem Konto), „Letzte Abrufe“ ist zugeklappt, und die Seite des
Bankzugangs hat oben nur noch den Weg zurück zu den Kontoumsätzen."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank.models import Abruf, Bankzugang, Umsatz
from apps.core.models import TafelEinstellungen
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def test_neuer_spender_mit_zweiter_person(admin_client):
    umsatz = Umsatz.objects.create(schluessel="e1", datum=TAG, betrag=D("40.00"),
                                   name="Erika und Max Beispiel", konto_name="Girokonto",
                                   zweck="Spende")  # fmt: skip
    seite = reverse("bank:spende", args=[umsatz.pk])
    html = admin_client.get(seite).content.decode()
    for feld in ("anrede2", "vorname2", "nachname2"):
        assert f'name="{feld}"' in html, feld
    # die zweite Person steht direkt hinter der ersten, vor der Anschrift
    assert (
        html.index('name="nachname"') < html.index('name="vorname2"') < html.index('name="strasse"')
    )
    antwort = admin_client.post(seite, {
        "aktion": "neu", "art": "person", "anrede": "Frau", "vorname": "Erika",
        "nachname": "Beispiel", "anrede2": "Herr", "vorname2": "Max", "nachname2": "",
        "plz": "12345", "ort": "Musterstadt",
    })  # fmt: skip
    assert antwort.status_code == 302
    adresse = Adresse.objects.get(nachname="Beispiel")
    assert (adresse.anrede2, adresse.vorname2, adresse.nachname2) == ("Herr", "Max", "")
    assert adresse.hat_zweite and Spende.objects.get(adresse=adresse).betrag == D("40.00")


def test_zweite_person_bleibt_freiwillig(admin_client):
    umsatz = Umsatz.objects.create(schluessel="e2", datum=TAG, betrag=D("10.00"),
                                   name="Erika Beispiel", konto_name="Girokonto")  # fmt: skip
    seite = reverse("bank:spende", args=[umsatz.pk])
    antwort = admin_client.post(seite, {"aktion": "neu", "art": "person", "nachname": "Beispiel"})
    assert antwort.status_code == 302 and not Adresse.objects.get().hat_zweite


def test_letzte_abrufe_zugeklappt(admin_client, admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", stand="fertig")
    Abruf.objects.create(zugang=zugang, zugang_name="Musterbank", wer="chefin", ab=TAG,
                         stand="eingelesen")  # fmt: skip
    html = admin_client.get(reverse("bank:umsaetze")).content.decode()
    assert '<details class="klappe" id="bank-abrufe-klappe">' in html
    assert "<summary>Letzte Abrufe</summary>" in html and "<h2>Letzte Abrufe</h2>" not in html


def test_bankzugang_ohne_link_mein_konto(admin_client):
    html = admin_client.get(reverse("bank:zugang_neu")).content.decode()
    assert "← Kontoumsätze</a>" in html
    assert ">Mein Konto</a>" not in html.split("<h1>")[0].split('class="karte"')[-1]
