"""Lange Auswahllisten haben überall ein Suchfeld (static/js/suchwahl.js) – auch am Tablet. Daten
erfunden."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.touren.models import Station

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]
NEU = reverse("touren:schliesszeit_neu")


def _stationen():
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    for i in range(12):
        Station.objects.create(name=f"Markt Muster {i:02d}", kennung=f"M-{i:02d}")
    return Station.objects.create(name="Grundschule im Musterrott", kennung="G-01")


def test_station_mitten_im_namen_suchen(angemeldet, admin):
    schule = _stationen()
    seite = angemeldet(admin)
    seite.goto(NEU)
    feld = seite.locator("#id_station")
    feld.click()
    suche = seite.locator(".suchwahl-suche")
    expect(suche).to_be_focused()
    suche.fill("rott")
    treffer = seite.locator(".suchwahl-liste li:visible")
    expect(treffer).to_have_count(1)
    expect(treffer).to_have_text("Grundschule im Musterrott")
    suche.press("Enter")
    expect(seite.locator(".suchwahl")).to_have_count(0)
    expect(feld).to_have_value(str(schule.pk))


def test_kurze_auswahl_bleibt_wie_sie_ist(angemeldet, admin):
    """Unter zehn Einträgen klappt die gewohnte Liste des Browsers auf; ``data-ohne-suchwahl`` nimmt
    auch eine lange Auswahl aus."""
    _stationen()
    seite = angemeldet(admin)
    seite.goto(NEU)
    seite.evaluate(
        """() => {
          const kurz = document.createElement("select");
          kurz.id = "kurz";
          for (let i = 0; i < 9; i++) kurz.add(new Option("Eintrag " + i, i));
          document.querySelector("main").prepend(kurz);
          const station = document.getElementById("id_station");
          station.removeAttribute("data-suchwahl");
          station.setAttribute("data-ohne-suchwahl", "");
        }"""
    )
    seite.locator("#kurz").focus()
    seite.keyboard.press("e")
    expect(seite.locator(".suchwahl")).to_have_count(0)
    seite.locator("#id_station").focus()
    seite.keyboard.press("g")
    expect(seite.locator(".suchwahl")).to_have_count(0)


def test_am_tablet_antippen_oeffnet_die_suche(browser, live_server, anmelden, admin):
    """Fingerbedienung: Antippen öffnet die Liste mit Suchfeld oben am Bildschirm statt der Liste
    des Geräts; die Tastatur (ändert nur die Höhe) und das Rollen der Seite schließen sie nicht."""
    from django.conf import settings
    from django.test import Client

    schule = _stationen()
    kontext = browser.new_context(
        base_url=live_server.url,
        locale="de-DE",
        has_touch=True,
        is_mobile=True,
        viewport={"width": 820, "height": 1180},
    )
    try:
        sitzung = anmelden(Client(), admin).cookies[settings.SESSION_COOKIE_NAME].value
        kontext.add_cookies([{"name": settings.SESSION_COOKIE_NAME, "value": sitzung,
                              "url": live_server.url}])  # fmt: skip
        seite = kontext.new_page()
        fehler = []
        seite.on("pageerror", lambda e: fehler.append(str(e)))
        seite.goto(NEU)
        feld = seite.locator("#id_station")
        feld.tap()
        kasten = seite.locator(".suchwahl")
        expect(kasten).to_be_visible()
        expect(kasten).to_have_class("suchwahl suchwahl-oben")
        assert kasten.bounding_box()["y"] < 20
        seite.set_viewport_size({"width": 820, "height": 700})  # die Tastatur kommt
        seite.evaluate("() => window.scrollBy(0, 40)")
        expect(kasten).to_be_visible()
        seite.locator(".suchwahl-suche").fill("muster rott")
        seite.locator(".suchwahl-liste li:visible").tap()
        expect(kasten).to_have_count(0)
        expect(feld).to_have_value(str(schule.pk))
        assert not fehler
    finally:
        kontext.close()


def test_am_tablet_kein_zweites_menue(live_server, admin, browser, anmelden):
    """Ein Tablet mit Tastatur oder Maus gilt nicht als reine Fingerbedienung. Nach der Wahl darf
    das Feld dort trotzdem nicht den Fokus bekommen – sonst klappt das Gerät seine eigene Liste
    mit dem alten Eintrag auf."""
    from django.conf import settings
    from django.test import Client

    schule = _stationen()
    kontext = browser.new_context(base_url=live_server.url, locale="de-DE", has_touch=True)
    try:
        sitzung = anmelden(Client(), admin).cookies[settings.SESSION_COOKIE_NAME].value
        kontext.add_cookies(
            [{"name": settings.SESSION_COOKIE_NAME, "value": sitzung, "url": live_server.url}]
        )
        seite = kontext.new_page()
        seite.goto(NEU)
        assert seite.evaluate("navigator.maxTouchPoints") > 0
        feld = seite.locator("#id_station")
        feld.click()
        seite.locator(".suchwahl-suche").fill("rott")
        seite.locator(".suchwahl-liste li:visible").click()
        expect(seite.locator(".suchwahl")).to_have_count(0)
        expect(feld).to_have_value(str(schule.pk))
        expect(feld).not_to_be_focused()
    finally:
        kontext.close()
