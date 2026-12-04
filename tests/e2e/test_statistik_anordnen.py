"""Kacheln und Abschnitte der Statistik je Person anordnen (ADR 0225)."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from tests.e2e.test_hilfe_bilder_module import oeffnen

pytestmark = pytest.mark.e2e


def _folge(admin, seite):
    from apps.core import anordnung

    admin.refresh_from_db()
    return anordnung.folge(admin, seite)


def test_abschnitt_ziehen_und_zuruecksetzen(angemeldet, admin, muster):
    seite = oeffnen(angemeldet, admin, reverse("statistik:uebersicht"), breite=1400)
    raster = seite.locator(".statistik-raster")
    abschnitte = raster.locator("> [data-anordnen-id]")
    erster = abschnitte.nth(0).get_attribute("data-anordnen-id")
    zweiter = abschnitte.nth(1).get_attribute("data-anordnen-id")
    # Den zweiten Abschnitt am Griff auf den ersten ziehen
    griff = abschnitte.nth(1).locator(".anordnen-griff")
    griff.scroll_into_view_if_needed()
    ziel = abschnitte.nth(0).locator("h2")
    with seite.expect_response(lambda r: "/anordnung/statistik/" in r.url):
        box = griff.bounding_box()
        seite.mouse.move(box["x"] + 4, box["y"] + 4)
        seite.mouse.down()
        zbox = ziel.bounding_box()
        seite.mouse.move(zbox["x"] + 20, zbox["y"] + 5, steps=8)
        seite.mouse.up()
    assert _folge(admin, "statistik")[:2] == [zweiter, erster]
    seite.reload()
    expect(abschnitte.nth(0)).to_have_attribute("data-anordnen-id", zweiter)
    # Kacheln mit den Pfeiltasten am Griff
    kacheln = seite.locator(".kacheln > [data-anordnen-id]")
    vorn = kacheln.nth(0).get_attribute("data-anordnen-id")
    with seite.expect_response(lambda r: "/anordnung/statistik.kacheln/" in r.url):
        kacheln.nth(0).locator(".anordnen-griff").press("ArrowRight")
    assert _folge(admin, "statistik.kacheln")[1] == vorn
    # Zurücksetzen stellt beides wieder her
    seite.reload()
    with seite.expect_navigation():
        seite.get_by_role("button", name="Anordnung zurücksetzen").click()
    expect(abschnitte.nth(0)).to_have_attribute("data-anordnen-id", erster)
    expect(kacheln.nth(0)).to_have_attribute("data-anordnen-id", vorn)
    assert not _folge(admin, "statistik") and not _folge(admin, "statistik.kacheln")
