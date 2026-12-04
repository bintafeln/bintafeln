"""Seite einer Person unter „Verein → Team → Verträge & Zeiten“: Knopf „Arbeitszeiten“, Vertrag nur
bei fest Angestellten, Arbeitszeiten direkt auf der Seite bei Stempelnden ohne Vertrag."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.konten import rollen
from apps.personal.models import Arbeitsvertrag, Zeitbuchung

pytestmark = pytest.mark.django_db


def _person(benutzer_mit_rolle, name, beschaeftigung, zeiterfassung="an"):
    b = benutzer_mit_rolle(name, rollen.AUSGABESTELLE)
    b.first_name, b.last_name = name.title(), "Probe"
    b.beschaeftigung = beschaeftigung
    b.zeiterfassung = zeiterfassung
    b.save()
    return b


def _seite(admin_client, p, **daten):
    return admin_client.get(reverse("personal:person", args=[p.pk]), daten).content.decode()


def test_fest_angestellt_mit_vertragsabschnitt_und_knopf(admin_client, benutzer_mit_rolle):
    kim = _person(benutzer_mit_rolle, "kim", "fest")
    Arbeitsvertrag.objects.create(benutzer=kim, beginn=dt.date(2026, 1, 1), wochenstunden=D("20"),
                                  urlaubstage=D("30"))  # fmt: skip
    seite = _seite(admin_client, kim)
    assert "<h2>Arbeitsvertrag</h2>" in seite
    assert f'class="knopf" href="{reverse("personal:zeiten", args=[kim.pk])}"' in seite
    assert 'id="arbeitszeiten"' not in seite
    # unten, nicht beim Knopf
    assert seite.index("Auskunft (PDF)") > seite.index("<h2>Arbeitsvertrag</h2>")


def test_fest_ohne_vertrag_zeigt_hinweis(admin_client, benutzer_mit_rolle):
    kim = _person(benutzer_mit_rolle, "kim", "fest", zeiterfassung="aus")
    seite = _seite(admin_client, kim)
    assert "Heute gilt kein Arbeitsvertrag" in seite


def test_ehrenamtlich_ohne_vertrag_ohne_vertragsabschnitt(admin_client, benutzer_mit_rolle):
    eva = _person(benutzer_mit_rolle, "eva", "ehrenamtlich", zeiterfassung="aus")
    seite = _seite(admin_client, eva)
    assert "Arbeitsvertrag" not in seite.split("<h2>Urlaub")[0]
    assert "Heute gilt kein Arbeitsvertrag" not in seite


def test_stempelt_ohne_vertrag_zeiten_auf_der_seite(admin_client, benutzer_mit_rolle):
    eva = _person(benutzer_mit_rolle, "eva", "ehrenamtlich")
    tag = timezone.localdate().replace(day=1)
    beginn = timezone.make_aware(dt.datetime.combine(tag, dt.time(9)))
    Zeitbuchung.objects.create(benutzer=eva, beginn=beginn, ende=beginn + dt.timedelta(hours=3))
    seite = _seite(admin_client, eva)
    assert 'id="arbeitszeiten"' in seite and "Zeit nachtragen" in seite
    assert "09:00 – 12:00" in seite
    assert f"&amp;jahr={timezone.localdate().year}#arbeitszeiten" in seite  # Blättern bleibt hier
    assert "Heute gilt kein Arbeitsvertrag" not in seite
    # anderer Monat über ?monat=
    frueher = _seite(admin_client, eva, monat=f"{tag.year - 1}-{tag.month:02d}")
    assert "09:00 – 12:00" not in frueher
