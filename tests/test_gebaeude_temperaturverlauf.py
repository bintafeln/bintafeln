"""Modul Gebäude: Temperaturverlauf einer Heizung (Klick auf den Namen).
Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf, temperatur
from apps.gebaeude.models import Geraet, Temperaturwert
from apps.konten import rollen
from apps.statistik import diagramme

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def heizung():
    return Geraet.objects.create(kennung="climate.raum_a", name="Heizkörper Raum A",
                                 art=Geraet.Art.HEIZUNG, anzeigen=True, zustand="heat",
                                 werte={"ist": 19.5, "soll": 20.0})  # fmt: skip


def test_erfassen_hoechstens_alle_fuenf_minuten(heizung):
    Geraet.objects.create(kennung="light.flur", name="Licht", art=Geraet.Art.LICHT,
                          werte={"ist": 1})  # fmt: skip
    Geraet.objects.create(kennung="climate.leer", name="Ohne Werte", art=Geraet.Art.HEIZUNG,
                          werte={"ist": None, "soll": None})  # fmt: skip
    jetzt = timezone.now()
    assert temperatur.erfassen(jetzt) == 1  # nur die Heizung mit Werten, kein Licht
    assert temperatur.erfassen(jetzt + dt.timedelta(minutes=2)) == 0
    assert temperatur.erfassen(jetzt + dt.timedelta(minutes=6)) == 1
    w = Temperaturwert.objects.first()
    assert (w.geraet, w.ist, w.soll) == (heizung, 19.5, 20.0)


def test_melden_haelt_temperatur_fest():
    ablauf.melden([{"id": "climate.buero", "name": "Büro", "ist": "18.5", "soll": "21",
                    "zustand": "heat"}])  # fmt: skip
    w = Temperaturwert.objects.get()
    assert (w.ist, w.soll) == (18.5, 21.0)


def test_fristen_loeschen_alte_werte(heizung):
    jetzt = timezone.now()
    Temperaturwert.objects.create(geraet=heizung, zeit=jetzt - dt.timedelta(days=9), ist=18)
    Temperaturwert.objects.create(geraet=heizung, zeit=jetzt - dt.timedelta(days=2), ist=19)
    ablauf.fristen()
    assert list(Temperaturwert.objects.values_list("ist", flat=True)) == [19]


def test_tagesverlauf_mittel_je_viertelstunde(heizung):
    tag = timezone.localdate() - dt.timedelta(days=1)
    anfang = timezone.make_aware(dt.datetime.combine(tag, dt.time(8, 0)))
    Temperaturwert.objects.create(geraet=heizung, zeit=anfang, ist=18, soll=20)
    Temperaturwert.objects.create(geraet=heizung, zeit=anfang + dt.timedelta(minutes=5), ist=19)
    zeiten, reihen = temperatur.tagesverlauf(heizung, tag)
    i = zeiten.index(dt.time(8, 0))
    ist, soll = reihen
    assert (ist.name, ist.werte[i], soll.name, soll.werte[i]) == ("Im Raum", 18.5, "Gewünscht", 20)
    assert ist.werte[i + 1] is None


def test_verlauf_achse_beginnt_nicht_bei_null():
    reihe = temperatur.Reihe("Im Raum", [16.0, 18.0], 0)
    svg = diagramme.verlauf(["08:00", "08:15"], [reihe], "Temperatur", " °C", ab=15)
    assert ">15</text>" in svg and ">0</text>" not in svg


def test_name_fuehrt_zum_verlauf(admin_client, heizung):
    seite = admin_client.get(reverse("gebaeude:heizung")).content.decode()
    adresse = reverse("gebaeude:heizung_verlauf", args=[heizung.pk])
    assert f'href="{adresse}"' in seite
    tag = timezone.localdate()
    Temperaturwert.objects.create(geraet=heizung, ist=18.5, soll=20, zeit=timezone.make_aware(
        dt.datetime.combine(tag, dt.time(0, 5))))  # fmt: skip
    seite = admin_client.get(adresse).content.decode()
    assert "Heizkörper Raum A" in seite and "<svg" in seite and "Gestern" in seite
    assert "00–01 Uhr" in seite and "18,5" in seite
    leer = admin_client.get(adresse + f"?tag={tag - dt.timedelta(days=1)}").content.decode()
    assert "Für diesen Tag ist keine Temperatur gemeldet." in leer


def test_verlauf_nur_fuer_gezeigte_heizungen(admin_client, heizung):
    licht = Geraet.objects.create(kennung="light.x", name="Licht", art=Geraet.Art.LICHT,
                                  anzeigen=True)  # fmt: skip
    verborgen = Geraet.objects.create(kennung="climate.v", name="V", art=Geraet.Art.HEIZUNG)
    for g in (licht, verborgen):
        url = reverse("gebaeude:heizung_verlauf", args=[g.pk])
        assert admin_client.get(url).status_code == 404


def test_verlauf_braucht_recht(client, anmelden, benutzer_mit_rolle, recht_geben, heizung):
    nutzer = benutzer_mit_rolle("bob", rollen.BUERO)
    anmelden(client, nutzer)
    url = reverse("gebaeude:heizung_verlauf", args=[heizung.pk])
    if not rollen.hat_recht(nutzer, "gebaeude.sehen"):
        assert client.get(url).status_code == 403
    recht_geben(rollen.BUERO, "gebaeude.sehen")
    assert client.get(url).status_code == 200
