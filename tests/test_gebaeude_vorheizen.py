"""Modul Gebäude: Räume heizen nach Außentemperatur (ADR 0252). Alle Daten sind erfunden."""

import datetime as dt
import json
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf, vorheizen
from apps.gebaeude.forms import VorheizenEinstellungenForm, VorheizenForm
from apps.gebaeude.models import Auftrag, GebaeudeEinstellungen, Geraet, Vorheizen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:vorheizen")
JETZT = reverse("gebaeude:vorheizen_jetzt")


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def geraete():
    heiz = Geraet.objects.create(kennung="climate.raum_a", name="Heizkörper Fenster", raum="Büro",
                                 art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                                 zustand="heat", werte={"ist": "15", "soll": "16"})  # fmt: skip
    komfort = Geraet.objects.create(kennung="input_boolean.komfort", name="Komfort Büro",
                                    art=Geraet.Art.LICHT, anzeigen=True, schaltbar=True,
                                    schalterseite="heizung", zustand="off")  # fmt: skip
    aussen = Geraet.objects.create(kennung="sensor.aussen", name="Außen", zustand="3.5",
                                   werte={"einheit": "°C"}, gemeldet_am=timezone.now())  # fmt: skip
    e = GebaeudeEinstellungen.laden()
    e.aussen_fuehler = aussen
    e.save()
    return heiz, komfort, aussen


def _zeit(tag, stunde, minute=0):
    return timezone.make_aware(dt.datetime.combine(tag, dt.time(stunde, minute)))


def _plan(heiz=None, komfort=None, **felder):
    p = Vorheizen.objects.create(ankunft=dt.time(9, 0), **felder)
    if heiz:
        p.heizkoerper.add(heiz)
    if komfort:
        p.schalter.add(komfort)
    return p


def test_vorlauf_nach_aussentemperatur():
    e = GebaeudeEinstellungen.laden()
    assert vorheizen.vorlauf(-3, e) == 60
    assert vorheizen.vorlauf(4.9, e) == 60
    assert vorheizen.vorlauf(5, e) == 45
    assert vorheizen.vorlauf(9.9, e) == 45
    assert vorheizen.vorlauf(10, e) == 30
    assert vorheizen.vorlauf(None, e) == 60  # ohne Wert lieber zu früh


def test_aussen_nur_frisch_und_als_zahl(geraete):
    _, _, aussen = geraete
    assert vorheizen.aussen() == 3.5
    Geraet.objects.filter(pk=aussen.pk).update(gemeldet_am=timezone.now() - dt.timedelta(hours=3))
    assert vorheizen.aussen() is None
    Geraet.objects.filter(pk=aussen.pk).update(gemeldet_am=timezone.now(), zustand="unavailable")
    assert vorheizen.aussen() is None


def test_ohne_fuehler_gilt_das_wetter_der_kopfzeile(monkeypatch):
    """Ein Außenfühler ist nicht nötig: dann gilt die Temperatur aus dem Modul Wetter."""
    from apps.wetter import wetter

    monkeypatch.setattr(wetter, "aussentemperatur", lambda: (7.0, "Musterstadt"))
    assert vorheizen.messung() == (None, "")  # Modul Wetter aus
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude", "wetter"]
    t.save()
    assert vorheizen.messung() == (7.0, "Wetter in Musterstadt")
    assert vorheizen.vorlauf(vorheizen.aussen()) == 45
    monkeypatch.setattr(wetter, "aussentemperatur", lambda: None)
    assert vorheizen.aussen() is None


def test_frischer_fuehler_geht_vor_dem_wetter(geraete, monkeypatch):
    from apps.wetter import wetter

    _, _, aussen = geraete
    monkeypatch.setattr(wetter, "aussentemperatur", lambda: (12.0, "Musterstadt"))
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude", "wetter"]
    t.save()
    assert vorheizen.messung() == (3.5, "Außenfühler „Außen“")
    Geraet.objects.filter(pk=aussen.pk).update(gemeldet_am=timezone.now() - dt.timedelta(hours=3))
    assert vorheizen.messung() == (12.0, "Wetter in Musterstadt")


def test_ohne_plan_wird_kein_wetter_abgerufen(monkeypatch):
    from apps.wetter import wetter

    def nie():
        raise AssertionError("kein Abruf ohne Plan")

    monkeypatch.setattr(wetter, "aussentemperatur", nie)
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude", "wetter"]
    t.save()
    assert vorheizen.pruefen() == 0


def test_seite_nennt_die_quelle(admin_client, monkeypatch):
    from apps.wetter import wetter

    monkeypatch.setattr(wetter, "aussentemperatur", lambda: (2.0, "Musterstadt"))
    inhalt = admin_client.get(SEITE).content.decode()
    assert "keine Außentemperatur bekannt" in inhalt
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude", "wetter"]
    t.save()
    inhalt = admin_client.get(SEITE).content.decode()
    assert "2,0 °C" in inhalt and "Wetter in Musterstadt" in inhalt


def test_einmal_startet_rechtzeitig_und_nur_einmal(geraete):
    heiz, komfort, _ = geraete
    morgen = timezone.localdate() + dt.timedelta(days=1)
    plan = _plan(heiz, komfort, datum=morgen, grad=Decimal("21"))
    # 3,5 °C → 60 Minuten: um 7:59 noch nichts, ab 8:00 schaltet es
    assert vorheizen.pruefen(_zeit(morgen, 7, 59)) == 0
    geraete[2].gemeldet_am = _zeit(morgen, 8, 0)
    Geraet.objects.filter(pk=geraete[2].pk).update(gemeldet_am=_zeit(morgen, 8, 0))
    assert vorheizen.pruefen(_zeit(morgen, 8, 0)) == 1
    heizen = Auftrag.objects.get(geraet=heiz)
    assert heizen.dienst == "climate.set_temperature" and heizen.daten == {"temperature": 21.0}
    assert "Vorheizen für 09:00 Uhr" in heizen.von
    assert Auftrag.objects.get(geraet=komfort).dienst == "homeassistant.turn_on"
    plan.refresh_from_db()
    assert not plan.aktiv and plan.aussen == 3.5 and plan.erledigt_fuer == _zeit(morgen, 9)
    assert vorheizen.pruefen(_zeit(morgen, 8, 1)) == 0
    assert Auftrag.objects.count() == 2


def test_waermer_draussen_spaeter_und_nach_ankunft_nichts(geraete):
    _, komfort, aussen = geraete
    morgen = timezone.localdate() + dt.timedelta(days=1)
    Geraet.objects.filter(pk=aussen.pk).update(zustand="12", gemeldet_am=_zeit(morgen, 8))
    _plan(komfort=komfort, datum=morgen)
    assert vorheizen.pruefen(_zeit(morgen, 8, 29)) == 0
    assert vorheizen.pruefen(_zeit(morgen, 8, 30)) == 1
    # verpasste Ankunft (keine Verbindung): danach wird nicht mehr geschaltet
    _plan(komfort=komfort, datum=timezone.localdate() - dt.timedelta(days=1))
    assert vorheizen.pruefen(_zeit(morgen, 9, 30)) == 0


def test_jede_woche_an_gewaehlten_tagen(geraete):
    heiz, _, _ = geraete
    heute = timezone.localdate()
    montag = heute + dt.timedelta(days=(7 - heute.weekday()) % 7 or 7)
    plan = _plan(heiz, wochentage="0,3", grad=Decimal("20"))  # Mo und Do
    assert vorheizen.naechste_ankunft(plan, _zeit(montag, 6)) == _zeit(montag, 9)
    assert vorheizen.pruefen(_zeit(montag, 8, 10)) == 1
    plan.refresh_from_db()
    assert plan.aktiv  # wiederkehrend bleibt aktiv
    donnerstag = montag + dt.timedelta(days=3)
    assert vorheizen.naechste_ankunft(plan, _zeit(montag, 8, 20)) == _zeit(donnerstag, 9)
    assert vorheizen.pruefen(_zeit(montag, 8, 30)) == 0
    # Dienstag nichts, Donnerstag wieder
    assert vorheizen.pruefen(_zeit(montag + dt.timedelta(days=1), 8, 30)) == 0
    assert vorheizen.pruefen(_zeit(donnerstag, 8, 30)) == 1
    # ausgesetzt: nichts
    Vorheizen.objects.filter(pk=plan.pk).update(aktiv=False)
    assert vorheizen.pruefen(_zeit(montag + dt.timedelta(days=7), 8, 30)) == 0


def test_nicht_mehr_freigegeben_wird_gemeldet(geraete):
    heiz, komfort, _ = geraete
    morgen = timezone.localdate() + dt.timedelta(days=1)
    plan = _plan(heiz, komfort, datum=morgen, grad=Decimal("21"))
    Geraet.objects.filter(pk=heiz.pk).update(schaltbar=False)
    assert vorheizen.pruefen(_zeit(morgen, 8, 30)) == 1
    plan.refresh_from_db()
    assert "Heizkörper Fenster" in plan.meldung
    assert list(Auftrag.objects.values_list("geraet", flat=True)) == [komfort.pk]


def test_taste_wird_gedrueckt(geraete):
    taste = Geraet.objects.create(kennung="button.komfort", name="Komfort Taste",
                                  art=Geraet.Art.TASTE, anzeigen=True, schaltbar=True,
                                  schalterseite="heizung")  # fmt: skip
    morgen = timezone.localdate() + dt.timedelta(days=1)
    _plan(komfort=taste, datum=morgen)
    vorheizen.pruefen(_zeit(morgen, 8, 30))
    assert Auftrag.objects.get(geraet=taste).dienst == "button.press"


def test_melden_von_home_assistant_startet(client, geraete):
    heiz, _, _ = geraete
    jetzt = timezone.localtime()
    ankunft = (jetzt + dt.timedelta(minutes=20)).time().replace(second=0, microsecond=0)
    p = Vorheizen.objects.create(ankunft=ankunft, datum=(jetzt + dt.timedelta(minutes=20)).date(),
                                 grad=Decimal("21.5"))  # fmt: skip
    p.heizkoerper.add(heiz)
    schluessel = ablauf.schluessel_neu()
    antwort = client.post(reverse("gebaeude:melden"),
                          json.dumps({"geraete": [{"id": "sensor.aussen", "zustand": "2"}]}),
                          content_type="application/json",
                          headers={"X-Gebaeude-Schluessel": schluessel}).json()  # fmt: skip
    assert antwort["auftraege"][0]["daten"] == {"temperature": 21.5}
    assert antwort["auftraege"][0]["ziel"] == "climate.raum_a"


def test_formular_pruefungen(geraete):
    heiz, komfort, _ = geraete
    morgen = (timezone.localdate() + dt.timedelta(days=1)).strftime("%d.%m.%Y")
    f = VorheizenForm({"wiederholung": "einmal", "ankunft": "09:00", "datum": ""})
    assert not f.is_valid()
    assert "datum" in f.errors and f.non_field_errors()
    f = VorheizenForm({"wiederholung": "woechentlich", "ankunft": "09:00",
                       "heizkoerper": [heiz.pk]})  # fmt: skip
    assert not f.is_valid() and "tage" in f.errors and "grad" in f.errors
    gestern = (timezone.localdate() - dt.timedelta(days=1)).strftime("%d.%m.%Y")
    f = VorheizenForm({"wiederholung": "einmal", "ankunft": "09:00", "datum": gestern,
                       "schalter": [komfort.pk]})  # fmt: skip
    assert "datum" in f.errors
    f = VorheizenForm({"wiederholung": "einmal", "ankunft": "09:00", "datum": morgen,
                       "heizkoerper": [heiz.pk], "grad": "20.0"})  # fmt: skip
    assert f.is_valid(), f.errors
    # Vorgaben der Heizungsseite stehen zur Wahl
    assert ("20.0", "Normal (20,0 °C)") in f.fields["grad"].choices
    # nicht freigegebene Geräte stehen nicht zur Wahl
    Geraet.objects.create(kennung="light.flur", name="Licht Flur", art=Geraet.Art.LICHT,
                          anzeigen=True, schaltbar=True)  # fmt: skip
    assert [g.name for g in VorheizenForm().fields["schalter"].queryset] == ["Komfort Büro"]


def test_seite_anlegen_aendern_loeschen(admin_client, geraete):
    heiz, komfort, _ = geraete
    morgen = timezone.localdate() + dt.timedelta(days=1)
    html = admin_client.get(SEITE).content.decode()
    assert "Draußen jetzt <strong>3,5 °C</strong>" in html and "60 Minuten" in html
    antwort = admin_client.post(SEITE, {
        "neu-titel": "Besprechung", "neu-wiederholung": "einmal",
        "neu-datum": morgen.strftime("%d.%m.%Y"), "neu-ankunft": "10:00",
        "neu-heizkoerper": [heiz.pk], "neu-grad": "21.0", "neu-schalter": [komfort.pk],
    })  # fmt: skip
    assert antwort.status_code == 302
    plan = Vorheizen.objects.get()
    assert plan.titel == "Besprechung" and plan.grad == Decimal("21.0")
    assert plan.angelegt_von is not None
    html = admin_client.get(SEITE).content.decode()
    assert "Besprechung" in html and "09:00 Uhr" in html  # Start eine Stunde vorher
    # einmal erledigt → mit neuem Datum wieder aktiv
    Vorheizen.objects.filter(pk=plan.pk).update(aktiv=False, gestartet_am=timezone.now())
    url = reverse("gebaeude:vorheizen_bearbeiten", args=[plan.pk])
    assert "data-autosave" in admin_client.get(url).content.decode()
    uebermorgen = morgen + dt.timedelta(days=1)
    admin_client.post(url, {
        "titel": "Besprechung", "wiederholung": "einmal", "ankunft": "10:00",
        "datum": uebermorgen.strftime("%d.%m.%Y"), "heizkoerper": [heiz.pk], "grad": "21.0",
    })  # fmt: skip
    plan.refresh_from_db()
    assert plan.aktiv and plan.datum == uebermorgen and not plan.schalter.exists()
    # auf jede Woche umstellen
    admin_client.post(url, {
        "titel": "Besprechung", "wiederholung": "woechentlich", "tage": ["1", "3"],
        "ankunft": "10:00", "heizkoerper": [heiz.pk], "grad": "21.0", "aktiv": "on",
    })  # fmt: skip
    plan.refresh_from_db()
    assert plan.wochentage == "1,3" and plan.datum is None and plan.tage_text == "Di, Do"
    admin_client.post(reverse("gebaeude:vorheizen_loeschen", args=[plan.pk]))
    assert not Vorheizen.objects.exists()
    from apps.core.models import PapierkorbEintrag

    assert PapierkorbEintrag.objects.filter(art="Vorheizen").exists()


def test_menue_nur_wenn_etwas_freigegeben(admin_client):
    assert "Räume heizen" not in admin_client.get(reverse("core:start")).content.decode()
    Geraet.objects.create(kennung="climate.x", name="Heizkörper", art=Geraet.Art.HEIZUNG,
                          anzeigen=True, schaltbar=True)  # fmt: skip
    assert "Räume heizen" in admin_client.get(reverse("core:start")).content.decode()


def test_einstellungen(admin_client, geraete):
    _, _, aussen = geraete
    e = GebaeudeEinstellungen.laden()
    f = VorheizenEinstellungenForm(instance=e)
    assert list(f.fields["aussen_fuehler"].queryset) == [aussen]
    f = VorheizenEinstellungenForm({"aussen_fuehler": aussen.pk, "vorlauf_kalt": 70,
                                    "grenze_mild": 8, "vorlauf_mild": 40, "grenze_warm": 8,
                                    "vorlauf_warm": 20}, instance=e)  # fmt: skip
    assert "grenze_warm" in f.errors
    antwort = admin_client.post(reverse("gebaeude:einrichten"), {
        "vorheizeneinstellungen": "1", "vorheizen-aussen_fuehler": aussen.pk,
        "vorheizen-komfort_grad": "21",
        "vorheizen-absenk_grad": "16",
        "vorheizen-vorlauf_kalt": 70, "vorheizen-grenze_mild": 3, "vorheizen-vorlauf_mild": 50,
        "vorheizen-grenze_warm": 12, "vorheizen-vorlauf_warm": 25,
    })  # fmt: skip
    assert antwort.status_code == 302
    e.refresh_from_db()
    assert (e.vorlauf_kalt, e.grenze_mild, e.grenze_warm) == (70, 3, 12)
    assert vorheizen.vorlauf(3.5) == 50


def test_ohne_recht_kein_zugriff(benutzer_mit_rolle, anmelden, recht_geben):
    from django.test import Client

    from apps.konten import rollen

    c = anmelden(Client(), benutzer_mit_rolle("angestellt", rollen.BUERO))
    assert c.get(SEITE).status_code == 403
    recht_geben(rollen.BUERO, "gebaeude.vorheizen")
    assert c.get(SEITE).status_code == 200


def test_schnellzugriff_nur_mit_recht_und_wenn_eingerichtet(benutzer_mit_rolle, anmelden,
                                                            recht_geben):  # fmt: skip
    from django.test import Client

    from apps.konten import rollen

    c = anmelden(Client(), benutzer_mit_rolle("vorstand", rollen.BUERO))
    start = reverse("core:start")
    recht_geben(rollen.BUERO, "gebaeude.vorheizen")
    assert 'id="start-vorheizen"' not in c.get(start).content.decode()  # nichts freigegeben
    Geraet.objects.create(kennung="climate.x", name="Heizkörper", art=Geraet.Art.HEIZUNG,
                          anzeigen=True, schaltbar=True)  # fmt: skip
    seite = c.get(start).content.decode()
    assert 'id="start-vorheizen"' in seite and f'href="{JETZT}"' in seite
    ohne = anmelden(Client(), benutzer_mit_rolle("helfer", rollen.VERTEILUNG))
    assert 'id="start-vorheizen"' not in ohne.get(start).content.decode()


def test_jetzt_vorheizen_ein_knopf_je_raum(admin_client, geraete):
    """Die einfache Seite: ein Tipp auf den Raum stellt seine Heizkörper auf die
    Komforttemperatur – nichts weiter, und zurückgestellt wird nicht."""
    heiz = geraete[0]
    Geraet.objects.create(kennung="climate.raum_b", name="Heizkörper", raum="Küche",
                          art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True, zustand="heat",
                          werte={"ist": "17.5", "soll": "16"})  # fmt: skip
    Geraet.objects.create(kennung="climate.raum_c", name="gesperrt", raum="Lager",
                          art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=False)  # fmt: skip
    seite = admin_client.get(JETZT).content.decode()
    assert "Büro" in seite and "Küche" in seite and "Lager" not in seite
    # die Komfortschaltung ohne eingetragenen Raum hat ihren eigenen Knopf (Fixture „Komfort Büro“)
    assert "jetzt 15,0 °C" in seite and seite.count("Jetzt heizen") == 3
    assert reverse("gebaeude:vorheizen") in seite  # der Weg zum Planen
    # keine Sprechblase am Knopf: am Tablet stünde sonst ein „?“ als leere Kachel daneben
    kacheln = seite.split('class="vorheizen-kacheln"')[1].split('class="vorheizen-absenken"')[0]
    assert "data-erklaerung" not in kacheln
    antwort = admin_client.post(JETZT, {"raum": "Büro"})
    assert antwort.status_code == 302 and antwort.url == JETZT
    auftrag = Auftrag.objects.get()
    assert auftrag.geraet == heiz and auftrag.dienst == "climate.set_temperature"
    assert auftrag.daten == {"temperature": 21.0} and "Jetzt heizen" in auftrag.von
    # der Knopf zeigt den Stand: erst unterwegs, nach der Bestätigung „heizt“
    teil = admin_client.get(JETZT, headers={"HX-Request": "true"}).content.decode()
    assert "wird eingeschaltet" in teil and "<h1" not in teil
    Auftrag.objects.all().delete()
    Geraet.objects.filter(pk=heiz.pk).update(werte={"ist": "15", "soll": "21"})
    assert "✓ heizt auf 21 °C" in admin_client.get(JETZT).content.decode()
    # einen Raum, den es hier nicht gibt, schaltet niemand
    admin_client.post(JETZT, {"raum": "Lager"})
    assert not Auftrag.objects.exists()


def test_jetzt_vorheizen_raeume_und_temperatur_einstellbar(admin_client, geraete):
    Geraet.objects.create(kennung="climate.raum_b", name="Heizkörper", raum="Küche",
                          art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True)  # fmt: skip
    e = GebaeudeEinstellungen.laden()
    form = VorheizenEinstellungenForm(instance=e)
    assert [n for n, _ in form.fields["vorheizen_raeume"].choices] == [
        "Büro", "Komfort Büro", "Küche",
    ]  # fmt: skip
    daten = {"komfort_grad": "22.5", "absenk_grad": "16", "vorheizen_raeume": ["Küche"],
             "aussen_fuehler": "", "vorlauf_kalt": 60, "grenze_mild": 5, "vorlauf_mild": 45,
             "grenze_warm": 10, "vorlauf_warm": 30}  # fmt: skip
    form = VorheizenEinstellungenForm(daten, instance=e)
    assert form.is_valid(), form.errors
    form.save()
    assert [r.name for r in vorheizen.raeume()] == ["Küche"]
    admin_client.post(JETZT, {"raum": "Küche"})
    assert Auftrag.objects.get().daten == {"temperature": 22.5}
    admin_client.post(JETZT, {"raum": "Büro"})  # nicht angehakt: kein Knopf, kein Auftrag
    assert Auftrag.objects.count() == 1
    assert not VorheizenEinstellungenForm({**daten, "komfort_grad": "21.3"}, instance=e).is_valid()
    assert not VorheizenEinstellungenForm({**daten, "komfort_grad": "40"}, instance=e).is_valid()


def test_jetzt_vorheizen_komfortschaltung_und_ohne_raum(admin_client, geraete):
    """Ein Raum bekommt seinen Knopf auch über die Komfortschaltung; ein Heizkörper ohne
    eingetragenen Raum steht unter seinem eigenen Namen."""
    heiz, komfort, _ = geraete
    Geraet.objects.filter(pk=komfort.pk).update(raum="Büro")
    Geraet.objects.create(kennung="input_boolean.komfort_b", name="Komfort", raum="Werkstatt",
                          art=Geraet.Art.LICHT, anzeigen=True, schaltbar=True,
                          schalterseite="heizung", zustand="off")  # fmt: skip
    Geraet.objects.create(kennung="button.komfort_c", name="Komfort-Taste", raum="Flur",
                          art=Geraet.Art.TASTE, anzeigen=True, schaltbar=True,
                          schalterseite="heizung")  # fmt: skip
    Geraet.objects.create(kennung="climate.ohne_raum", name="Heizkörper Eingang",
                          art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                          werte={"ist": "14", "soll": "16"})  # fmt: skip
    assert [r.name for r in vorheizen.raeume()] == [
        "Büro", "Flur", "Heizkörper Eingang", "Werkstatt",
    ]  # fmt: skip
    # Büro: Heizkörper auf Komfort und die Komfortschaltung an
    admin_client.post(JETZT, {"raum": "Büro"})
    assert {(a.geraet_id, a.dienst) for a in Auftrag.objects.all()} == {
        (heiz.pk, "climate.set_temperature"), (komfort.pk, "homeassistant.turn_on"),
    }  # fmt: skip
    Auftrag.objects.all().delete()
    # nur eine Komfortschaltung im Raum: ein Auftrag, danach zeigt der Knopf „heizt“
    admin_client.post(JETZT, {"raum": "Werkstatt"})
    assert Auftrag.objects.get().geraet.kennung == "input_boolean.komfort_b"
    Auftrag.objects.all().delete()
    Geraet.objects.filter(kennung="input_boolean.komfort_b").update(zustand="on")
    werkstatt = next(r for r in vorheizen.raeume() if r.name == "Werkstatt")
    assert werkstatt.stand == "heizt"
    # eine Taste wird gedrückt und meldet keinen Zustand
    admin_client.post(JETZT, {"raum": "Flur"})
    assert Auftrag.objects.get().geraet.kennung == "button.komfort_c"
    assert next(r for r in vorheizen.raeume() if r.name == "Flur").stand == ""
    Auftrag.objects.all().delete()
    admin_client.post(JETZT, {"raum": "Heizkörper Eingang"})
    assert Auftrag.objects.get().geraet.kennung == "climate.ohne_raum"


def test_jetzt_vorheizen_sagt_warum_kein_knopf_da_ist(admin_client, benutzer_mit_rolle, anmelden,
                                                       recht_geben):  # fmt: skip
    """Ohne Knopf erfährt der Admin den Grund – wer nur vorheizen darf, nur dass keiner da ist."""
    from django.test import Client

    from apps.konten import rollen

    assert "noch keinen Heizkörper gemeldet" in admin_client.get(JETZT).content.decode()
    Geraet.objects.create(kennung="climate.raum_a", name="Heizkörper", raum="Büro",
                          art=Geraet.Art.HEIZUNG)  # fmt: skip
    seite = admin_client.get(JETZT).content.decode()
    assert "1 Heizkörper gemeldet, aber keiner ist freigegeben" in seite
    Geraet.objects.update(anzeigen=True, schaltbar=True)
    e = GebaeudeEinstellungen.laden()
    e.vorheizen_raeume = "Lager"
    e.save()
    seite = admin_client.get(JETZT).content.decode()
    assert "nichts davon gehört zu den Räumen" in seite and "Jetzt heizen" not in seite
    recht_geben(rollen.VERTEILUNG, "gebaeude.vorheizen")
    helfer = anmelden(Client(), benutzer_mit_rolle("helfer", rollen.VERTEILUNG))
    seite = helfer.get(JETZT).content.decode()
    assert "Hier steht noch kein Knopf" in seite and "So bekommen die Räume" not in seite
    e.vorheizen_raeume = ""
    e.save()
    assert "Jetzt heizen" in helfer.get(JETZT).content.decode()


def test_alle_raeume_absenken(admin_client, geraete):
    """Ein Knopf für alle: Heizkörper auf die Absenktemperatur, Komfortschaltung aus."""
    heiz, komfort, _ = geraete
    Geraet.objects.filter(pk=komfort.pk).update(raum="Büro", zustand="on")
    Geraet.objects.create(kennung="climate.raum_b", name="Heizkörper", raum="Küche",
                          art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                          werte={"ist": "20", "soll": "21"})  # fmt: skip
    Geraet.objects.create(kennung="button.komfort_c", name="Komfort-Taste", raum="Flur",
                          art=Geraet.Art.TASTE, anzeigen=True, schaltbar=True,
                          schalterseite="heizung")  # fmt: skip
    Geraet.objects.create(kennung="climate.raum_d", name="gesperrt", raum="Lager",
                          art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=False)  # fmt: skip
    seite = admin_client.get(JETZT).content.decode()
    assert "Alle Räume auf 16 °C absenken" in seite and 'name="absenken"' in seite
    antwort = admin_client.post(JETZT, {"absenken": "1"})
    assert antwort.status_code == 302 and antwort.url == JETZT
    auftraege = {(a.geraet.kennung, a.dienst) for a in Auftrag.objects.all()}
    assert auftraege == {
        ("climate.raum_a", "climate.set_temperature"),
        ("climate.raum_b", "climate.set_temperature"),
        ("input_boolean.komfort", "homeassistant.turn_off"),
    }  # eine Taste lässt sich nicht ausschalten, Gesperrtes bleibt unberührt
    temperaturen = {a.daten.get("temperature") for a in Auftrag.objects.filter(
        dienst="climate.set_temperature")}  # fmt: skip
    assert temperaturen == {16.0}
    assert all("Alle Räume absenken" in a.von for a in Auftrag.objects.all())
    # die Temperatur stellt die Tafel ein; nur angehakte Räume
    Auftrag.objects.all().delete()
    e = GebaeudeEinstellungen.laden()
    e.absenk_grad, e.vorheizen_raeume = 17.5, "Küche"
    e.save()
    admin_client.post(JETZT, {"absenken": "1"})
    auftrag = Auftrag.objects.get()
    assert auftrag.geraet.kennung == "climate.raum_b" and auftrag.daten == {"temperature": 17.5}
    # ohne Knopf auf der Seite auch kein Absenken-Knopf
    e.vorheizen_raeume = "Dachboden"
    e.save()
    assert 'name="absenken"' not in admin_client.get(JETZT).content.decode()
