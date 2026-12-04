"""Heizungskarte ohne Knopf „Stellen“: das Feld schickt die Temperatur selbst (sofort.js), Enter
stellt sie ebenfalls, „−“/„+“ gehen vor."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import Auftrag, GebaeudeEinstellungen, Geraet

pytestmark = pytest.mark.django_db


@pytest.fixture
def heizung():
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    return Geraet.objects.create(kennung="climate.probe", name="Heizkörper Probe", raum="Büro",
                                 art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                                 zustand="heat", werte={"ist": "19.0", "soll": "20.0"})  # fmt: skip


def test_kein_knopf_stellen_feld_sendet_selbst(admin_client, heizung):
    html = admin_client.get(reverse("gebaeude:heizung")).content.decode()
    assert ">Stellen<" not in html
    assert 'class="heiz-stellen" data-sofort' in html
    # „Ausschalten“ steht in der Zeile der Vorgaben
    vorgaben = html[html.index('class="heiz-vorgaben"') :]
    assert "ausschalten" in vorgaben[: vorgaben.index("</div>")]


def test_feld_allein_stellt_die_temperatur(admin_client, heizung):
    url = reverse("gebaeude:schalten", args=[heizung.pk])
    # so schickt sofort.js das Formular: nur das versteckte „setzen“
    admin_client.post(url, {"aktion": "setzen", "grad": "21,5", "seite": "heizung"})
    assert Auftrag.objects.get(geraet=heizung).text.endswith("auf 21,5 °C")


def test_minus_geht_vor(admin_client, heizung):
    url = reverse("gebaeude:schalten", args=[heizung.pk])
    # „−“ geklickt: das versteckte „setzen“ und der Knopf – der Knopf steht später und gilt
    admin_client.post(url, {"aktion": ["setzen", "kaelter"], "grad": "20", "seite": "heizung"})
    assert "19,5" in Auftrag.objects.get(geraet=heizung).text
