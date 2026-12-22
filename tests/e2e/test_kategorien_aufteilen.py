"""Einen Kontoumsatz im Browser auf Kategorien aufteilen (ADR 0247): der ganze Betrag steht oben,
beim Tippen trägt die Seite den Rest in die letzte Zeile mit Kategorie ein. Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_kategorien_aufteilen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    essen = Kategorie.objects.create(name="Lebensmittel (Test)")
    putzen = Kategorie.objects.create(name="Reinigung (Test)")
    u = Umsatz.objects.create(schluessel="k1", datum=dt.date(2026, 3, 15),
                              betrag=Decimal("-393.60"), name="Musterladen GmbH",
                              kategorie=essen)  # fmt: skip
    seite = angemeldet(admin)
    # über „ändern“: das Formular steht zum Aufklappen auf der Seite
    seite.goto(reverse("bank:umsatz_aendern", args=[u.pk]))
    seite.get_by_text("Auf mehrere Kategorien oder Spender aufteilen").click()
    betrag = [seite.get_by_label(f"Betrag {i}") for i in (1, 2)]
    kategorie = [seite.get_by_label(f"Kategorie {i}") for i in (1, 2)]
    anzeige = seite.locator(".aufteilen-rechner")
    expect(betrag[0]).to_have_value("393,60")
    betrag[0].fill("300")
    expect(anzeige).to_contain_text("es fehlen noch 93,60 €")
    kategorie[1].select_option(str(putzen.pk))
    expect(betrag[1]).to_have_value("93,60")
    seite.get_by_role("button", name="Speichern").click()
    expect(seite.locator(".meldungen")).to_contain_text("Aufteilung gespeichert.")
    assert sorted(t.betrag for t in u.kategorieteile.all()) == [Decimal("-300"), Decimal("-93.60")]
    # zurück auf „ändern“, die Aufteilung steht aufgeklappt da
    expect(seite.get_by_text("Aufgeteilt auf 2 Kategorien")).to_be_visible()
    expect(seite.get_by_label("Betrag 2")).to_have_value("93,60")


def test_teil_als_spende(angemeldet, admin):
    """150 € eingegangen: 100 € Spende, 50 € Mitgliedsbeitrag – danach den Spender wählen."""
    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    beitrag = Kategorie.objects.create(name="Mitgliedsbeitrag (Test)")
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    u = Umsatz.objects.create(schluessel="k2", datum=dt.date(2026, 3, 15),
                              betrag=Decimal("150.00"), name="Erika Beispiel",
                              zweck="Spende und Beitrag")  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:kategorien_aufteilen", args=[u.pk]))
    seite.get_by_label("Kategorie 1").select_option("spende")
    seite.get_by_label("Betrag 1").fill("100")
    seite.get_by_label("Kategorie 2").select_option(str(beitrag.pk))
    expect(seite.get_by_label("Betrag 2")).to_have_value("50,00")
    seite.get_by_role("button", name="Speichern").click()
    # weiter zur Wahl des Spenders – nur über den Teilbetrag
    expect(seite.get_by_role("heading", name="Teil des Umsatzes als Spende übernehmen")
           ).to_be_visible()  # fmt: skip
    expect(seite.locator("#spende-teilbetrag")).to_have_text("100,00 €")
    seite.locator("#bank-vorschlaege").get_by_role("radio").first.check()
    seite.locator("#bank-vorschlaege").get_by_role("button", name="Als Spende übernehmen").click()
    titel = seite.get_by_role("heading", name="Auf Kategorien oder Spender aufteilen")
    expect(titel).to_be_visible()
    expect(seite.locator("#kategorien-zeilen")).to_contain_text("Spende von Erika Beispiel")
    spende = Spende.objects.get()
    assert (spende.betrag, spende.adresse) == (Decimal("100.00"), erika)
