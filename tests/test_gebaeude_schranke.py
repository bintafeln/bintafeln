"""Modul Gebäude: eigene Seite „Schranke“ mit Bild und Knopf „Schranke öffnen“ (ADR 0244)."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.forms import GeraetForm
from apps.gebaeude.models import Auftrag, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:schranke")


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def schranke():
    return Geraet.objects.create(kennung="button.muster_tor", name="Hoftor Muster",
                                 art=Geraet.Art.TASTE, anzeigen=True, schaltbar=True,
                                 schalterseite=Geraet.Schalterseite.SCHRANKE)  # fmt: skip


def _stand():
    return [g.schranke for b in ablauf.schranke() for g in b.geraete]


def test_nur_tasten_auf_die_seite_schranke():
    werte = {"name": "Tor", "art": "taste", "raum": "", "anzeigen": True, "schaltbar": True,
             "reihenfolge": 0, "schalterseite": "schranke"}  # fmt: skip
    assert GeraetForm(werte).is_valid()
    form = GeraetForm({**werte, "art": "licht"})
    assert not form.is_valid() and "nur Tasten" in str(form.errors)
    # eine Taste darf weiter auf „Heizung“, aber nicht auf „Kundenmonitore“
    assert GeraetForm({**werte, "schalterseite": "heizung"}).is_valid()
    form = GeraetForm({**werte, "schalterseite": "schalter"})
    assert not form.is_valid() and "„Schranke“" in str(form.errors)


def test_stand_folgt_dem_auftrag(schranke):
    assert ablauf.schranke_eingerichtet()
    assert _stand() == ["zu"]
    auftrag = ablauf.schalten(schranke, "druecken", "Erika Muster")
    assert _stand() == ["oeffnet"]
    ablauf.melden([])  # Home Assistant holt den Auftrag ab und drückt
    assert _stand() == ["offen"]
    Auftrag.objects.filter(pk=auftrag.pk).update(
        abgeholt_am=timezone.now() - ablauf.SCHRANKE_OFFEN - dt.timedelta(seconds=1)
    )
    assert _stand() == ["zu"]


def test_menue_nur_wenn_eingerichtet(admin_client):
    taste = Geraet.objects.create(kennung="button.muster_klingel", name="Klingel",
                                  art=Geraet.Art.TASTE, anzeigen=True,
                                  schalterseite=Geraet.Schalterseite.HEIZUNG)  # fmt: skip
    assert not ablauf.schranke_eingerichtet()
    assert f'href="{SEITE}"' not in admin_client.get(reverse("gebaeude:heizung")).content.decode()
    taste.schalterseite = Geraet.Schalterseite.SCHRANKE
    taste.save()
    assert f'href="{SEITE}"' in admin_client.get(reverse("gebaeude:heizung")).content.decode()


def test_seite_bild_knopf_und_rueckleitung(admin_client, schranke):
    html = admin_client.get(SEITE).content.decode()
    assert "schranke--zu" in html and "Geschlossen" in html
    assert 'value="druecken"' in html and "Hoftor Muster: Schranke jetzt öffnen?" in html
    daten = {"aktion": "druecken", "seite": "schranke"}
    antwort = admin_client.post(reverse("gebaeude:schalten", args=[schranke.pk]), daten,
                                follow=True)  # fmt: skip
    assert antwort.redirect_chain[-1][0] == SEITE
    html = antwort.content.decode()
    assert "schranke--oeffnet" in html and "wartet auf Home Assistant" in html
    # htmx holt nur den Inhalt
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "schranke-karte" in teil and "<html" not in teil


def test_nie_gedrueckt_ist_nicht_unerreichbar(admin_client, schranke):
    schranke.zustand = "unknown"  # so meldet Home Assistant eine Taste, die nie gedrückt wurde
    schranke.save()
    assert "nicht erreichbar" not in admin_client.get(SEITE).content.decode()
    schranke.zustand = "unavailable"
    schranke.save()
    assert "nicht erreichbar" in admin_client.get(SEITE).content.decode()


def test_ohne_freigabe_kein_knopf(admin_client, schranke):
    schranke.schaltbar = False
    schranke.save()
    html = admin_client.get(SEITE).content.decode()
    assert 'value="druecken"' not in html and "Nicht zum Öffnen freigegeben" in html


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, schranke):
    anmelden(client, benutzer_mit_rolle("abends", rollen.AUSGABESTELLE))
    assert client.get(SEITE).status_code == 403
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.sehen")
    assert 'value="druecken"' in client.get(SEITE).content.decode()
