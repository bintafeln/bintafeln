"""Stationsliste: nach Kette filtern und die Spalte „Kette“."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.touren.models import Station
from apps.touren.views import ketten

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()


@pytest.fixture
def buero(client, admin, benutzer_mit_rolle, anmelden):
    return anmelden(client, benutzer_mit_rolle("bea", "Büro"))


def _station(name, kette=""):
    return Station.objects.create(
        name=name, kennung=f"T-{name}", kette=kette, strasse="Musterweg", hausnummer="1",
        plz="12345", ort="Musterstadt",
    )  # fmt: skip


def _namen(antwort):
    return [s.name for s in antwort.context["stationen"]]


def test_ketten_ohne_doppelte_schreibweisen():
    _station("Markt Nord", "Musterkauf")
    _station("Markt Süd", "MUSTERKAUF")
    _station("Bäckerei", "Brotecke")
    _station("Hofladen")
    assert ketten() == ["Brotecke", "Musterkauf"]


def test_filter_nach_kette_und_ohne_kette(buero):
    _station("Markt Nord", "Musterkauf")
    _station("Markt Süd", "musterkauf")
    _station("Bäckerei", "Brotecke")
    _station("Hofladen")
    url = reverse("touren:stationen")
    antwort = buero.get(url, {"kette": "Musterkauf"})
    assert sorted(_namen(antwort)) == ["Markt Nord", "Markt Süd"]
    inhalt = antwort.content.decode()
    assert 'name="kette"' in inhalt and ">Kette</button>" in inhalt
    antwort = buero.get(url, {"kette": "-"})
    assert "Hofladen" in _namen(antwort) and "Bäckerei" not in _namen(antwort)
    assert {"Markt Nord", "Bäckerei", "Hofladen"} <= set(_namen(buero.get(url, {"kette": ""})))
