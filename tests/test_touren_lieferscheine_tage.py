"""Modul Touren: Liste der Lieferscheine nach Tagen, je Tag eine Überschrift. Erfundene Daten."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.touren.models import Lieferschein

pytestmark = pytest.mark.django_db
MONTAG = dt.date(2026, 11, 2)
DIENSTAG = dt.date(2026, 11, 3)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()


@pytest.fixture
def buero(client, admin, benutzer_mit_rolle, anmelden):
    return anmelden(client, benutzer_mit_rolle("bernd", "Büro"))


def schein(nummer, datum, name):
    return Lieferschein.objects.create(nummer=nummer, datum=datum, station_name=name,
                                       unterschrieben_von="Erika Probe")  # fmt: skip


def test_je_tag_eine_ueberschrift_neuester_tag_zuerst(buero):
    # Nummern nicht in Tagesfolge: ein später nachgetragener Schein gehört trotzdem zu seinem Tag
    schein(1, DIENSTAG, "Markt Dienstag A")
    schein(2, MONTAG, "Markt Montag A")
    schein(3, DIENSTAG, "Markt Dienstag B")
    schein(4, MONTAG, "Markt Montag B")
    html = buero.get(reverse("touren:lieferscheine")).content.decode()
    assert html.count('class="tag-kopf"') == 2
    di, mo = html.index("Dienstag, 03.11.2026"), html.index("Montag, 02.11.2026")
    assert di < mo
    assert di < html.index("Markt Dienstag B") < html.index("Markt Dienstag A") < mo
    assert mo < html.index("Markt Montag B") < html.index("Markt Montag A")
    assert "2 Lieferscheine" in html
    assert "<th>Datum</th>" not in html  # steht in der Überschrift


def test_ein_schein_am_tag_und_leere_liste(buero):
    assert (
        "Keine Lieferscheine gefunden."
        in buero.get(reverse("touren:lieferscheine")).content.decode()
    )
    schein(1, MONTAG, "Markt Montag A")
    html = buero.get(reverse("touren:lieferscheine")).content.decode()
    assert "· 1 Lieferschein</small>" in html
