"""Serienbrief ohne Empfänger: ein allgemeiner Brief ohne Anschrift und ohne persönliche Anrede,
einmal oder mehrfach im PDF, zum Ausdrucken."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.serienbriefe import empfaenger as emp
from apps.serienbriefe.models import Versand, Vorlage

pytestmark = pytest.mark.django_db
URL = reverse("serienbriefe:erstellen")
JAHR = dt.date.today().year


@pytest.fixture
def vorlage():
    return Vorlage.objects.create(
        name="Aushang", betreff="Einladung zum Sommerfest",
        text="<p>{anrede}</p><p>wir laden herzlich ein, {name}am 1. Juli.</p>",
    )  # fmt: skip


def test_allgemeiner_brief_ohne_anschrift(admin_client, vorlage, pdf_text):
    form = {"vorlage": vorlage.pk, "quelle": "ohne", "versandart": "brief", "jahr": JAHR,
            "exemplare": "3"}  # fmt: skip
    seite = admin_client.get(URL).content.decode()
    assert emp.OHNE_TITEL in seite and "Exemplare" in seite
    vorschau = admin_client.post(URL, form).content.decode()
    assert "</span> von 3 Empfängern" in vorschau
    assert "Sehr geehrte Damen und Herren," in vorschau
    antwort = admin_client.post(URL, form | {"schritt": "pdf"})
    assert f'filename="Aushang {JAHR}.pdf"' in antwort["Content-Disposition"]
    text = pdf_text(antwort)
    # dreimal derselbe Brief, neutrale Anrede, kein Name eingesetzt
    assert text.count("Sehr geehrte Damen und Herren,") == 3
    assert text.count("Einladung zum Sommerfest") == 3 and "herzlich ein, am 1. Juli" in text
    v = Versand.objects.get()
    assert (v.art, v.anzahl) == ("brief", 3) and "Ohne Empfänger" in v.auswahl


def test_ohne_empfaenger_steht_fuer_sich_und_wird_gedruckt(admin_client, vorlage):
    form = {"vorlage": vorlage.pk, "quelle": ["ohne", "spender"], "versandart": "brief",
            "jahr": JAHR}  # fmt: skip
    assert "nur das eine anhaken" in admin_client.post(URL, form).content.decode()
    form = {"vorlage": vorlage.pk, "quelle": "ohne", "versandart": "email", "jahr": JAHR}
    assert "nur drucken" in admin_client.post(URL, form).content.decode()
    # ohne Angabe ein Exemplar; mehr als erlaubt geht nicht
    assert len(emp.ohne_empfaenger()) == 1
    assert len(emp.ohne_empfaenger(10_000)) == emp.EXEMPLARE_HOECHSTENS
