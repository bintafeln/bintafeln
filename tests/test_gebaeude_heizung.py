"""Modul Gebäude: Seite „Heizung“ – Heizkörper stellen, Vorgaben, Komfortschalter mit Rückmeldung
(ADR 0229). Alle Daten sind erfunden."""

import datetime as dt
import json

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.forms import GeraetForm, HeizungVorgabenForm
from apps.gebaeude.models import Abschnitt, Auftrag, GebaeudeEinstellungen, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:heizung")


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def geraete():
    heiz = Geraet.objects.create(kennung="climate.raum_a", name="Heizkörper Raum A", raum="Büro",
                                 art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                                 zustand="heat", werte={"ist": "19.5", "soll": "20.0"})  # fmt: skip
    komfort = Geraet.objects.create(kennung="input_boolean.komfort", name="Komfort Büro",
                                    art=Geraet.Art.LICHT, anzeigen=True, schaltbar=True,
                                    schalterseite="heizung", zustand="off",
                                    raum="Büro")  # fmt: skip
    Geraet.objects.create(kennung="light.flur", name="Licht Flur", art=Geraet.Art.LICHT,
                          anzeigen=True, schaltbar=True, zustand="on")  # fmt: skip
    return heiz, komfort


def melden(client, zeilen):
    schluessel = ablauf.schluessel_neu()
    return client.post(reverse("gebaeude:melden"), json.dumps({"geraete": zeilen}),
                       content_type="application/json",
                       headers={"X-Gebaeude-Schluessel": schluessel}).json()  # fmt: skip


def test_seite_zeigt_heizung_und_schalter(admin_client, geraete):
    html = admin_client.get(SEITE).content.decode()
    assert "Heizkörper Raum A" in html and "Komfort Büro" in html and "Licht Flur" not in html
    assert "19,5" in html and 'role="switch" aria-checked="false"' in html
    # Vorgaben als Knöpfe
    assert "Nacht <small>16,0°</small>" in html and 'value="20.0"' in html
    assert "heizkoerper--an" in html


def test_temperatur_stellen_und_vorgaben(admin_client, geraete):
    heiz, _ = geraete
    url = reverse("gebaeude:schalten", args=[heiz.pk])
    antwort = admin_client.post(url, {"aktion": "setzen", "grad": "21,5", "seite": "heizung"})
    assert antwort.url == SEITE
    a = Auftrag.objects.get()
    assert a.dienst == "climate.set_temperature" and a.daten == {"temperature": 21.5}
    assert a.text == "Heizkörper Raum A auf 21,5 °C"
    for falsch in ("31", "abc", "20,3", "nan", ""):
        admin_client.post(url, {"aktion": "setzen", "grad": falsch, "seite": "heizung"})
    assert Auftrag.objects.count() == 1
    # ohne „seite“ zur Heizung
    assert admin_client.post(url, {"aktion": "aus"}).url == SEITE


def test_grad_lesen():
    assert str(ablauf.grad_lesen("20,5")) == "20.5" and str(ablauf.grad_lesen(5)) == "5"
    for falsch in ("4,5", "30.5", "x", "20.25", "inf"):
        with pytest.raises(ablauf.GebaeudeFehler):
            ablauf.grad_lesen(falsch)


def test_vorgaben_lesen_und_formular():
    v = ablauf.vorgaben_lesen("Nacht 16; ; Normal 20,5;22")
    assert [(x.name, x.text, x.wert) for x in v] == [
        ("Nacht", "16,0", "16.0"), ("Normal", "20,5", "20.5"), ("22,0 °C", "22,0", "22.0"),
    ]  # fmt: skip
    with pytest.raises(ablauf.GebaeudeFehler, match="„Warm 40“"):
        ablauf.vorgaben_lesen("Warm 40")
    with pytest.raises(ablauf.GebaeudeFehler, match="acht"):
        ablauf.vorgaben_lesen(";".join(["20"] * 9))
    e = GebaeudeEinstellungen.laden()
    assert not HeizungVorgabenForm({"heizung_vorgaben": "Warm 40"}, instance=e).is_valid()
    assert HeizungVorgabenForm({"heizung_vorgaben": "Aus 5"}, instance=e).is_valid()
    GebaeudeEinstellungen.objects.update(heizung_vorgaben="kaputt x")
    assert ablauf.vorgaben() == []


def test_einrichten_vorgaben_speichern(admin_client):
    url = reverse("gebaeude:einrichten")
    antwort = admin_client.post(
        url, {"heizungvorgaben": "1", "heizung-heizung_vorgaben": "Warm 22"}
    )
    assert antwort.url.endswith("#heizung")
    assert GebaeudeEinstellungen.laden().heizung_vorgaben == "Warm 22"
    seite = admin_client.post(url, {"heizungvorgaben": "1", "heizung-heizung_vorgaben": "Warm 99"})
    assert seite.status_code == 200 and "Erlaubt sind" in seite.content.decode()


def test_schalterseite_nur_fuer_schalter():
    g = Geraet.objects.create(kennung="sensor.x", name="X")
    daten = {"name": "X", "art": "strom", "raum": "", "reihenfolge": 0, "schalterseite": "heizung"}
    form = GeraetForm(daten, instance=g)
    assert not form.is_valid() and "schalterseite" in form.errors
    # eine Heizung auf „Heizung“ ist kein Fehler: Sie steht dort ohnehin
    form = GeraetForm({**daten, "art": "heizung"}, instance=Geraet(kennung="climate.test"))
    assert form.is_valid(), form.errors
    form = GeraetForm({**daten, "art": "heizung", "schalterseite": "schalter"},
                      instance=Geraet(kennung="climate.test2"))  # fmt: skip
    assert not form.is_valid() and "schalterseite" in form.errors
    assert GeraetForm({**daten, "art": "licht"}, instance=g).is_valid()


def test_komfortschalter_rueckmeldung(admin_client, client, geraete):
    _, komfort = geraete
    url = reverse("gebaeude:schalten", args=[komfort.pk])
    admin_client.post(url, {"aktion": "an", "seite": "heizung"})
    a = Auftrag.objects.get()
    assert a.dienst == "homeassistant.turn_on"
    assert "wartet auf Home Assistant" in admin_client.get(SEITE).content.decode()
    # Home Assistant holt ab – die Meldung dabei zeigt noch den alten Stand
    auftraege = melden(client, [{"id": komfort.kennung, "zustand": "off"}])
    assert auftraege["auftraege"][0]["ziel"] == "input_boolean.komfort"
    assert "wird gerade geschaltet" in admin_client.get(SEITE).content.decode()
    # nächste Meldung: bestätigt
    spaeter = timezone.now() + dt.timedelta(seconds=5)
    Geraet.objects.filter(pk=komfort.pk).update(gemeldet_am=spaeter, zustand="on")
    html = admin_client.get(SEITE).content.decode()
    assert "Komfort Büro an – bestätigt" in html and 'aria-checked="true"' in html


def test_input_boolean_erlaubt_und_erkannt():
    assert ablauf.art_raten("input_boolean.komfort", "", "") == Geraet.Art.LICHT
    assert ablauf.DIENSTE["input_boolean"] == ("homeassistant.turn_on", "homeassistant.turn_off")


def test_rechte(benutzer_mit_rolle, anmelden, recht_geben, geraete):
    heiz, _ = geraete
    c = anmelden(Client(), benutzer_mit_rolle("angestellt", rollen.BUERO))
    recht_geben(rollen.BUERO, "gebaeude.fenster")
    assert c.get(SEITE).status_code == 403
    recht_geben(rollen.BUERO, "gebaeude.sehen")
    html = c.get(SEITE).content.decode()
    assert "Heizkörper Raum A" in html and "heiz-stellen" not in html
    assert c.post(reverse("gebaeude:schalten", args=[heiz.pk]),
                  {"aktion": "setzen", "grad": "20"}).status_code == 403  # fmt: skip
    recht_geben(rollen.BUERO, "gebaeude.schalten")
    assert "heiz-stellen" in c.get(SEITE).content.decode()


def test_anordnen_und_htmx(admin_client, geraete):
    assert admin_client.get(reverse("gebaeude:anordnen", args=["heizung"])).status_code == 200
    assert [a.titel for a in Abschnitt.objects.filter(seite="heizung")] == ["Büro"]
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "<html" not in teil and "Komfort Büro" in teil
    Geraet.objects.all().delete()
    Abschnitt.objects.all().delete()
    assert "Noch keine Heizung" in admin_client.get(SEITE).content.decode()
