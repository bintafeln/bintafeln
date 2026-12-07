"""Zuletzt als „Keine Spende“ markierte Eingänge sehen und zurücknehmen. Alles erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.bank import ablauf
from apps.bank.models import Kategorie, Umsatz
from tests import test_bank as tb

pytestmark = pytest.mark.django_db
kasse, modul_an = tb.kasse, tb.modul_an
LISTE = reverse("bank:keine_spende")


def _eingang(nr, name="Erika Beispiel", **felder):
    return Umsatz.objects.create(schluessel=f"k{nr}", datum=dt.date(2026, 12, 1), name=name,
                                 betrag=Decimal(25), zweck=f"Zweck {nr}", **felder)  # fmt: skip


def test_zuletzt_markierte_und_zuruecknehmen(kasse):
    erster, zweiter, offen = _eingang(1), _eingang(2, "Max Probe"), _eingang(3, "Clara Muster")
    kasse.post(reverse("bank:umsatz", args=[erster.pk]), {"stand": "uebergangen"})
    kasse.post(reverse("bank:umsatz", args=[zweiter.pk]), {"stand": "uebergangen"})
    seite = kasse.get(LISTE).content.decode()
    assert "Max Probe" in seite and "Erika Beispiel" in seite and "Clara Muster" not in seite
    assert seite.index("Max Probe") < seite.index("Erika Beispiel")  # neueste zuerst

    antwort = kasse.post(reverse("bank:umsatz", args=[zweiter.pk]),
                         {"stand": "offen", "zurueck": LISTE})  # fmt: skip
    assert antwort.url == LISTE
    zweiter.refresh_from_db()
    assert zweiter.stand == Umsatz.Stand.OFFEN
    assert "Max Probe" not in kasse.get(LISTE).content.decode()
    offen.refresh_from_db()
    assert offen.stand == Umsatz.Stand.OFFEN


def test_nur_was_sich_wieder_oeffnen_laesst(kasse):
    jetzt = dt.datetime(2026, 12, 1, 9, tzinfo=dt.UTC)
    kat = Kategorie.objects.create(name="Erstattung")
    markiert = dict(stand=Umsatz.Stand.UEBERGANGEN, bearbeitet_am=jetzt)
    _eingang(1, "Mit Kategorie", kategorie=kat, **markiert)
    _eingang(2, "Kasse", von_hand=True, **markiert)
    _eingang(3, "Umbuchung", umbuchung=True, **markiert)
    _eingang(4, "Ohne Hand", stand=Umsatz.Stand.UEBERGANGEN)
    Umsatz.objects.create(schluessel="aus", datum=dt.date(2026, 12, 1), betrag=-5, name="Ausgang",
                          **markiert)  # fmt: skip
    _eingang(5, "Erika Beispiel", **markiert)
    assert [u.name for u in ablauf.zuletzt_keine_spende()] == ["Erika Beispiel"]


def test_anzahl_waehlbar(kasse):
    for nr in range(25):
        _eingang(nr, stand=Umsatz.Stand.UEBERGANGEN,
                 bearbeitet_am=dt.datetime(2026, 12, 1, 9, nr, tzinfo=dt.UTC))  # fmt: skip
    assert kasse.get(LISTE).content.decode().count("Wieder offen</button>") == 20
    assert kasse.get(LISTE + "?anzahl=50").content.decode().count("Wieder offen</button>") == 25
    assert kasse.get(LISTE + "?anzahl=7").context["anzahl"] == 20
