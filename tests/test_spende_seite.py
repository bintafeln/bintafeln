"""Neue Seite einer Spende: Kopfzeile mit Stand der Bescheinigung, Felder je Art, Karten rechts
(nur erfundene Daten)."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.spenden.models import Spende, Zuwendungsbestaetigung
from apps.spenden.views import _bescheinigung

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture
def spende():
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                               strasse="Lindenweg 2", plz="12345", ort="Musterstadt")  # fmt: skip
    return Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("50"))


def _werte(b):
    return [wert for wert, _, _ in b.get("knoepfe", [])]


def test_stand_einer_offenen_geldspende(spende):
    b = _bescheinigung(spende)
    assert b["text"] == "noch nicht verschickt" and b["marke"] == "marke-warnung"
    assert _werte(b) == ["versendet", "ohne_bescheinigung"]
    spende.verschickt_von_hand = True
    b = _bescheinigung(spende)
    assert b["marke"] == "marke-ok" and _werte(b) == ["offen"]


def test_stand_mit_beleg_aus_wiso_meinverein(spende):
    spende.fremdbeleg = Spende.Fremdbeleg.VERSENDET
    b = _bescheinigung(spende)
    assert b["text"] == "in WISO MeinVerein verschickt" and _werte(b) == ["offen"]
    spende.fremdbeleg_von_hand = True
    b = _bescheinigung(spende)
    assert "(von Hand gesetzt)" in b["text"] and _werte(b) == ["offen", "auto"]
    spende.fremdbeleg = Spende.Fremdbeleg.OFFEN
    b = _bescheinigung(spende)
    assert b["marke"] == "marke-warnung"
    assert _werte(b) == ["versendet", "ohne_bescheinigung", "auto"]
    spende.fremdbeleg_von_hand = False
    assert _werte(_bescheinigung(spende)) == ["versendet", "ohne_bescheinigung"]


def test_stand_einer_sachspende(spende):
    sach = Spende(art="sach", adresse=spende.adresse, datum=TAG, beschreibung="Regal")
    b = _bescheinigung(sach)
    assert b["text"] == "ohne Wert keine Bestätigung" and not _werte(b)
    sach.betrag = D("20")
    b = _bescheinigung(sach)
    assert b["text"] == "noch nicht bestätigt" and _werte(b) == ["ohne_bescheinigung"]


def test_stand_einer_bestaetigten_spende(spende):
    spende.bestaetigung = Zuwendungsbestaetigung.objects.create(
        nummer=7, art="geld", adresse=spende.adresse, ausgestellt_am=TAG, betrag=spende.betrag
    )
    spende.save()
    b = _bescheinigung(spende)
    assert b["text"] == "bestätigt, Nr. 7" and b["link"] == reverse("spenden:bestaetigungen")


def test_seite_zeigt_kopf_karten_und_loeschen(admin_client, spende):
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "spende-kopf" in seite and "50,00 €" in seite and "noch nicht verschickt" in seite
    assert 'data-zeigen-bei="art=geld"' in seite and 'data-zeigen-bei="art=sach"' in seite
    assert "spende-leiste" in seite and "Anschrift" in seite and "Lindenweg 2" in seite
    assert "Spende löschen" in seite and 'class="feld-tipp"' in seite


def test_bestaetigte_spende_zeigt_link_statt_knoepfen(admin_client, spende):
    spende.bestaetigung = Zuwendungsbestaetigung.objects.create(
        nummer=8, art="geld", adresse=spende.adresse, ausgestellt_am=TAG, betrag=spende.betrag
    )
    spende.save()
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "Zu den Zuwendungsbestätigungen" in seite and 'name="vermerk"' not in seite


def test_neue_spende_ohne_kopf_und_leiste(admin_client):
    seite = admin_client.get(reverse("spenden:neu")).content.decode()
    assert "spende-kopf" not in seite and "spende-leiste" not in seite
    assert "Anlegen" in seite and "Spende löschen" not in seite
