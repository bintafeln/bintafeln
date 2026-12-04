"""Modul Gebäude: Die Seite „Heizung, Fenster, Licht“ gibt es nicht mehr – alles steht auf den
eigenen Seiten. Tasten wie die Schranke kommen über „Auch auf Seite“ auf die Seite „Heizung“."""

import importlib

import pytest
from django.apps import apps as django_apps
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude.forms import GeraetForm
from apps.gebaeude.models import Geraet

pytestmark = pytest.mark.django_db
HEIZUNG = reverse("gebaeude:heizung")


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def _taste(**angaben):
    return Geraet.objects.create(**{"kennung": "button.schranke_hof", "name": "Schranke Hof",
                                    "art": Geraet.Art.TASTE, "anzeigen": True,
                                    "schaltbar": True, **angaben})  # fmt: skip


def test_alte_adresse_fuehrt_zu_fenster_und_tueren(admin_client):
    antwort = admin_client.get(reverse("gebaeude:start"))
    assert antwort.status_code == 302 and antwort.url == reverse("gebaeude:fenster")


def test_taste_auf_der_heizungsseite(admin_client):
    _taste(schalterseite=Geraet.Schalterseite.HEIZUNG)
    html = admin_client.get(HEIZUNG).content.decode()
    assert "Schranke Hof" in html and 'value="druecken"' in html
    assert "Schranke Hof jetzt drücken?" in html


def test_taste_ohne_seite_steht_nirgends(admin_client):
    _taste()
    assert "Schranke Hof" not in admin_client.get(HEIZUNG).content.decode()


def test_nicht_freigegebene_taste_ohne_knopf(admin_client):
    _taste(schalterseite=Geraet.Schalterseite.HEIZUNG, schaltbar=False)
    html = admin_client.get(HEIZUNG).content.decode()
    assert "Schranke Hof" in html and 'value="druecken"' not in html
    assert "nicht zum Drücken freigegeben" in html


def test_formular_taste_nur_auf_heizung():
    werte = {"name": "Schranke", "art": "taste", "raum": "", "anzeigen": True, "schaltbar": True,
             "reihenfolge": 0}  # fmt: skip
    assert GeraetForm({**werte, "schalterseite": "heizung"}).is_valid()
    form = GeraetForm({**werte, "schalterseite": "schalter"})
    assert not form.is_valid() and "auf der Seite „Heizung“" in str(form.errors)
    form = GeraetForm({**werte, "art": "strom", "schalterseite": "heizung"})
    assert not form.is_valid() and "nur Schalter" in str(form.errors)


def test_datenmigration_bringt_angezeigte_tasten_auf_die_heizung():
    angezeigt = _taste()
    versteckt = _taste(kennung="button.tor", anzeigen=False)
    andere = _taste(kennung="button.tor2", schalterseite=Geraet.Schalterseite.HEIZUNG)
    licht = Geraet.objects.create(kennung="light.flur", name="Flur", art=Geraet.Art.LICHT,
                                  anzeigen=True)  # fmt: skip
    migration = importlib.import_module("apps.gebaeude.migrations.0014_tasten_auf_heizung")
    migration.tasten_auf_heizung(django_apps, None)
    seiten = {g.pk: g.schalterseite for g in Geraet.objects.all()}
    assert seiten == {angezeigt.pk: "heizung", versteckt.pk: "", andere.pk: "heizung",
                      licht.pk: ""}  # fmt: skip


def test_alte_adresse_nur_mit_recht(client, benutzer_mit_rolle, anmelden, recht_geben):
    from apps.konten import rollen

    anmelden(client, benutzer_mit_rolle("abends", rollen.AUSGABESTELLE))
    assert client.get(reverse("gebaeude:start")).status_code == 403
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.fenster")
    assert client.get(reverse("gebaeude:start")).url == reverse("gebaeude:fenster")
