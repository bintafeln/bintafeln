"""Modul Gebäude: Seite „Monitore und Schalter“ mit kleiner Vorschau des Kundenmonitors (ADR 0230).
Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

from apps.aufruf.models import AufrufEinstellungen
from apps.ausgabe.models import Ausgabestelle
from apps.core import module
from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.forms import GeraetFormSet
from apps.gebaeude.models import Abschnitt, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:schalter")


@pytest.fixture(autouse=True)
def module_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude", "aufruf"]
    t.save()


@pytest.fixture
def monitor():
    return AufrufEinstellungen.laden(Ausgabestelle.objects.create(name="Waldweg"))


@pytest.fixture
def schalter(monitor):
    mit = Geraet.objects.create(kennung="switch.monitor_a", name="Monitor Eingang",
                                art=Geraet.Art.LICHT, anzeigen=True, schaltbar=True,
                                schalterseite="schalter", bildschirm=f"aufruf:{monitor.pk}",
                                zustand="on", raum="Flur")  # fmt: skip
    ohne = Geraet.objects.create(kennung="switch.monitor_b", name="Monitor Hof",
                                 art=Geraet.Art.LICHT, anzeigen=True, schaltbar=True,
                                 schalterseite="schalter", zustand="off", raum="Hof")  # fmt: skip
    Geraet.objects.create(kennung="light.flur", name="Licht Flur", art=Geraet.Art.LICHT,
                          anzeigen=True, schaltbar=True, zustand="on")  # fmt: skip
    return mit, ohne


def test_seite_zeigt_schalter_und_kleinen_monitor(admin_client, schalter, monitor):
    html = admin_client.get(SEITE).content.decode()
    assert "Monitor Eingang" in html and "Monitor Hof" in html and "Licht Flur" not in html
    assert 'role="switch" aria-checked="true"' in html and 'aria-checked="false"' in html
    vorschau = reverse("aufruf:vorschau", args=[monitor.pk])
    assert f'src="{vorschau}"' in html and "Kundenmonitor Waldweg" in html
    assert 'hx-preserve="true"' in html and "mini-monitor--an" in html
    # der Schlüssel des Monitors steht nie auf der Seite
    assert monitor.schluessel not in html
    # beim Erneuern (htmx) nur der Inhalt
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "<h1>" not in teil and "Monitor Eingang" in teil


def test_schalten_fuehrt_zurueck_auf_die_seite(admin_client, schalter):
    mit, _ = schalter
    antwort = admin_client.post(reverse("gebaeude:schalten", args=[mit.pk]),
                                {"aktion": "aus", "seite": "schalter"})  # fmt: skip
    assert antwort.url == SEITE
    html = admin_client.get(SEITE).content.decode()
    assert "wartet auf Home Assistant" in html
    # fremde Werte für „seite“ führen zur Übersicht
    antwort = admin_client.post(reverse("gebaeude:schalten", args=[mit.pk]),
                                {"aktion": "an", "seite": "https://anderswo"})  # fmt: skip
    assert antwort.url == reverse("gebaeude:uebersicht")


def test_vorschau_nur_mit_recht(client, benutzer_mit_rolle, anmelden, recht_geben, schalter,
                                monitor):  # fmt: skip
    wer = benutzer_mit_rolle("vorstand_test", rollen.AUSGABESTELLE)
    anmelden(client, wer)
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.sehen")
    html = client.get(SEITE).content.decode()
    assert "Monitor Eingang" in html and "mini-monitor-bild" not in html
    assert "Kundenmonitore als kleine Vorschau sehen" in html
    assert client.get(reverse("aufruf:vorschau", args=[monitor.pk])).status_code == 403
    recht_geben(rollen.AUSGABESTELLE, "aufruf.vorschau")
    assert "mini-monitor-bild" in client.get(SEITE).content.decode()


def test_vorschau_ohne_schluessel_stumm_und_einbettbar(admin_client, monitor):
    antwort = admin_client.get(reverse("aufruf:vorschau", args=[monitor.pk]))
    html = antwort.content.decode()
    assert antwort.status_code == 200 and antwort["X-Frame-Options"] == "SAMEORIGIN"
    assert monitor.schluessel not in html
    assert "const VORSCHAU = true" in html
    assert reverse("aufruf:vorschau_stand", args=[monitor.pk]) in html
    stand = admin_client.get(reverse("aufruf:vorschau_stand", args=[monitor.pk]))
    assert stand.status_code == 200 and stand.json()
    # der große Monitor mit Schlüssel bleibt, wie er ist: laut und nicht einbettbar
    gross = admin_client.get(reverse("aufruf:monitor", args=[monitor.schluessel]))
    assert "const VORSCHAU = false" in gross.content.decode()
    assert gross["X-Frame-Options"] == "DENY"


def test_vorschau_inaktive_stelle_und_ausgeschaltetes_modul(admin_client, monitor):
    stelle = monitor.ausgabestelle
    stelle.aktiv = False
    stelle.save()
    assert admin_client.get(reverse("aufruf:vorschau", args=[monitor.pk])).status_code == 404
    assert module.bildschirme() == []
    stelle.aktiv = True
    stelle.save()
    assert [b.titel for b in module.bildschirme()] == ["Kundenmonitor Waldweg"]
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    assert module.bildschirme() == []


def test_einrichten_waehlt_monitor_nur_fuer_die_seite(admin_client, monitor):
    g = Geraet.objects.create(kennung="switch.monitor_c", name="Monitor C", art=Geraet.Art.LICHT)
    formset = GeraetFormSet(queryset=Geraet.objects.all())
    wahl = dict(formset.forms[0].fields["bildschirm"].choices)
    assert wahl[f"aufruf:{monitor.pk}"] == "Kundenmonitor Waldweg"

    def daten(**felder):
        zeile = {"form-0-id": g.pk, "form-0-name": g.name, "form-0-art": "licht",
                 "form-0-reihenfolge": 0,
                 **{f"form-0-{k}": v for k, v in felder.items()}}  # fmt: skip
        return {"form-TOTAL_FORMS": 1, "form-INITIAL_FORMS": 1, **zeile}  # fmt: skip

    falsch = GeraetFormSet(daten(bildschirm=f"aufruf:{monitor.pk}"), queryset=Geraet.objects.all())
    assert not falsch.is_valid() and "bildschirm" in falsch.forms[0].errors
    richtig = GeraetFormSet(daten(schalterseite="schalter", bildschirm=f"aufruf:{monitor.pk}",
                                  schaltbar="on"), queryset=Geraet.objects.all())  # fmt: skip
    assert richtig.is_valid(), richtig.errors
    richtig.save()
    g.refresh_from_db()
    assert g.bildschirm == f"aufruf:{monitor.pk}" and g.schalterseite == "schalter"
    # ein gespeicherter Monitor, den es nicht mehr gibt, bleibt wählbar
    monitor.ausgabestelle.delete()
    wahl = dict(GeraetFormSet(queryset=Geraet.objects.all()).forms[0].fields["bildschirm"].choices)
    assert wahl[f"aufruf:{monitor.pk}"] == "(nicht mehr vorhanden)"


def test_seite_ohne_schalter_und_anordnen(admin_client):
    html = admin_client.get(SEITE).content.decode()
    assert "Noch kein Schalter auf dieser Seite" in html
    Geraet.objects.create(kennung="switch.m", name="Monitor M", art=Geraet.Art.LICHT,
                          anzeigen=True, schalterseite="schalter", raum="Saal")  # fmt: skip
    assert admin_client.get(reverse("gebaeude:anordnen", args=["schalter"])).status_code == 200
    ablauf.anordnen_beginnen(Abschnitt.Seite.SCHALTER)
    assert [b.titel for b in ablauf.schalter(None)] == ["Saal"]
