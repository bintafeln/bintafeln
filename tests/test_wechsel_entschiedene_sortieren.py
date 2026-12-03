"""Wechselwünsche: „Zuletzt entschieden“ zeigt die neuesten Entscheidungen oben, jede Spalte lässt
sich im Browser sortieren. Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.kunden.models import Ausgabestelle, Haushalt, Kundengruppe, Wechselwunsch
from apps.kunden.views_wechsel import _mail_wert

pytestmark = pytest.mark.django_db


def test_neueste_entscheidung_oben(admin_client):
    stelle = Ausgabestelle.objects.create(name="Zentrale")
    g = Kundengruppe.objects.create(name="Mi 12:00", ausgabestelle=stelle, wochentage="Mi")
    jetzt = timezone.now()
    # eingetragen in anderer Reihenfolge als entschieden
    for nr, eingetragen, entschieden in [("101", 1, 5), ("102", 2, 1), ("103", 3, 9)]:
        Haushalt.objects.create(kundennummer=nr, kundengruppe=g)
        Wechselwunsch.objects.create(
            kundennummer=nr, art="uhrzeit", wunsch=f"Wunsch {nr}", status="genehmigt",
            erstellt_am=jetzt - dt.timedelta(days=10 - eingetragen),
            entschieden_am=jetzt - dt.timedelta(days=10 - entschieden),
            mail_stand=f"gesendet am 0{entschieden}.11.2026 10:00",
        )  # fmt: skip
    seite = admin_client.get(reverse("kunden:wechselwuensche")).content.decode()
    tabelle = seite[seite.index('id="wechsel-entschieden"') :]
    assert tabelle.index("Wunsch 103") < tabelle.index("Wunsch 101") < tabelle.index("Wunsch 102")
    assert "data-sortierbar" in seite and seite.count('class="sortieren') >= 4
    assert 'data-wert="2026-11-09 10:00"' in tabelle


@pytest.mark.parametrize(("stand", "wert"), [
    ("gesendet am 01.12.2026 13:18", "2026-12-01 13:18"),
    ("bestätigt am 27.11.2026", "2026-11-27"),
    ("keine E-Mail-Adresse", ""),
    ("", ""),
])  # fmt: skip
def test_mail_spalte_sortiert_nach_datum(stand, wert):
    assert _mail_wert(stand) == wert
