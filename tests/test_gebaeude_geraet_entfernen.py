"""Modul Gebäude: ein gemeldetes Gerät aus der Liste entfernen (Papierkorb). Erfundene Daten."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.gebaeude.models import Auftrag, BatterieRuhe, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
EINRICHTEN = reverse("gebaeude:einrichten")


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def handy():
    return Geraet.objects.create(kennung="sensor.muster_handy_batterie", name="Handy Batterie",
                                 art=Geraet.Art.BATTERIE, zustand="80")  # fmt: skip


def test_entfernen_legt_in_den_papierkorb(admin_client, admin_user, handy):
    Auftrag.objects.create(geraet=handy, dienst="homeassistant.turn_on", text="an", von="x")
    BatterieRuhe.objects.create(geraet=handy, benutzer=admin_user, art="tief",
                                bis=timezone.now())  # fmt: skip
    bleibt = Geraet.objects.create(kennung="sensor.muster_rest", name="Rest")
    html = admin_client.get(EINRICHTEN).content.decode()
    adresse = reverse("gebaeude:geraet_entfernen", args=[handy.pk])
    assert f'action="{adresse}"' in html and f'form="geraet-entfernen-{handy.pk}"' in html
    antwort = admin_client.post(adresse)
    assert antwort.url == EINRICHTEN + "#geraete"
    assert list(Geraet.objects.all()) == [bleibt]
    assert not Auftrag.objects.exists() and not BatterieRuhe.objects.exists()
    eintrag = PapierkorbEintrag.objects.get()
    assert "Handy Batterie" in eintrag.bezeichnung
    html = admin_client.get(EINRICHTEN).content.decode()
    assert "liegt im Papierkorb" in html and "sensor.muster_handy_batterie" not in html


def test_entfernen_nur_mit_recht_und_per_post(client, benutzer_mit_rolle, anmelden, recht_geben,
                                               admin_client, handy):  # fmt: skip
    adresse = reverse("gebaeude:geraet_entfernen", args=[handy.pk])
    assert admin_client.get(adresse).status_code == 405
    assert admin_client.post(reverse("gebaeude:geraet_entfernen", args=[999999])).status_code == 404
    wer = benutzer_mit_rolle("haus", rollen.AUSGABESTELLE)
    anmelden(client, wer)
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.sehen", "gebaeude.schalten")
    assert client.post(adresse).status_code == 403
    assert Geraet.objects.filter(pk=handy.pk).exists()
