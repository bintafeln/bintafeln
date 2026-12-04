"""Barkasse: neue Buchungen sind zunächst eine Ausgabe, und die Namensvorschläge bei „Von / An“
finden auch hinter vielen gleichen Vornamen die richtige Person. Daten erfunden."""

import datetime as dt
import re
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank import spenden
from apps.bank.models import Bankkonto
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
GESTERN = timezone.localdate() - dt.timedelta(days=1)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def barkasse():
    return Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=D("100"),
                                    stand_von_hand_am=GESTERN)  # fmt: skip


def test_neue_buchung_ist_ausgabe(admin_client, barkasse):
    html = admin_client.get(reverse("bank:kasse_buchung", args=[barkasse.pk])).content.decode()
    assert re.search(r'value="aus"[^>]*checked', html)
    assert not re.search(r'value="ein"[^>]*checked', html)


@pytest.fixture
def viele_klaus():
    # mehr Klaus, als Vorschläge angezeigt werden – der gesuchte steht weit hinten im Alphabet
    for i in range(60):
        Adresse.objects.create(art="person", vorname="Klaus", nachname=f"Abel{i:02d}")
    return Adresse.objects.create(art="person", vorname="Klaus", nachname="Zimmermann")


def test_kurzer_nachname_grenzt_ein(viele_klaus):
    assert viele_klaus not in spenden.nach_namen("Klaus", grenze=40, anfang=True)
    for text in ("Klaus Z", "Klaus Zi", "Zi Klaus", "klaus zimm"):
        assert spenden.nach_namen(text, grenze=40, anfang=True) == [viele_klaus], text
    # ohne „anfang“ bleibt die Suche wie bisher (kurze Wörter zählen nicht)
    assert viele_klaus not in spenden.nach_namen("Klaus Z", grenze=10)


def test_vorschlaege_beim_tippen(admin_client, barkasse, viele_klaus):
    namen = reverse("bank:kasse_namen")
    antwort = admin_client.get(namen, {"name": "Klaus"}).content.decode()
    assert antwort.count("<option") == 40
    antwort = admin_client.get(namen, {"name": "Klaus Z"}).content.decode()
    assert antwort == '<option value="Klaus Zimmermann"></option>'
    assert admin_client.get(namen, {"name": "Kl"}).content == b""
