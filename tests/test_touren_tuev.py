"""Erinnerung an den TÜV der Fahrzeuge (ADR 0160 Nachtrag) – nur erfundene Daten."""

import datetime as dt

import pytest
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.core.models import MailEinstellungen, TafelEinstellungen
from apps.touren import modul, tuev
from apps.touren.models import Fahrzeug

pytestmark = pytest.mark.django_db
HEUTE = dt.date(2026, 12, 7)


@pytest.fixture(autouse=True)
def module_an(admin):
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()


@pytest.fixture
def mailserver(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    e = MailEinstellungen.laden()
    e.server, e.absender = "smtp.example.org", "tafel@example.org"
    e.save()


@pytest.fixture
def leitung(benutzer_mit_rolle):
    konto = benutzer_mit_rolle("erika", "Büro")
    konto.email = "erika@example.org"
    konto.save()
    return konto


def test_monate_vorher_und_stufe():
    assert tuev.monate_vorher(dt.date(2027, 3, 31), 1) == dt.date(2027, 2, 28)
    assert tuev.monate_vorher(dt.date(2027, 1, 15), 2) == dt.date(2026, 11, 15)
    assert tuev.monate_vorher(dt.date(2026, 12, 7), -2) == dt.date(2027, 2, 7)
    f = Fahrzeug(name="Kühlwagen", tuev_bis=dt.date(2027, 2, 10))
    assert tuev.stufe(f, dt.date(2026, 12, 9)) == 0
    assert tuev.stufe(f, dt.date(2026, 12, 10)) == 1
    assert tuev.stufe(f, dt.date(2027, 1, 10)) == 2
    assert tuev.stufe(Fahrzeug(name="Ohne"), HEUTE) == 0


def test_erinnern_je_stufe_einmal_bis_bestaetigt(mailserver, leitung, settings):
    settings.DOMAIN = "tafel.example.org"
    wagen = Fahrzeug.objects.create(name="Kühlwagen", kennzeichen="MU-ST 1",
                                    tuev_bis=dt.date(2027, 2, 10))  # fmt: skip
    Fahrzeug.objects.create(name="Später", tuev_bis=dt.date(2027, 6, 1))
    Fahrzeug.objects.create(name="Verkauft", tuev_bis=dt.date(2027, 1, 1),
                            verkauft_am=dt.date(2026, 1, 1))  # fmt: skip
    assert tuev.erinnern(dt.date(2026, 12, 9)) == 0
    assert tuev.erinnern(dt.date(2026, 12, 10)) == 1
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["erika@example.org"]
    assert "TÜV fällig am 10.02.2027: Kühlwagen (MU-ST 1)" in mail.outbox[0].subject
    link = f"https://tafel.example.org{reverse('touren:fahrzeug', args=[wagen.pk])}"
    assert link in mail.outbox[0].body and "noch einmal einen Monat vorher" in mail.outbox[0].body
    assert tuev.erinnern(dt.date(2026, 12, 20)) == 0  # dieselbe Stufe nur einmal
    assert tuev.erinnern(dt.date(2027, 1, 10)) == 1
    assert "nicht mehr per Mail" in mail.outbox[1].body
    assert tuev.erinnern(dt.date(2027, 2, 11)) == 0  # danach keine Mail mehr
    assert [f.name for f in tuev.offene(dt.date(2027, 2, 11))] == ["Kühlwagen"]
    tuev.bestaetigen(wagen, leitung, dt.date(2027, 2, 3))
    assert wagen.tuev_vereinbart and tuev.offene(dt.date(2027, 2, 11)) == []
    assert not tuev.offen(str(wagen.pk)) and not tuev.offen("x")
    # neuer TÜV: Erinnerung beginnt von vorn
    Fahrzeug.objects.filter(name="Später").delete()
    wagen.tuev_bis = dt.date(2029, 2, 10)
    wagen.save()
    assert not wagen.tuev_vereinbart and tuev.offen(str(wagen.pk))
    assert tuev.erinnern(dt.date(2029, 1, 12)) == 1  # erst im letzten Monat: nur die zweite
    assert tuev.erinnern(dt.date(2029, 1, 20)) == 0


def test_abgelaufen_und_zuruecknehmen(mailserver, leitung):
    wagen = Fahrzeug.objects.create(name="Alt", tuev_bis=timezone.localdate() - dt.timedelta(1))
    assert tuev.erinnern() == 1 and "TÜV abgelaufen: Alt" in mail.outbox[0].subject
    assert "war am" in mail.outbox[0].body
    tuev.bestaetigen(wagen, leitung)
    assert wagen.tuev_marke == "Termin vereinbart" and wagen.tuev_bestaetigt_von == "erika"
    tuev.zuruecknehmen(wagen)
    wagen.refresh_from_db()
    assert not wagen.tuev_vereinbart and wagen.tuev_marke == "abgelaufen"
    assert tuev.offene() == [wagen]


def test_regelmaessig_und_mail_empfaenger(mailserver, leitung):
    Fahrzeug.objects.create(name="Bald", tuev_bis=timezone.localdate() + dt.timedelta(days=20))
    modul.regelmaessig()
    assert len(mail.outbox) == 1
    from apps.core import benachrichtigung

    art = benachrichtigung.arten()["touren_tuev"]
    assert art.wahl is not None and art.fuer(leitung)


def test_startseite_und_bestaetigen(client, anmelden, leitung, benutzer_mit_rolle):
    heute = timezone.localdate()
    wagen = Fahrzeug.objects.create(name="Kühlwagen", tuev_bis=heute + dt.timedelta(days=20))
    Fahrzeug.objects.create(name="Später", tuev_bis=heute + dt.timedelta(days=200))
    fahrer = benutzer_mit_rolle("max", "Fahrer")
    anmelden(client, fahrer)
    assert "TÜV bald fällig" not in client.get(reverse("core:start")).content.decode()
    adresse = reverse("touren:fahrzeug_tuev", args=[wagen.pk])
    assert client.post(adresse).status_code == 403
    client.logout()
    anmelden(client, leitung)
    start = client.get(reverse("core:start")).content.decode()
    assert "TÜV bald fällig" in start and "Kühlwagen" in start and "Später" not in start
    seite = client.get(reverse("touren:fahrzeug", args=[wagen.pk])).content.decode()
    assert "TÜV-Termin ist vereinbart" in seite
    antwort = client.post(adresse, {"termin": f"{heute + dt.timedelta(days=10):%d.%m.%Y}"})
    assert antwort.url.endswith("#tuev")
    wagen.refresh_from_db()
    assert wagen.tuev_vereinbart and wagen.tuev_termin == heute + dt.timedelta(days=10)
    assert "TÜV bald fällig" not in client.get(reverse("core:start")).content.decode()
    seite = client.get(reverse("touren:fahrzeug", args=[wagen.pk])).content.decode()
    assert "Termin vereinbart" in seite and "Zurücknehmen" in seite
    liste = client.get(reverse("touren:einrichten")).content.decode()
    assert "Termin vereinbart" in liste and "bald fällig" not in liste
    client.post(adresse, {"zuruecknehmen": "1"})
    wagen.refresh_from_db()
    assert not wagen.tuev_vereinbart
    # ohne „Nächsten TÜV“ nichts zu bestätigen, und der Abschnitt fehlt
    ohne = Fahrzeug.objects.create(name="Ohne")
    client.post(reverse("touren:fahrzeug_tuev", args=[ohne.pk]))
    ohne.refresh_from_db()
    assert ohne.tuev_bestaetigt_fuer is None
    seite = client.get(reverse("touren:fahrzeug", args=[ohne.pk])).content.decode()
    assert 'id="tuev"' not in seite
