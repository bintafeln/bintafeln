"""„Gehen“, wenn keine Eingabe mehr kommt (ADR 0239). Nur Dokumentationsadressen
(203.0.113.0/24, 198.51.100.0/24) – nie eine echte Adresse."""

import datetime as dt
import importlib

import pytest
from django.apps import apps
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.konten import rollen
from apps.personal import automatisch
from apps.personal.models import ArbeitszeitEinstellungen, Zeitbuchung

pytestmark = pytest.mark.django_db

TAFEL = "203.0.113.7"
ANDERS = "198.51.100.20"
EINGABE = reverse("personal:eingabe")


@pytest.fixture
def fest(benutzer_mit_rolle):
    b = benutzer_mit_rolle("kim", rollen.AUSGABESTELLE)
    b.beschaeftigung = b.Beschaeftigung.FEST
    b.save()
    return b


@pytest.fixture
def ort():
    e = ArbeitszeitEinstellungen.laden()
    e.arbeitsort_1 = TAFEL
    e.save()
    return e


def test_vorgaben():
    e = ArbeitszeitEinstellungen.laden()
    assert e.ruhe_minuten == 15


def test_vorgabe_gehen_automatisch(fest):
    assert fest.zeit_gehen == fest.ZeitGehen.RUHE


def test_eingabe_haelt_die_zeit_offen(client, anmelden, fest, ort):
    anmelden(client, fest)
    beginn = timezone.now().replace(microsecond=0) - dt.timedelta(minutes=40)
    b = Zeitbuchung.objects.create(benutzer=fest, beginn=beginn, automatisch=True,
                                   zuletzt_aktiv=beginn + dt.timedelta(minutes=30))  # fmt: skip
    antwort = client.post(EINGABE, REMOTE_ADDR=TAFEL)
    assert antwort.status_code == 204
    b.refresh_from_db()
    assert b.ende is None and b.zuletzt_aktiv > beginn + dt.timedelta(minutes=35)


def test_ohne_eingabe_gehen_zur_letzten_eingabe(fest, ort):
    jetzt = timezone.now().replace(microsecond=0)
    letzte = jetzt - dt.timedelta(minutes=16)
    b = Zeitbuchung.objects.create(benutzer=fest, beginn=letzte - dt.timedelta(hours=1),
                                   automatisch=True, zuletzt_aktiv=letzte)  # fmt: skip
    call_command("benachrichtigungen_senden")
    b.refresh_from_db()
    assert b.ende == letzte and b.ende_automatisch


def test_vierzehn_minuten_noch_nicht(fest, ort):
    jetzt = timezone.now().replace(microsecond=0)
    b = Zeitbuchung.objects.create(benutzer=fest, beginn=jetzt - dt.timedelta(hours=1),
                                   automatisch=True,
                                   zuletzt_aktiv=jetzt - dt.timedelta(minutes=14))  # fmt: skip
    assert automatisch.ruhe_beenden(jetzt) == 0
    b.refresh_from_db()
    assert b.ende is None


def test_von_hand_bleibt_offen(fest, ort):
    fest.zeit_gehen = fest.ZeitGehen.HAND
    fest.save()
    jetzt = timezone.now()
    Zeitbuchung.objects.create(
        benutzer=fest,
        beginn=jetzt - dt.timedelta(hours=3),
        automatisch=True,
        zuletzt_aktiv=jetzt - dt.timedelta(hours=2),
    )
    assert automatisch.ruhe_beenden(jetzt) == 0


def test_eingabe_nach_der_ruhezeit_kommt_neu(client, anmelden, fest, ort):
    anmelden(client, fest)
    letzte = timezone.now().replace(microsecond=0) - dt.timedelta(minutes=30)
    alt = Zeitbuchung.objects.create(benutzer=fest, beginn=letzte - dt.timedelta(hours=1),
                                     automatisch=True, zuletzt_aktiv=letzte)  # fmt: skip
    client.post(EINGABE, REMOTE_ADDR=TAFEL)
    alt.refresh_from_db()
    assert alt.ende == letzte
    neu = Zeitbuchung.objects.get(benutzer=fest, ende__isnull=True)
    assert neu.automatisch and neu.pk != alt.pk


def test_eingabe_von_anderswo_zaehlt_nicht(client, anmelden, fest, ort):
    anmelden(client, fest)
    letzte = timezone.now().replace(microsecond=0) - dt.timedelta(minutes=5)
    b = Zeitbuchung.objects.create(benutzer=fest, beginn=letzte - dt.timedelta(hours=1),
                                   automatisch=True, zuletzt_aktiv=letzte)  # fmt: skip
    assert client.post(EINGABE, REMOTE_ADDR=ANDERS).status_code == 204
    b.refresh_from_db()
    assert b.zuletzt_aktiv == letzte


def test_nur_post_und_angemeldet(client, anmelden, fest):
    assert client.post(EINGABE).status_code == 302  # zur Anmeldung
    anmelden(client, fest)
    assert client.get(EINGABE).status_code == 405


def test_skript_nur_am_arbeitsort(client, anmelden, fest, ort):
    anmelden(client, fest)
    seite = reverse("personal:meine_arbeitszeit")
    assert "arbeitszeit_eingabe.js" in client.get(seite, REMOTE_ADDR=TAFEL).content.decode()
    # innerhalb der Minute gilt der vermerkte Stand, ohne Abfrage
    assert "arbeitszeit_eingabe.js" in client.get(seite, REMOTE_ADDR=ANDERS).content.decode()
    sitzung = client.session
    sitzung[automatisch.SITZUNG_NAECHSTER] = 0  # eine Minute später
    sitzung.save()
    assert "arbeitszeit_eingabe.js" not in client.get(seite, REMOTE_ADDR=ANDERS).content.decode()


def test_skript_nicht_ohne_erfassung(client, anmelden, benutzer_mit_rolle, ort):
    ehrenamt = benutzer_mit_rolle("eva", rollen.AUSGABESTELLE)
    anmelden(client, ehrenamt)
    assert "arbeitszeit_eingabe.js" not in client.get("/", REMOTE_ADDR=TAFEL).content.decode()


def test_migrationen(fest):
    konten = importlib.import_module("apps.konten.migrations.0054_gehen_ohne_eingabe")
    personal = importlib.import_module("apps.personal.migrations.0012_gehen_ohne_eingabe")
    fest.zeit_gehen = ""
    fest.save()
    konten.automatisch(apps, None)
    fest.refresh_from_db()
    assert fest.zeit_gehen == "ruhe"
    fest.zeit_gehen = "hand"
    fest.save()
    konten.zurueck(apps, None)
    fest.refresh_from_db()
    assert fest.zeit_gehen == ""
    e = ArbeitszeitEinstellungen.laden()
    e.ruhe_minuten = 60
    e.save()
    personal.kuerzer(apps, None)
    assert ArbeitszeitEinstellungen.laden().ruhe_minuten == 15
    personal.laenger(apps, None)
    assert ArbeitszeitEinstellungen.laden().ruhe_minuten == 60
