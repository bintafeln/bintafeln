"""Teilnahmen einer Sonderaktion: nach Ausgabestelle filtern und nach jeder Spalte sortieren.
Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe.models import Ausgabestelle, Sonderaktion, SonderaktionAuswahl, Teilnahme

pytestmark = pytest.mark.django_db


@pytest.fixture
def aktion():
    heute = timezone.localdate()
    a = Sonderaktion.objects.create(bezeichnung="Weihnachtsgutschein", von=heute,
                                    bis=heute + dt.timedelta(days=5))  # fmt: skip
    nord = Ausgabestelle.objects.create(name="Nordstadt")
    sued = Ausgabestelle.objects.create(name="Südstadt")
    rot = SonderaktionAuswahl.objects.create(aktion=a, bezeichnung="Rot")
    blau = SonderaktionAuswahl.objects.create(aktion=a, bezeichnung="Blau")
    jetzt = timezone.now()
    for i, (nummer, stelle, wahl, menge, von) in enumerate((
        ("100", nord, rot, 1, "Clara"), ("9", sued, blau, 3, "Anton"),
        ("25", nord, blau, 2, "Bea"), ("31", None, rot, 1, "Dora"),
    )):  # fmt: skip
        Teilnahme.objects.create(aktion=a, kundennummer=nummer, ausgabestelle=stelle,
                                 auswahl=wahl, menge=menge, eingetragen_von=von,
                                 zeitpunkt=jetzt - dt.timedelta(minutes=10 - i))  # fmt: skip
    return a, nord, sued


def _nummern(antwort):
    html = antwort.content.decode().split('<div id="ergebnis">')[1]
    return [z.split(">")[1].split("<")[0] for z in html.split('data-titel="Kundennummer"><a')[1:]]


def test_vorgabe_neueste_zuerst(admin_client, aktion):
    a, _, _ = aktion
    antwort = admin_client.get(reverse("ausgabe:sonderaktion", args=[a.pk]))
    assert _nummern(antwort) == ["31", "25", "9", "100"]
    assert 'name="stelle"' in antwort.content.decode()
    assert "ohne Ausgabestelle" in antwort.content.decode()


@pytest.mark.parametrize(("sort", "erwartet"), [
    ("kundennummer", ["9", "25", "31", "100"]),
    ("-kundennummer", ["100", "31", "25", "9"]),
    ("auswahl", ["9", "25", "100", "31"]),
    ("menge", ["100", "31", "25", "9"]),
    ("zeitpunkt", ["100", "9", "25", "31"]),
    ("stelle", ["100", "25", "9", "31"]),
    ("von", ["9", "25", "100", "31"]),
    ("unbekannt", ["31", "25", "9", "100"]),
])  # fmt: skip
def test_sortieren(admin_client, aktion, sort, erwartet):
    a, _, _ = aktion
    antwort = admin_client.get(reverse("ausgabe:sonderaktion", args=[a.pk]), {"sort": sort})
    assert _nummern(antwort) == erwartet


def test_nach_ausgabestelle(admin_client, aktion):
    a, nord, _ = aktion
    url = reverse("ausgabe:sonderaktion", args=[a.pk])
    antwort = admin_client.get(url, {"stelle": nord.pk, "sort": "kundennummer"})
    assert _nummern(antwort) == ["25", "100"]
    html = antwort.content.decode()
    assert "2 von 4 Haushalten, 3 Stück bei Nordstadt" in html
    assert "4 Haushalte, 7 Stück" in html  # die Gesamtzahl oben bleibt
    assert _nummern(admin_client.get(url, {"stelle": "ohne"})) == ["31"]
    assert len(_nummern(admin_client.get(url, {"stelle": "x"}))) == 4  # Unsinn = alle


def test_csv_folgt_filter_und_sortierung(admin_client, aktion):
    a, nord, _ = aktion
    url = reverse("ausgabe:sonderaktion", args=[a.pk])
    html = admin_client.get(url, {"stelle": nord.pk, "sort": "-kundennummer"}).content.decode()
    assert f'href="?stelle={nord.pk}&amp;sort=-kundennummer&amp;format=csv"' in html
    csv = admin_client.get(url, {"stelle": nord.pk, "sort": "-kundennummer", "format": "csv"})
    zeilen = csv.content.decode("utf-8-sig").strip().splitlines()[1:]
    assert [z.split(";")[0].split(",")[0] for z in zeilen] == ["100", "25"]


def test_filter_bleibt_gemerkt(admin_client, aktion):
    a, nord, _ = aktion
    url = reverse("ausgabe:sonderaktion", args=[a.pk])
    admin_client.get(url, {"stelle": nord.pk, "sort": "von"})
    antwort = admin_client.get(url)
    assert antwort.status_code == 302 and f"stelle={nord.pk}" in antwort["Location"]
    zurueck = admin_client.get(url, {"filter": "zuruecksetzen"})
    assert zurueck.status_code in (200, 302)
    assert len(_nummern(admin_client.get(url))) == 4
