"""Erklärung an Knöpfen (ADR 0283): Sprechblase beim Überfahren und mit der Tastatur, am Gerät
ohne Maus ein „?“ daneben, das nichts auslöst. Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.spenden.models import Spende, SpendenEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def _spender():
    e = SpendenEinstellungen.laden()  # ohne diese Angaben wären die Knöpfe gesperrt
    e.zwecke, e.finanzamt, e.steuernummer = "mildtätiger Zwecke", "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von = "Clara Beispiel, Vorsitzende"
    e.save()
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                               strasse="Musterweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    Spende.objects.create(adresse=a, datum=dt.date(dt.date.today().year, 3, 1),
                          betrag=Decimal("50"))  # fmt: skip
    return a


def test_sprechblase_beim_ueberfahren(angemeldet, admin):
    _spender()
    seite = angemeldet(admin)
    seite.goto(reverse("spenden:bestaetigungen"))
    blase = seite.locator("#erklaerung-blase")
    knopf = seite.get_by_role("button", name="Ausgewählte ausstellen")
    assert knopf.get_attribute("title") is None
    knopf.hover()
    expect(blase).to_be_visible()
    expect(blase).to_contain_text("Verschickt wird dabei nichts")
    seite.mouse.move(5, 300)
    expect(blase).to_be_hidden()
    # mit der Tastatur: beim Ansteuern
    seite.locator("#q").focus()
    for _ in range(8):
        seite.keyboard.press("Tab")
        if seite.evaluate("document.activeElement.textContent.trim()") == "Ausgewählte ausstellen":
            break
    expect(blase).to_be_visible()
    seite.keyboard.press("Escape")
    expect(blase).to_be_hidden()
    assert seite.locator(".erklaerung-frage").count() == 0  # mit Maus kein „?“


def test_fragezeichen_am_geraet_ohne_maus(browser, live_server, admin, anmelden):
    _spender()
    kontext = browser.new_context(
        base_url=live_server.url,
        locale="de-DE",
        has_touch=True,
        is_mobile=True,
        viewport={"width": 820, "height": 1100},
    )
    sitzung = anmelden(Client(), admin).cookies[settings.SESSION_COOKIE_NAME].value
    kontext.add_cookies(
        [{"name": settings.SESSION_COOKIE_NAME, "value": sitzung, "url": live_server.url}]
    )
    seite = kontext.new_page()
    seite.goto(reverse("spenden:bestaetigungen"))
    frage = seite.get_by_role("button", name="Was passiert bei „Ausgewählte ausstellen“?")
    expect(frage).to_be_visible()
    frage.tap()
    expect(seite.locator("#erklaerung-blase")).to_contain_text("Verschickt wird dabei nichts")
    assert seite.url.endswith(reverse("spenden:bestaetigungen"))  # nichts ausgelöst
    kontext.close()


def test_fragezeichen_am_feld_zeigt_text_beim_antippen(angemeldet, admin):
    """Das „?“ an einem Feld (Spende erfassen) zeigt seinen Text beim Antippen – auf dem Tablet
    erscheint der Hinweis des Browsers nie. Das Feld daneben wird dabei nicht angewählt."""
    seite = angemeldet(admin)
    seite.goto(reverse("spenden:neu"))
    tipp = seite.locator(".feld-tipp").first
    tipp.click()
    blase = seite.locator("#erklaerung-blase")
    expect(blase).to_be_visible()
    assert blase.inner_text().strip()
    assert seite.evaluate("document.activeElement.tagName") == "BODY"
    assert seite.locator(".erklaerung-frage").count() == 0  # kein zweites „?“ daneben
    tipp.click()  # noch einmal: wieder zu
    expect(blase).to_be_hidden()
