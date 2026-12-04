"""Seite „Heizung“: Der eben eingestellte Wert steht sofort im Feld und bei „gewünscht“ – rot,
solange Home Assistant ihn nicht bestätigt hat, danach grün (ADR 0229). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Geraet

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:heizung")


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def heiz():
    return Geraet.objects.create(kennung="climate.raum_b", name="Heizkörper Raum B", raum="Büro",
                                 art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                                 zustand="heat", werte={"ist": "18.0", "soll": "16.0"})  # fmt: skip


def _karte(g):
    ablauf.rueckmeldung([g])
    ablauf.sollwert(g)
    return g.soll, g.soll_stand


def test_ohne_auftrag_gilt_der_gemeldete_wert_gruen(heiz):
    assert _karte(heiz) == ("16.0", "bestaetigt")


def test_wartet_zeigt_den_neuen_wert_rot(admin_client, heiz):
    ablauf.schalten(heiz, "setzen", "Test", grad="15,5")
    assert _karte(heiz) == ("15.5", "offen")
    html = admin_client.get(SEITE).content.decode()
    assert "heiz-soll--offen" in html and "15,5 °C" in html
    assert 'value="15.5" class="heiz-grad heiz-grad--offen"' in html
    assert "noch nicht bestätigt" in html


def test_unterwegs_bleibt_rot(heiz):
    a = ablauf.schalten(heiz, "setzen", "Test", grad="15,5")
    jetzt = timezone.now()
    a.abgeholt_am = jetzt
    a.save()
    heiz.gemeldet_am = jetzt - dt.timedelta(seconds=1)  # Meldung beim Abholen: noch der alte Stand
    heiz.save()
    assert _karte(heiz) == ("15.5", "offen")


def test_bestaetigt_zeigt_den_gemeldeten_wert_gruen(admin_client, heiz):
    a = ablauf.schalten(heiz, "setzen", "Test", grad="15,5")
    jetzt = timezone.now()
    a.abgeholt_am = jetzt - dt.timedelta(seconds=30)
    a.save()
    heiz.gemeldet_am = jetzt
    heiz.werte = {"ist": "18.0", "soll": 15.5}
    heiz.save()
    assert _karte(heiz) == ("15.5", "bestaetigt")
    html = admin_client.get(SEITE).content.decode()
    assert "heiz-soll--bestaetigt" in html and "heiz-grad--bestaetigt" in html
    assert "heiz-soll--offen" not in html


def test_waermer_zeigt_den_neuen_wert(heiz):
    ablauf.schalten(heiz, "waermer", "Test")
    assert _karte(heiz) == ("16.5", "offen")


def test_ein_ausschalten_aendert_den_wunschwert_nicht(heiz):
    ablauf.schalten(heiz, "aus", "Test")
    assert _karte(heiz) == ("16.0", "bestaetigt")


def test_vorgabe_ist_sofort_gewaehlt(admin_client, heiz):
    from apps.gebaeude.models import GebaeudeEinstellungen

    e = GebaeudeEinstellungen.laden()
    e.heizung_vorgaben = "Nacht 15; Normal 20"
    e.save()
    ablauf.schalten(heiz, "setzen", "Test", grad="15")
    html = admin_client.get(SEITE).content.decode()
    assert "gewaehlt" in html.split("Nacht <small>")[0].rsplit("<button", 1)[1]


def test_ohne_gemeldeten_wert(heiz):
    heiz.werte = {"soll": "kaputt"}
    heiz.save()
    assert _karte(heiz) == (None, "")


def test_heizung_stellen_ohne_zeile_oben(admin_client, heiz):
    """Die Kachel zeigt den Auftrag; eine Meldung oben würde die Seite verschieben."""
    from apps.gebaeude.models import Auftrag

    url = reverse("gebaeude:schalten", args=[heiz.pk])
    antwort = admin_client.post(url, {"seite": "heizung", "aktion": "setzen", "grad": "15,5"},
                          follow=True)  # fmt: skip
    assert Auftrag.objects.filter(geraet=heiz).exists()
    assert not list(antwort.context["messages"])
    assert "wartet auf Home Assistant" in antwort.content.decode()
    # falsche Eingabe: der Fehler bleibt sichtbar
    antwort = admin_client.post(url, {"seite": "heizung", "aktion": "setzen", "grad": "99"},
                          follow=True)  # fmt: skip
    assert [str(m) for m in antwort.context["messages"]] == ["Erlaubt sind 5 bis 30 °C."]
