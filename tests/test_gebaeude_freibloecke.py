"""Modul Gebäude: freie Plätze beim Anordnen (ADR 0220, Ergänzung) – leere Abschnitte nur mit
Breite, damit die Seite übersichtlicher gegliedert ist."""

import json

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Abschnitt, Geraet

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:batterien")
ANORDNEN = reverse("gebaeude:anordnen", args=["batterien"])
SPEICHERN = reverse("gebaeude:anordnen_speichern", args=["batterien"])
NEU = reverse("gebaeude:abschnitt_neu", args=["batterien"])


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def batterie(name, raum="Büro"):
    return Geraet.objects.create(kennung=f"sensor.{name.lower()}_batterie", name=name, raum=raum,
                                 zustand="50", art=Geraet.Art.BATTERIE, anzeigen=True)  # fmt: skip


def test_freier_platz_anlegen(admin_client):
    batterie("Anna")
    admin_client.get(ANORDNEN)
    antwort = admin_client.post(NEU, {"art": "frei"})
    frei = Abschnitt.objects.get(art=Abschnitt.Art.FREI)
    assert antwort.url.endswith(f"#abschnitt-{frei.pk}")
    assert frei.titel == "" and str(frei) == "Freier Platz"
    html = admin_client.get(ANORDNEN).content.decode()
    assert "+ Freier Platz" in html and "abschnitt-frei-bearbeiten" in html
    assert 'aria-label="Breite des freien Platzes"' in html


def test_freier_platz_auf_der_seite_leer_mit_breite(admin_client):
    batterie("Anna")
    ablauf.anordnen_beginnen("batterien")
    frei = ablauf.abschnitt_neu("batterien", Abschnitt.Art.FREI)
    frei.breite = Abschnitt.Breite.SCHMAL
    frei.save()
    bloecke = ablauf.batterien()
    assert [b.frei for b in bloecke] == [False, True]
    assert bloecke[1].geraete == []
    html = admin_client.get(SEITE).content.decode()
    assert '<div class="abschnitt-frei breite--schmal" aria-hidden="true"></div>' in html


def test_speichern_nimmt_breite_aber_keinen_titel_und_keine_geraete(admin_client):
    anna = batterie("Anna")
    ablauf.anordnen_beginnen("batterien")
    gruppe = Abschnitt.objects.get(art=Abschnitt.Art.GRUPPE)
    frei = ablauf.abschnitt_neu("batterien", Abschnitt.Art.FREI)
    bloecke = [
        {"id": frei.pk, "titel": "Soll nicht", "breite": "halb", "geraete": [anna.pk]},
        {"id": gruppe.pk, "titel": "Büro", "breite": "halb", "geraete": [anna.pk]},
    ]
    antwort = admin_client.post(SPEICHERN, json.dumps(bloecke), content_type="application/json")
    assert antwort.status_code == 204
    frei.refresh_from_db()
    anna.refresh_from_db()
    assert (frei.titel, frei.breite, frei.reihenfolge) == ("", "halb", 10)
    assert anna.abschnitt_id == gruppe.pk


def test_freier_platz_auf_allen_seiten_vorgesehen():
    for name in ("_heizung", "_fenster", "_schalter", "_batterien"):
        with open(f"apps/gebaeude/templates/gebaeude/{name}.html", encoding="utf-8") as datei:
            assert "b.frei" in datei.read(), name
