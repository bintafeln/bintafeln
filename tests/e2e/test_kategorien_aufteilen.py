"""Einen Kontoumsatz im Browser auf Kategorien aufteilen (ADR 0247): der ganze Betrag steht oben,
beim Tippen trägt die Seite den Rest in die letzte Zeile mit Kategorie ein. Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_kategorien_aufteilen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    essen = Kategorie.objects.create(name="Lebensmittel (Test)")
    putzen = Kategorie.objects.create(name="Reinigung (Test)")
    u = Umsatz.objects.create(schluessel="k1", datum=dt.date(2026, 3, 15),
                              betrag=Decimal("-393.60"), name="Musterladen GmbH",
                              kategorie=essen)  # fmt: skip
    seite = angemeldet(admin)
    # über „ändern“: das Formular steht zum Aufklappen auf der Seite
    seite.goto(reverse("bank:umsatz_aendern", args=[u.pk]))
    seite.get_by_text("Auf mehrere Kategorien aufteilen").click()
    betrag = [seite.get_by_label(f"Betrag {i}") for i in (1, 2)]
    kategorie = [seite.get_by_label(f"Kategorie {i}") for i in (1, 2)]
    anzeige = seite.locator(".aufteilen-rechner")
    expect(betrag[0]).to_have_value("393,60")
    betrag[0].fill("300")
    expect(anzeige).to_contain_text("es fehlen noch 93,60 €")
    kategorie[1].select_option(str(putzen.pk))
    expect(betrag[1]).to_have_value("93,60")
    seite.get_by_role("button", name="Speichern").click()
    expect(seite.locator(".meldungen")).to_contain_text("Aufteilung gespeichert.")
    assert sorted(t.betrag for t in u.kategorieteile.all()) == [Decimal("-300"), Decimal("-93.60")]
    # zurück auf „ändern“, die Aufteilung steht aufgeklappt da
    expect(seite.get_by_text("Aufgeteilt auf 2 Kategorien")).to_be_visible()
    expect(seite.get_by_label("Betrag 2")).to_have_value("93,60")
