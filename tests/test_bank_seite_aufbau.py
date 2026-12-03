"""Aufbau der Seite „Kontoumsätze“: Karten, Verlauf zum Zuklappen, Filter, und die Knöpfe eines
Kontos direkt über seinen Buchungen. Alle Daten sind erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.bank.models import Bankkonto, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db


@pytest.fixture
def barkasse():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    heute = dt.date.today()
    konto = Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=Decimal("100"),
                                     stand_von_hand_am=heute - dt.timedelta(days=30))  # fmt: skip
    Umsatz.objects.create(konto=konto, datum=heute - dt.timedelta(days=3), betrag=Decimal("12"),
                          name="Greta Garten", zweck="Kuchenverkauf", von_hand=True)  # fmt: skip
    return konto


def test_reihenfolge_der_bereiche(admin_client, barkasse):
    html = admin_client.get(reverse("bank:umsaetze"), {"konto": barkasse.pk}).content.decode()
    folge = ['id="bank-konten"', 'id="bank-verlauf-klappe"', 'class="filter-kompakt filter-eng"',
             'id="bank-kasse-knoepfe"', 'id="ergebnis"', 'id="bank-umsaetze"']  # fmt: skip
    stellen = [html.index(teil) for teil in folge]
    assert stellen == sorted(stellen)
    # der Verlauf ist ein Bereich zum Zuklappen, dessen Stand sich das Gerät merkt
    assert (
        '<details class="klappe" id="bank-verlauf-klappe" data-merken="bank-verlauf" open>' in html
    )
    assert "Buchung eintragen" in html and "Barkasse:" in html


def test_ohne_gewaehltes_konto_keine_konto_knoepfe(admin_client, barkasse):
    html = admin_client.get(reverse("bank:umsaetze")).content.decode()
    assert 'id="bank-kasse-knoepfe"' not in html and 'id="bank-konten"' in html
