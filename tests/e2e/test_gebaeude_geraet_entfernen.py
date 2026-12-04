"""Gebäude → Einstellungen → Home Assistant und Geräte: ein Gerät mit „Entfernen“ aus der
automatisch speichernden Liste nehmen (Rückfrage, Papierkorb). Erfundene Daten."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.gebaeude.models import Geraet

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_geraet_entfernen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    Geraet.objects.create(kennung="sensor.muster_handy_batterie", name="Handy Batterie",
                          art=Geraet.Art.BATTERIE, zustand="80")  # fmt: skip
    Geraet.objects.create(kennung="sensor.muster_rest", name="Thermostat Lager")
    seite = angemeldet(admin)
    seite.goto(reverse("gebaeude:einrichten"))
    # „Abbrechen“ in der Rückfrage lässt alles stehen
    seite.once("dialog", lambda d: d.dismiss())
    seite.get_by_role("button", name="Handy Batterie entfernen").click()
    expect(seite.locator("#gebaeude-geraete")).to_contain_text("sensor.muster_handy_batterie")
    assert Geraet.objects.count() == 2
    seite.once("dialog", lambda d: d.accept())
    seite.get_by_role("button", name="Handy Batterie entfernen").click()
    expect(seite.locator(".meldungen")).to_contain_text("„Handy Batterie“ liegt im Papierkorb.")
    expect(seite.locator("#gebaeude-geraete")).not_to_contain_text("sensor.muster_handy_batterie")
    assert list(Geraet.objects.values_list("name", flat=True)) == ["Thermostat Lager"]
    assert PapierkorbEintrag.objects.count() == 1
