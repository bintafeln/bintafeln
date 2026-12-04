"""Seite einer Sonderaktion: mehrere Ausgabestellen wählen, alle Zahlen folgen der Auswahl.
Alle Daten sind erfunden."""

import datetime as dt
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe.models import Ausgabestelle, Sonderaktion, SonderaktionAuswahl, Teilnahme

pytestmark = pytest.mark.django_db


@pytest.fixture
def aktion():
    heute = timezone.localdate()
    a = Sonderaktion.objects.create(bezeichnung="Gutscheine", von=heute,
                                    bis=heute + dt.timedelta(days=5))  # fmt: skip
    nord = Ausgabestelle.objects.create(name="Nordstadt")
    sued = Ausgabestelle.objects.create(name="Südstadt")
    markt = Ausgabestelle.objects.create(name="Am Markt")
    gut = SonderaktionAuswahl.objects.create(aktion=a, bezeichnung="Gutschein")
    for nummer, stelle, menge in (("1", nord, 1), ("2", nord, 1), ("3", sued, 2), ("4", markt, 1),
                                  ("5", None, 1)):  # fmt: skip
        Teilnahme.objects.create(aktion=a, kundennummer=nummer, ausgabestelle=stelle,
                                 auswahl=gut, menge=menge)  # fmt: skip
    return a, nord, sued, markt


def _seite(client, a, **params):
    return client.get(reverse("ausgabe:sonderaktion", args=[a.pk]), params).content.decode()


def _zeile_auswahl(html):
    teil = html.split("<td>Gutschein</td>")[1]
    return [z.split("<")[0] for z in teil.split('class="zahl">')[1:3]]


def test_ohne_auswahl_alle_zahlen(admin_client, aktion):
    a, *_ = aktion
    html = _seite(admin_client, a)
    assert "5 Haushalte, 6 Stück" in html
    assert _zeile_auswahl(html) == ["5", "6"]
    assert "alle Ausgabestellen" in html


def test_eine_stelle_auch_oben(admin_client, aktion):
    a, nord, *_ = aktion
    html = _seite(admin_client, a, stelle=nord.pk)
    assert "<strong>2</strong> von 5 Haushalten, 2 Stück – Nordstadt" in html
    assert _zeile_auswahl(html) == ["2", "2"]


def test_mehrere_stellen(admin_client, aktion):
    a, nord, sued, _ = aktion
    html = _seite(admin_client, a, stelle=[nord.pk, sued.pk])
    assert "<strong>3</strong> von 5 Haushalten, 4 Stück" in html
    assert _zeile_auswahl(html) == ["3", "4"]
    assert html.count('type="checkbox" name="stelle"') == 4  # drei Stellen + ohne
    angehakt = {m for m in re.findall(r'<input[^>]*name="stelle"[^>]*>', html) if "checked" in m}
    assert {re.search(r'value="(\w+)"', m).group(1) for m in angehakt} == {
        str(nord.pk),
        str(sued.pk),
    }


def test_stelle_und_ohne(admin_client, aktion):
    a, _, _, markt = aktion
    html = _seite(admin_client, a, stelle=[markt.pk, "ohne"])
    assert "<strong>2</strong> von 5 Haushalten" in html and "ohne Ausgabestelle" in html


def test_csv_mit_mehreren_stellen(admin_client, aktion):
    a, nord, sued, _ = aktion
    url = reverse("ausgabe:sonderaktion", args=[a.pk])
    html = _seite(admin_client, a, stelle=[nord.pk, sued.pk], sort="kundennummer")
    assert f"stelle={nord.pk}&amp;stelle={sued.pk}&amp;sort=kundennummer&amp;format=csv" in html
    csv = admin_client.get(url, {"stelle": [nord.pk, sued.pk], "sort": "kundennummer",
                                 "format": "csv"})  # fmt: skip
    zeilen = csv.content.decode("utf-8-sig").strip().splitlines()[1:]
    assert [z.split(";")[0].split(",")[0] for z in zeilen] == ["1", "2", "3"]


def test_mehrere_bleiben_gemerkt(admin_client, aktion):
    a, nord, sued, _ = aktion
    url = reverse("ausgabe:sonderaktion", args=[a.pk])
    admin_client.get(url, {"stelle": [nord.pk, sued.pk]})
    weiter = admin_client.get(url)
    assert weiter.status_code == 302
    assert f"stelle={nord.pk}" in weiter["Location"] and f"stelle={sued.pk}" in weiter["Location"]


def test_unsinn_heisst_alle(admin_client, aktion):
    a, *_ = aktion
    assert "5 Haushalte, 6 Stück" in _seite(admin_client, a, stelle=["x", "99999"])
