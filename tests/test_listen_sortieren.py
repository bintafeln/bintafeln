"""Die Pflege-Listen der Einstellungen (Kundengruppen, Schließzeiten …) lassen sich nach jeder
Spalte sortieren: Klick auf die Spaltenüberschrift (static/js/sortieren.js)."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.ausgabe.models import BeitragsfreierZeitraum
from apps.kunden.models import Kundengruppe

pytestmark = pytest.mark.django_db


def test_jede_spalte_der_kundengruppen_hat_einen_sortierknopf(admin_client):
    Kundengruppe.objects.create(kuerzel="A1", name="Gruppe Anfang", maximum=12)
    seite = admin_client.get(reverse("kunden:liste", args=["kundengruppen"])).content.decode()
    assert 'data-sortierbar id="liste-pflegen"' in seite
    for spalte in ["Kürzel", "Name", "Ausgabestelle", "Wochentage", "Uhrzeit", "Höchstzahl",
                   "Belegung", "Farbe", "Stand"]:  # fmt: skip
        assert (
            f'<button type="button" class="sortieren" data-sort="text">{spalte}</button>' in seite
        )


def test_datum_sortiert_nach_dem_tag_nicht_nach_dem_text(admin_client):
    """Angezeigt wird TT.MM.JJJJ; sortiert wird nach JJJJ-MM-TT, sonst käme der 01.12. vor dem
    15.01."""
    BeitragsfreierZeitraum.objects.create(
        bezeichnung="Winterpause", von=dt.date(2026, 12, 1), bis=dt.date(2026, 12, 31)
    )
    seite = admin_client.get(reverse("kunden:liste", args=["beitragsfrei"])).content.decode()
    assert 'data-wert="2026-12-01"' in seite and ">01.12.2026<" in seite
    assert 'data-wert="Winterpause"' in seite


def test_leerer_wert_sortiert_als_leer(admin_client):
    Kundengruppe.objects.create(kuerzel="B2", name="Gruppe ohne Uhrzeit")
    seite = admin_client.get(reverse("kunden:liste", args=["kundengruppen"])).content.decode()
    assert '<td data-titel="Uhrzeit" data-wert="">–</td>' in seite
