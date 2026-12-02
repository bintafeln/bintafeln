"""Modul Gebäude (ADR 0212): Home Assistant meldet Zustände und holt Schaltaufträge ab; die Seite
zeigt Fenster, Heizung, Licht und Strom; geschaltet wird nur Freigegebenes."""

import datetime as dt
import json

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Auftrag, GebaeudeEinstellungen, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
MELDEN = reverse("gebaeude:melden")
SEITE = reverse("gebaeude:uebersicht")
ZEILEN = [
    {"id": "climate.buero", "zustand": "heat", "name": "Büro", "ist": 19.5, "soll": 21},
    {"id": "binary_sensor.fenster_lager", "zustand": "on", "name": "Fenster Lager",
     "klasse": "window"},
    {"id": "binary_sensor.tuer_hof", "zustand": "off", "name": "Tür Hof", "klasse": "door"},
    {"id": "light.flur", "zustand": "on", "name": "Flur"},
    {"id": "sensor.strom", "zustand": "1234", "name": "Strom gesamt", "einheit": "W"},
    {"id": "sensor.feuchte", "zustand": "55", "name": "Feuchte Lager", "einheit": "%"},
]  # fmt: skip


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def schluessel():
    return ablauf.schluessel_neu()


def _melden(client, schluessel, zeilen=ZEILEN):
    return client.post(MELDEN, json.dumps({"geraete": zeilen}), content_type="application/json",
                       headers={"X-Gebaeude-Schluessel": schluessel})  # fmt: skip


@pytest.fixture
def geraete(client, schluessel):
    _melden(client, schluessel)
    Geraet.objects.update(anzeigen=True)
    Geraet.objects.filter(art__in=["heizung", "licht"]).update(schaltbar=True)
    return {g.kennung: g for g in Geraet.objects.all()}


def test_melden_legt_geraete_an_und_raet_die_art(client, schluessel):
    antwort = _melden(client, schluessel)
    assert antwort.status_code == 200 and antwort.json() == {"auftraege": []}
    arten = dict(Geraet.objects.values_list("kennung", "art"))
    assert arten == {
        "climate.buero": "heizung", "binary_sensor.fenster_lager": "fenster",
        "binary_sensor.tuer_hof": "fenster", "light.flur": "licht", "sensor.strom": "strom",
        "sensor.feuchte": "sonstiges",
    }  # fmt: skip
    buero = Geraet.objects.get(kennung="climate.buero")
    assert buero.werte == {"ist": "19.5", "soll": "21.0", "einheit": ""}
    assert not buero.anzeigen and not buero.schaltbar  # erst die Tafel gibt frei
    assert ablauf.verbunden() is True
    # ein zweites Mal: Zustand neu, Name und Einstellungen der Tafel bleiben
    buero.name, buero.raum, buero.anzeigen = "Heizung Büro", "Büro", True
    buero.save()
    _melden(client, schluessel, [{"id": "climate.buero", "zustand": "off", "name": "Anders",
                                  "soll": "unlesbar"}, "Unsinn", {"id": "ohnepunkt"}])  # fmt: skip
    buero.refresh_from_db()
    assert (buero.name, buero.zustand, buero.anzeigen) == ("Heizung Büro", "off", True)
    assert buero.werte["soll"] is None and Geraet.objects.count() == 6


def test_melden_nur_mit_gueltigem_schluessel(client, schluessel):
    assert _melden(client, "falsch").status_code == 403
    assert _melden(client, "").status_code == 403
    assert client.get(MELDEN).status_code == 405
    kopf = {"X-Gebaeude-Schluessel": schluessel}
    for inhalt in ("kein json", "[]"):
        antwort = client.post(MELDEN, inhalt, content_type="application/json", headers=kopf)
        assert antwort.status_code == 400
    assert not Geraet.objects.exists()
    neu = ablauf.schluessel_neu()  # der alte gilt nicht mehr
    assert _melden(client, schluessel).status_code == 403
    assert _melden(client, neu).status_code == 200
    ablauf.schluessel_sperren()
    assert _melden(client, neu).status_code == 403
    assert GebaeudeEinstellungen.laden().schluessel_hash == ""


def test_seite_zeigt_alles_und_was_offen_ist(admin_client, geraete):
    html = admin_client.get(SEITE).content.decode()
    assert "1 Fenster oder Tür offen" in html and "Fenster Lager" in html
    assert "jetzt 19.5 °C" in html and "gewünscht <strong>21.0 °C</strong>" in html
    assert "1234" in html and "Strom gesamt" in html and "+ wärmer" in html
    start = admin_client.get(reverse("core:start")).content.decode()
    assert "gebaeude-startseite" in start and "Fenster Lager" in start
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "<h1>" not in teil and "Fenster Lager" in teil  # nur der Stand zum Nachladen
    # ist alles zu, steht nichts auf der Startseite
    Geraet.objects.filter(art="fenster").update(zustand="off")
    assert "gebaeude-startseite" not in admin_client.get(reverse("core:start")).content.decode()


def test_schalten_legt_auftrag_an_den_home_assistant_abholt(admin_client, client, schluessel,
                                                           geraete):  # fmt: skip
    buero, flur = geraete["climate.buero"], geraete["light.flur"]
    for _ in range(2):  # zweimal wärmer: vom gewünschten Wert aus weiter
        admin_client.post(reverse("gebaeude:schalten", args=[buero.pk]), {"aktion": "waermer"})
    admin_client.post(reverse("gebaeude:schalten", args=[flur.pk]), {"aktion": "aus"})
    admin_client.post(reverse("gebaeude:schalten", args=[buero.pk]), {"aktion": "aus"})
    texte = list(Auftrag.objects.order_by("pk").values_list("text", flat=True))
    assert texte == ["Büro auf 21,5 °C", "Büro auf 22,0 °C", "Flur aus", "Büro aus"]
    assert Auftrag.objects.first().von
    html = admin_client.get(SEITE).content.decode()
    assert "wartet auf Home Assistant" in html and "noch nicht abgeholt" in html
    auftraege = _melden(client, schluessel).json()["auftraege"]
    assert [(a["dienst"], a["ziel"], a["daten"]) for a in auftraege] == [
        ("climate.set_temperature", "climate.buero", {"temperature": 21.5}),
        ("climate.set_temperature", "climate.buero", {"temperature": 22.0}),
        ("homeassistant.turn_off", "light.flur", {}),
        ("climate.turn_off", "climate.buero", {}),
    ]
    assert _melden(client, schluessel).json() == {"auftraege": []}  # jeder nur einmal
    assert "wartet auf Home Assistant" not in admin_client.get(SEITE).content.decode()


def test_schalten_nur_freigegebenes_und_passendes(admin_client, geraete):
    buero, fenster = geraete["climate.buero"], geraete["binary_sensor.fenster_lager"]
    for geraet, aktion in ((fenster, "an"), (buero, "explodieren"), (geraete["light.flur"],
                                                                     "waermer")):  # fmt: skip
        with pytest.raises(ablauf.GebaeudeFehler):
            ablauf.schalten(geraet, aktion, "Test")
    buero.schaltbar = False
    buero.save()
    antwort = admin_client.post(reverse("gebaeude:schalten", args=[buero.pk]),
                                {"aktion": "waermer"}, follow=True)  # fmt: skip
    assert "nicht zum Schalten freigegeben" in antwort.content.decode()
    assert not Auftrag.objects.exists()
    buero.schaltbar, buero.werte = True, {"ist": None, "soll": None, "einheit": ""}
    buero.save()
    with pytest.raises(ablauf.GebaeudeFehler):  # ohne Solltemperatur kein wärmer
        ablauf.schalten(buero, "waermer", "Test")
    buero.werte = {"soll": "30.0"}
    buero.save()
    assert ablauf.schalten(buero, "waermer", "Test").daten == {"temperature": 30.0}  # Grenze
    assert ablauf.schalten(geraete["light.flur"], "an", "Test").dienst == "homeassistant.turn_on"


def test_alter_auftrag_verfaellt_und_gesperrtes_wird_nicht_ausgeliefert(client, schluessel,
                                                                       geraete):  # fmt: skip
    flur = geraete["light.flur"]
    alt = ablauf.schalten(flur, "aus", "Test")
    Auftrag.objects.filter(pk=alt.pk).update(angelegt_am=timezone.now() - dt.timedelta(minutes=11))
    neu = ablauf.schalten(flur, "an", "Test")
    Geraet.objects.filter(pk=flur.pk).update(schaltbar=False)  # inzwischen zurückgenommen
    assert _melden(client, schluessel).json() == {"auftraege": []}
    Geraet.objects.filter(pk=flur.pk).update(schaltbar=True)
    assert [a["nr"] for a in _melden(client, schluessel).json()["auftraege"]] == [neu.pk]
    Auftrag.objects.update(angelegt_am=timezone.now() - dt.timedelta(days=91))
    ablauf.fristen()
    assert not Auftrag.objects.exists()


def test_keine_verbindung_wird_angezeigt(admin_client, geraete):
    assert "Keine Verbindung" not in admin_client.get(SEITE).content.decode()
    GebaeudeEinstellungen.objects.update(letzter_kontakt=timezone.now() - dt.timedelta(minutes=6))
    assert ablauf.verbunden() is False
    assert "Keine Verbindung zu Home Assistant" in admin_client.get(SEITE).content.decode()
    GebaeudeEinstellungen.objects.update(letzter_kontakt=None)
    Geraet.objects.all().delete()
    html = admin_client.get(SEITE).content.decode()
    assert "noch nie gemeldet" in html and "noch kein Gerät" in html


def test_rechte_fenster_sehen_schalten(client, benutzer_mit_rolle, anmelden, recht_geben, geraete):
    konto = benutzer_mit_rolle("angestellt", rollen.BUERO)
    anmelden(client, konto)
    buero = geraete["climate.buero"]
    schalten = reverse("gebaeude:schalten", args=[buero.pk])
    assert client.get(SEITE).status_code == 403
    assert "gebaeude-startseite" not in client.get(reverse("core:start")).content.decode()
    recht_geben(rollen.BUERO, "gebaeude.fenster")  # nur Fenster und Türen
    html = client.get(SEITE).content.decode()
    assert "Fenster Lager" in html and "Tür Hof" in html
    assert "Büro" not in html and "Strom gesamt" not in html and "wärmer" not in html
    assert "gebaeude-startseite" in client.get(reverse("core:start")).content.decode()
    assert client.post(schalten, {"aktion": "aus"}).status_code == 403
    recht_geben(rollen.BUERO, "gebaeude.sehen")  # alles sehen, nichts schalten
    html = client.get(SEITE).content.decode()
    assert "Strom gesamt" in html and "wärmer" not in html
    assert client.post(schalten, {"aktion": "aus"}).status_code == 403
    assert client.get(reverse("gebaeude:einrichten")).status_code == 403
    recht_geben(rollen.BUERO, "gebaeude.schalten")
    assert "+ wärmer" in client.get(SEITE).content.decode()
    assert client.post(schalten, {"aktion": "aus"}).status_code == 302


def test_einrichten_schluessel_einmal_zeigen_und_geraete_pflegen(admin_client, client):
    seite = reverse("gebaeude:einrichten")
    html = admin_client.get(seite).content.decode()
    assert "kein Schlüssel" in html and "Noch kein Gerät gemeldet" in html
    antwort = admin_client.post(seite, {"schluessel": "neu"}, follow=True)
    html = antwort.content.decode()
    assert "wird nur dieses eine Mal gezeigt" in html
    schluessel = html.split("<code>")[1].split("</code>")[0]
    assert ablauf.schluessel_gilt(schluessel)
    assert schluessel not in admin_client.get(seite).content.decode()  # danach nie wieder
    assert schluessel not in GebaeudeEinstellungen.laden().schluessel_hash
    _melden(client, schluessel)
    html = admin_client.get(seite).content.decode()
    assert "climate.buero" in html and "verbunden" in html
    g = Geraet.objects.get(kennung="sensor.strom")
    daten = {"form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1", "form-0-id": g.pk,
             "form-0-name": "Strom Haus", "form-0-art": "strom", "form-0-raum": "Keller",
             "form-0-anzeigen": "on", "form-0-reihenfolge": "3"}  # fmt: skip
    assert admin_client.post(seite, daten | {"form-0-schaltbar": "on"}).status_code == 200
    assert admin_client.post(seite, daten).status_code == 302
    g.refresh_from_db()
    assert (g.name, g.raum, g.anzeigen, g.schaltbar) == ("Strom Haus", "Keller", True, False)
    admin_client.post(seite, {"schluessel": "sperren"})
    assert _melden(client, schluessel).status_code == 403


def test_melden_geht_ohne_csrf_marke(schluessel):
    """Home Assistant schickt keine CSRF-Marke: Die Meldung muss trotzdem ankommen. Der
    Test-Client prüft CSRF sonst nicht – deshalb hier ausdrücklich eingeschaltet."""
    from django.test import Client

    streng = Client(enforce_csrf_checks=True)
    antwort = streng.post(MELDEN, json.dumps({"geraete": []}), content_type="application/json",
                          headers={"X-Gebaeude-Schluessel": schluessel})  # fmt: skip
    assert antwort.status_code == 200 and antwort.json() == {"auftraege": []}
    # ohne Schlüssel bleibt es bei der Ablehnung – nicht bei einer Umleitung zur Anmeldung
    assert streng.post(MELDEN, "{}", content_type="application/json").status_code == 403


def test_nur_melden_ist_von_der_csrf_pruefung_ausgenommen():
    """Die Ausnahme gehört allein an die Adresse für Home Assistant – jede andere Ansicht des
    Moduls behält den Schutz."""
    from apps.gebaeude import urls, views

    assert getattr(views.melden, "csrf_exempt", False) is True
    assert not hasattr(views.batterien, "csrf_exempt")
    ausgenommen = [m.name for m in urls.urlpatterns if getattr(m.callback, "csrf_exempt", False)]
    assert ausgenommen == ["melden"]


def test_vorlage_fuer_home_assistant(admin_client):
    antwort = admin_client.get(reverse("gebaeude:vorlage"))
    text = antwort.content.decode()
    assert "attachment" in antwort["Content-Disposition"]
    assert "http://testserver/gebaeude/melden/" in text and "X-Gebaeude-Schluessel" in text
    assert "{{ repeat.item.dienst }}" in text
    assert "!secret bintafeln_schluessel" in text  # der Schlüssel steht nie in der Datei


def test_ohne_modul_nicht_erreichbar(admin_client, client, schluessel):
    t = TafelEinstellungen.laden()
    t.module = []
    t.save()
    assert admin_client.get(SEITE).status_code in (403, 404)
    assert _melden(client, schluessel).status_code in (403, 404)
