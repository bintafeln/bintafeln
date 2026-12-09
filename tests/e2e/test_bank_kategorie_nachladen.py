"""Kontoumsätze: Die Kategorie-Auswahl je Zeile bekommt ihre Einträge erst beim Antippen
(static/js/auswahl_nachladen.js) – danach wählen und speichern wie gewohnt. Erfundene Daten."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_kategorie_erst_beim_antippen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    miete = Kategorie.objects.create(name="Miete Muster")
    u = Umsatz.objects.create(
        schluessel="k1", datum=dt.date.today(), betrag=Decimal("-107.10"), konto_name="Girokonto",
        name="Hausverwaltung Muster", zweck="Miete Lager", stand="uebergangen",
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=alle")
    wahl = seite.locator("#bank-umsaetze select[name=kategorie]")
    expect(wahl.locator("option")).to_have_count(1)
    wahl.click()
    anzahl = Kategorie.objects.filter(aktiv=True).count() + 2  # dazu „–“ und Umbuchung
    expect(wahl.locator("option")).to_have_count(anzahl)
    wahl.click()  # ein zweites Antippen fügt nichts doppelt ein
    expect(wahl.locator("option")).to_have_count(anzahl)
    seite.keyboard.press("Escape")
    with seite.expect_navigation():
        wahl.select_option(label="Miete Muster")
    u.refresh_from_db()
    assert u.kategorie == miete
