"""Kontoumsätze: Nach „Als Spende“ steht die Liste wieder auf derselben Höhe wie vorher – nicht
ganz oben. Fällt die Zeile durch den neuen Stand aus dem Filter, steht dort die nächste."""

import datetime as dt
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen


def test_nach_als_spende_an_derselben_stelle(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    tag = dt.date(2026, 11, 1)
    Umsatz.objects.bulk_create(
        Umsatz(schluessel=f"s{nr}", datum=tag + dt.timedelta(days=nr % 28),
               betrag=Decimal("10.00") + nr, name="Erika Beispiel" if nr == 20 else f"Muster {nr}",
               zweck=f"Zahlung Nummer {nr:03d}", konto_name="Girokonto")
        for nr in range(45)
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=offen&zeilen=100")
    zeile = seite.locator("tr", has_text="Zahlung Nummer 020")
    zeile.scroll_into_view_if_needed()
    assert seite.evaluate("window.scrollY") > 300  # wirklich weit unten
    zeile.get_by_role("link", name="Als Spende").click()
    seite.get_by_role("button", name="Als Spende übernehmen").first.click()
    expect(seite.get_by_text("Als Spende von Erika Beispiel übernommen.")).to_be_visible()
    assert "stand=offen" in seite.url and "zeilen=100" in seite.url
    # die übernommene Zeile ist aus den offenen gefallen; die Seite steht auf derselben Höhe
    expect(seite.locator("tr", has_text="Zahlung Nummer 020")).to_have_count(0)
    # Maßstab ist die Höhe, auf der die Liste beim Verlassen stand (der Klick selbst kann die
    # Seite noch ein Stück verschieben, wenn der Knopf am Rand liegt) – genau die merkt sich
    # listen_position.js und stellt sie wieder her
    verlassen = seite.evaluate(
        "JSON.parse(sessionStorage.getItem('bintafeln-listen-position'))"
        "[location.pathname + location.search].y"
    )
    assert verlassen > 300
    seite.wait_for_function(f"Math.abs(window.scrollY - {verlassen}) < 80")
