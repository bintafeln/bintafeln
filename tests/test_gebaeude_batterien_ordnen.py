"""Modul Gebäude: Reihenfolge der Batterien auf der Seite ändern (Ziehen oder Pfeile)."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:batterien")
ORDNEN = reverse("gebaeude:batterien_ordnen")


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def batterie(name, raum="Büro", art=Geraet.Art.BATTERIE, reihenfolge=0):
    return Geraet.objects.create(kennung=f"sensor.{name.lower()}_batterie", name=name, raum=raum,
                                 zustand="50", art=art, anzeigen=True,
                                 reihenfolge=reihenfolge)  # fmt: skip


def namen():
    return [(raum, [g.name for g in liste]) for raum, liste in ablauf.batterien()]


def test_neue_reihenfolge_wird_gespeichert(admin_client):
    a, b, c = batterie("Anna"), batterie("Berta"), batterie("Carla")
    assert namen() == [("Büro", ["Anna", "Berta", "Carla"])]
    antwort = admin_client.post(ORDNEN, {"geraet": [c.pk, a.pk, b.pk]})
    assert antwort.status_code == 204
    assert namen() == [("Büro", ["Carla", "Anna", "Berta"])]
    assert list(Geraet.objects.order_by("reihenfolge").values_list("reihenfolge", flat=True)) == [
        10, 20, 30,
    ]  # fmt: skip


def test_nur_batterien_werden_umgestellt(admin_client):
    a = batterie("Anna")
    licht = batterie("Licht", art=Geraet.Art.LICHT, reihenfolge=5)
    admin_client.post(ORDNEN, {"geraet": [licht.pk, a.pk]})
    licht.refresh_from_db()
    assert licht.reihenfolge == 5


def test_unsinn_wird_abgelehnt(admin_client):
    assert admin_client.post(ORDNEN, {"geraet": ["x"]}).status_code == 400
    assert admin_client.get(ORDNEN).status_code == 405


def test_nur_mit_recht_einrichten(client, anmelden, benutzer_mit_rolle, recht_geben):
    a, b = batterie("Anna"), batterie("Berta")
    recht_geben(rollen.BUERO, "gebaeude.sehen")
    c = anmelden(client, benutzer_mit_rolle("bea", rollen.BUERO))
    assert c.post(ORDNEN, {"geraet": [b.pk, a.pk]}).status_code == 403
    assert namen() == [("Büro", ["Anna", "Berta"])]
    # wer nur sehen darf, bekommt keinen Knopf und kein Skript
    html = c.get(SEITE).content.decode()
    assert "Reihenfolge ändern" not in html and "batterien_ordnen.js" not in html


def test_knopf_fuer_admin(admin_client):
    batterie("Anna")
    html = admin_client.get(SEITE).content.decode()
    assert 'id="batterien-ordnen-knopf"' in html and "batterien_ordnen.js" in html
    assert f'data-ordnen-url="{ORDNEN}"' in html and "[!this.classList.contains('ordnen')]" in html
