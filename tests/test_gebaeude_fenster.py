"""Modul Gebäude: Seite „Fenster und Türen“ – Bilder grün/rot, anordenbar (ADR 0228).
Alle Daten sind erfunden."""

import json

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Abschnitt, GebaeudeEinstellungen, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:fenster")


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def kontakt(name, zustand, raum="", klasse="window", **mehr):
    return Geraet.objects.create(
        kennung=f"binary_sensor.{name.lower().replace(' ', '_')}", name=name, zustand=zustand,
        raum=raum, art=Geraet.Art.FENSTER, anzeigen=True, werte={"klasse": klasse}, **mehr,
    )  # fmt: skip


def test_bilder_nach_stand(admin_client):
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    kontakt("Fenster Büro", "off", "Büro")
    kontakt("Fenster Lager", "on", "Lager")
    kontakt("Tür Hof", "unavailable", "Lager", klasse="door")
    Geraet.objects.create(kennung="sensor.akku", name="Akku", art=Geraet.Art.BATTERIE,
                          anzeigen=True, zustand="50")  # fmt: skip
    html = admin_client.get(SEITE).content.decode()
    assert "fenster-kachel--zu" in html and "fenster-kachel--offen" in html
    assert "fenster-kachel--unbekannt" in html and "Akku" not in html
    assert "1 offen:" in html and "Fenster Lager (Lager)" in html
    assert 'aria-label="Tür Hof: Stand unbekannt"' in html
    # HTMX: nur der Inhalt
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "<html" not in teil and "fenster-kachel" in teil


def test_alles_zu_und_tuer_bild(admin_client):
    kontakt("Tür Hof", "off", klasse="door")
    html = admin_client.get(SEITE).content.decode()
    assert "Alle Fenster und Türen sind zu" in html and 'class="fb-feld"' in html
    Geraet.objects.all().delete()
    assert "Noch kein Fenster" in admin_client.get(SEITE).content.decode()


def test_melden_merkt_klasse(client):
    schluessel = ablauf.schluessel_neu()
    zeilen = [{"id": "binary_sensor.tuer_hof", "zustand": "off", "klasse": "door"},
              {"id": "sensor.temperatur", "zustand": "20", "klasse": "temperature"}]  # fmt: skip
    client.post(reverse("gebaeude:melden"), json.dumps({"geraete": zeilen}),
                content_type="application/json",
                headers={"X-Gebaeude-Schluessel": schluessel})  # fmt: skip
    assert Geraet.objects.get(kennung="binary_sensor.tuer_hof").werte["klasse"] == "door"
    assert "klasse" not in Geraet.objects.get(kennung="sensor.temperatur").werte
    g = ablauf.fenster_stand(Geraet.objects.get(kennung="binary_sensor.tuer_hof"))
    assert g.tuer and g.stand == "zu"


def test_anordnen_wie_batterien(admin_client):
    a = kontakt("Fenster A", "off", "Büro")
    b = kontakt("Fenster B", "on", "Lager")
    assert admin_client.get(reverse("gebaeude:anordnen", args=["fenster"])).status_code == 200
    gruppen = list(Abschnitt.objects.filter(seite="fenster"))
    assert [g.titel for g in gruppen] == ["Büro", "Lager"]
    admin_client.post(reverse("gebaeude:abschnitt_neu", args=["fenster"]), {"art": "ueberschrift"})
    kopf = Abschnitt.objects.get(seite="fenster", art="ueberschrift")
    daten = [{"id": kopf.pk, "titel": "Erdgeschoss"},
             {"id": gruppen[0].pk, "titel": "Alle", "breite": "halb", "geraete": [b.pk, a.pk]},
             {"id": gruppen[1].pk, "titel": "Leer", "geraete": []}]  # fmt: skip
    antwort = admin_client.post(reverse("gebaeude:anordnen_speichern", args=["fenster"]),
                                json.dumps(daten), content_type="application/json")  # fmt: skip
    assert antwort.status_code == 204
    bloecke = ablauf.fenster()
    assert [(x.titel, [g.name for g in x.geraete]) for x in bloecke] == [
        ("Erdgeschoss", []),
        ("Alle", ["Fenster B", "Fenster A"]),
        ("Leer", []),
    ]
    # die Batterieseite bleibt davon unberührt
    assert not Abschnitt.objects.filter(seite="batterien").exists()
    html = admin_client.get(SEITE).content.decode()
    assert "Erdgeschoss" in html and "breite--halb" in html


def test_rechte(benutzer_mit_rolle, anmelden, recht_geben):
    kontakt("Fenster Lager", "on", "Lager")
    c = anmelden(Client(), benutzer_mit_rolle("angestellt", rollen.BUERO))
    assert c.get(SEITE).status_code == 403
    recht_geben(rollen.BUERO, "gebaeude.fenster")
    html = c.get(SEITE).content.decode()
    assert "Fenster Lager" in html and "Anordnen" not in html
    start = c.get(reverse("core:start")).content.decode()
    assert f'href="{SEITE}"' in start  # die Meldung auf der Startseite führt hierher
    assert c.get(reverse("gebaeude:anordnen", args=["fenster"])).status_code == 403


def test_menue(admin):
    from django.test import RequestFactory

    from apps.core.menue import menue

    anfrage = RequestFactory().get("/")
    anfrage.user = admin
    gebaeude = next(b for b in menue(anfrage) if b["titel"] == "Gebäude")
    urls = [e.get("url") for e in gebaeude["eintraege"]]
    assert urls.count(SEITE) == 1  # ein Eintrag für beide Rechte


def test_offene_fenster_stehen_im_kasten_der_begruessung(admin_client):
    """Die Meldung steht oben bei „Hallo …“, vor dem Schnellzugriff und den Link-Kacheln."""
    kontakt("Fenster Büro", "on", "Büro")
    html = admin_client.get(reverse("core:start")).content.decode()
    hallo = html.index("<h1>Hallo")
    meldung = html.index('id="gebaeude-startseite"')
    ende = html.index("</section>", hallo)
    assert hallo < meldung < ende
