"""Schnellzugriff der Startseite: Knopf „Bar buchen“ – nur mit beiden Rechten und nur, wenn es
ein Konto ohne Bank gibt; bei mehreren Konten je eines ein Knopf."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.bank.models import Bankkonto
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
START = reverse("core:start")


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def _kasse(name):
    return Bankkonto.objects.create(bezeichnung=name, stand_von_hand=Decimal("0"),
                                    stand_von_hand_am=dt.date(2026, 1, 1))  # fmt: skip


def test_ohne_konto_ohne_bank_kein_knopf(admin_client):
    assert "Bar buchen" not in admin_client.get(START).content.decode()


def test_ein_konto_ein_knopf_zur_buchung(admin_client):
    kasse = _kasse("Barkasse")
    html = admin_client.get(START).content.decode()
    assert "💶 Bar buchen</a>" in html
    assert reverse("bank:kasse_buchung", args=[kasse.pk]) in html
    assert admin_client.get(reverse("bank:kasse_buchung", args=[kasse.pk])).status_code == 200


def test_mehrere_konten_mit_namen(admin_client):
    _kasse("Barkasse")
    _kasse("Handkasse Lager")
    html = admin_client.get(START).content.decode()
    assert "Bar buchen: Barkasse" in html and "Bar buchen: Handkasse Lager" in html


def test_nur_mit_beiden_rechten(client, benutzer_mit_rolle, anmelden, recht_geben):
    _kasse("Barkasse")
    anmelden(client, benutzer_mit_rolle("vorstand", rollen.BUERO))
    assert "Bar buchen" not in client.get(START).content.decode()
    recht_geben(rollen.BUERO, "bank.kasse")
    assert "Bar buchen" not in client.get(START).content.decode()
    recht_geben(rollen.BUERO, "bank.umsaetze")
    assert "Bar buchen" in client.get(START).content.decode()


def test_knopf_spende_buchen_fuehrt_zur_bestaetigung(admin_client):
    html = admin_client.get(START).content.decode()
    assert "🧾 Spende buchen</a>" in html
    assert reverse("spenden:neu") + "?bestaetigung=1" in html
    seite = admin_client.get(reverse("spenden:neu") + "?bestaetigung=1").content.decode()
    assert 'name="bestaetigung" value="1" class="knopf">Spende buchen' in seite
    assert "Nur anlegen" in seite
    # ohne den Zusatz bleibt die Seite wie gewohnt
    seite = admin_client.get(reverse("spenden:neu")).content.decode()
    assert "Nur anlegen" not in seite and ">Anlegen</button>" in seite


def test_spende_buchen_nur_mit_beiden_spendenrechten(client, benutzer_mit_rolle, anmelden,
                                                     recht_geben):  # fmt: skip
    anmelden(client, benutzer_mit_rolle("aufnahme", rollen.AUFNAHME))
    assert "Spende buchen" not in client.get(START).content.decode()
    recht_geben(rollen.AUFNAHME, "spenden.erfassen")
    assert "Spende buchen" not in client.get(START).content.decode()
    recht_geben(rollen.AUFNAHME, "spenden.bestaetigen")
    assert "🧾 Spende buchen" in client.get(START).content.decode()


def test_kasten_heisst_schnellzugriff_und_bringt_den_kalender(admin_client):
    _kasse("Barkasse")
    html = admin_client.get(START).content.decode()
    assert "<h2>Schnellzugriff</h2>" in html and "<h2>Barkasse</h2>" not in html
    assert "Mein Kalender" not in html  # Modul Kalender ist aus
    t = TafelEinstellungen.laden()
    t.module = ["bank", "kalender"]
    t.save()
    html = admin_client.get(START).content.decode()
    assert f'href="{reverse("kalender:start")}" id="start-kalender">📅 Mein Kalender</a>' in html


def test_ohne_knoepfe_kein_kasten(client, benutzer_mit_rolle, anmelden):
    anmelden(client, benutzer_mit_rolle("aufnahme", rollen.AUFNAHME))
    assert "Schnellzugriff" not in client.get(START).content.decode()
