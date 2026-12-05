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


def _gespeichert(seite, erwartet, alle=False):
    """Die Liste speichert sofort (ADR 0145): warten, bis der Stand in der Datenbank ist."""
    for _ in range(40):
        stand = _gruppen() if alle else _gruppen()[:3]
        if stand == erwartet:
            return
        seite.wait_for_timeout(250)
    assert stand == erwartet


def test_pfeile_verschieben_und_speichern(angemeldet, admin, muster):
    _module("touren")
    _anlegen()
    seite = oeffnen(angemeldet, admin, reverse("touren:einrichten"))
    tabelle = seite.locator("#warengruppen-tabelle")
    # Das Zahlenfeld ist verschwunden, an seiner Stelle stehen die Pfeile
    expect(tabelle.locator('input[name$="reihenfolge"]').first).to_be_hidden()
    expect(seite.get_by_role("button", name="Warengruppen speichern")).to_be_hidden()
    tabelle.locator("tbody tr").nth(2).locator(".reihenfolge-hoch").click()
    _gespeichert(seite, ["Obst", "Milch", "Brot"])

    seite.locator("#warengruppen-tabelle tbody tr").first.locator(".reihenfolge-runter").click()
    _gespeichert(seite, ["Milch", "Obst", "Brot"])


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
    _gespeichert(seite, ["Milch", "Obst", "Brot"])


def test_neue_zeile_kommt_ans_ende(angemeldet, admin, muster):
    _module("touren")
    _anlegen()
    seite = oeffnen(angemeldet, admin, reverse("touren:einrichten"))
    zeilen = seite.locator("#warengruppen-tabelle tbody tr")
    zeilen.nth(3).locator('input[name$="-name"]').fill("Gemüse")
    zeilen.nth(0).locator(".reihenfolge-runter").click()
    _gespeichert(seite, ["Brot", "Obst", "Milch", "Gemüse"], alle=True)
    # Nach dem Speichern kommen neue leere Zeilen dazu – auch sie mit Griff und Pfeilen
    seite.wait_for_function(
        "() => { const z = document.querySelectorAll('#warengruppen-zeilen tr');"
        " return z.length > 4 && [...z].every(t => t.querySelector('.reihenfolge-leiste')); }"
    )


def _fahrzeuge():
    from apps.touren.models import Fahrzeug

    return list(Fahrzeug.objects.order_by("reihenfolge", "name").values_list("name", flat=True))


def test_fahrzeuge_ordnen_speichert_sofort(angemeldet, admin, muster):
    """Liste ohne Formular (ADR 0224): Verschieben geht gleich an den Server."""
    from apps.touren.models import Fahrzeug

    _module("touren")
    for nr, name in enumerate(("Bulli", "Kastenwagen", "Stromer"), start=1):
        Fahrzeug.objects.create(name=name, reihenfolge=nr)
    seite = oeffnen(angemeldet, admin, reverse("touren:einrichten"))
    zeilen = seite.locator("#fahrzeuge-tabelle tbody tr")
    with seite.expect_response(lambda r: "/reihenfolge/touren.fahrzeuge/" in r.url):
        zeilen.nth(2).locator(".reihenfolge-hoch").click()
    expect(seite.locator(".reihenfolge-stand")).to_have_text("Reihenfolge gespeichert.")
    assert _fahrzeuge() == ["Bulli", "Stromer", "Kastenwagen"]

    zeilen.nth(0).scroll_into_view_if_needed()
    griff = zeilen.nth(0).locator(".reihenfolge-griff").bounding_box()
    ziel = zeilen.nth(2).bounding_box()
    with seite.expect_response(lambda r: "/reihenfolge/touren.fahrzeuge/" in r.url):
        seite.mouse.move(griff["x"] + griff["width"] / 2, griff["y"] + griff["height"] / 2)
        seite.mouse.down()
        seite.mouse.move(griff["x"] + 5, ziel["y"] + ziel["height"] - 2, steps=8)
        seite.mouse.up()
    assert _fahrzeuge() == ["Stromer", "Kastenwagen", "Bulli"]
    # Nach dem Neuladen steht die Liste so da
    seite.reload()
    expect(seite.locator("#fahrzeuge-tabelle tbody tr").first).to_contain_text("Stromer")


def test_notizvorlagen_ordnen(angemeldet, admin, muster):
    from apps.kunden.models import NotizVorlage

    NotizVorlage.objects.all().delete()
    for nr, text in enumerate(("Muster eins", "Muster zwei"), start=1):
        NotizVorlage.objects.create(text=text, reihenfolge=nr)
    seite = oeffnen(angemeldet, admin, reverse("kunden:liste", args=["notizvorlagen"]))
    with seite.expect_response(lambda r: "/reihenfolge/kunden.notizvorlagen/" in r.url):
        seite.locator("#liste-pflegen tbody tr").first.locator(".reihenfolge-runter").click()
    texte = list(NotizVorlage.objects.order_by("reihenfolge").values_list("text", flat=True))
    assert texte == ["Muster zwei", "Muster eins"]


def test_links_zwei_listen_auf_einer_seite(angemeldet, admin, muster):
    from apps.links.models import Link, LinkGruppe

    _module("links")
    Link.objects.all().delete()
    LinkGruppe.objects.all().delete()
    a = LinkGruppe.objects.create(titel="Muster A")
    b = LinkGruppe.objects.create(titel="Muster B")
    for titel in ("Eins", "Zwei"):
        Link.objects.create(titel=titel, adresse="/kunden/", gruppe=a)
    seite = oeffnen(angemeldet, admin, reverse("links:liste"))
    gruppen = seite.locator('tbody[data-reihenfolge-adresse$="/links.gruppen/"]')
    with seite.expect_response(lambda r: "/reihenfolge/links.gruppen/" in r.url):
        gruppen.locator("tr").nth(1).locator(".reihenfolge-hoch").click()
    assert list(LinkGruppe.objects.values_list("pk", flat=True)) == [b.pk, a.pk]
    # Die Meldung steht unter der Liste, die gespeichert wurde
    rahmen = seite.locator(".tabelle-rahmen", has=gruppen)
    expect(rahmen.locator("xpath=following-sibling::*[1]")).to_have_text("Reihenfolge gespeichert.")
    links = seite.locator('tbody[data-reihenfolge-adresse$="/links.links/"]')
    with seite.expect_response(lambda r: "/reihenfolge/links.links/" in r.url):
        links.locator("tr").first.locator(".reihenfolge-runter").click()
    assert list(a.links.values_list("titel", flat=True)) == ["Zwei", "Eins"]
