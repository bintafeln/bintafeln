"""Gespeicherter API-Schlüssel: Sternchen, Eingabefeld erst mit dem Häkchen."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.antraege.models import AntragEinstellungen
from apps.core import geheimnis

pytestmark = pytest.mark.e2e


def test_gespeicherter_schluessel_ist_geschuetzt(angemeldet, admin, live_server):
    e = AntragEinstellungen.laden()
    e.ki_schluessel_verschluesselt = geheimnis.verschluesseln("sk-ant-erfunden-0000000000")
    e.save()
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("antraege:einstellungen"))
    sterne = seite.locator(".schluessel-gespeichert")
    expect(sterne).to_be_visible()
    expect(sterne).to_be_disabled()
    feld = seite.locator("#id_ki_schluessel")
    expect(feld).to_be_hidden()
    seite.locator("#id_ki_schluessel_aendern").check()
    expect(feld).to_be_visible()
    seite.locator("#id_ki_schluessel_aendern").uncheck()
    expect(feld).to_be_hidden()
