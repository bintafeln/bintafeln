"""Warteliste: „Nächste 10 anhaken“ und gemerkte Häkchen – wer zwischendurch einen Antrag öffnet
und zurückkommt, findet seine Auswahl wieder."""

import datetime as dt

from playwright.sync_api import expect

from apps.antraege.models import Antrag
from apps.core.models import TafelEinstellungen
from apps.warteliste import ablauf


def test_naechste_zehn_anhaken_und_auswahl_bleibt(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["warteliste"]
    t.save()
    for nr in range(25):
        Antrag.objects.create(vorname="Erika", nachname=f"Beispiel{nr:02d}",
                              geburtsdatum=dt.date(1980, 2, 3))  # fmt: skip
    ablauf.automatik()
    seite = angemeldet(admin)
    seite.goto("/warteliste/")
    haken = seite.locator('#aktionen tbody input[name="ids"]')
    expect(haken).to_have_count(25)
    zahl = seite.locator("#warteliste-auswahl-zahl")
    knopf = seite.get_by_role("button", name="Nächste 10 anhaken")

    knopf.click()
    expect(zahl).to_have_text("10 ausgewählt")
    expect(haken.nth(9)).to_be_checked()
    expect(haken.nth(10)).not_to_be_checked()
    # von Hand abgewählt: der Knopf lässt diese Zeile danach aus
    haken.nth(3).uncheck()
    knopf.click()
    expect(zahl).to_have_text("19 ausgewählt")
    expect(haken.nth(3)).not_to_be_checked()
    expect(haken.nth(19)).to_be_checked()
    expect(haken.nth(20)).not_to_be_checked()

    # einen Antrag öffnen und zurück: die Häkchen stehen wieder da
    seite.locator("#aktionen tbody tr").nth(3).get_by_role("link").first.click()
    expect(seite.locator("h1")).to_contain_text("Beispiel")
    seite.goto("/warteliste/")
    expect(zahl).to_have_text("19 ausgewählt")
    expect(haken.nth(3)).not_to_be_checked()
    knopf.click()
    expect(zahl).to_have_text("24 ausgewählt")  # nur noch fünf frei, die abgewählte bleibt aus

    # das Kästchen im Kopf hebt alles auf – auch das Gemerkte
    kopf = seite.locator("#warteliste-alle")
    kopf.check()
    kopf.uncheck()
    expect(zahl).to_have_text("0 ausgewählt")
    seite.reload()
    expect(zahl).to_have_text("0 ausgewählt")
