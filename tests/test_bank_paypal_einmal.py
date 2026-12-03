"""Kontokarten in den Kontoumsätzen: Bank und Nummer stehen nur da, wenn sie etwas Neues sagen –
beim PayPal-Konto also nicht dreimal „PayPal“."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import konten
from apps.bank.models import Bankkonto, Bankzugang
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def _paypal(benutzer):
    zugang = Bankzugang.objects.create(benutzer=benutzer, art="paypal", name="PayPal",
                                       anmeldename="erfundene-id", stand="fertig")  # fmt: skip
    return Bankkonto.objects.create(zugang=zugang, aq_id="1", nummer="PayPal", bezeichnung="PayPal",
                                    saldo=D("12.50"), saldo_am=dt.date(2026, 12, 3))  # fmt: skip


def _giro(benutzer):
    zugang = Bankzugang.objects.create(benutzer=benutzer, name="Musterbank", blz="12345678")
    return Bankkonto.objects.create(zugang=zugang, aq_id="2", bezeichnung="Giro",
                                    iban="DE00123456780000001234")  # fmt: skip


def test_paypal_steht_einmal(admin_user):
    _paypal(admin_user)
    (s,) = konten.uebersicht()
    assert (s.name, s.nummer, s.bank_anders) == ("PayPal", "", "")
    assert s.unterzeile == "laut Bank am 03.12.2026"


def test_girokonto_zeigt_nummer_und_bank(admin_user):
    _giro(admin_user)
    (s,) = konten.uebersicht()
    assert (s.name, s.nummer, s.bank_anders) == ("Giro", "…1234", "Musterbank")
    assert s.unterzeile == "Musterbank · Kontostand unbekannt"


def test_barkasse_ohne_stand():
    Bankkonto.objects.create(bezeichnung="Barkasse")
    (s,) = konten.uebersicht()
    assert s.unterzeile == "Ohne Bank"


def test_seite_und_kontofilter(admin_client, admin_user):
    _paypal(admin_user)
    _giro(admin_user)
    html = admin_client.get(reverse("bank:umsaetze")).content.decode()
    assert "PayPal PayPal" not in html and "PayPal · " not in html and "(PayPal)" not in html
    assert ">PayPal</option>" in html
    assert "Giro …1234 (Musterbank)</option>" in html
