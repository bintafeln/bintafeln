"""Jede geeignete Liste lässt sich von selbst sortieren und ab zehn Zeilen durchsuchen
(``static/js/listen_selbst.js``); Listen mit eigener Reihenfolge und das Handbuch bleiben, wie
sie sind."""

import pytest
from django.urls import reverse

from apps.kunden.models import Ausgabestelle

pytestmark = pytest.mark.e2e


def test_liste_von_selbst_sortieren_und_suchen(angemeldet, admin, live_server):
    for nummer in (3, 11, 7, 1, 12, 5, 9, 2, 10, 4, 8, 6):
        Ausgabestelle.objects.create(name=f"Stelle {nummer:02d}")
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("kunden:ausgabestellen"))
    namen = seite.locator("main table.tabelle tbody tr:visible td:first-child")
    kopf = seite.locator("main table.tabelle thead").get_by_role("button", name="Ausgabestelle")
    kopf.click()
    assert namen.first.inner_text().strip() == "Stelle 01"
    kopf.click()
    assert namen.first.inner_text().strip() == "Stelle 12"
    # ab zehn Zeilen steht ein Suchfeld über der Liste; es blendet nur aus
    suche = seite.get_by_placeholder("In dieser Liste suchen …")
    suche.fill("stelle 07")
    seite.get_by_text("1 Treffer").wait_for()
    assert namen.count() == 1
    suche.fill("")
    assert namen.count() == 12


def test_sortierung_und_suche_bleiben_gemerkt(angemeldet, admin, live_server):
    """Wer eine Liste sortiert oder durchsucht, die Seite verlässt und zurückkommt, findet sie
    so vor, wie er sie verlassen hat."""
    for nummer in (3, 11, 7, 1, 12, 5, 9, 2, 10, 4, 8, 6):
        Ausgabestelle.objects.create(name=f"Stelle {nummer:02d}")
    seite = angemeldet(admin)
    liste = live_server.url + reverse("kunden:ausgabestellen")
    seite.goto(liste)
    namen = seite.locator("main table.tabelle tbody tr:visible td:first-child")
    kopf = seite.locator("main table.tabelle thead").get_by_role("button", name="Ausgabestelle")
    kopf.click()
    kopf.click()  # absteigend
    seite.goto(live_server.url + reverse("core:start"))
    seite.goto(liste)
    seite.locator("main table.tabelle thead th[aria-sort=descending]").wait_for()
    assert namen.first.inner_text().strip() == "Stelle 12"
    # auch der Suchtext steht wieder da und gilt
    seite.get_by_placeholder("In dieser Liste suchen …").fill("stelle 1")
    seite.get_by_text("4 Treffer").wait_for()
    seite.goto(live_server.url + reverse("core:start"))
    seite.goto(liste)
    seite.get_by_text("4 Treffer").wait_for()
    assert seite.get_by_placeholder("In dieser Liste suchen …").input_value() == "stelle 1"
    assert namen.first.inner_text().strip() == "Stelle 12"
    # geleert ist auch das vergessen
    seite.get_by_placeholder("In dieser Liste suchen …").fill("")
    seite.goto(liste)
    seite.locator("main table.tabelle thead th[aria-sort=descending]").wait_for()
    assert namen.count() == 12


def test_eigene_reihenfolge_und_handbuch_bleiben(angemeldet, admin, live_server):
    seite = angemeldet(admin)
    # Rollen haben ihre eigene Reihenfolge (Griff ⠿): hier wird nichts umsortiert
    seite.goto(live_server.url + reverse("konten:rollen"))
    seite.locator("main table.tabelle").first.wait_for()
    assert seite.locator("main table.tabelle button.sortieren").count() == 0
    seite.goto(live_server.url + reverse("core:hilfe"))
    seite.locator("main table.tabelle").first.wait_for()
    assert seite.locator("main button.sortieren").count() == 0
    assert seite.locator(".tabellen-suche-selbst").count() == 0
