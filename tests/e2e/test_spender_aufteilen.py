"""Einen Eingang im Browser auf mehrere Spender aufteilen (ADR 0247, Nachtrag): Name tippen,
Vorschlag anklicken, Betrag – der Rest steht von selbst in der letzten Zeile. Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from apps.spenden.models import Spende

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_spender_aufteilen(angemeldet, admin, tmp_path):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Erika", nachname="Beispiel",
                           strasse="Musterweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse")
    u = Umsatz.objects.create(konto=kasse, konto_name="Barkasse", schluessel="s1",
                              datum=dt.date(2026, 3, 15), betrag=Decimal("150.00"),
                              name="Sammlung", zweck="Barspenden", von_hand=True,
                              kategorie=Kategorie.objects.create(name="Sonstiges (Test)"),
                              stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:kasse_buchung_aendern", args=[u.pk]))
    seite.get_by_role("link", name="Auf mehrere Spender aufteilen").click()
    name = [seite.get_by_label(f"Spender {i}") for i in (1, 2)]
    betrag = [seite.get_by_label(f"Betrag {i}") for i in (1, 2)]
    # htmx lädt mit „defer“: erst tippen, wenn es das Feld angeschlossen hat – sonst fragt
    # das Tippen keine Vorschläge ab
    seite.wait_for_function("window.htmx && document.readyState === 'complete'")
    name[0].press_sequentially("Erika", delay=40)
    seite.get_by_role("button", name="Erika Beispiel").click()
    expect(name[0]).to_have_value("Erika Beispiel")
    expect(seite.locator("#sp-zus-1")).to_contain_text("Musterweg 1")
    betrag[0].fill("100")
    name[1].fill("Paula Probe")
    name[1].press("Tab")
    expect(betrag[1]).to_have_value("50,00")
    expect(seite.locator(".aufteilen-rechner")).to_be_visible()
    expect(seite.locator("#sp-zus-2")).to_be_hidden()  # frei getippt: nichts aus dem Adressbuch
    seite.screenshot(path=str(tmp_path / "spender.png"), full_page=True)
    seite.get_by_role("button", name="Speichern").click()
    expect(seite.locator(".meldungen")).to_contain_text("auf 2 Spender aufgeteilt")
    expect(seite.get_by_text("Aufgeteilt auf 2 Spender")).to_be_visible()
    assert {s.adresse.name: s.betrag for s in Spende.objects.all()} == {
        "Erika Beispiel": Decimal("100.00"), "Paula Probe": Decimal("50.00")}  # fmt: skip
