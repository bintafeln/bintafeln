"""PayPal-Zahlung mit Gebühr in der Liste der Kontoumsätze (ADR 0209, Nachtrag): Als Betrag
steht, was auf dem Konto angekommen ist; darunter die Gebühr und der gezahlte Betrag."""

import re
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import ablauf
from apps.bank.models import Umsatz
from tests.test_bank_paypal_gebuehren import _ergebnis, modul_an, paypal  # noqa: F401

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")
SPENDE = ("10.51", "Erika Beispiel", "Spende · PayPal ERFUNDEN0002")
GEBUEHR = ("-0.51", "PayPal", "Gebühr zu PayPal ERFUNDEN0002")
OHNE = ("25.00", "Max Muster", "Spende · PayPal ERFUNDEN0003")


def _betragszelle(html, zweck):
    zeile = html[html.index(zweck) :]
    zelle = re.search(r'<td data-titel="Betrag"[^>]*>(.*?)</td>', zeile, re.S).group(1)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "|", zelle))


def test_betrag_ist_was_angekommen_ist(admin_client, paypal):  # noqa: F811
    ablauf.einlesen(paypal.zugang, _ergebnis(SPENDE, GEBUEHR, OHNE))
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    zelle = _betragszelle(html, "ERFUNDEN0002")
    teile = [t.strip() for t in zelle.split("|") if t.strip()]
    assert teile == ["10,00 €", "PayPal-Gebühr -0,51 €", "Spendenbetrag 10,51 €"]
    # ohne Gebühr bleibt es bei dem einen Betrag
    assert [t.strip() for t in _betragszelle(html, "ERFUNDEN0003").split("|") if t.strip()] == [
        "25,00 €"]  # fmt: skip
    # gespeichert bleibt die Zahlung mit dem vollen Betrag – über ihn wird die Spende bestätigt
    assert Umsatz.objects.get(zweck__endswith="ERFUNDEN0002", betrag__gt=0).betrag == D("10.51")


def test_keine_spende_heisst_gezahlt(admin_client, paypal):  # noqa: F811
    ablauf.einlesen(paypal.zugang, _ergebnis(SPENDE, GEBUEHR))
    Umsatz.objects.filter(betrag__gt=0).update(stand=Umsatz.Stand.UEBERGANGEN)
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    zelle = _betragszelle(html, "ERFUNDEN0002")
    assert "Gezahlt 10,51 €" in zelle and "Spendenbetrag" not in zelle


def test_als_eigene_zeilen_bleibt_jeder_betrag_fuer_sich(admin_client, paypal):  # noqa: F811
    """Mit Filter (hier: Suche) steht die Gebühr als eigene Zeile – dann zeigt die Zahlung ihren
    vollen Betrag, sonst wäre die Gebühr doppelt abgezogen."""
    ablauf.einlesen(paypal.zugang, _ergebnis(SPENDE, GEBUEHR))
    html = admin_client.get(LISTE, {"stand": "alle", "q": "ERFUNDEN0002"}).content.decode()
    assert "Spendenbetrag" not in html and "10,51 €" in html and "-0,51 €" in html
