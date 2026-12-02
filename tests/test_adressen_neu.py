"""Neue Adresse speichert sofort (ADR 0145, Nachtrag): Die Seite legt die Adresse beim ersten
gültigen Speichern an und bearbeitet sie danach weiter."""

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse

pytestmark = pytest.mark.django_db
SOFORT = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
DATEN = {"art": "person", "vorname": "Greta", "nachname": "Gartenzwerg", "land": "Deutschland"}


def test_seite_speichert_ohne_knopf(admin_client):
    html = admin_client.get(reverse("adressen:neu")).content.decode()
    assert "data-autosave-neu=" in html and ">Anlegen</button>" in html
    # „Neues Mitglied“ behält den Knopf: Adresse und Mitgliedschaft entstehen zusammen
    html = admin_client.get(reverse("adressen:neu"), {"mitglied": "1"}).content.decode()
    assert '<form method="post">' in html and ">Speichern</button>" in html


def test_sofort_gespeichert_bleibt_auf_der_bearbeiten_seite(admin_client):
    antwort = admin_client.post(reverse("adressen:neu"), DATEN, **SOFORT)
    a = Adresse.objects.get()
    assert antwort.url == reverse("adressen:bearbeiten", args=[a.pk])
    html = admin_client.get(antwort.url).content.decode()
    assert "data-autosave-neu" not in html and "Gartenzwerg bearbeiten" in html
    # die nächste Änderung geht an dieselbe Adresse
    admin_client.post(antwort.url, DATEN | {"ort": "Musterstadt"}, **SOFORT)
    a.refresh_from_db()
    assert a.ort == "Musterstadt" and Adresse.objects.count() == 1


def test_ohne_namen_entsteht_nichts(admin_client):
    antwort = admin_client.post(reverse("adressen:neu"), DATEN | {"nachname": ""}, **SOFORT)
    assert antwort.status_code == 200 and not Adresse.objects.exists()


def test_mit_knopf_wie_bisher_zur_adresse(admin_client):
    """Ohne JavaScript bleibt der Knopf „Anlegen“ und führt zur Seite der Adresse."""
    antwort = admin_client.post(reverse("adressen:neu"), DATEN)
    assert antwort.url == reverse("adressen:adresse", args=[Adresse.objects.get().pk])
