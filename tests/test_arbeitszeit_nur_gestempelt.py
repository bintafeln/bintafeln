"""Arbeitszeit nur gestempelt (ADR 0276): Wer nicht stempelt, sieht nichts davon. Alle Daten sind
erfunden."""

import pytest
from django.urls import NoReverseMatch, reverse

from apps.core import hilfe
from apps.personal.models import ArbeitszeitEinstellungen

pytestmark = pytest.mark.django_db


@pytest.fixture
def erfassung_an():
    e = ArbeitszeitEinstellungen.laden()
    e.aktiv = True
    e.save()


def _kapitel(benutzer):
    return {k.kennung for k in hilfe.sichtbar(benutzer)}


def test_wer_nicht_stempelt_sieht_nichts(client, anmelden, benutzer_mit_rolle, erfassung_an):
    ehrenamt = benutzer_mit_rolle("erika", "Verteilung")  # ehrenamtlich: stempelt nicht
    anmelden(client, ehrenamt)
    assert "arbeitszeit" not in _kapitel(ehrenamt)
    seite = client.get(reverse("core:start")).content.decode()
    assert "Meine Arbeitszeit" not in seite
    assert client.get(reverse("personal:meine_arbeitszeit")).status_code == 403
    assert "Arbeitsplatz" not in client.get(reverse("konten:mein_konto")).content.decode()


def test_wer_stempelt_sieht_menue_und_kapitel(client, anmelden, benutzer_mit_rolle, erfassung_an):
    max_ = benutzer_mit_rolle("max", "Verteilung")
    max_.zeiterfassung = max_.Zeiterfassung.AN
    max_.save()
    anmelden(client, max_)
    assert "arbeitszeit" in _kapitel(max_)
    assert "Meine Arbeitszeit" in client.get(reverse("core:start")).content.decode()
    assert client.get(reverse("personal:meine_arbeitszeit")).status_code == 200
    # ausdrücklich „stempelt nicht“ geht vor
    max_.zeiterfassung = max_.Zeiterfassung.AUS
    max_.save()
    assert "arbeitszeit" not in _kapitel(max_)


def test_wer_andere_betreut_behaelt_das_kapitel(admin):
    assert "arbeitszeit" in _kapitel(admin)


def test_automatische_erfassung_ist_weg(admin_client, erfassung_an):
    from apps.personal.models import Zeitbuchung

    for name in ("eingabe", "arbeitsplatz"):
        with pytest.raises(NoReverseMatch):
            reverse(f"personal:{name}")
    seite = admin_client.get(reverse("personal:arbeitszeit_einstellungen")).content.decode()
    assert "Arbeitsort" not in seite and "Ruhezeit" not in seite
    # Seiten aufrufen stempelt niemanden ein
    admin_client.get(reverse("core:start"))
    assert not Zeitbuchung.objects.exists()
