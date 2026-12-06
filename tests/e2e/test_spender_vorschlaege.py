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
    gewaehlt = "Erika Musterfrau"
    hinweis = seite.locator("#spender-gewaehlt")
    feld.press_sequentially("Muster", delay=30)
    vorschlag = seite.locator("#spender-vorschlaege button.vorschlag")
    expect(vorschlag).to_have_count(1)
    vorschlag.click()  # Klick übernimmt den Vorschlag: nur der Name, Anschrift darunter
    expect(feld).to_have_value(gewaehlt)
    expect(vorschlag).to_have_count(0)
    expect(hinweis).to_contain_text(f"12345 Musterstadt · Nr. {erika.nummer}")
    expect(seite.locator("#id_adresse")).to_have_value(str(erika.pk))
    feld.fill("")
    feld.press_sequentially("Erika", delay=30)  # mit Pfeil und Enter
    expect(vorschlag).to_have_count(1)
    feld.press("ArrowDown")
    feld.press("Enter")
    expect(feld).to_have_value(gewaehlt)
    feld.press_sequentially(" x", delay=30)  # weitergetippt: Auswahl verworfen
    expect(vorschlag).to_have_count(0)
    expect(hinweis).to_be_hidden()
    expect(seite.locator("#id_adresse")).to_have_value("")
    feld.fill("")
    feld.press_sequentially("Mus", delay=30)
    expect(vorschlag).to_have_count(1)
    feld.press("Escape")
    expect(vorschlag).to_have_count(0)
    feld.fill("Max Musterknabe")
    seite.get_by_label("Betrag").first.fill("10,00")
    seite.get_by_role("button", name="Anlegen").click()
    expect(seite.get_by_text("Max Musterknabe ist neu im Adressbuch.")).to_be_visible()
    assert Spende.objects.get().adresse.nachname == "Musterknabe"
