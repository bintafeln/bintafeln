"""Abrufen direkt auf den Kontoumsätzen (ADR 0259) im Browser: Solange der Abruf läuft, fragt die
Seite nur nach dem Stand – sie schickt nie wieder „Abrufen“ (htmx schickt bei einem Element mit
hx-post und hx-get beide Anfragen; der Abruf begann so alle zwei Sekunden neu). Alles erfunden."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.bank import dienst
from apps.bank.models import Abruf, Bankzugang
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_waehrend_des_abrufs_nur_nachfragen(angemeldet, admin, monkeypatch, settings):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    settings.BANK_SCHLUESSEL = "ein-langer-schluessel-nur-im-test"
    monkeypatch.setattr(
        dienst,
        "_anfrage",
        lambda pfad, daten: {
            "stand": "laeuft",
            "schritt": "",
            "fehler": "",
            "art": "abrufen",
            "ergebnis": {},
        },
    )
    zugang = Bankzugang.objects.create(benutzer=admin, name="Musterbank",
                                       anmeldename="muster", blz="12345678")  # fmt: skip
    Abruf.objects.create(
        zugang=zugang, zugang_name=zugang.name, wer="Test", ab=dt.date(2026, 11, 1)
    )
    seite = angemeldet(admin)
    anfragen = []
    seite.on("request", lambda r: anfragen.append((r.method, r.url)))
    seite.goto(reverse("bank:umsaetze"))
    stand = reverse("bank:schnell_stand", args=[zugang.pk])
    abrufen = reverse("bank:schnell_abrufen", args=[zugang.pk])
    seite.wait_for_timeout(5000)
    nachgefragt = [u for m, u in anfragen if m == "GET" and stand in u]
    gestartet = [u for m, u in anfragen if m == "POST" and abrufen in u]
    assert len(nachgefragt) >= 2 and gestartet == []
    assert seite.locator(".bank-balken--klein").count() == 1
