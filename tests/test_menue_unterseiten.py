"""Menü links: Auf Unterseiten ohne eigenen Eintrag (Seite einer Person, Stundenkonto)
und Arbeitszeiten bleibt der Bereich offen, in dem man arbeitet – das Menü klappt nicht zu."""

import pytest
from django.test import RequestFactory
from django.urls import reverse

from apps.core.menue import menue
from apps.konten import rollen

pytestmark = pytest.mark.django_db


def _menue(benutzer, pfad):
    anfrage = RequestFactory().get(pfad)
    anfrage.user = benutzer
    return menue(anfrage)


def _flach(eintraege):
    for e in eintraege:
        yield e
        yield from _flach(e.get("kinder", []))


def _aktiv(bereiche):
    return [e["titel"] for b in bereiche for e in _flach(b["eintraege"]) if e["aktiv"]]


def _offen(bereiche):
    return [b["titel"] for b in bereiche if b["offen"]]


@pytest.mark.parametrize("name", ["personal:person", "personal:zeiten", "personal:urlaubsjahr"])
def test_seiten_einer_person_lassen_verein_offen(admin, name):
    bereiche = _menue(admin, reverse(name, args=[admin.pk]))
    assert _offen(bereiche) == ["Verein"]
    assert _aktiv(bereiche) == ["Verträge & Zeiten"]
    team = next(g for g in next(b for b in bereiche if b["titel"] == "Verein")["gruppen"]
                if g["titel"] == "Team")  # fmt: skip
    assert team["offen"]


def test_auch_ohne_verwaltung_der_mitarbeitenden(benutzer_mit_rolle):
    hr = benutzer_mit_rolle("hr", rollen.PERSONAL)
    bereiche = _menue(hr, reverse("personal:person", args=[hr.pk]))
    assert _aktiv(bereiche) == ["Verträge & Zeiten"]


def test_eigene_eintraege_gehen_weiter_vor(admin):
    # „Arbeitszeiterfassung“ liegt ebenfalls unter /personal/ und bleibt selbst aktiv
    assert _aktiv(_menue(admin, reverse("personal:arbeitszeit_einstellungen"))) == [
        "Arbeitszeiterfassung"
    ]
    assert _aktiv(_menue(admin, reverse("personal:liste"))) == ["Verträge & Zeiten"]


def test_startseite_oeffnet_nichts_fremdes(admin):
    assert _aktiv(_menue(admin, "/")) == ["Start"]
    assert _aktiv(_menue(admin, "/gibt-es-nicht/")) == []
