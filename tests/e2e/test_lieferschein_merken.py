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


def test_ziffernfeld_statt_tastatur_bei_fingerbedienung(angemeldet, admin, browser, live_server):
    """Am Handy und Tablet füllt ein eigenes Ziffernfeld die Mengen (static/js/ziffernfeld.js): Das
    Feld bekommt nie den Fokus, die Seite rollt nicht, die Eingaben werden gemerkt. Mit Maus gibt es
    das Ziffernfeld nicht."""
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    station = Station.objects.create(kennung="M-8", name="Beispielmarkt", strasse="Musterweg",
                                     hausnummer="1", plz="12345", ort="Musterstadt")  # fmt: skip
    adresse = live_server.url + reverse("touren:lieferschein", args=[station.pk])
    seite = angemeldet(admin)
    seite.goto(adresse)
    obst = seite.get_by_label("Obst/Gemüse: Menge")
    expect(obst).to_be_editable()
    obst.click()
    expect(seite.locator(".ziffernfeld")).to_have_count(0)

    kontext = browser.new_context(
        locale="de-DE", viewport={"width": 390, "height": 700}, has_touch=True, is_mobile=True,
        storage_state=seite.context.storage_state(),
    )  # fmt: skip
    try:
        handy = kontext.new_page()
        fehler = []
        handy.on("pageerror", lambda e: fehler.append(str(e)))
        handy.goto(adresse)
        obst = handy.get_by_label("Obst/Gemüse: Menge")
        block = handy.locator(".ziffernfeld")
        obst.scroll_into_view_if_needed()
        oben = handy.evaluate("window.scrollY")
        obst.tap()
        expect(block).to_be_visible()
        expect(block.locator(".ziffern-titel")).to_have_text("Obst/Gemüse")
        for zeichen in ["4", ",", "5", ",", "7"]:
            block.get_by_role(
                "button", name="Komma" if zeichen == "," else zeichen, exact=True
            ).tap()
        expect(obst).to_have_value("4,57")
        block.get_by_role("button", name="Letzte Ziffer löschen").tap()
        expect(obst).to_have_value("4,5")
        expect(block.locator(".ziffern-wert")).to_have_text("4,5")
        # das Feld hat nie den Fokus, die Seite steht
        assert handy.evaluate("document.activeElement === document.body")
        block.get_by_role("button", name="Nächstes Feld ↓").tap()
        zweites = handy.locator(".ls-zeile input").nth(1)
        expect(block.locator(".ziffern-titel")).to_have_text(
            handy.locator(".ls-zeile label").nth(1).inner_text()
        )
        expect(zweites).to_have_class(re.compile("ziffern-aktiv"))
        block.get_by_role("button", name="2", exact=True).tap()
        expect(zweites).to_have_value("2")
        block.get_by_role("button", name="Fertig").tap()
        expect(block).to_be_hidden()
        assert handy.evaluate("window.scrollY") == oben
        # gemerkt wie getippt: nach dem Neuladen steht alles wieder da
        handy.reload()
        expect(handy.get_by_label("Obst/Gemüse: Menge")).to_have_value("4,5")
        expect(handy.locator(".ls-zeile input").nth(1)).to_have_value("2")
        # Tippen auf ein anderes Feld schließt das Ziffernfeld
        handy.get_by_label("Obst/Gemüse: Menge").tap()
        expect(handy.locator(".ziffernfeld")).to_be_visible()
        handy.get_by_label("Anmerkung").tap()
        expect(handy.locator(".ziffernfeld")).to_be_hidden()
        assert not fehler, fehler
    finally:
        kontext.close()


def test_kilometerstand_mit_ziffernfeld(angemeldet, admin, browser, live_server):
    """Auch der Kilometerstand kommt bei Fingerbedienung über das Ziffernfeld – ohne Komma, und ein
    leeres Pflichtfeld schickt das Formular nicht ab, sondern öffnet das Ziffernfeld."""
    from apps.touren import ablauf
    from apps.touren.models import Fahrt, Fahrzeug, Tour

    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    station = Station.objects.create(kennung="M-9", name="Beispielmarkt", strasse="Musterweg",
                                     hausnummer="1", plz="12345", ort="Musterstadt")  # fmt: skip
    tour = Tour.objects.create(name="Tour 1")
    ablauf.halt_anhaengen(tour, station)
    Fahrzeug.objects.create(name="Transporter")
    seite = angemeldet(admin)
    kontext = browser.new_context(
        locale="de-DE", viewport={"width": 390, "height": 700}, has_touch=True, is_mobile=True,
        storage_state=seite.context.storage_state(),
    )  # fmt: skip
    try:
        handy = kontext.new_page()
        fehler = []
        handy.on("pageerror", lambda e: fehler.append(str(e)))
        handy.goto(live_server.url + reverse("touren:fahren", args=[tour.pk]))
        handy.get_by_label("Fahrzeug").select_option(label="Transporter")
        block = handy.locator(".ziffernfeld")
        # leer abschicken: bleibt auf der Seite, das Ziffernfeld geht auf
        handy.get_by_role("button", name="Fahrt beginnen", exact=True).tap()
        expect(block).to_be_visible()
        expect(block.locator(".ziffern-hinweis")).to_be_visible()
        expect(block.get_by_role("button", name="Komma")).to_be_disabled()
        assert not Fahrt.objects.exists()
        for z in "1234":
            block.get_by_role("button", name=z, exact=True).tap()
        expect(handy.get_by_label("Kilometerstand bei Abfahrt")).to_have_value("1234")
        block.get_by_role("button", name="Fertig").tap()
        handy.get_by_role("button", name="Fahrt beginnen", exact=True).tap()
        expect(handy.locator("section.karte").first).to_contain_text("Unterwegs")
        assert Fahrt.objects.get(tour=tour).km_start == 1234
        assert not fehler, fehler
    finally:
        kontext.close()
