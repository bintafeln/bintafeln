"""Modul Gebäude: Zeit der letzten Änderung bei Fenstern und Türen (ADR 0228, Ergänzung) – nur
mit dem eigenen Recht `gebaeude.fenster_zeit`. Alle Daten sind erfunden."""

from datetime import datetime

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Geraet
from apps.konten import rechte, rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:fenster")
KENNUNG = "binary_sensor.fenster_buero"


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def melden(zustand, jetzt, monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: jetzt)
    ablauf.melden([{"id": KENNUNG, "name": "Fenster Büro", "zustand": zustand,
                    "klasse": "window"}])  # fmt: skip
    return Geraet.objects.get(kennung=KENNUNG)


def zeit(stunde, minute=0):
    return timezone.make_aware(datetime(2026, 12, 4, stunde, minute))


def test_nur_ein_wechsel_setzt_die_zeit(monkeypatch):
    assert melden("off", zeit(8), monkeypatch).geaendert_am == zeit(8)  # neu: erster Stand
    assert melden("off", zeit(9), monkeypatch).geaendert_am == zeit(8)  # gleich: bleibt
    g = melden("on", zeit(10, 15), monkeypatch)
    assert (g.geaendert_am, g.gemeldet_am) == (zeit(10, 15), zeit(10, 15))
    assert melden("on", zeit(11), monkeypatch).geaendert_am == zeit(10, 15)


def test_zeit_nur_mit_recht(benutzer_mit_rolle, anmelden, recht_geben, admin_client):
    Geraet.objects.create(kennung=KENNUNG, name="Fenster Büro", zustand="on", anzeigen=True,
                          art=Geraet.Art.FENSTER, werte={"klasse": "window"},
                          geaendert_am=zeit(10, 15))  # fmt: skip
    ohne = Geraet.objects.create(kennung="binary_sensor.tuer_hof", name="Tür Hof", zustand="off",
                                 anzeigen=True, art=Geraet.Art.FENSTER)  # fmt: skip
    assert ohne.geaendert_am is None
    html = admin_client.get(SEITE).content.decode()
    assert html.count('class="fenster-zeit"') == 1  # ohne bekannte Zeit steht nichts
    assert "seit 04.12.2026, 10:15 Uhr" in html
    c = anmelden(Client(), benutzer_mit_rolle("buero", rollen.BUERO))
    recht_geben(rollen.BUERO, "gebaeude.fenster")
    html = c.get(SEITE).content.decode()
    assert "Fenster Büro" in html and "fenster-zeit" not in html
    recht_geben(rollen.BUERO, "gebaeude.fenster_zeit")
    assert "seit 04.12.2026, 10:15 Uhr" in c.get(SEITE).content.decode()


def test_recht_hat_keine_rolle_ausser_admin():
    assert "gebaeude.fenster_zeit" in rechte.ALLE
    for rolle, vorgabe in rechte.VORGABEN.items():
        assert "gebaeude.fenster_zeit" not in vorgabe, rolle
