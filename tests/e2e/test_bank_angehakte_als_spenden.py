"""Kontoumsätze: Eingänge anhaken, „Angehakte als Spenden übernehmen …“ – nach der Rückfrage
zeigt „Spenden auswählen“ genau diese Eingänge, auch ohne „Spende“ im Zweck. Erfundene Daten."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_angehakte_auf_die_auswahlseite(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    for nr, name in enumerate(["Beispiel, Erika", "Probe, Max"], start=1):
        Umsatz.objects.create(
            schluessel=f"e{nr}", datum=dt.date.today(), betrag=Decimal("20.00"),
            konto_name="Girokonto", name=name, zweck=f"Danke {nr}", stand="offen",
        )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=alle")
    seite.get_by_label("Alle auf dieser Seite anhaken").check()
    fragen = []
    seite.once("dialog", lambda d: (fragen.append(d.message), d.accept()))
    with seite.expect_navigation():
        seite.get_by_role("button", name="Angehakte als Spenden übernehmen …").click()
    assert fragen and fragen[0].startswith("2 Umsätze als Spenden ansehen?")
    expect(seite.get_by_role("heading", name="Spenden auswählen")).to_be_visible()
    hinweis = seite.get_by_text("Die in den Kontoumsätzen angehakten offenen Eingänge")
    expect(hinweis).to_be_visible()
    expect(seite.locator('input[name="umsatz"]')).to_have_count(2)
