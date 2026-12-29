"""Anmerkung der Fahrer zur Station: speichert beim Tippen von selbst, ohne Knopf."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.touren.models import Station, StationsAnmerkung

pytestmark = pytest.mark.e2e


def test_anmerkung_speichert_von_selbst(angemeldet, admin, live_server):
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    s = Station.objects.create(kennung="S-1", name="Supermarkt Muster", strasse="Lindenweg",
                               hausnummer="3", plz="12345", ort="Musterstadt")  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("touren:station", args=[s.pk]))
    expect(seite.get_by_role("button", name="Anmerkung speichern")).to_be_hidden()
    feld = seite.get_by_label("Neue Anmerkung zu dieser Station")
    feld.fill("Rampe gesperrt")
    expect(seite.locator("[data-anmerkung-stand]")).to_have_text("✓ gespeichert", timeout=8000)
    assert StationsAnmerkung.objects.get().text == "Rampe gesperrt"
    # weitertippen ändert dieselbe Anmerkung, legt keine zweite an
    feld.fill("Rampe gesperrt, hinten klingeln")
    feld.blur()
    expect(seite.locator("[data-anmerkung-stand]")).to_have_text("✓ gespeichert", timeout=8000)
    seite.wait_for_function("document.querySelector('input[name=pk]').value !== ''")
    seite.reload()
    expect(seite.locator(".station-anmerkungen .notiz")).to_have_count(1)
    expect(seite.locator(".station-anmerkungen .notiz")).to_contain_text("hinten klingeln")
