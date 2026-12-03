"""Kontoumsätze: Kommen die Hinweise oben auf der Seite nach, während man weiter unten in der Liste
ist, bleibt die Zeile unter dem Finger stehen – auch wo der Browser das nicht selbst ausgleicht."""

import datetime as dt
from decimal import Decimal

from django.urls import reverse

from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen


def test_liste_springt_nicht_wenn_die_hinweise_nachladen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    tag = dt.date(2026, 11, 1)
    Umsatz.objects.bulk_create(
        Umsatz(schluessel=f"s{nr}", datum=tag + dt.timedelta(days=nr % 28),
               betrag=Decimal("10.00") + nr, name=f"Muster {nr}",
               zweck=f"Zahlung Nummer {nr:03d}", konto_name="Girokonto")
        for nr in range(45)
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=offen&zeilen=100")
    seite.wait_for_selector("#bank-hinweise:not([hx-get])")  # das erste Nachladen ist durch
    # wie Safari: der Browser gleicht nichts selbst aus; und der Bereich ist beim Laden höher
    seite.evaluate(
        "document.documentElement.style.overflowAnchor = 'none';"
        "document.body.style.overflowAnchor = 'none';"
        "document.getElementById('bank-hinweise').style.height = '400px'"
    )
    zeile = seite.locator("tr", has_text="Zahlung Nummer 020")
    zeile.scroll_into_view_if_needed()
    assert seite.evaluate("window.scrollY") > 500
    vorher = zeile.bounding_box()["y"]
    seite.evaluate(
        f"htmx.ajax('GET', '{reverse('bank:hinweise')}', "
        "{target: '#bank-hinweise', swap: 'outerHTML'})"
    )
    seite.wait_for_function("document.getElementById('bank-hinweise').style.height !== '400px'")
    seite.wait_for_timeout(300)
    assert abs(zeile.bounding_box()["y"] - vorher) < 3
