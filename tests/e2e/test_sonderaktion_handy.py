"""Seite einer Sonderaktion am Handy: Filter untereinander, nichts ragt über den Rand."""

import datetime as dt

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.ausgabe.models import Ausgabestelle, Sonderaktion, Teilnahme
from apps.kunden.models import Haushalt, Kundengruppe


def test_filter_am_handy(angemeldet, admin, muster):
    heute = timezone.localdate()
    aktion = Sonderaktion.objects.create(
        bezeichnung="Weihnachtsgutscheine", von=heute - dt.timedelta(3), bis=heute
    )
    stelle = Ausgabestelle.objects.create(name="Zentrale")
    for i in range(12):
        gruppe = Kundengruppe.objects.create(
            name=f"Donnerstag Nachmittag Gruppe {i} mit langem Namen", ausgabestelle=stelle
        )
        haushalt = Haushalt.objects.create(kundennummer=f"9{i:03}", kundengruppe=gruppe)
        Teilnahme.objects.create(
            aktion=aktion,
            kundennummer=haushalt.kundennummer,
            ausgabestelle=stelle,
            zeitpunkt=timezone.now() - dt.timedelta(i % 4),
        )
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 390, "height": 800})
    seite.goto(reverse("ausgabe:sonderaktion", args=[aktion.pk]) + f"?stelle={stelle.pk}")
    for titel in ("Ausgabestellen", "Kundengruppen", "Ausgabetage"):
        expect(seite.locator(".filter-feld", has_text=titel)).to_be_visible()
    expect(seite.get_by_role("button", name="Anzeigen")).to_be_in_viewport()
    breite = seite.evaluate("document.documentElement.scrollWidth")
    assert breite <= 390
    for knopf in seite.locator(".sonderaktion-kopf .filter-kompakt .knopf").all():
        rechts = knopf.evaluate("e => e.getBoundingClientRect().right")
        assert rechts <= 390
    # Die aufgeklappte Liste bleibt ebenfalls auf dem Bildschirm.
    seite.locator("#gruppe > summary").click()
    liste = seite.locator("#gruppe .mehrfach-liste")
    expect(liste).to_be_visible()
    assert liste.evaluate("e => e.getBoundingClientRect().right") <= 390
