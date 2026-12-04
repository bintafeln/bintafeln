"""Seite „Home Assistant und Geräte“: Schlüssel-Knöpfe eingeklappt, Geräte in der gespeicherten
Reihenfolge mit ↑/↓. Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Geraet

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:einrichten")


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def test_ohne_schluessel_steht_der_knopf_offen(admin_client):
    html = admin_client.get(SEITE).content.decode()
    assert ">Schlüssel erzeugen</button>" in html
    assert "Schlüssel ersetzen oder sperren" not in html


def test_mit_schluessel_sind_die_knoepfe_eingeklappt(admin_client):
    ablauf.schluessel_neu()
    html = admin_client.get(SEITE).content.decode()
    klappe = html.split('<details class="schluessel-aendern">')[1].split("</details>")[0]
    assert "<summary>Schlüssel ersetzen oder sperren</summary>" in klappe
    assert "Neuen Schlüssel erzeugen" in klappe and "Schlüssel sperren" in klappe
    assert klappe.count("return confirm(") == 2
    assert html.count('name="schluessel"') == 2  # nirgends sonst ein Knopf dafür


def test_geraete_in_gespeicherter_reihenfolge_mit_pfeilen(admin_client):
    Geraet.objects.create(kennung="switch.muster_b", name="B", raum="Aaa", reihenfolge=20)
    Geraet.objects.create(kennung="switch.muster_a", name="A", raum="Zzz", reihenfolge=10)
    html = admin_client.get(SEITE).content.decode()
    assert "<tbody data-reihenfolge>" in html
    assert html.index("switch.muster_a") < html.index("switch.muster_b")  # nicht nach Raum
    assert 'class="reihenfolge-spalte"' in html
