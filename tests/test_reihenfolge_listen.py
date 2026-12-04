"""Reihenfolge von Listen per Ziehen speichern (ADR 0224, apps/core/reihenfolge.py)."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.adressen.models import AdressKategorie
from apps.core import reihenfolge
from apps.kunden.models import NotizVorlage

pytestmark = pytest.mark.django_db


def _namen():
    return list(
        AdressKategorie.objects.filter(name__startswith="Muster").values_list("name", flat=True)
    )


def _anlegen():
    return [
        AdressKategorie.objects.create(name=f"Muster {b}", reihenfolge=nr)
        for nr, b in enumerate("ABC", start=1)
    ]


def test_speichern_vergibt_zehnerschritte():
    a, b, c = _anlegen()
    assert reihenfolge.speichern("adressen.kategorien", [c.pk, a.pk, b.pk]) == 3
    assert _namen() == ["Muster C", "Muster A", "Muster B"]
    c.refresh_from_db()
    assert c.reihenfolge == 10
    # Unveränderte Reihenfolge schreibt nichts
    assert reihenfolge.speichern("adressen.kategorien", [c.pk, a.pk, b.pk]) == 0


def test_neuer_eintrag_kommt_ans_ende():
    _anlegen()
    hoechste = max(AdressKategorie.objects.values_list("reihenfolge", flat=True))
    neu = AdressKategorie.objects.create(name="Muster neu")
    assert neu.reihenfolge == hoechste + 10
    # Eine selbst gesetzte Zahl bleibt
    eigene = AdressKategorie.objects.create(name="Muster eigen", reihenfolge=3)
    assert eigene.reihenfolge == 3


def test_ansicht_speichert_mit_recht(client, admin, anmelden):
    a, b, c = _anlegen()
    anmelden(client, admin)
    adresse = reverse("core:reihenfolge", args=["adressen.kategorien"])
    assert client.get(adresse).status_code == 405
    antwort = client.post(adresse, {"pk": [b.pk, c.pk, a.pk]})
    assert antwort.status_code == 204
    assert _namen() == ["Muster B", "Muster C", "Muster A"]
    assert client.post(adresse, {"pk": ["x"]}).status_code == 400


def test_ansicht_ohne_recht_oder_unbekannte_liste(client, anmelden, benutzer_mit_rolle):
    a, b, c = _anlegen()
    Group.objects.get_or_create(name="Ohne")
    ohne = benutzer_mit_rolle("ohne_rechte")
    anmelden(client, ohne)
    adresse = reverse("core:reihenfolge", args=["adressen.kategorien"])
    assert client.post(adresse, {"pk": [c.pk, b.pk, a.pk]}).status_code == 403
    assert _namen() == ["Muster A", "Muster B", "Muster C"]
    unbekannt = reverse("core:reihenfolge", args=["gibt.es_nicht"])
    assert client.post(unbekannt, {"pk": [a.pk]}).status_code == 403


def test_listen_zeigen_griff_statt_zahlenfeld(client, admin, anmelden):
    anmelden(client, admin)
    NotizVorlage.objects.create(text="Muster-Vorlage")
    seite = client.get(reverse("kunden:liste", args=["notizvorlagen"])).content.decode()
    assert 'data-reihenfolge-adresse="/reihenfolge/kunden.notizvorlagen/"' in seite
    assert "reihenfolge-platz" in seite
    formular = client.get(reverse("kunden:listeneintrag_neu", args=["notizvorlagen"]))
    assert 'name="reihenfolge"' not in formular.content.decode()
    # Listen ohne Reihenfolge bleiben nach Spalten sortierbar
    andere = client.get(reverse("kunden:liste", args=["dokumentarten"])).content.decode()
    assert "data-sortierbar" in andere and "reihenfolge-platz" not in andere
