"""Seite einer Sonderaktion: nach Ausgabetagen filtern (Tag der Teilnahme, mehrere zugleich), auch
zusammen mit Ausgabestellen und Kundengruppen. Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe.models import Ausgabestelle, Sonderaktion, SonderaktionAuswahl, Teilnahme

pytestmark = pytest.mark.django_db
MO = dt.date(2026, 12, 7)  # Montag
DI = dt.date(2026, 12, 8)
MI = dt.date(2026, 12, 9)


def _zeit(tag):
    return timezone.make_aware(dt.datetime.combine(tag, dt.time(10, 0)))


@pytest.fixture
def aktion():
    a = Sonderaktion.objects.create(bezeichnung="Gutscheine", von=MO, bis=MI)
    nord = Ausgabestelle.objects.create(name="Nordstadt")
    sued = Ausgabestelle.objects.create(name="Südstadt")
    gut = SonderaktionAuswahl.objects.create(aktion=a, bezeichnung="Gutschein")
    for nummer, tag, stelle in (("1", MO, nord), ("2", DI, nord), ("3", DI, sued), ("4", MI, sued)):
        Teilnahme.objects.create(aktion=a, kundennummer=nummer, ausgabestelle=stelle,
                                 auswahl=gut, zeitpunkt=_zeit(tag))  # fmt: skip
    return a, nord


def _seite(client, a, **params):
    return client.get(reverse("ausgabe:sonderaktion", args=[a.pk]), params).content.decode()


def test_tage_werden_angeboten(admin_client, aktion):
    a, _ = aktion
    html = _seite(admin_client, a)
    assert "alle Ausgabetage" in html
    assert "Mo 07.12.2026" in html and "Di 08.12.2026" in html and "Mi 09.12.2026" in html


def test_ein_tag(admin_client, aktion):
    a, _ = aktion
    html = _seite(admin_client, a, tag=DI.isoformat())
    assert "<strong>2</strong> von 4 Haushalten" in html
    assert ">1</a>" not in html and ">2</a>" in html and ">3</a>" in html


def test_mehrere_tage(admin_client, aktion):
    a, _ = aktion
    html = _seite(admin_client, a, tag=[MO.isoformat(), MI.isoformat()])
    assert "<strong>2</strong> von 4 Haushalten" in html
    assert "Mo 07.12.2026, Mi 09.12.2026" in html


def test_zusammen_mit_stelle(admin_client, aktion):
    a, nord = aktion
    html = _seite(admin_client, a, tag=DI.isoformat(), stelle=nord.pk)
    assert "<strong>1</strong> von 4 Haushalten" in html


def test_ungueltiger_tag_wird_uebergangen(admin_client, aktion):
    a, _ = aktion
    html = _seite(admin_client, a, tag="kein-datum")
    assert "4 Haushalte, 4 Stück" in html  # ungefiltert


def test_csv_folgt_dem_tag(admin_client, aktion):
    a, _ = aktion
    antwort = admin_client.get(reverse("ausgabe:sonderaktion", args=[a.pk]),
                               {"tag": MI.isoformat(), "format": "csv"})  # fmt: skip
    zeilen = antwort.content.decode("utf-8-sig").strip().splitlines()
    assert len(zeilen) == 2 and zeilen[1].startswith("4;")
