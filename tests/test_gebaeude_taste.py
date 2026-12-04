"""Modul Gebäude: Tasten aus Home Assistant (Schranke, Tor) – drücken darf, wer die Seite ganz
sehen darf; freigegeben sein muss die Taste trotzdem."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.forms import GeraetForm
from apps.gebaeude.models import Auftrag, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:heizung")


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def schranke():
    return Geraet.objects.create(kennung="button.schranke_hof", name="Schranke Hof",
                                 art=Geraet.Art.TASTE, anzeigen=True, schaltbar=True,
                                 schalterseite=Geraet.Schalterseite.HEIZUNG)  # fmt: skip


def test_art_raten_erkennt_tasten():
    assert ablauf.art_raten("button.schranke_hof", "", "") == "taste"
    assert ablauf.art_raten("switch.schranke", "", "") == "licht"


def test_druecken_erzeugt_button_press(schranke):
    auftrag = ablauf.schalten(schranke, "druecken", "Erika Muster")
    assert (auftrag.dienst, auftrag.daten, auftrag.tuer) == ("button.press", {}, False)
    assert auftrag.text == "Schranke Hof gedrückt" and auftrag.von == "Erika Muster"
    # Home Assistant bekommt ihn beim nächsten Melden
    assert ablauf.melden([]) == [{"nr": auftrag.pk, "dienst": "button.press",
                                  "ziel": "button.schranke_hof", "daten": {}}]  # fmt: skip


def test_nur_druecken_und_nur_freigegeben(schranke):
    for aktion in ("an", "aus", "waermer", ""):
        with pytest.raises(ablauf.GebaeudeFehler):
            ablauf.schalten(schranke, aktion, "x")
    schranke.schaltbar = False
    schranke.save()
    with pytest.raises(ablauf.GebaeudeFehler, match="nicht zum Schalten freigegeben"):
        ablauf.schalten(schranke, "druecken", "x")
    # die Art „Taste“ an einem Gerät, das keine Taste ist: kein Auftrag
    licht = Geraet.objects.create(kennung="light.flur", name="Flur", art=Geraet.Art.TASTE,
                                  anzeigen=True, schaltbar=True)  # fmt: skip
    with pytest.raises(ablauf.GebaeudeFehler, match="nur eine Taste"):
        ablauf.schalten(licht, "druecken", "x")
    assert not Auftrag.objects.exists()


def test_taste_darf_schaltbar_sein():
    werte = {"name": "Schranke", "art": "taste", "raum": "", "anzeigen": True, "schaltbar": True,
             "reihenfolge": 0}  # fmt: skip
    assert GeraetForm(werte).is_valid()
    assert not GeraetForm({**werte, "art": "fenster"}).is_valid()


def test_seite_mit_rueckfrage(admin_client, schranke):
    html = admin_client.get(SEITE).content.decode()
    assert "Schranke Hof" in html
    assert 'value="druecken"' in html and "Schranke Hof jetzt drücken?" in html
    antwort = admin_client.post(reverse("gebaeude:schalten", args=[schranke.pk]),
                                {"aktion": "druecken"}, follow=True)  # fmt: skip
    assert antwort.redirect_chain[-1][0] == SEITE
    assert Auftrag.objects.get().dienst == "button.press"


def test_rechte_sehen_reicht_fuer_tasten_nicht_fuer_licht(client, benutzer_mit_rolle, anmelden,
                                                           recht_geben, schranke):  # fmt: skip
    licht = Geraet.objects.create(kennung="light.flur", name="Flur", art=Geraet.Art.LICHT,
                                  anzeigen=True, schaltbar=True, zustand="off")  # fmt: skip
    anmelden(client, benutzer_mit_rolle("abends", rollen.AUSGABESTELLE))
    druecken = reverse("gebaeude:schalten", args=[schranke.pk])
    # ohne Recht und nur mit „Fenster sehen“: nichts – auch kein Hinweis, ob es das Gerät gibt
    assert client.post(druecken, {"aktion": "druecken"}).status_code == 403
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.fenster")
    assert client.post(druecken, {"aktion": "druecken"}).status_code == 403
    assert client.post(reverse("gebaeude:schalten", args=[99999])).status_code == 403
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.sehen")
    html = client.get(SEITE).content.decode()
    assert 'value="druecken"' in html
    assert client.post(druecken, {"aktion": "druecken"}).status_code == 302
    assert client.post(reverse("gebaeude:schalten", args=[licht.pk]),
                       {"aktion": "an"}).status_code == 403  # fmt: skip
    assert [a.dienst for a in Auftrag.objects.all()] == ["button.press"]
    # wer schalten darf, aber die Seite nicht ganz sieht, drückt keine Taste
    recht_geben(rollen.BUERO, "gebaeude.schalten")
    buero = benutzer_mit_rolle("buero", rollen.BUERO)
    anmelden(client, buero)
    assert client.post(druecken, {"aktion": "druecken"}).status_code == 403
