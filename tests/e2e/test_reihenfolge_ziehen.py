"""Reihenfolge in Einrichten-Listen mit ↑/↓ und Ziehen statt Zahlen (ADR 0223)."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from tests.e2e.test_hilfe_bilder_module import _module, oeffnen

pytestmark = pytest.mark.e2e


def _gruppen():
    from apps.touren.models import Warengruppe

    return list(Warengruppe.objects.order_by("reihenfolge", "pk").values_list("name", flat=True))


def _anlegen():
    from apps.touren.models import Warengruppe

    Warengruppe.objects.all().delete()
    for nr, name in enumerate(("Obst", "Brot", "Milch"), start=1):
        Warengruppe.objects.create(name=name, reihenfolge=nr)


def _speichern(seite):
    with seite.expect_navigation():
        seite.get_by_role("button", name="Warengruppen speichern").click()


def test_pfeile_verschieben_und_speichern(angemeldet, admin, muster):
    _module("touren")
    _anlegen()
    seite = oeffnen(angemeldet, admin, reverse("touren:einrichten"))
    tabelle = seite.locator("#warengruppen-tabelle")
    # Das Zahlenfeld ist verschwunden, an seiner Stelle stehen die Pfeile
    expect(tabelle.locator('input[name$="reihenfolge"]').first).to_be_hidden()
    tabelle.locator("tbody tr").nth(2).locator(".reihenfolge-hoch").click()
    _speichern(seite)
    assert _gruppen()[:3] == ["Obst", "Milch", "Brot"]

    seite.locator("#warengruppen-tabelle tbody tr").first.locator(".reihenfolge-runter").click()
    _speichern(seite)
    assert _gruppen()[:3] == ["Milch", "Obst", "Brot"]


def test_ziehen_am_griff(angemeldet, admin, muster):
    _module("touren")
    _anlegen()
    seite = oeffnen(angemeldet, admin, reverse("touren:einrichten"))
    zeilen = seite.locator("#warengruppen-tabelle tbody tr")
    zeilen.nth(2).scroll_into_view_if_needed()
    griff = zeilen.nth(2).locator(".reihenfolge-griff").bounding_box()
    ziel = zeilen.nth(0).bounding_box()
    seite.mouse.move(griff["x"] + griff["width"] / 2, griff["y"] + griff["height"] / 2)
    seite.mouse.down()
    seite.mouse.move(griff["x"] + 5, ziel["y"] + 2, steps=8)
    seite.mouse.up()
    _speichern(seite)
    assert _gruppen()[:3] == ["Milch", "Obst", "Brot"]


def test_neue_zeile_kommt_ans_ende(angemeldet, admin, muster):
    _module("touren")
    _anlegen()
    seite = oeffnen(angemeldet, admin, reverse("touren:einrichten"))
    zeilen = seite.locator("#warengruppen-tabelle tbody tr")
    zeilen.nth(3).locator('input[name$="-name"]').fill("Gemüse")
    zeilen.nth(0).locator(".reihenfolge-runter").click()
    _speichern(seite)
    assert _gruppen() == ["Brot", "Obst", "Milch", "Gemüse"]
