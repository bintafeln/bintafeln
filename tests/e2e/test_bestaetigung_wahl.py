"""Adressseite: Die Box „Zuwendungsbestätigung erstellen und verschicken“ bietet nur an, was links
angehakt ist – je Jahr ein Knopf, der genau diese Spenden mitnimmt. Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.spenden.models import Spende

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_nur_angehakte_werden_angeboten(angemeldet, admin):
    a = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Erika", nachname="Beispiel",
                               strasse="Musterweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    eins, zwei, alt = (
        Spende.objects.create(adresse=a, art=Spende.Art.GELD, datum=tag, betrag=Decimal(betrag))
        for tag, betrag in ((dt.date(2026, 3, 1), "1000"), (dt.date(2026, 7, 6), "300"),
                            (dt.date(2025, 12, 17), "50"))
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("adressen:adresse", args=[a.pk]))
    box = seite.locator("#bescheinigungen")
    expect(box.get_by_text("Haken Sie links die Spenden an")).to_be_visible()
    expect(box.locator("#bestaetigung-wahl a")).to_have_count(0)
    seite.get_by_label("Spende vom 01.03.2026 anhaken").check()
    knopf = box.locator("#bestaetigung-wahl a")
    expect(knopf).to_have_count(1)
    expect(knopf).to_contain_text(
        "Bestätigung 2026 erstellen und verschicken (1 Spende, 1.000,00 €)"
    )
    seite.get_by_label("Spende vom 06.07.2026 anhaken").check()
    expect(knopf).to_contain_text("Sammelbestätigung 2026")
    expect(knopf).to_contain_text("(2 Spenden, 1.300,00 €)")
    # ein Haken aus einem anderen Jahr: eigener Knopf, eine Bestätigung gilt für ein Jahr
    seite.get_by_label("Spende vom 17.12.2025 anhaken").check()
    expect(knopf).to_have_count(2)
    seite.get_by_label("Spende vom 17.12.2025 anhaken").uncheck()
    seite.get_by_label("Spende vom 06.07.2026 anhaken").uncheck()
    knopf.click()
    # der Vorgang öffnet sich mit genau der angehakten Spende
    seite.wait_for_url(f"**{reverse('spenden:versenden', args=[eins.pk])}?nur={eins.pk}")
    assert zwei.pk != eins.pk and alt.pk
