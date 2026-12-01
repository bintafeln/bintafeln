"""Adressen zusammenführen im Browser: anhaken, Vorschau, zusammenführen (ADR 0202)."""

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_angehakte_adressen_zusammenfuehren(angemeldet, admin):
    from apps.adressen.models import Adresse

    a = Adresse.objects.create(art="person", vorname="Clara", nachname="Mustermann",
                               strasse="Altweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    b = Adresse.objects.create(art="person", vorname="", nachname="Clara Mustermann",
                               telefon="0123 456")  # fmt: skip
    Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    seite = angemeldet(admin)
    seite.goto("/adressen/?doppelte=1")
    haken = seite.locator('tbody input[name="id"]')
    expect(haken).to_have_count(2)  # Max Probe ist nicht doppelt
    haken.nth(0).check()
    haken.nth(1).check()
    seite.get_by_role("button", name="Angehakte zusammenführen").click()
    expect(seite.get_by_role("heading", name="Adressen zusammenführen")).to_be_visible()
    expect(seite.locator("#zusammen-adressen tbody tr")).to_have_count(2)
    seite.locator(f'input[name="bleibt"][value="{a.pk}"]').check()
    seite.locator(f'input[name="feld_nachname"][value="{a.pk}"]').check()
    seite.once("dialog", lambda d: d.accept())
    seite.get_by_role("button", name="Zusammenführen", exact=True).click()
    expect(seite.get_by_text("zu „Clara Mustermann“ zusammengeführt")).to_be_visible()
    a.refresh_from_db()
    assert a.telefon == "0123 456" and not Adresse.objects.filter(pk=b.pk).exists()
