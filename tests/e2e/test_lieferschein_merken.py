"""Lieferschein: Das Gerät merkt sich die Eingaben, bis er abgeschickt ist
(static/js/lieferschein_merken.js)."""

import re

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.touren import ablauf
from apps.touren.models import Lieferschein, Station, Tour

pytestmark = pytest.mark.e2e


def test_eingaben_bleiben_bis_zum_abschicken(angemeldet, admin, live_server):
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    station = Station.objects.create(kennung="M-1", name="Beispielmarkt", strasse="Musterweg",
                                     hausnummer="1", plz="12345", ort="Musterstadt")  # fmt: skip
    tour = Tour.objects.create(name="Tour 1")
    ablauf.halt_anhaengen(tour, station)
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 390, "height": 800})
    tourseite = live_server.url + reverse("touren:fahren", args=[tour.pk])
    seite.goto(tourseite)
    seite.get_by_role("link", name="📝 Lieferschein ausfüllen").click()
    hinweis = seite.locator("#lieferschein-gemerkt")
    expect(hinweis).to_be_hidden()
    seite.get_by_label("Obst/Gemüse: Menge").fill("4")
    seite.get_by_label("Backwaren: Menge").fill("2,5")
    seite.get_by_label("Backwaren: Einheit").select_option("kg")
    seite.get_by_label("Abgabe").check()
    seite.get_by_label("Anmerkung").fill("zwei Kisten beschädigt")

    # zurück zur Tour und wieder hinein: alles steht noch da
    seite.goto(tourseite)
    seite.get_by_role("link", name="📝 Lieferschein ausfüllen").click()
    expect(seite.get_by_label("Obst/Gemüse: Menge")).to_have_value("4")
    expect(seite.get_by_label("Backwaren: Menge")).to_have_value("2,5")
    expect(seite.get_by_label("Backwaren: Einheit")).to_have_value("kg")
    expect(seite.get_by_label("Abgabe")).to_be_checked()
    expect(seite.get_by_label("Anmerkung")).to_have_value("zwei Kisten beschädigt")
    expect(hinweis).to_be_visible()

    # „Leeren“ wirft die gemerkten Eingaben weg – auch nach dem Neuladen
    seite.get_by_role("button", name="Leeren").click()
    expect(seite.get_by_label("Obst/Gemüse: Menge")).to_have_value("")
    expect(seite.get_by_label("Abholung")).to_be_checked()
    seite.reload()
    expect(seite.get_by_label("Obst/Gemüse: Menge")).to_have_value("")
    expect(hinweis).to_be_hidden()

    # ohne Unterschrift abgeschickt: Fehler, die Eingaben bleiben gemerkt
    seite.get_by_label("Obst/Gemüse: Menge").fill("7")
    seite.get_by_role("button", name="Unterschreiben und abschicken").click()
    expect(seite.get_by_role("alert")).to_contain_text("Bitte im Feld unterschreiben")
    seite.goto(tourseite)
    seite.get_by_role("link", name="📝 Lieferschein ausfüllen").click()
    expect(seite.get_by_label("Obst/Gemüse: Menge")).to_have_value("7")

    # unterschrieben und abgeschickt: Der nächste Lieferschein beginnt leer
    flaeche = seite.locator("#unterschrift-flaeche")
    flaeche.scroll_into_view_if_needed()
    kasten = flaeche.bounding_box()
    seite.mouse.move(kasten["x"] + 30, kasten["y"] + 60)
    seite.mouse.down()
    seite.mouse.move(kasten["x"] + 200, kasten["y"] + 90, steps=8)
    seite.mouse.up()
    seite.get_by_role("button", name="Unterschreiben und abschicken").click()
    expect(seite).to_have_url(re.compile(rf"/touren/tour/{tour.pk}/"))
    assert [p.menge_text for p in Lieferschein.objects.get().positionen.all()] == ["7 Kisten"]
    seite.goto(live_server.url + reverse("touren:lieferschein", args=[station.pk])
               + f"?tour={tour.pk}")  # fmt: skip
    expect(seite.get_by_label("Obst/Gemüse: Menge")).to_have_value("")
    expect(hinweis).to_be_hidden()


def test_platz_unter_dem_lieferschein_bei_fingerbedienung(angemeldet, admin, browser, live_server):
    """Am Handy und Tablet ist unter dem Formular Platz frei: Das Gerät muss die Seite für die
    Tastatur nicht bis ans Seitenende schieben. Mit Maus gibt es den Platz nicht."""
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    station = Station.objects.create(kennung="M-9", name="Beispielmarkt", strasse="Musterweg",
                                     hausnummer="1", plz="12345", ort="Musterstadt")  # fmt: skip
    adresse = live_server.url + reverse("touren:lieferschein", args=[station.pk])
    seite = angemeldet(admin)
    seite.goto(adresse)
    expect(seite.locator(".tastatur-platz")).to_be_hidden()

    kontext = browser.new_context(
        locale="de-DE", viewport={"width": 390, "height": 700}, has_touch=True, is_mobile=True,
        storage_state=seite.context.storage_state(),
    )  # fmt: skip
    try:
        handy = kontext.new_page()
        handy.goto(adresse)
        platz = handy.locator(".tastatur-platz").bounding_box()
        assert platz and platz["height"] >= 0.6 * 700
        # unter dem letzten Mengenfeld ist mehr als ein Bildschirm Seite
        unter = handy.evaluate(
            "() => { const f = [...document.querySelectorAll('.ls-zeile input')].pop();"
            " const unten = f.getBoundingClientRect().bottom + scrollY;"
            " return document.documentElement.scrollHeight - unten; }"
        )
        assert unter > 700
    finally:
        kontext.close()
