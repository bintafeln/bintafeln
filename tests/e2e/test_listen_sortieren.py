"""Kundengruppen im Browser sortieren: Klick auf die Spaltenüberschrift, zweiter Klick dreht."""

from django.urls import reverse
from playwright.sync_api import expect

from apps.kunden.models import Kundengruppe


def test_kundengruppen_nach_spalten_sortieren(angemeldet, admin):
    Kundengruppe.objects.create(kuerzel="B", name="Zweite Gruppe", maximum=9)
    Kundengruppe.objects.create(kuerzel="C", name="Erste Gruppe", maximum=100)
    Kundengruppe.objects.create(kuerzel="A", name="Mittlere Gruppe", maximum=20, aktiv=False)
    seite = angemeldet(admin)
    seite.goto(reverse("kunden:liste", args=["kundengruppen"]))
    erste = seite.locator("#liste-pflegen tbody tr").first
    seite.get_by_role("button", name="Kürzel").click()
    expect(erste).to_contain_text("Mittlere Gruppe")
    seite.get_by_role("button", name="Kürzel").click()
    expect(erste).to_contain_text("Erste Gruppe")
    seite.locator("#liste-pflegen th:nth-child(2) button").click()
    expect(erste).to_contain_text("Erste Gruppe")
    # Zahlen nach ihrem Wert: 9 vor 20 vor 100
    seite.get_by_role("button", name="Höchstzahl").click()
    expect(erste).to_contain_text("Zweite Gruppe")
    seite.get_by_role("button", name="Stand").click()
    expect(erste).not_to_contain_text("Mittlere Gruppe")
    seite.get_by_role("button", name="Stand").click()
    expect(erste).to_contain_text("Mittlere Gruppe")
