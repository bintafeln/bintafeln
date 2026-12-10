"""Seite einer Sonderaktion: nach Kundengruppen filtern (mehrere zugleich), auch zusammen mit den
Ausgabestellen. Es zählt die Kundengruppe, in der der Haushalt heute ist. Alle Daten sind
erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe.models import Ausgabestelle, Sonderaktion, SonderaktionAuswahl, Teilnahme
from apps.kunden.models import Haushalt, Kundengruppe

pytestmark = pytest.mark.django_db
GUELTIG = dt.date(2099, 12, 31)


@pytest.fixture
def aktion():
    heute = timezone.localdate()
    a = Sonderaktion.objects.create(bezeichnung="Gutscheine", von=heute,
                                    bis=heute + dt.timedelta(days=5))  # fmt: skip
    nord = Ausgabestelle.objects.create(name="Nordstadt")
    sued = Ausgabestelle.objects.create(name="Südstadt")
    di_a = Kundengruppe.objects.create(name="Dienstag A", ausgabestelle=nord)
    di_b = Kundengruppe.objects.create(name="Dienstag B", ausgabestelle=nord)
    fr = Kundengruppe.objects.create(name="Freitag", ausgabestelle=sued)
    gut = SonderaktionAuswahl.objects.create(aktion=a, bezeichnung="Gutschein")
    for nummer, gruppe, stelle in (("1", di_a, nord), ("2", di_b, nord), ("3", fr, sued),
                                   ("4", None, None)):  # fmt: skip
        Haushalt.objects.create(kundennummer=nummer, kundengruppe=gruppe,
                                ausweis_gueltig_bis=GUELTIG)  # fmt: skip
        Teilnahme.objects.create(aktion=a, kundennummer=nummer, ausgabestelle=stelle,
                                 auswahl=gut)  # fmt: skip
    return a, nord, di_a, di_b, fr


def _seite(client, a, **params):
    return client.get(reverse("ausgabe:sonderaktion", args=[a.pk]), params).content.decode()


def test_filter_wird_angeboten(admin_client, aktion):
    a, *_ = aktion
    html = _seite(admin_client, a)
    assert "alle Kundengruppen" in html
    assert "Dienstag A (Nordstadt)" in html and "Freitag (Südstadt)" in html
    assert "ohne Kundengruppe" in html  # Haushalt 4 hat keine


def test_mehrere_kundengruppen(admin_client, aktion):
    a, _, di_a, di_b, _ = aktion
    html = _seite(admin_client, a, gruppe=[di_a.pk, di_b.pk])
    assert "<strong>2</strong> von 4 Haushalten" in html
    assert "Dienstag A (Nordstadt), Dienstag B (Nordstadt)" in html
    assert 'data-titel="Kundennummer">3<' not in html


def test_ohne_kundengruppe(admin_client, aktion):
    a, *_ = aktion
    html = _seite(admin_client, a, gruppe="ohne")
    assert "<strong>1</strong> von 4 Haushalten" in html


def test_zusammen_mit_ausgabestelle(admin_client, aktion):
    a, nord, di_a, _, fr = aktion
    html = _seite(admin_client, a, stelle=nord.pk, gruppe=[di_a.pk, fr.pk])
    assert "<strong>1</strong> von 4 Haushalten" in html  # nur Haushalt 1
    html = _seite(admin_client, a, stelle=nord.pk, gruppe=fr.pk)
    assert "Keine bei den gewählten Ausgabestellen und Kundengruppen." in html


def test_heutige_gruppe_zaehlt(admin_client, aktion):
    a, _, di_a, _, fr = aktion
    Haushalt.objects.filter(kundennummer="1").update(kundengruppe=fr)
    html = _seite(admin_client, a, gruppe=di_a.pk)
    assert "Keine bei den gewählten Ausgabestellen und Kundengruppen." in html


def test_unbekannte_gruppe_wird_ignoriert(admin_client, aktion):
    a, *_ = aktion
    assert "4 Haushalte" in _seite(admin_client, a, gruppe="999999")


def test_csv_folgt_dem_filter(admin_client, aktion):
    a, _, di_a, _, _ = aktion
    html = _seite(admin_client, a, gruppe=di_a.pk, sort="kundennummer")
    assert f"gruppe={di_a.pk}&amp;sort=kundennummer&amp;format=csv" in html
    csv = admin_client.get(reverse("ausgabe:sonderaktion", args=[a.pk]),
                           {"gruppe": di_a.pk, "format": "csv"}).content.decode()  # fmt: skip
    zeilen = csv.strip().splitlines()
    assert len(zeilen) == 2 and zeilen[1].startswith("1;")
