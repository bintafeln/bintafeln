"""Kopf-Suche: Jeder Bereich der Trefferliste hat seine eigene Farbe (ADR 0040)."""

import os

import pytest
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.kunden.models import Haushalt, Person

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _daten():
    for i in range(8):
        h = Haushalt.objects.create(kundennummer=f"0010{i}", ort="Musterstadt")
        Person.objects.create(
            haushalt=h, ist_hauptperson=True, vorname=f"Eva{i}", nachname="Muster"
        )
    Adresse.objects.create(nachname="Muster", vorname="Paula")
    Adresse.objects.create(nachname="Musterfrau", vorname="Erika")


def _helligkeit(farbe):
    """Relative Helligkeit einer Farbe „rgb(r, g, b)“ (WCAG)."""
    teile = [int(t) / 255 for t in farbe[farbe.index("(") + 1 : farbe.index(")")].split(",")[:3]]
    linear = [t / 12.92 if t <= 0.03928 else ((t + 0.055) / 1.055) ** 2.4 for t in teile]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.parametrize("darstellung", ["hell", "dunkel"])
def test_bereiche_der_suchliste_farbig(angemeldet, admin, darstellung):
    _daten()
    admin.darstellung = darstellung
    admin.save()
    seite = angemeldet(admin)
    seite.goto("/")
    seite.fill("#kopf-suche", "muster")
    gruppen = seite.locator("#kopf-suche-liste .suche-gruppe")
    expect(gruppen.first).to_be_visible()
    assert gruppen.count() >= 2
    farben = []
    for i in range(gruppen.count()):
        band = gruppen.nth(i).locator(".suche-bereich")
        farbe = band.evaluate("e => getComputedStyle(e).backgroundColor")
        schrift = band.evaluate("e => getComputedStyle(e).color")
        assert schrift == "rgb(255, 255, 255)"
        # weiße Schrift auf dem Band: mindestens 4,5 : 1
        assert 1.05 / (_helligkeit(farbe) + 0.05) >= 4.5, farbe
        streifen = (
            gruppen.nth(i).locator("a").first.evaluate("e => getComputedStyle(e).borderLeftColor")
        )
        assert streifen == farbe
        farben.append(farbe)
    assert len(set(farben)) == len(farben)  # jeder Bereich eine andere Farbe
    # beim Rollen bleibt die Überschrift des Bereichs oben in der Liste stehen
    liste = seite.locator("#kopf-suche-liste .suche-liste")
    if liste.evaluate("e => e.scrollHeight > e.clientHeight"):
        liste.evaluate("e => { e.scrollTop = 60; }")
        oben = liste.evaluate("e => e.getBoundingClientRect().top")
        band = gruppen.first.locator(".suche-bereich").evaluate(
            "e => e.getBoundingClientRect().top"
        )
        assert abs(band - oben) <= 2
    ziel = os.environ.get("BINTAFELN_SUCHE_BILD")
    if ziel:
        seite.screenshot(path=f"{ziel}-{darstellung}.png")
