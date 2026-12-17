"""Der Knopf oben links führt dorthin zurück, woher man kam (static/js/zurueck.js)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.spenden.models import Spende

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_zurueck_fuehrt_zur_seite_von_der_man_kam(seite, live_server, angemeldet, admin):
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                               strasse="Musterweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    spende = Spende.objects.create(art="geld", adresse=a, datum=dt.date(2026, 11, 20),
                                   betrag=Decimal("50"))  # fmt: skip
    angemeldet(admin)
    spendenseite = reverse("spenden:bearbeiten", args=[spende.pk])
    adressseite = reverse("adressen:adresse", args=[a.pk])

    # direkt aufgerufen: der Knopf bleibt, wie er in der Seite steht
    seite.goto(live_server.url + adressseite)
    expect(seite.locator("a.zurueck-knopf").first).to_have_text("← Adressbuch")

    # von der Spende zur Person: zurück führt wieder zur Spende, nicht ins Adressbuch
    seite.goto(live_server.url + spendenseite)
    expect(seite.locator("a.zurueck-knopf").first).to_have_text("← Spenden")
    seite.get_by_role("link", name="Erika Beispiel").first.click()
    seite.wait_for_url("**" + adressseite)
    knopf = seite.locator("a.zurueck-knopf").first
    expect(knopf).to_have_text("← Zurück")
    knopf.click()
    seite.wait_for_url("**" + spendenseite)
    # die Spende merkt sich die Rückkehr nicht als Herkunft – kein Hin und Her
    expect(seite.locator("a.zurueck-knopf").first).to_have_text("← Spenden")

    # aus der Liste geöffnet: der Knopf führt ohnehin dorthin und behält seinen Namen
    seite.goto(live_server.url + reverse("adressen:liste"))
    seite.get_by_role("link", name="Beispiel").first.click()
    seite.wait_for_url("**" + adressseite)
    expect(seite.locator("a.zurueck-knopf").first).to_have_text("← Adressbuch")
