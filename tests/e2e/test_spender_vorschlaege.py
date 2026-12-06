"""Spende erfassen: beim Tippen des Spenders schlägt bintafeln Adressen aus dem Adressbuch vor;
ein neuer Name wird beim Speichern angelegt (nur erfundene Daten)."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.spenden.models import Spende
from tests.e2e.hilfe_bilder import oeffnen

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_spender_vorschlagen_und_neu_anlegen(angemeldet, admin):
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Musterfrau",
                                   plz="12345", ort="Musterstadt")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("spenden:neu"), breite=1250)
    feld = seite.locator("#id_spender")
    feld.press_sequentially("Muster", delay=30)
    vorschlag = seite.locator("#spender-namen option")
    expect(vorschlag).to_have_count(1)
    expect(vorschlag).to_have_attribute("value", f"Erika Musterfrau, 12345 Musterstadt "
                                                 f"[Nr. {erika.nummer}]")  # fmt: skip
    feld.fill("Max Musterknabe")
    seite.get_by_label("Betrag").first.fill("10,00")
    seite.get_by_role("button", name="Anlegen").click()
    expect(seite.get_by_text("Max Musterknabe ist neu im Adressbuch.")).to_be_visible()
    assert Spende.objects.get().adresse.nachname == "Musterknabe"
