"""Umbuchung, deren Gegenbuchung im anderen Konto in mehreren Buchungen steht (ADR 0246): Die
Summe der angehakten Buchungen rechnet mit, verknüpft wird alles auf einmal."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Bankkonto, Umsatz
from apps.core.models import TafelEinstellungen
from tests.e2e.hilfe_bilder import oeffnen

pytestmark = pytest.mark.e2e
TAG = dt.date(2026, 11, 20)


def _umsatz(konto, nr, betrag, **mehr):
    return Umsatz.objects.create(
        konto=konto, konto_name=konto.bezeichnung, schluessel=f"m{nr}", datum=TAG,
        betrag=Decimal(betrag), name="Bareinzahlung", zweck=f"Text {nr}", **mehr,
    )  # fmt: skip


def test_mehrere_gegenbuchungen_anhaken_und_verknuepfen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    stand = {"stand_von_hand": Decimal("0"), "stand_von_hand_am": dt.date(2026, 10, 31)}
    giro = Bankkonto.objects.create(bezeichnung="Girokonto Beispiel", **stand)
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse", **stand)
    aus = _umsatz(kasse, 1, "-30.00", umbuchung=True, stand="uebergangen")
    for nr, betrag in ((2, "15.00"), (3, "15.00"), (4, "15.00")):  # mehrdeutig: nichts angehakt
        _umsatz(giro, nr, betrag)
    seite = oeffnen(angemeldet, admin, reverse("bank:umsatz_aendern", args=[aus.pk]))
    bereich = seite.locator("#gegenbuchung-mehrere")
    anzeige = bereich.locator("[data-summe-anzeige]")
    expect(anzeige).to_have_text("Angehakt: 0,00 € – es fehlen 30,00 €.")
    kaestchen = bereich.locator("input[name=teil]")
    kaestchen.nth(0).check()
    expect(anzeige).to_have_text("Angehakt: 15,00 € – es fehlen 15,00 €.")
    kaestchen.nth(1).check()
    expect(anzeige).to_have_text("Angehakt: 30,00 € – stimmt.")
    kaestchen.nth(2).check()
    expect(anzeige).to_have_text("Angehakt: 45,00 € – 15,00 € zu viel.")
    kaestchen.nth(2).uncheck()
    bereich.get_by_role("button", name="Angehakte als Gegenbuchung verknüpfen").click()
    expect(seite.get_by_text("Mit 2 Buchungen verknüpft.")).to_be_visible()
    aus.refresh_from_db()
    assert aus.gegenbuchung_id and Umsatz.objects.filter(gegenbuchung=aus).count() == 2
