"""Handbuch-Bild „Anschrift erfragen“ (ADR 0278), nur mit erfundenen Daten."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.spenden.models import Spende
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]
JAHR = 2026


def _spender(vorname, nachname, email="", zweck=""):
    a = Adresse.objects.create(art="person", vorname=vorname, nachname=nachname, email=email)
    Spende.objects.create(art="geld", adresse=a, datum=dt.date(JAHR, 11, 20),
                          betrag=Decimal("50"), zweck=zweck)  # fmt: skip
    return a


def test_hilfe_bild_anschrift_erfragen(angemeldet, admin, muster):
    _spender("Erika", "Beispiel", email="erika.beispiel@example.org")
    _spender("Paula", "Muster", zweck="Spende paula.muster@example.org bitte Quittung")
    _spender("Max", "Probe")
    adresse = reverse("spenden:anschrift") + f"?jahr={JAHR}"
    seite = oeffnen(angemeldet, admin, adresse, breite=1250)
    expect(seite.get_by_role("button", name="übernehmen")).to_be_visible()
    aufnehmen(seite, "spenden-anschrift", seite.locator("section.karte").first,
              Marke(seite.get_by_label("Erika Beispiel auswählen"), "pfeil", 1),
              Marke(seite.get_by_role("button", name="übernehmen"), "pfeil", 2, von="rechts"),
              Marke(seite.get_by_role("button", name="Angehakte um die Anschrift bitten …"),
                    "pfeil", 3, von="rechts"))  # fmt: skip
