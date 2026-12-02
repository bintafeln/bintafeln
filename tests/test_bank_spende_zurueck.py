"""Nach „Als Spende“ geht es zurück an dieselbe Stelle der Liste (gleicher Filter, gleiche
Seite) – nicht auf die erste Seite ohne Filter."""

import datetime as dt
from decimal import Decimal as D
from urllib.parse import quote

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")
WO = LISTE + "?stand=offen&zeilen=50&seite=2"


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def eingang():
    return Umsatz.objects.create(schluessel="e1", datum=dt.date(2026, 11, 20),
                                 betrag=D("40.00"), name="Erika Beispiel", zweck="Spende",
                                 konto_name="Girokonto")  # fmt: skip


@pytest.fixture
def erika():
    return Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")


def test_knopf_gibt_die_stelle_mit(admin_client, eingang):
    html = admin_client.get(LISTE, {"stand": "offen", "zeilen": "50"}).content.decode()
    ziel = reverse("bank:spende", args=[eingang.pk])
    assert f"{ziel}?zurueck={quote(LISTE + '?stand=offen&zeilen=50', safe='/')}" in html


def test_nach_dem_uebernehmen_zurueck_an_die_stelle(admin_client, eingang, erika):
    seite = reverse("bank:spende", args=[eingang.pk]) + "?zurueck=" + quote(WO)
    html = admin_client.get(seite).content.decode()
    assert f'href="{WO.replace("&", "&amp;")}"' in html  # „← Kontoumsätze“
    # die Suche im Adressbuch behält die Stelle
    assert f'name="zurueck" value="{WO.replace("&", "&amp;")}"' in html
    antwort = admin_client.post(seite, {"adresse": erika.pk})
    assert antwort.status_code == 302 and antwort["Location"] == WO


def test_neu_anlegen_und_fehler_fuehren_auch_zurueck(admin_client, eingang):
    seite = reverse("bank:spende", args=[eingang.pk]) + "?zurueck=" + quote(WO)
    antwort = admin_client.post(seite, {"aktion": "neu", "art": "person", "nachname": "Neu"})
    assert antwort["Location"] == WO
    # schon übernommen: zurück an die Stelle, mit Meldung
    assert admin_client.get(seite)["Location"] == WO


@pytest.mark.parametrize("fremd", ["https://boese.example/", "//boese.example/", "/kunden/",
                                   "/bank/einstellungen/", ""])  # fmt: skip
def test_fremde_adresse_wird_nicht_uebernommen(admin_client, eingang, erika, fremd):
    seite = reverse("bank:spende", args=[eingang.pk]) + "?zurueck=" + quote(fremd)
    assert admin_client.post(seite, {"adresse": erika.pk})["Location"] == LISTE
