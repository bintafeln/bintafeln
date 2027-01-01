"""Lastschriften zuordnen im Browser (ADR 0199, Schritt 3), zugleich das Bild fürs Handbuch
(Werkzeug und Anleitung in ``hilfe_bilder.py``). Alle Daten erfunden."""

import datetime as dt
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.bank.models import Bankkonto, Lastschriftlauf, Lastschriftposten, Umsatz
from apps.core.models import TafelEinstellungen
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def test_hilfe_bild_lastschriften_zuordnen(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    konto = Bankkonto.objects.create(bezeichnung="Girokonto")
    lauf = Lastschriftlauf.objects.create(
        faellig_am=dt.date(2026, 3, 2), glaeubiger_id="DE98ZZZ09999999999", konto=konto,
        stand=Lastschriftlauf.Stand.EINGEREICHT)  # fmt: skip
    for vorname, nachname, betrag in (("Anna", "Abel", "10"), ("Bert", "Bauer", "15"),
                                      ("Cora", "Conrad", "25")):  # fmt: skip
        a = Adresse.objects.create(art="person", vorname=vorname, nachname=nachname)
        Lastschriftposten.objects.create(
            lauf=lauf, adresse=a, name=a.name, iban="DE02120300000000202051",
            mandatsreferenz=f"BT-{a.pk}", mandat_datum=dt.date(2025, 1, 1),
            betrag=Decimal(betrag), zweck="Spende Maerz 2026")  # fmt: skip
    u = Umsatz.objects.create(konto=konto, konto_name="Girokonto", schluessel="bild-ls",
                              datum=dt.date(2026, 3, 3), betrag=Decimal("50"),
                              zweck="Sammellastschrift Einzug")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("bank:lastschriften_zuordnen", args=[u.pk]))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    summe = seite.locator("#sammel-summe")
    expect(summe).to_contain_text("3 Lastschriften, zusammen 50,00 €")
    aufnehmen(
        seite, "lastschriften-zuordnen", seite.locator("section.karte"),
        Marke(seite.locator("#lauf-wahl"), "rahmen", 1),
        Marke(summe, "rahmen", 2),
        Marke(seite.get_by_role("button", name="Lastschriften zuordnen"), "rahmen", 3),
    )  # fmt: skip
    # die Summe rechnet bei jedem Haken mit
    seite.get_by_label("Anna Abel ist eingegangen").uncheck()
    expect(summe).to_contain_text("2 Lastschriften, zusammen 40,00 €")
    expect(summe).to_contain_text("10,00 € Unterschied zum Eingang")
    seite.get_by_label("Anna Abel ist eingegangen").check()
    expect(summe).to_contain_text("stimmt genau")
    seite.get_by_role("button", name="Lastschriften zuordnen").click()
    expect(seite.locator("#sammel-teile tbody tr")).to_have_count(3)
