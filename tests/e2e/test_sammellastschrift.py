"""Sammellastschrift im Browser (ADR 0192): Rhythmus wählen lädt die Seite mit genau dessen Abos,
die Spalten sortieren per Klick. Alle Daten erfunden."""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.adressen.models import Adresse, Bankverbindung
from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_rhythmus_und_sortieren(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    abos = (("Anna", "Abel", "monat", "10"), ("Bert", "Bauer", "jahr", "120"),
            ("Cora", "Conrad", "quartal", "30"))  # fmt: skip
    for vor, nach, abo, betrag in abos:
        a = Adresse.objects.create(art="person", vorname=vor, nachname=nach)
        Bankverbindung.objects.create(adresse=a, abo=abo, abo_betrag=Decimal(betrag))
    u = Umsatz.objects.create(schluessel="s1", datum=timezone.localdate(), betrag=Decimal("130"),
                              zweck="ANZAHL 2")  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:sammellastschrift", args=[u.pk]))
    namen = seite.locator("#sammel-abos tbody tr td:nth-child(2)")
    vornamen = seite.locator("#sammel-abos tbody tr td:nth-child(3)")
    haken = seite.locator("#sammel-abos tbody input[type=checkbox]")
    expect(seite.get_by_label("je Quartal")).not_to_be_checked()
    expect(namen).to_have_text(["Abel", "Bauer", "Conrad"])
    expect(vornamen).to_have_text(["Anna", "Bert", "Cora"])
    # die Summe steht oben bei den Rhythmen
    oben = seite.locator("#sammel-rhythmus #sammel-summe")
    expect(oben).to_contain_text("2 Abos, zusammen 130,00 €")
    # Rhythmus „je Quartal“ dazu: die Seite lädt neu, alle drei sind angehakt
    seite.get_by_label("je Quartal").check()
    expect(seite.locator("#sammel-summe")).to_contain_text("3 Abos, zusammen 160,00 €")
    expect(seite.get_by_label("je Quartal")).to_be_checked()
    # nur jährlich
    seite.get_by_label("monatlich").uncheck()
    expect(seite.locator("#sammel-summe")).to_contain_text("2 Abos")
    seite.get_by_label("je Quartal").uncheck()
    expect(seite.locator("#sammel-summe")).to_contain_text("1 Abos, zusammen 120,00 €")
    # einzelner Haken lädt nicht neu, die Summe rechnet gleich mit
    seite.get_by_label("Anna Abel ist enthalten").check()
    expect(seite.locator("#sammel-summe")).to_contain_text("2 Abos, zusammen 130,00 €")
    expect(seite.locator("#sammel-summe")).to_contain_text("stimmt genau")
    seite.get_by_label("Anna Abel ist enthalten").uncheck()
    expect(seite.locator("#sammel-summe")).to_contain_text("1 Abos, zusammen 120,00 €")
    expect(seite.locator("#sammel-summe")).to_contain_text("10,00 € Unterschied zum Eingang")
    seite.get_by_label("Anna Abel ist enthalten").check()
    # Suchzeile: blendet nur aus, lädt nicht neu, Haken bleiben
    seite.get_by_label("Spender suchen").fill("bau")
    expect(seite.locator("#sammel-abos tbody tr:visible")).to_have_count(1)
    expect(seite.get_by_label("je Quartal")).not_to_be_checked()
    seite.get_by_label("Spender suchen").fill("")
    expect(seite.locator("#sammel-abos tbody tr:visible")).to_have_count(3)
    expect(seite.locator("#sammel-summe")).to_contain_text("2 Abos")
    # nach Vorname und nach Nachname sortieren
    seite.get_by_role("button", name="Vorname").click()
    expect(vornamen).to_have_text(["Anna", "Bert", "Cora"])
    seite.get_by_role("button", name="Vorname").click()
    expect(vornamen).to_have_text(["Cora", "Bert", "Anna"])
    seite.get_by_role("button", name="Nachname").click()
    expect(namen).to_have_text(["Abel", "Bauer", "Conrad"])
    # sortieren: nach Betrag, dann absteigend; nach „Enthalten“ zuerst die angehakten unten
    seite.get_by_role("button", name="Betrag").click()
    expect(namen).to_have_text(["Abel", "Conrad", "Bauer"])
    seite.get_by_role("button", name="Betrag").click()
    expect(namen).to_have_text(["Bauer", "Conrad", "Abel"])
    seite.get_by_role("button", name="Spenden-Abo").click()
    expect(namen).to_have_text(["Abel", "Conrad", "Bauer"])
    seite.get_by_role("button", name="Enthalten").click()
    expect(namen.first).to_have_text("Conrad")
    expect(haken.first).not_to_be_checked()
    # „Summe neu berechnen“ zählt die Haken nach dem Sortieren
    seite.get_by_role("button", name="Summe neu berechnen").click()
    expect(seite.locator("#sammel-summe")).to_contain_text("2 Abos, zusammen 130,00 €")
    expect(seite.locator("#sammel-summe")).to_contain_text("stimmt genau")
