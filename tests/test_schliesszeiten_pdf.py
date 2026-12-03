"""Kommende Schließzeiten als PDF zum Ausdrucken, mit Link auf der Startseite (ADR 0144,
Nachtrag). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe import schliesszeiten
from apps.ausgabe.models import Schliesszeit
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle

pytestmark = pytest.mark.django_db
PDF = reverse("ausgabe:schliesszeiten_pdf")
START = reverse("core:start")


@pytest.fixture
def zeiten():
    heute = timezone.localdate()
    mitte = Ausgabestelle.objects.create(name="Mitte")
    nord = Ausgabestelle.objects.create(name="Nord")
    tag = dt.timedelta
    Schliesszeit.objects.create(ausgabestelle=mitte, bezeichnung="Vorbei",
                                von=heute - tag(days=30), bis=heute - tag(days=20))  # fmt: skip
    Schliesszeit.objects.create(ausgabestelle=mitte, bezeichnung="Sommerpause",
                                von=heute + tag(days=40), bis=heute + tag(days=54))  # fmt: skip
    Schliesszeit.objects.create(ausgabestelle=nord, bezeichnung="Umbau",
                                von=heute - tag(days=2), bis=heute + tag(days=3))  # fmt: skip
    return mitte, nord


def test_nur_laufende_und_kuenftige_die_naechste_zuerst(admin_user, zeiten):
    assert [z.bezeichnung for z in schliesszeiten.kommende(admin_user)] == ["Umbau", "Sommerpause"]


def test_pdf_und_link_auf_der_startseite(admin_client, zeiten, pdf_text):
    start = admin_client.get(START).content.decode()
    assert "2 Schließzeiten der Ausgabestellen eingetragen" in start and PDF in start
    text = pdf_text(admin_client.get(PDF))
    assert "Schließzeiten der Ausgabestellen" in text
    assert "Sommerpause" in text and "Umbau" in text and "Vorbei" not in text
    assert "Mitte" in text and "Nord" in text and "15" in text  # 15 Tage Sommerpause


def test_ohne_kommende_kein_link_und_leeres_pdf(admin_client, pdf_text):
    assert "start-schliesszeiten" not in admin_client.get(START).content.decode()
    assert "keine kommenden Schließzeiten" in pdf_text(admin_client.get(PDF))


def test_konto_einer_ausgabestelle_sieht_nur_die_eigene(client, anmelden, benutzer_mit_rolle,
                                                         admin_user, zeiten, pdf_text):  # fmt: skip
    mitte, _ = zeiten
    konto = benutzer_mit_rolle("stelle-mitte", rollen.AUSGABESTELLE)
    konto.stelle = mitte
    konto.save()
    anmelden(client, konto)
    assert "1 Schließzeit der Ausgabestellen eingetragen" in client.get(START).content.decode()
    text = pdf_text(client.get(PDF, {"_pdf": "roh"}))
    assert "Sommerpause" in text and "Umbau" not in text
