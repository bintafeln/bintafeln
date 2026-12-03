"""Gebäude → Batterien: Mit „Reihenfolge ändern“ lassen sich die Kacheln ziehen oder mit den
Pfeilen verschieben; die neue Reihenfolge bleibt nach dem Neuladen."""

import re

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import GebaeudeEinstellungen, Geraet

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def _namen(seite):
    return seite.locator(".batterie .batterie-name").all_inner_texts()


def test_batterien_ziehen_und_pfeile(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    for nr, name in enumerate(["Anna", "Berta", "Carla", "Dora"]):
        Geraet.objects.create(kennung=f"sensor.muster_{nr}_batterie", name=name, raum="Büro",
                              zustand=str(20 * nr + 10), art=Geraet.Art.BATTERIE, anzeigen=True,
                              reihenfolge=nr)  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("gebaeude:batterien"))
    assert _namen(seite) == ["Anna", "Berta", "Carla", "Dora"]
    expect(seite.locator(".batterie-pfeil")).to_have_count(0)
    seite.get_by_role("button", name="Reihenfolge ändern").click()
    expect(seite.locator("#batterien-ordnen-hinweis")).to_be_visible()
    # Dora mit der Maus vor Anna ziehen
    dora = seite.locator(".batterie", has_text="Dora").bounding_box()
    anna = seite.locator(".batterie", has_text="Anna").bounding_box()
    seite.mouse.move(dora["x"] + 20, dora["y"] + 10)
    seite.mouse.down()
    seite.mouse.move(anna["x"] + 30, anna["y"] + 10, steps=8)
    seite.mouse.move(anna["x"] + 5, anna["y"] + 10, steps=4)
    seite.mouse.up()
    assert _namen(seite) == ["Dora", "Anna", "Berta", "Carla"]
    bereich = seite.locator("#gebaeude-batterien")
    expect(bereich).to_have_attribute("data-gespeichert", re.compile(r"\d+"))
    # Carla mit dem Pfeil eins nach vorn
    with seite.expect_response(lambda r: "ordnen" in r.url):
        seite.get_by_role("button", name="Carla nach vorn").click()
    assert _namen(seite) == ["Dora", "Anna", "Carla", "Berta"]
    seite.get_by_role("button", name="Fertig").click()
    expect(seite.locator(".batterie-pfeil")).to_have_count(0)
    seite.reload()
    assert _namen(seite) == ["Dora", "Anna", "Carla", "Berta"]
