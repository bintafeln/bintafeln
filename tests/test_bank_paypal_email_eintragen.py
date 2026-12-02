"""Die E-Mail-Adresse, die PayPal zu einer Zahlung mitliefert, wird beim Übernehmen als Spende
von selbst beim Spender eingetragen – wenn dort noch keine steht."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import auswahl
from apps.bank import spenden as bankspenden
from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def _umsatz(schluessel="p1", email="erika@example.org", zweck="Spende · PayPal ERFUNDEN0011"):
    return Umsatz.objects.create(schluessel=schluessel, datum=TAG, betrag=D("20.00"),
                                 name="Erika Beispiel", zweck=zweck, email=email,
                                 konto_name="PayPal")  # fmt: skip


@pytest.fixture
def erika():
    return Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")


def test_uebernehmen_traegt_die_email_ein(erika):
    bankspenden.uebernehmen(_umsatz(), erika, "Karla Kasse")
    erika.refresh_from_db()
    assert erika.email == "erika@example.org" and erika.geaendert_von == "Karla Kasse"
    assert erika.einwilligung_email is None  # eintragen ist keine Einwilligung


def test_vorhandene_email_bleibt(erika):
    erika.email = "alt@example.org"
    erika.save()
    bankspenden.uebernehmen(_umsatz(), erika, "Karla Kasse")
    erika.refresh_from_db()
    assert erika.email == "alt@example.org"


def test_nur_die_angabe_des_zahlungsdienstes_nie_der_zweck(erika):
    """Eine Adresse im Verwendungszweck schreibt irgendwer hinein – sie bleibt ein Vorschlag."""
    umsatz = _umsatz(email="", zweck="Spende, Bescheinigung an fremd@example.org")
    bankspenden.uebernehmen(umsatz, erika, "Karla Kasse")
    erika.refresh_from_db()
    assert erika.email == ""
    assert not bankspenden.email_eintragen(Umsatz(email="kein Mail <x>"), erika, "x")


def test_zuordnen_zu_vorhandener_spende_traegt_auch_ein(erika):
    spende = Spende.objects.create(art=Spende.Art.GELD, adresse=erika, datum=TAG,
                                   betrag=D("20.00"))  # fmt: skip
    bankspenden.zuordnen(_umsatz(), spende, "Karla Kasse")
    erika.refresh_from_db()
    assert erika.email == "erika@example.org"


def test_seite_meldet_die_eingetragene_adresse(admin_client, erika):
    umsatz = _umsatz()
    antwort = admin_client.post(reverse("bank:spende", args=[umsatz.pk]),
                                {"adresse": erika.pk}, follow=True)  # fmt: skip
    html = antwort.content.decode()
    assert "Als Spende von" in html
    assert "Die E-Mail-Adresse erika@example.org steht jetzt im Adressbuch." in html
    erika.refresh_from_db()
    assert erika.email == "erika@example.org"


def test_neu_angelegt_gilt_das_formular(admin_client):
    """Wer beim Anlegen das vorbelegte Feld E-Mail leert, will keine – dann wird auch keine
    eingetragen."""
    umsatz = _umsatz()
    admin_client.post(reverse("bank:spende", args=[umsatz.pk]), {
        "aktion": "neu", "art": "person", "vorname": "Erika", "nachname": "Beispiel",
        "email": "",
    })  # fmt: skip
    adresse = Adresse.objects.get(nachname="Beispiel")
    assert adresse.email == "" and Spende.objects.filter(adresse=adresse).exists()


def test_viele_auf_einmal_neue_spender_mit_email(admin_user):
    umsatz = _umsatz()
    fertig, ausgelassen = auswahl.uebernehmen({umsatz.pk: auswahl.NEU}, "Karla Kasse", True)
    assert (fertig, ausgelassen) == (1, 0)
    assert Adresse.objects.get(nachname="Beispiel").email == "erika@example.org"
