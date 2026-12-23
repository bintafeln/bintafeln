"""Einlass: Rückfrage, wenn eine laufende Sonderaktion nicht abgehakt ist – erfundene Daten."""

import datetime as dt

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.ausgabe.models import Sonderaktion, Teilnahme
from apps.kunden.models import Abholung


def test_fenster_pfeil_und_zweites_mal(angemeldet, admin, muster):
    cache.clear()
    heute = timezone.localdate()
    Sonderaktion.objects.create(bezeichnung="Weihnachtsgutschein", von=heute - dt.timedelta(1),
                                bis=heute + dt.timedelta(5))  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("ausgabe:empfang") + "?nummer=00042")
    seite.fill("#bar", "9,00")
    seite.get_by_role("button", name="✓ Abholung eintragen").click()
    fenster = seite.locator("#sonderaktion-frage")
    expect(fenster).to_be_visible()
    expect(fenster.get_by_text("Sonderaktion nicht abgehakt")).to_be_visible()
    weiter = fenster.get_by_role("button", name="Abholung ohne Sonderaktion eintragen")
    expect(weiter).to_be_disabled()
    fenster.locator("[data-sonderaktion-nein]").check()
    expect(weiter).to_be_enabled()
    # zurück zum Kunden: roter Pfeil an der Sonderaktion, nichts eingetragen
    fenster.get_by_role("button", name="Zurück zum Kunden").click()
    expect(fenster).to_be_hidden()
    expect(seite.locator(".sonderaktion-zeigen .sonderaktion-pfeil")).to_be_visible()
    assert not Abholung.objects.exists()
    # das zweite Mal: wieder das Fenster – eingetragen wird erst nach der Entscheidung dort
    seite.get_by_role("button", name="✓ Abholung eintragen").click()
    fenster = seite.locator("#sonderaktion-frage")
    expect(fenster).to_be_visible()
    assert not Abholung.objects.exists()
    fenster.locator("[data-sonderaktion-nein]").check()
    fenster.get_by_role("button", name="Abholung ohne Sonderaktion eintragen").click()
    expect(seite.locator("#nummer")).to_be_visible()
    assert Abholung.objects.count() == 1 and not Teilnahme.objects.exists()


def test_doch_bekommen_traegt_beides_ein(angemeldet, admin, muster):
    cache.clear()
    heute = timezone.localdate()
    Sonderaktion.objects.create(bezeichnung="Weihnachtsgutschein", von=heute, bis=heute)
    seite = angemeldet(admin)
    seite.goto(reverse("ausgabe:empfang") + "?nummer=00042")
    seite.fill("#bar", "9,00")
    seite.get_by_role("button", name="✓ Abholung eintragen").click()
    seite.locator("#sonderaktion-frage").get_by_role("button", name="Doch, bekommen").click()
    expect(seite.get_by_text("Weihnachtsgutschein eingetragen")).to_be_visible()
    expect(seite.locator("#nummer")).to_be_visible()
    assert Abholung.objects.count() == 1 and Teilnahme.objects.count() == 1
