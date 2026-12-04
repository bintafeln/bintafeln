"""Batteriewarnung (ADR 0219) im Browser: Eule in der Kopfzeile öffnen, „Gelesen“ – weg."""

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import BatterieRuhe, Geraet

pytestmark = pytest.mark.e2e


def test_eule_oeffnen_und_gelesen(angemeldet, admin, live_server):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    Geraet.objects.create(kennung="sensor.thermostat_batterie", name="Thermostat", raum="Lager",
                          zustand="6", art=Geraet.Art.BATTERIE, anzeigen=True,
                          batterie_tief_seit=timezone.now())  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("core:start"))
    eule = seite.locator("#batterie-eule summary")
    expect(eule).to_have_attribute("aria-label", "1 Batteriewarnung")
    eule.click()
    brief = seite.locator(".batterie-eule-brief")
    expect(brief).to_contain_text("Thermostat (Lager): nur noch 6 %")
    brief.get_by_role("button", name="✓ Gelesen").click()
    expect(seite.locator("#batterie-eule summary")).to_have_count(0)
    expect(seite.locator("#batterie-eule")).to_be_hidden()
    assert BatterieRuhe.objects.filter(benutzer=admin).count() == 1
    # die Seite selbst ist nicht neu geladen worden, die Adresse bleibt
    assert seite.url.endswith(reverse("core:start"))


def test_brief_am_handy_ganz_im_bild(angemeldet, admin, live_server):
    """Am Handy steht die Eule mitten in der Kopfzeile: der Brief muss trotzdem ganz zu sehen sein
    (er ragte links aus dem Bild)."""
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    Geraet.objects.create(kennung="sensor.thermostat_batterie", name="Thermostat links Heizung",
                          raum="Lager", zustand="6", art=Geraet.Art.BATTERIE, anzeigen=True,
                          batterie_tief_seit=timezone.now())  # fmt: skip
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 390, "height": 844})
    seite.goto(live_server.url + reverse("core:start"))
    seite.locator("#batterie-eule summary").click()
    brief = seite.locator(".batterie-eule-brief")
    expect(brief).to_be_visible()
    box = brief.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390
    assert box["y"] >= 0 and box["y"] + box["height"] <= 844
    expect(brief.get_by_role("button", name="✓ Gelesen")).to_be_in_viewport()
