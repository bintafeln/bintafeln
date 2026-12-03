"""Modul Gebäude: Seiten in Überschriften und Gruppen anordnen (ADR 0220) – zuerst die Batterien;
dazu „Schwächste zuerst“."""

import json

import pytest
from django.urls import reverse

from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Abschnitt, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:batterien")
ANORDNEN = reverse("gebaeude:anordnen", args=["batterien"])
SPEICHERN = reverse("gebaeude:anordnen_speichern", args=["batterien"])
NEU = reverse("gebaeude:abschnitt_neu", args=["batterien"])


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def batterie(name, raum="Büro", zustand="50", art=Geraet.Art.BATTERIE):
    return Geraet.objects.create(kennung=f"sensor.{name.lower()}_batterie", name=name, raum=raum,
                                 zustand=zustand, art=art, anzeigen=True)  # fmt: skip


def bild():
    return [(b.art, b.titel, b.breite, [g.name for g in b.geraete]) for b in ablauf.batterien()]


def speichern(client, bloecke):
    return client.post(SPEICHERN, json.dumps(bloecke), content_type="application/json")


def test_ohne_einrichtung_je_raum_eine_gruppe():
    batterie("Anna", "Lager")
    batterie("Berta")
    batterie("Lose", "")
    assert bild() == [("gruppe", "Büro", "voll", ["Berta"]), ("gruppe", "Lager", "voll", ["Anna"]),
                      ("gruppe", "Ohne Raum", "voll", ["Lose"])]  # fmt: skip
    assert not Abschnitt.objects.exists()


def test_erstes_anordnen_macht_die_raeume_zu_gruppen(admin_client):
    batterie("Anna", "Lager")
    batterie("Berta")
    html = admin_client.get(ANORDNEN).content.decode()
    assert "Batterien anordnen" in html and "gebaeude_anordnen.js" in html
    assert list(Abschnitt.objects.values_list("titel", flat=True)) == ["Büro", "Lager"]
    assert bild() == [("gruppe", "Büro", "voll", ["Berta"]), ("gruppe", "Lager", "voll", ["Anna"])]
    admin_client.get(ANORDNEN)  # zweites Mal: nichts doppelt
    assert Abschnitt.objects.count() == 2


def test_ueberschrift_gruppen_und_kacheln_verschieben(admin_client):
    a, b, c = batterie("Anna"), batterie("Berta"), batterie("Carla", "Lager")
    admin_client.get(ANORDNEN)
    buero, lager = Abschnitt.objects.all()
    admin_client.post(NEU, {"art": "ueberschrift"})
    kopf = Abschnitt.objects.get(art="ueberschrift")
    antwort = speichern(
        admin_client,
        [
            {"id": kopf.pk, "titel": "Erdgeschoss", "breite": "voll", "geraete": []},
            {"id": lager.pk, "titel": "Lager hinten", "breite": "halb", "geraete": [b.pk, c.pk]},
            {"id": buero.pk, "titel": "Büro", "breite": "schmal", "geraete": [a.pk]},
        ],
    )
    assert antwort.status_code == 204
    assert bild() == [
        ("ueberschrift", "Erdgeschoss", "voll", []),
        ("gruppe", "Lager hinten", "halb", ["Berta", "Carla"]),
        ("gruppe", "Büro", "schmal", ["Anna"]),
    ]
    html = admin_client.get(SEITE).content.decode()
    assert '<h2 class="abschnitt-ueberschrift">Erdgeschoss</h2>' in html
    assert "breite--halb" in html and "breite--schmal" in html


def test_neue_batterie_steht_unter_weitere(admin_client):
    batterie("Anna")
    admin_client.get(ANORDNEN)
    batterie("Neu", "Keller")
    assert bild()[-1] == ("gruppe", "Weitere", "voll", ["Neu"])
    html = admin_client.get(ANORDNEN).content.decode()
    assert "noch in keiner Gruppe" in html and "data-weitere" in html


def test_fremdes_wird_uebergangen(admin_client):
    a = batterie("Anna")
    licht = batterie("Licht", art=Geraet.Art.LICHT)
    admin_client.get(ANORDNEN)
    buero = Abschnitt.objects.get()
    block = {"id": buero.pk, "titel": "B", "breite": "riesig", "geraete": [licht.pk, a.pk, "x"]}
    speichern(admin_client, [block, "unsinn", {"id": 999}])
    buero.refresh_from_db()
    licht.refresh_from_db()
    assert buero.breite == "voll" and buero.titel == "B" and licht.abschnitt is None
    assert speichern(admin_client, {"kein": "liste"}).status_code == 400
    assert admin_client.post(SPEICHERN, "{", content_type="application/json").status_code == 400
    assert admin_client.post(NEU, {"art": "quatsch"}).status_code == 400
    assert admin_client.get(reverse("gebaeude:anordnen", args=["gibtsnicht"])).status_code == 404


def test_gruppe_entfernen_in_den_papierkorb(admin_client):
    a = batterie("Anna")
    admin_client.get(ANORDNEN)
    buero = Abschnitt.objects.get()
    antwort = admin_client.post(reverse("gebaeude:abschnitt_loeschen", args=[buero.pk]))
    assert antwort.url == ANORDNEN
    assert not Abschnitt.objects.exists() and PapierkorbEintrag.objects.exists()
    a.refresh_from_db()
    assert a.abschnitt is None
    # ohne Abschnitte gliedert sich die Seite wieder nach Räumen
    assert bild() == [("gruppe", "Büro", "voll", ["Anna"])]


def test_schwaechste_zuerst_und_gemerkt(admin_client):
    batterie("Voll", zustand="90")
    batterie("Leer", "Lager", zustand="10")
    batterie("Stumm", zustand="unavailable")
    html = admin_client.get(SEITE, {"sortierung": "schwach"}).content.decode()
    assert html.index("Stumm") < html.index("Leer") < html.index("Voll")
    assert "Schwächste zuerst" in html and "?sortierung=schwach" in html
    # ohne Angabe gilt das Gemerkte
    assert admin_client.get(SEITE).url.endswith("sortierung=schwach")
    html = admin_client.get(SEITE, {"sortierung": "eigen"}).content.decode()
    assert html.index("Leer") > html.index("Voll")  # Büro vor Lager


def test_nur_mit_recht_einrichten(client, anmelden, benutzer_mit_rolle, recht_geben):
    batterie("Anna")
    recht_geben(rollen.BUERO, "gebaeude.sehen")
    c = anmelden(client, benutzer_mit_rolle("bea", rollen.BUERO))
    assert c.get(ANORDNEN).status_code == 403
    assert speichern(c, []).status_code == 403
    assert c.post(NEU, {"art": "gruppe"}).status_code == 403
    html = c.get(SEITE, {"sortierung": "eigen"}).content.decode()
    assert ANORDNEN not in html and "Schwächste zuerst" in html
