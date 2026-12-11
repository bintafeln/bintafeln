"""Dauerspender einlesen im Browser: „Alle streichen“ setzt und entfernt alle Haken (ADR 0272)."""

from decimal import Decimal

import pytest
from playwright.sync_api import expect

from tests.test_dauerspender import _mappe, _person

pytestmark = pytest.mark.e2e


def test_alle_streichen_auf_einmal(angemeldet, admin, tmp_path):
    from apps.adressen.models import Bankverbindung

    _person("Max", "Probe")
    for vorname, nachname in (("Willi", "Weg"), ("Berta", "Bleibt")):
        Bankverbindung.objects.create(adresse=_person(vorname, nachname), abo="monat",
                                      abo_betrag=Decimal("5.00"))  # fmt: skip
    datei = tmp_path / "liste.xlsx"
    datei.write_bytes(_mappe(monat=[("Probe, Max", [10] * 12)]))
    seite = angemeldet(admin)
    seite.goto("/adressen/dauerspender/einlesen/")
    seite.locator('input[type="file"]').set_input_files(str(datei))
    seite.get_by_role("button", name="Ansehen").click()
    haken = seite.locator('input[name="kein_abo"]')
    expect(haken).to_have_count(2)
    alle = seite.get_by_label("Alle streichen")
    expect(alle).to_be_checked()
    alle.uncheck()
    expect(haken.nth(0)).not_to_be_checked()
    expect(haken.nth(1)).not_to_be_checked()
    alle.check()
    expect(haken.nth(0)).to_be_checked()
    expect(haken.nth(1)).to_be_checked()
    alle.uncheck()
    seite.get_by_role("button", name="Eintragen").click()
    expect(seite.get_by_role("heading", name="Dauerspender", exact=True)).to_be_visible()
    assert Bankverbindung.objects.filter(abo="monat").count() == 3  # niemand gestrichen
