"""Zuwendungsbestätigung zu einer Spende verschicken: Schritt für Schritt mit Vorschaubildern
(ADR 0236, nur erfundene Daten)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.serienbriefe.models import SPENDENDANK, Vorlage
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _spende():
    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.save()
    Vorlage.objects.create(name="Dank für eine Spende", betreff="Danke für Ihre Spende",
                           verwendung=SPENDENDANK,
                           text="{anrede}\n\nherzlichen Dank für Ihre Spende über {spendensumme}. "
                                "Damit helfen Sie Menschen in unserer Stadt.")  # fmt: skip
    a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Beispiel",
                               strasse="Lindenweg 2", plz="12345", ort="Musterstadt")  # fmt: skip
    return Spende.objects.create(art="geld", adresse=a, datum=dt.date(2026, 11, 20),
                                 betrag=Decimal("50"), zahlungsweg="Überweisung")  # fmt: skip


def test_verschicken_per_brief(angemeldet, admin, muster):
    s = _spende()
    seite = oeffnen(angemeldet, admin, reverse("spenden:bearbeiten", args=[s.pk]), breite=1250)
    seite.get_by_role("link", name="Zuwendungsbestätigung erstellen und verschicken").click()
    expect(seite.get_by_role("heading", name="Zuwendungsbestätigung verschicken")).to_be_visible()
    expect(seite.get_by_role("radio", name="Ausdrucken und per Post schicken")).to_be_checked()
    seite.get_by_role("button", name="Weiter zur Vorschau").click()
    bilder = seite.locator(".versand-bild img")
    expect(bilder).to_have_count(2)  # Dankesbrief und Bestätigung
    assert not Zuwendungsbestaetigung.objects.exists()

    # ein Klick vergrößert das Bild, ein zweiter macht es wieder klein
    klein = bilder.first.bounding_box()["width"]
    bilder.first.click()
    assert bilder.first.bounding_box()["width"] > klein * 1.5
    bilder.first.click()
    assert abs(bilder.first.bounding_box()["width"] - klein) < 2

    seite.get_by_role("button", name="Menü einfahren").click()
    aufnehmen(seite, "spende-verschicken-vorschau", seite.locator("section.karte").first,
              Marke(seite.locator(".versand-schritte"), "rahmen", 1),
              Marke(seite.locator(".versand-bild").first, "rahmen", 2),
              Marke(seite.get_by_role("button", name="Ausstellen und zum Drucken öffnen"),
                    "rahmen", 3))  # fmt: skip

    seite.get_by_role("button", name="Ausstellen und zum Drucken öffnen").click()
    expect(seite.locator(".versand-ergebnis")).to_contain_text("ist ausgestellt")
    expect(seite.get_by_role("link", name="PDF zum Drucken öffnen")).to_be_visible()
    assert Zuwendungsbestaetigung.objects.get().versandt_weg == "brief"


def test_vorschau_am_handy(angemeldet, admin, muster):
    s = _spende()
    url = reverse("spenden:versand_vorschau", args=[s.pk]) + "?weg=brief&vorlage="
    seite = oeffnen(angemeldet, admin, url, breite=390)
    expect(seite.locator(".versand-bild img")).to_have_count(2)
    breite = seite.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    assert breite[0] <= breite[1]
