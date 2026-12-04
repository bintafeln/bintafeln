"""„Touren heute“: Beim Überfahren einer Tourkarte erscheinen ihre Stationen, sonst nicht."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from tests.e2e.test_hilfe_bilder_module import _module, oeffnen

pytestmark = pytest.mark.e2e


def test_stationen_beim_ueberfahren(angemeldet, admin, muster):
    from apps.touren import ablauf
    from apps.touren.models import Station, Tour

    _module("touren")
    t = Tour.objects.create(name="Westtour", fahrtage="Mo, Di, Mi, Do, Fr, Sa, So")
    for nr, strasse in ((1, "Ahornweg"), (2, "Birkenstraße")):
        s = Station.objects.create(kennung=f"P-{nr}", name=f"Markt {nr}", strasse=strasse,
                                   hausnummer=str(nr), plz="12345", ort="Musterstadt")  # fmt: skip
        ablauf.halt_anhaengen(t, s)
    seite = oeffnen(angemeldet, admin, reverse("touren:heute"))
    karte = seite.locator(".tour-karte", has_text="Westtour")
    popup = karte.locator(".tour-popup")
    expect(popup).to_be_hidden()
    karte.locator("h2").hover()
    expect(popup).to_be_visible()
    expect(popup).to_contain_text("Markt 1")
    expect(popup).to_contain_text("Birkenstraße 2")
    seite.mouse.move(0, 0)
    expect(popup).to_be_hidden()


def test_ganze_tour_ohne_scrollen(angemeldet, admin, muster):
    """Auch eine lange Tour steht vollständig im Feld – kein Scrollbalken darin."""
    from apps.touren import ablauf
    from apps.touren.models import Station, Tour

    _module("touren")
    t = Tour.objects.create(name="Langtour", fahrtage="Mo, Di, Mi, Do, Fr, Sa, So")
    for nr in range(1, 21):
        s = Station.objects.create(kennung=f"L-{nr}", name=f"Laden {nr}", strasse="Lindenweg",
                                   hausnummer=str(nr), plz="12345", ort="Musterstadt")  # fmt: skip
        ablauf.halt_anhaengen(t, s)
    seite = oeffnen(angemeldet, admin, reverse("touren:heute"))
    karte = seite.locator(".tour-karte", has_text="Langtour")
    karte.locator("h2").hover()
    popup = karte.locator(".tour-popup")
    expect(popup).to_contain_text("Laden 20")
    assert popup.evaluate("e => e.scrollHeight <= e.clientHeight + 1")
