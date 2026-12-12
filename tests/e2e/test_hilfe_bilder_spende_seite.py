"""Seite einer Spende: Kopfzeile, nur die Felder der gewählten Art, Karten rechts (nur erfundene
Daten)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.spenden.models import Spende
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _spende():
    a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Beispiel",
                               strasse="Lindenweg 2", plz="12345", ort="Musterstadt",
                               email="erika.beispiel@example.org")  # fmt: skip
    return Spende.objects.create(art="geld", adresse=a, datum=dt.date(2026, 11, 20),
                                 betrag=Decimal("50"), zahlungsweg="Überweisung",
                                 zweck="Für die Ausgabe")  # fmt: skip


def test_felder_wechseln_mit_der_art(angemeldet, admin, muster):
    s = _spende()
    seite = oeffnen(angemeldet, admin, reverse("spenden:bearbeiten", args=[s.pk]), breite=1250)
    expect(seite.get_by_label("Zahlungsweg")).to_be_visible()
    expect(seite.get_by_label("Bezeichnung")).to_be_hidden()
    seite.get_by_role("radio", name="Sachspende").check()
    expect(seite.get_by_label("Bezeichnung")).to_be_visible()
    expect(seite.get_by_label("Zahlungsweg")).to_be_hidden()
    seite.get_by_role("radio", name="Geldspende").check()
    expect(seite.get_by_label("Zahlungsweg")).to_be_visible()
    # Die Seite speichert sofort: erst enden, wenn das Speichern fertig ist – sonst läuft es noch,
    # während die Testdatenbank geleert wird, und beide blockieren sich.
    expect(seite.locator(".spende-haupt .autosave-ok")).to_have_text("✓ gespeichert")


def test_hilfe_bild_spende_bearbeiten(angemeldet, admin, muster):
    s = _spende()
    seite = oeffnen(angemeldet, admin, reverse("spenden:bearbeiten", args=[s.pk]), breite=1250)
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    expect(seite.get_by_role("button", name="Schon verschickt")).to_be_visible()
    aufnehmen(seite, "spenden-bearbeiten", seite.locator("section.karte").first,
              Marke(seite.locator(".spende-kopf"), "rahmen", 1),
              Marke(seite.locator(".spende-haupt form"), "rahmen", 2),
              Marke(seite.locator(".spende-leiste"), "rahmen", 3))  # fmt: skip


def test_am_handy_ohne_seitliches_scrollen(angemeldet, admin, muster):
    s = _spende()
    seite = oeffnen(angemeldet, admin, reverse("spenden:bearbeiten", args=[s.pk]), breite=390)
    breite = seite.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    assert breite[0] <= breite[1]
    haupt = seite.locator(".spende-haupt").bounding_box()
    karte = seite.locator(".spende-spender").bounding_box()
    assert karte["y"] >= haupt["y"] + haupt["height"] - 1  # Anschrift steht unter der Spende
