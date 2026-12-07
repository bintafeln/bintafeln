"""Kontoumsätze: „weiter →“ steht auch über der Liste, nicht nur darunter. Daten erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def test_weiter_oben_und_unten(admin_client):
    for nr in range(60):
        Umsatz.objects.create(schluessel=f"u{nr}", datum=dt.date(2026, 11, 1), betrag=D(5),
                              name="Erika Beispiel", konto_name="Girokonto")  # fmt: skip
    html = admin_client.get(LISTE, {"zeilen": "50"}).content.decode()
    assert html.count('aria-label="Seiten"') == 2
    tabelle = html.index('id="bank-umsaetze"')
    assert html.index("weiter →") < tabelle < html.rindex("weiter →")
    # nur eine Seite: gar keine Leiste
    Umsatz.objects.filter(schluessel__in=[f"u{nr}" for nr in range(20)]).delete()
    assert 'aria-label="Seiten"' not in admin_client.get(LISTE, {"zeilen": "50"}).content.decode()
