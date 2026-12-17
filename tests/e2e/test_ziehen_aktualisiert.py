"""Seite herunterziehen und loslassen lädt sie neu (static/js/ziehen.js) – für Tablets im Vollbild,
wo es keinen Knopf zum Neuladen gibt."""

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]

ZIEHEN = """(weg) => {
    const ziel = document.querySelector("main") || document.body;
    const finger = (y) => [new Touch({identifier: 1, target: ziel, clientX: 200, clientY: y})];
    const los = (art, y) => ziel.dispatchEvent(new TouchEvent(art, {
        bubbles: true, cancelable: true, touches: art === "touchend" ? [] : finger(y),
        changedTouches: finger(y)}));
    los("touchstart", 100);
    for (let y = 120; y <= 100 + weg; y += 20) los("touchmove", y);
    window.__text = (document.querySelector(".ziehen-anzeige") || {}).textContent || "";
    los("touchend", 100 + weg);
}"""


@pytest.fixture
def tablet(browser, live_server, anmelden, admin):
    groesse = {"width": 820, "height": 1180}
    kontext = browser.new_context(base_url=live_server.url, locale="de-DE", has_touch=True,
                                  is_mobile=True, viewport=groesse)  # fmt: skip
    sitzung = anmelden(Client(), admin).cookies[settings.SESSION_COOKIE_NAME].value
    kontext.add_cookies([{"name": settings.SESSION_COOKIE_NAME, "value": sitzung,
                          "url": live_server.url}])  # fmt: skip
    seite = kontext.new_page()
    fehler = []
    seite.on("pageerror", lambda e: fehler.append(str(e)))
    yield seite
    kontext.close()
    assert not fehler


def test_herunterziehen_laedt_neu(tablet):
    seite = tablet
    adresse = reverse("core:start") + "?probe=1"
    seite.goto(adresse)
    seite.evaluate("() => { window.__alt = true; }")
    # kurz gezogen: nichts passiert
    seite.evaluate(ZIEHEN, 60)
    seite.wait_for_timeout(300)
    assert seite.evaluate("() => window.__alt") is True
    expect(seite.locator(".ziehen-anzeige")).to_have_count(0)
    # weit gezogen und losgelassen: dieselbe Adresse, frisch geladen
    seite.evaluate(ZIEHEN, 260)
    seite.wait_for_function("() => window.__alt === undefined")
    assert seite.url.endswith(adresse)


def test_nicht_mitten_in_der_seite_und_nicht_mit_ungespeicherten_eingaben(tablet):
    seite = tablet
    seite.goto(reverse("core:start"))
    seite.evaluate("""() => {
        window.__alt = true;
        const platz = document.createElement("div");
        platz.style.height = "3000px";
        document.body.appendChild(platz);
        window.scrollTo(0, 400);
    }""")
    seite.evaluate(ZIEHEN, 260)  # nicht ganz oben: gewöhnliches Rollen
    seite.wait_for_timeout(300)
    assert seite.evaluate("() => window.__alt") is True
    # ganz oben, aber in einem Formular steht etwas Ungespeichertes
    seite.evaluate("""() => {
        window.scrollTo(0, 0);
        const form = document.createElement("form");
        form.method = "post";
        form.innerHTML = '<input name="probe">';
        document.body.prepend(form);
        const feld = form.querySelector("input");
        feld.value = "halb getippt";
        feld.dispatchEvent(new Event("input", {bubbles: true}));
    }""")
    seite.evaluate(ZIEHEN, 260)
    seite.wait_for_timeout(300)
    assert seite.evaluate("() => window.__alt") is True
    assert "Erst speichern" in seite.evaluate("() => window.__text")
