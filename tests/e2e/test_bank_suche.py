"""„Umsatz als Spende übernehmen“: Die Suche im Adressbuch läuft beim Tippen."""

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_adressbuch_suche_beim_tippen(angemeldet, admin):
    from django.utils import timezone

    from apps.adressen.models import Adresse
    from apps.bank.models import Umsatz
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    Adresse.objects.create(art="person", vorname="Jörg", nachname="Müller")
    u = Umsatz.objects.create(schluessel="s1", datum=timezone.localdate(), betrag=20,
                              name="Unbekannt", zweck="Spende")  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(f"/bank/umsatz/{u.pk}/spende/")
    seite.locator("#q").press_sequentially("muller")  # ohne „Suchen“ zu drücken
    expect(seite.locator("#ergebnis")).to_contain_text("Jörg Müller")
    expect(seite.locator('#ergebnis input[name="adresse"]')).to_have_count(1)
