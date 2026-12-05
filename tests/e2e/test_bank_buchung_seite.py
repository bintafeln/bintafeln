"""Konto ohne Bank: die Seite „Buchung ändern“ im Browser – Einnahme/Ausgabe als Umschalter,
Betrag mit €, Belege daneben. Alle Daten sind erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.bank import kasse
from apps.bank.models import Bankkonto, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def _kaesten(seite):
    return seite.locator(".buchung-haupt").bounding_box(), seite.locator("#belege").bounding_box()


def test_buchung_aendern(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    gestern = timezone.localdate() - dt.timedelta(days=1)
    konto = Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=Decimal("100"),
                                     stand_von_hand_am=gestern - dt.timedelta(days=30))  # fmt: skip
    u = kasse.buchen(konto, gestern, Decimal("-63"), "Erika Muster", "Fahrgeld November", "Test")
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 1400, "height": 900})
    seite.goto(reverse("bank:kasse_buchung_aendern", args=[u.pk]))
    expect(seite.locator(".buchung-betrag")).to_contain_text("-63,00 €")
    expect(seite.get_by_label("Ausgabe")).to_be_checked()
    # Belege stehen rechts neben den Feldern
    felder, belege = _kaesten(seite)
    assert belege["x"] > felder["x"] + felder["width"] - 1
    # Einnahme anklicken, Betrag ändern – gespeichert wird sofort, der Betrag beim Verlassen
    expect(seite.get_by_role("button", name="Speichern")).to_be_hidden()
    seite.locator(".art-knopf", has_text="Einnahme").click()
    expect(seite.get_by_label("Einnahme")).to_be_checked()
    seite.get_by_label("Betrag in Euro").fill("12,50")
    seite.get_by_label("Betrag in Euro").press("Tab")
    expect(seite.locator(".autosave-ok").first).to_be_visible()
    seite.wait_for_function("() => !document.querySelector('.autosave-meldung.fehler')")
    seite.wait_for_timeout(500)
    u.refresh_from_db()
    assert u.betrag == Decimal("12.50")
    # am Handy untereinander
    seite.set_viewport_size({"width": 390, "height": 800})
    seite.goto(reverse("bank:kasse_buchung_aendern", args=[u.pk]))
    felder, belege = _kaesten(seite)
    assert belege["y"] > felder["y"] + felder["height"] - 1
    assert Umsatz.objects.count() == 1
