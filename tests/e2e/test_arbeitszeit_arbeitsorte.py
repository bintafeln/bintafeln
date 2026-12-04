"""Adressen der Arbeitsorte speichern sofort – ein zweites Formular auf der Seite der
Arbeitszeit-Einstellungen, ohne das erste zu berühren (ADR 0231). Nur Dokumentationsadressen."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.personal.models import ArbeitszeitEinstellungen

pytestmark = pytest.mark.e2e


def test_arbeitsort_speichert_sofort(angemeldet, admin):
    seite = angemeldet(admin)
    seite.goto(reverse("personal:arbeitszeit_einstellungen"))
    feld = seite.locator("#id_orte-arbeitsort_1")
    feld.fill("198.51.100.7/24")
    feld.blur()
    expect(seite.locator("#arbeitsorte .autosave-ok").first).to_have_text("✓ gespeichert")
    e = ArbeitszeitEinstellungen.laden()
    assert e.arbeitsort_1 == "198.51.100.0/24" and e.aktiv
    seite.locator("#id_orte-arbeitsort_2").fill("kein netz")
    seite.locator("#id_orte-arbeitsort_2").blur()
    expect(seite.locator("#arbeitsorte")).to_contain_text("Keine gültige Adresse")
    assert ArbeitszeitEinstellungen.laden().arbeitsort_2 == ""
