"""Bilder für das Handbuch: DATEV-Export (Werkzeug und Anleitung in ``hilfe_bilder.py``).
Alle Daten erfunden."""

import datetime as dt
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Bankkonto, DatevEinstellungen, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def test_hilfe_bild_datev_export(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    e = DatevEinstellungen.laden()
    e.berater, e.mandant = 1001, 1
    e.konto_spenden, e.konto_geldtransit, e.kost_ideell = "8100", "1360", "1"
    e.save()
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse", datev_konto="1000",
                                     stand_von_hand=Decimal("0"),
                                     stand_von_hand_am=dt.date(2026, 2, 28))  # fmt: skip
    buero = Kategorie.objects.create(name="Bürobedarf Beispiel", datev_konto="4930",
                                     sphaere="ideell")  # fmt: skip
    for nr, (tag, betrag, name, mehr) in enumerate([
        (3, "-12.80", "Schreibwaren Muster", {"kategorie": buero}),
        (5, "50.00", "Erika Beispiel", {"stand": Umsatz.Stand.SPENDE}),
        (9, "-7.50", "Unbekannt", {}),
    ]):  # fmt: skip
        Umsatz.objects.create(konto=kasse, konto_name="Barkasse", schluessel=f"bild-{nr}",
                              datum=dt.date(2026, 3, tag), betrag=Decimal(betrag), name=name,
                              **{"stand": Umsatz.Stand.UEBERGANGEN, **mehr})  # fmt: skip
    seite = oeffnen(angemeldet, admin,
                    reverse("bank:datev") + "?von=2026-03-01&bis=2026-03-31")  # fmt: skip
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    expect(seite.locator("#datev-buchungen tbody tr")).to_have_count(3)
    aufnehmen(
        seite, "datev-export", seite.locator("section.karte"),
        Marke(seite.locator("#datev-zeitraum"), "rahmen", 1),
        Marke(seite.locator("#datev-vorschau p.meldung.error"), "rahmen", 2),
        Marke(seite.locator("#datev-buchungen tbody tr").first, "rahmen", 3),
    )  # fmt: skip


def test_hilfe_bild_datev_konten(angemeldet, admin, muster):
    from apps.bank import datev_konten

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=Decimal("0"),
                             stand_von_hand_am=dt.date(2026, 2, 28))  # fmt: skip
    Kategorie.objects.create(name="Versicherung Beispiel")
    datev_konten.uebernehmen([
        ("16000", "Kasse"), ("13720", "Geldtransit"), ("40401", "Geldspenden"),
        ("40500", "Mitgliedsbeiträge"), ("61000", "Versicherungen"),
    ])  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("bank:datev_konten"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    expect(seite.locator("#datev-vorschlaege tbody tr").first).to_be_visible()
    aufnehmen(
        seite, "datev-konten", [seite.locator("section.karte h1"), seite.locator("#datev-stapel")],
        Marke(seite.locator("#datev-konten-hochladen"), "rahmen", 1),
        Marke(seite.locator("#datev-vorschlaege"), "rahmen", 2),
        Marke(seite.locator("#datev-stapel"), "rahmen", 3),
    )  # fmt: skip
