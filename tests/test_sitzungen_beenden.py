"""Abgelaufene Anmeldungen beendet der Server selbst (ADR 0254) – auch wenn das Gerät schläft und
nichts mehr fragt. Alle Daten erfunden."""

import datetime as dt
import time

import pytest
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.konten import anmeldeprotokoll, sitzungen
from apps.konten.middleware import StellenKontoMiddleware
from apps.konten.models import AnmeldeEinstellungen, AnmeldeProtokoll
from tests.conftest import PASSWORT

pytestmark = pytest.mark.django_db
TABLET = "Mozilla/5.0 (Linux; Android 10; Test-Tablet)"


@pytest.fixture
def stellen_konto(admin):
    from apps.kunden.models import Ausgabestelle

    konto = type(admin).objects.create_user(username="stelle-nord", password=PASSWORT)
    konto.stelle = Ausgabestelle.objects.create(name="Nord")
    konto.save()
    return konto


def _anmelden(client, name):
    client.post(reverse("konten:anmelden"), {"username": name, "password": PASSWORT},
                HTTP_USER_AGENT=TABLET, REMOTE_ADDR="203.0.113.7")  # fmt: skip
    return client


def _still_seit(client, minuten):
    s = client.session
    s[StellenKontoMiddleware.SCHLUESSEL] = time.time() - minuten * 60
    s.save()
    return s.session_key


def test_schlafendes_tablet_wird_abgemeldet(client, stellen_konto):
    _anmelden(client, "stelle-nord")
    schluessel = _still_seit(client, 31)
    assert sitzungen.beenden() == 1
    assert not Session.objects.filter(session_key=schluessel).exists()
    e = AnmeldeProtokoll.objects.filter(grund__startswith="Abmeldung").get()
    assert e.benutzer == stellen_konto and e.ergebnis == "abgemeldet (automatisch)"
    # dasselbe Gerät wie bei der Anmeldung; Zeitpunkt = Ende der 30 Minuten, nicht jetzt
    assert e.browser == TABLET and e.ip == "203.0.113.7"
    assert timezone.now() - e.zeitpunkt > dt.timedelta(seconds=50)
    # wacht das Tablet auf, ist es abgemeldet – ohne zweiten Eintrag
    antwort = client.get(reverse("core:start"))
    assert antwort.status_code == 302
    assert AnmeldeProtokoll.objects.filter(grund__startswith="Abmeldung").count() == 1


def test_tablet_mit_eingabe_bleibt_angemeldet(client, stellen_konto):
    _anmelden(client, "stelle-nord")
    _still_seit(client, 10)
    assert sitzungen.beenden() == 0
    assert client.get(reverse("core:start")).status_code == 200


def test_mitarbeitende_bleiben_bis_zum_ende_der_sitzung(client, anmelden, admin):
    """Für persönliche Konten gilt keine Frist ohne Eingabe – erst das Ende der Sitzung."""
    c = anmelden(client, admin)
    s = c.session
    s[StellenKontoMiddleware.SCHLUESSEL] = time.time() - 120 * 60  # zählt bei Personen nicht
    s.save()
    assert sitzungen.beenden() == 0
    Session.objects.filter(session_key=s.session_key).update(
        expire_date=timezone.now() - dt.timedelta(minutes=1)
    )
    assert sitzungen.beenden() == 1
    e = AnmeldeProtokoll.objects.get(grund=anmeldeprotokoll.ABMELDUNG_ABGELAUFEN)
    assert e.benutzer == admin and e.ergebnis == "abgemeldet (Sitzung abgelaufen)"


def test_sitzungen_ohne_anmeldung_werden_nur_aufgeraeumt(client):
    client.get(reverse("konten:anmelden"))
    s = client.session
    s["etwas"] = 1
    s.save()
    Session.objects.update(expire_date=timezone.now() - dt.timedelta(minutes=1))
    assert sitzungen.beenden() == 0
    assert not Session.objects.exists()
    assert not AnmeldeProtokoll.objects.exists()


def test_protokoll_aus_beendet_trotzdem(client, stellen_konto):
    e = AnmeldeEinstellungen.laden()
    e.protokoll_tage = 0
    e.save()
    _anmelden(client, "stelle-nord")
    _still_seit(client, 45)
    assert sitzungen.beenden() == 1
    assert not AnmeldeProtokoll.objects.exists()


def test_laeuft_mit_den_regelmaessigen_aufgaben(client, stellen_konto, admin_client):
    tablet = _anmelden(type(client)(), "stelle-nord")  # admin_client ist derselbe wie client
    _still_seit(tablet, 31)
    call_command("benachrichtigungen_senden")
    seite = admin_client.get(reverse("konten:anmeldeprotokoll"), {"nur": "abmeldungen"})
    assert "abgemeldet (automatisch)" in seite.content.decode()
