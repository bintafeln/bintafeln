"""Modul Gebäude: Seite „Batterien“ – Ladestand je Raum als Kacheln, Farbe nach Stufe."""

import json

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:batterien")


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def batterie(name, zustand, raum="", reihenfolge=0, **mehr):
    werte = {"anzeigen": True, "art": Geraet.Art.BATTERIE, **mehr}
    return Geraet.objects.create(kennung=f"sensor.{name.lower().replace(' ', '_')}_batterie",
                                 name=name, zustand=zustand, raum=raum, reihenfolge=reihenfolge,
                                 werte={"einheit": "%"}, **werte)  # fmt: skip


def test_art_raten_erkennt_batterien():
    assert ablauf.art_raten("sensor.thermostat_buero_batterie", "battery", "%") == "batterie"
    # die Geräteklasse geht vor Einheit und Bereich: nie „Strom“ oder „Sonstiges“
    assert ablauf.art_raten("sensor.zaehler_batterie", "battery", "W") == "batterie"
    assert ablauf.art_raten("sensor.feuchte", "humidity", "%") == "sonstiges"
    assert ablauf.art_raten("sensor.strom", "power", "W") == "strom"


def test_melden_stuft_nur_neue_geraete_ein(client):
    schluessel = ablauf.schluessel_neu()
    alt = Geraet.objects.create(kennung="sensor.fenster_lager_batterie", name="Fenster Lager",
                                art=Geraet.Art.SONSTIGES)  # fmt: skip
    zeilen = [{"id": alt.kennung, "zustand": "81", "klasse": "battery", "einheit": "%"},
              {"id": "sensor.thermostat_buero_batterie", "zustand": "42", "klasse": "battery",
               "einheit": "%", "name": "Thermostat Büro"}]  # fmt: skip
    kopf = {"X-Gebaeude-Schluessel": schluessel}
    client.post(reverse("gebaeude:melden"), json.dumps({"geraete": zeilen}),
                content_type="application/json", headers=kopf)  # fmt: skip
    arten = dict(Geraet.objects.values_list("kennung", "art"))
    assert arten == {alt.kennung: "sonstiges", "sensor.thermostat_buero_batterie": "batterie"}


@pytest.mark.parametrize(("zustand", "prozent", "stufe"), [
    ("29", 29, "niedrig"), ("29.9", 30, "niedrig"), ("30", 30, "mittel"), ("69", 69, "mittel"),
    ("69.5", 70, "mittel"), ("70", 70, "gut"), ("100", 100, "gut"), ("0", 0, "niedrig"),
    ("140", 100, "gut"), ("-5", 0, "niedrig"), ("55,5", 56, "mittel"),
    ("unavailable", None, "unbekannt"), ("unknown", None, "unbekannt"), ("", None, "unbekannt"),
    ("nan", None, "unbekannt"), (None, None, "unbekannt"),
])  # fmt: skip
def test_stufen_an_den_grenzen(zustand, prozent, stufe):
    assert ablauf.batterie_stand(zustand) == (prozent, stufe)


def test_gruppen_nach_raum_und_reihenfolge():
    batterie("Fenster links", "80", raum="Lager", reihenfolge=2)
    batterie("Thermostat", "20", raum="Lager", reihenfolge=1)
    batterie("anton", "50", raum="Lager", reihenfolge=2)
    batterie("Thermostat Büro", "65", raum="Büro")
    batterie("Lose Batterie", "unavailable")
    batterie("Versteckt", "10", raum="Büro", anzeigen=False)
    Geraet.objects.create(kennung="sensor.strom", name="Strom", art=Geraet.Art.STROM,
                          anzeigen=True, zustand="12")  # fmt: skip
    gruppen = [(b.titel, [g.name for g in b.geraete]) for b in ablauf.batterien()]
    assert gruppen == [
        ("Büro", ["Thermostat Büro"]),
        ("Lager", ["Thermostat", "anton", "Fenster links"]),
        ("Ohne Raum", ["Lose Batterie"]),
    ]


def test_seite_zeigt_kacheln_mit_farbe_und_balken(admin_client):
    batterie("Thermostat Büro", "23", raum="Büro")
    batterie("Fenster Lager", "64.4", raum="Lager")
    batterie("Tür Hof", "97", raum="Lager")
    batterie("Lose Batterie", "unknown")
    html = admin_client.get(SEITE).content.decode()
    for stufe in ("niedrig", "mittel", "gut", "unbekannt"):
        assert html.count(f'class="batterie batterie--{stufe}"') == 1
    assert "<h3>Büro</h3>" in html and "<h3>Lager</h3>" in html and "<h3>Ohne Raum</h3>" in html
    assert html.index("<h3>Büro</h3>") < html.index("<h3>Lager</h3>") < html.index("Ohne Raum")
    assert "23 %" in html and 'style="width: 23%"' in html
    assert "64 %" in html and 'style="width: 64%"' in html
    assert "unbekannt" in html and 'style="width: 0%"' in html
    # per htmx kommt nur der Inhalt, nicht die ganze Seite
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "<h1>" not in teil and "Thermostat Büro" in teil


def test_ohne_batterien_hinweis_und_nicht_auf_der_uebersicht(admin_client):
    assert "Noch keine Batterie zu sehen" in admin_client.get(SEITE).content.decode()
    batterie("Thermostat Büro", "23", raum="Büro")
    uebersicht = admin_client.get(reverse("gebaeude:uebersicht")).content.decode()
    assert "Thermostat Büro" not in uebersicht


def test_rechte_und_menue(client, benutzer_mit_rolle, anmelden, recht_geben):
    from django.test import RequestFactory

    from apps.core.menue import menue

    wer = benutzer_mit_rolle("abends", rollen.AUSGABESTELLE)
    anmelden(client, wer)
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.fenster")  # nur die Fenster: keine Batterien
    assert client.get(SEITE).status_code == 403

    def eintraege():
        anfrage = RequestFactory().get("/")
        anfrage.user = type(wer).objects.get(pk=wer.pk)
        return [e["titel"] for b in menue(anfrage) if b["titel"] == "Gebäude"
                for e in b["eintraege"]]  # fmt: skip

    assert eintraege() == ["Heizung, Fenster, Licht", "Fenster und Türen"]
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.sehen")
    assert client.get(SEITE).status_code == 200
    assert eintraege() == [
        "Heizung, Fenster, Licht", "Heizung", "Fenster und Türen", "Monitore und Schalter",
        "Batterien",
    ]  # fmt: skip
