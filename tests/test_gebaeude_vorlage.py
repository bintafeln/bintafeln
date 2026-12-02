"""Die Konfiguration für Home Assistant (Modul Gebäude): eine Geräteliste, feste Kennung der
Automation und die Schutzbedingung – Home Assistant führt nur aus, was dort erlaubt ist."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Geraet

pytestmark = pytest.mark.django_db

# Bereiche der Kennung (der Teil vor dem Punkt), die ein Gerät dieser Art haben kann
BEREICHE = {
    Geraet.Art.HEIZUNG: ("climate",),
    Geraet.Art.LICHT: ("light", "switch"),
}


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def text(admin_client):
    return admin_client.get(reverse("gebaeude:vorlage")).content.decode()


def test_eine_geraeteliste_und_feste_kennung(text):
    assert "id: bintafeln_melden_und_schalten" in text
    # die Liste steht nur in der Automation und geht von dort an den Aufruf
    assert text.count("- climate.buero") == 1 and "GERAETE" not in text
    assert 'geraete: "{{ geraete }}"' in text and "{% for kennung in geraete %}" in text
    assert "automation bintafeln:" in text  # Hinweis im Kopf für vorhandene Abschnitte
    assert "{% verbatim" not in text and "templatetag" not in text


def test_schutzbedingung_steht_vor_dem_dienstaufruf(text):
    bedingung, _, danach = text.partition("then:")
    assert "condition: template" in bedingung
    assert "{% set erlaubt = " + ablauf.dienste_text() + " %}" in bedingung
    assert "z is string and z in geraete and d in erlaubt.get(zd, [])" in bedingung
    # der Dienst wird nur im „then“ aufgerufen, nie ohne Prüfung
    assert text.count('service: "{{ repeat.item.dienst }}"') == 1
    assert 'service: "{{ repeat.item.dienst }}"' in danach


def test_jeder_erzeugte_dienst_ist_erlaubt():
    """Was ``schalten()`` erzeugen kann, muss in ``DIENSTE`` stehen – sonst verwirft Home
    Assistant den Auftrag stillschweigend. Eine neue Art oder Aktion fällt hier auf."""
    assert set(BEREICHE) == set(ablauf.AKTIONEN)
    for art, aktionen in ablauf.AKTIONEN.items():
        for bereich in BEREICHE[art]:
            geraet = Geraet.objects.create(
                kennung=f"{bereich}.muster_{art}", name="Muster", art=art, anzeigen=True,
                schaltbar=True, werte={"soll": 20},
            )  # fmt: skip
            for aktion in aktionen:
                auftrag = ablauf.schalten(geraet, aktion, "Erika Muster")
                assert auftrag.dienst in ablauf.DIENSTE[bereich], (art, bereich, aktion)


def test_nichts_ausserhalb_der_drei_bereiche():
    assert set(ablauf.DIENSTE) == {"climate", "light", "switch"}
    for bereich, dienste in ablauf.DIENSTE.items():
        for dienst in dienste:
            assert dienst.split(".")[0] in (bereich, "homeassistant")
            assert dienst.split(".")[1] in ("turn_on", "turn_off", "set_temperature")
    assert "climate.set_temperature" not in ablauf.DIENSTE["light"] + ablauf.DIENSTE["switch"]
