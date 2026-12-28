"""Handbuch-Bild der Seite „Übersetzungen“ (ADR 0290), nur mit erfundenen Daten."""

import pytest
from django.urls import reverse

from apps.antraege.models import AntragEinstellungen, AntragText
from apps.core import geheimnis
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

pytestmark = pytest.mark.e2e


def test_hilfe_bild_uebersetzungen(angemeldet, admin, muster):
    e = AntragEinstellungen.laden()
    e.ki_schluessel_verschluesselt = geheimnis.verschluesseln("sk-ant-erfunden-0000000000")
    e.save()
    AntragText.objects.create(sprache="de", einleitung="Willkommen bei der Tafel Musterstadt.")
    for code in ("en", "uk", "ar", "tr", "ru"):
        AntragText.objects.create(sprache=code, einleitung="Übersetzung")
    seite = oeffnen(angemeldet, admin, reverse("core:uebersetzungen"), breite=1200)
    karten = seite.locator("section.karte")
    aufnehmen(
        seite,
        "uebersetzungen",
        [karten.nth(0), karten.nth(1)],
        Marke(seite.locator(".schluessel-gespeichert"), nummer=1, von="rechts"),
        Marke(seite.locator("#id_ki_schluessel_aendern"), nummer=2, von="links"),
        Marke(karten.nth(1).locator("tbody tr").first.locator("td").nth(1), "rahmen", 3),
    )
