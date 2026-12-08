"""Umsätze aus Datei einlesen (ADR 0264): Konto wählen, Datei ansehen, fast gleiche anhaken,
übernehmen; dazu das Bild fürs Handbuch. Alle Daten erfunden."""

import datetime as dt
import re
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Bankkonto, Bankzugang, Umsatz
from apps.core.models import TafelEinstellungen
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

DATEI = (
    "Wertstellung;Empfänger/Auftraggeber;Verwendungszweck;Kategorie;Betrag;Stand\n"
    "05.08.2022;;Eröffnungssaldo, automatisch erzeugt;Keine;;1.000,00\n"
    "08.08.2022;Erika Beispiel;Spende;;200,00;\n"
    "10.08.2022;Max Probe;Mitgliedsbeitrag 2022;;60,00;\n"
    "12.08.2022;Stadtwerke Musterstadt;Abschlag Strom;;-80,00;\n"
    "15.08.2022;Clara Muster;Spende Sommerfest;;50,00;1.230,00\n"
)


def _konten(admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    zugang = Bankzugang.objects.create(benutzer=admin, name="Musterbank", blz="12345678")
    giro = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Girokonto Beispiel",
                                    saldo=Decimal("1230.00"),
                                    saldo_am=dt.date(2022, 8, 31))  # fmt: skip
    Bankkonto.objects.create(bezeichnung="Barkasse Beispiel")
    for nr, (tag, betrag, name, zweck) in enumerate([
        (11, "60.00", "PROBE, MAX", "MITGLIEDSBEITRAG 2022"),
        (12, "-80.00", "Stadtwerke Musterstadt", "Rechnung Juli"),
    ]):  # fmt: skip
        Umsatz.objects.create(konto=giro, konto_name=str(giro), schluessel=f"e2e-{nr}",
                              datum=dt.date(2022, 8, tag), betrag=Decimal(betrag), name=name,
                              zweck=zweck)  # fmt: skip
    return giro


def test_hilfe_bild_umsaetze_aus_datei(angemeldet, admin, muster, tmp_path):
    giro = _konten(admin)
    seite = oeffnen(angemeldet, admin, reverse("bank:einlesen"))
    seite.get_by_role("button", name="Menü einfahren").click()
    # anderes Konto gewählt: die Seite wechselt sofort; zurück zum Girokonto
    seite.select_option("#konto", label="Barkasse Beispiel (ohne Bank)")
    expect(seite.locator("#einlesen-konto")).to_be_visible()
    expect(seite.locator("#konto option:checked")).to_have_text("Barkasse Beispiel (ohne Bank)")
    seite.select_option("#konto", value=str(giro.pk))
    expect(seite).to_have_url(re.compile(reverse("bank:kasse_import", args=[giro.pk]) + "$"))
    datei = tmp_path / "umsaetze.csv"
    datei.write_text(DATEI, encoding="utf-8")
    seite.set_input_files("input[type=file]", str(datei))
    seite.get_by_role("button", name="Ansehen").click()
    expect(seite.locator("#einlesen-zahlen")).to_contain_text("schon vorhanden 1")
    expect(seite.locator("#einlesen-fast tbody tr")).to_have_count(1)
    seite.locator("#einlesen-fast input[name=nehmen]").check()
    aufnehmen(
        seite, "umsaetze-aus-datei", seite.locator("section.karte"),
        Marke(seite.locator("#einlesen-konto"), "rahmen", 1),
        Marke(seite.locator("#einlesen-zahlen"), "rahmen", 2),
        Marke(seite.locator("#einlesen-fast input[name=nehmen]"), nummer=3),
    )  # fmt: skip
    seite.locator("#einlesen-uebernehmen").click()
    expect(seite.locator(".meldung").first).to_contain_text("3 Umsätze eingelesen")
    assert Umsatz.objects.filter(konto=giro).count() == 5
