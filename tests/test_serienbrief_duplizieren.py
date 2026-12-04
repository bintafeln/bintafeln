"""Serienbrief-Vorlage duplizieren: Kopie als Grundlage für eine neue. Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

from apps.serienbriefe.models import GEBURTSTAG, Vorlage

pytestmark = pytest.mark.django_db


def _vorlage(**mehr):
    return Vorlage.objects.create(
        name="Einladung Sommerfest", betreff="Sommerfest", text="<p>Liebe {anrede}</p>",
        briefkopf=False, fusszeile="<p>Musterbank</p>",
        freie_grafiken=[{"grafik": 1, "x": 10, "y": 20}], **mehr,
    )  # fmt: skip


def test_kopie_mit_allem_ausser_verwendung():
    alt = _vorlage(verwendung=GEBURTSTAG)
    neu = alt.duplizieren()
    assert neu.pk != alt.pk and neu.name == "Einladung Sommerfest (Kopie)"
    assert (neu.betreff, neu.text, neu.briefkopf, neu.fusszeile, neu.freie_grafiken) == (
        alt.betreff, alt.text, alt.briefkopf, alt.fusszeile, alt.freie_grafiken,
    )  # fmt: skip
    assert neu.verwendung == ""
    alt.refresh_from_db()
    assert alt.verwendung == GEBURTSTAG
    assert alt.duplizieren().name == "Einladung Sommerfest (Kopie 2)"


def test_knopf_legt_kopie_an_und_oeffnet_sie(admin_client):
    alt = _vorlage()
    liste = admin_client.get(reverse("serienbriefe:vorlagen")).content.decode()
    url = reverse("serienbriefe:vorlage_duplizieren", args=[alt.pk])
    assert url in liste
    assert url in admin_client.get(reverse("serienbriefe:vorlage", args=[alt.pk])).content.decode()
    antwort = admin_client.post(url)
    neu = Vorlage.objects.get(name="Einladung Sommerfest (Kopie)")
    assert antwort["Location"] == reverse("serienbriefe:vorlage", args=[neu.pk])
    assert admin_client.get(url).status_code == 405  # nur per POST


def test_ohne_recht_keine_kopie(client, benutzer_mit_rolle, anmelden):
    from apps.konten import rollen

    alt = _vorlage()
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    antwort = client.post(reverse("serienbriefe:vorlage_duplizieren", args=[alt.pk]))
    assert antwort.status_code == 403
    assert not Vorlage.objects.filter(name__contains="(Kopie").exists()
