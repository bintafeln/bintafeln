"""Bereiche, die sich von selbst erneuern, werden nur ausgetauscht, wenn sich etwas geändert hat
(``static/js/ruhig.js``) – sonst blitzt die Seite alle paar Sekunden."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import Geraet

pytestmark = pytest.mark.e2e


def test_schranke_blitzt_nicht(angemeldet, admin, live_server):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    tor = Geraet.objects.create(kennung="button.muster_tor", name="Hoftor Muster",
                                art=Geraet.Art.TASTE, anzeigen=True, schaltbar=True,
                                schalterseite=Geraet.Schalterseite.SCHRANKE)  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("gebaeude:schranke"))
    karte = seite.locator(".schranke-karte")
    karte.evaluate("el => el.setAttribute('data-marke', 'steht')")

    def abfrage(antwort):
        return antwort.request.headers.get("hx-request") == "true" and "/schranke" in antwort.url

    # zwei Abfragen ohne Neues: derselbe Baustein steht noch da, nichts wurde neu aufgebaut
    for _ in range(2):
        with seite.expect_response(abfrage, timeout=15000):
            pass
    seite.wait_for_timeout(300)
    assert karte.get_attribute("data-marke") == "steht"
    # ändert sich etwas, kommt es an
    tor.name = "Hoftor Neu"
    tor.save()
    seite.get_by_role("heading", name="Hoftor Neu").wait_for(timeout=15000)
    assert karte.get_attribute("data-marke") is None
    # und danach ist wieder Ruhe
    karte.evaluate("el => el.setAttribute('data-marke', 'steht')")
    with seite.expect_response(abfrage, timeout=15000):
        pass
    seite.wait_for_timeout(300)
    assert karte.get_attribute("data-marke") == "steht"
