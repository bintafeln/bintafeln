"""Jede Seite: Lädt ein Bereich oberhalb dessen nach, was man gerade sieht, bleibt die Seite stehen
– ohne dass der Bereich dafür gekennzeichnet sein muss. Ein Bereich, den man gerade ansieht (die
Treffer einer Suche), wird nicht ausgeglichen."""

from django.urls import reverse

AUFBAU = """
document.documentElement.style.overflowAnchor = 'none';
document.body.style.overflowAnchor = 'none';
const haupt = document.querySelector('main');
haupt.innerHTML = '<div id="oben" style="height:400px">oben</div>'
  + '<div id="liste" style="height:3000px"><p id="zeile" style="margin-top:900px">Zeile</p></div>';
"""
TAUSCH = "(a) => htmx.ajax('GET', '/probe-' + a + '/', {target: '#' + a, swap: 'outerHTML'})"


def _antworten(seite, kennung, hoehe):
    """Die nachgeladene Antwort kommt aus dem Test – es geht nur um das Verhalten der Seite."""
    seite.route(
        f"**/probe-{kennung}/",
        lambda route: route.fulfill(
            content_type="text/html", body=f'<div id="{kennung}" style="height:{hoehe}px">neu</div>'
        ),
    )


def test_bereich_oberhalb_laedt_nach_seite_bleibt_stehen(angemeldet, admin):
    seite = angemeldet(admin)
    seite.goto(reverse("core:start"))
    seite.evaluate(AUFBAU)
    zeile = seite.locator("#zeile")
    zeile.scroll_into_view_if_needed()
    assert seite.evaluate("document.getElementById('oben').getBoundingClientRect().bottom") < 0
    vorher = zeile.bounding_box()["y"]
    _antworten(seite, "oben", 40)
    seite.evaluate(TAUSCH, "oben")
    seite.wait_for_function("document.getElementById('oben').textContent === 'neu'")
    seite.wait_for_timeout(300)
    assert abs(zeile.bounding_box()["y"] - vorher) < 3


def test_bereich_den_man_ansieht_wird_nicht_ausgeglichen(angemeldet, admin):
    seite = angemeldet(admin)
    seite.goto(reverse("core:start"))
    seite.evaluate(AUFBAU)
    seite.evaluate("window.scrollTo(0, document.getElementById('liste').offsetTop + 200)")
    vorher = seite.evaluate("window.scrollY")
    _antworten(seite, "liste", 2500)
    seite.evaluate(TAUSCH, "liste")  # die Liste selbst wird ausgetauscht
    seite.wait_for_function("document.getElementById('liste').textContent === 'neu'")
    seite.wait_for_timeout(300)
    assert abs(seite.evaluate("window.scrollY") - vorher) < 3
