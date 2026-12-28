"""Zählung „Ausweise: Ablauf je Monat“ im Browser: Monate sortieren sich nach der Zeit."""

import datetime as dt

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.kunden.models import Haushalt, Person


def test_monate_sortieren_nach_der_zeit(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["listen"]
    t.save()
    jahr = timezone.localdate().year + 1
    enden = [dt.date(jahr, 11, 30), dt.date(jahr, 12, 31), dt.date(jahr + 1, 1, 31)]
    for i, ende in enumerate(enden):
        h = Haushalt.objects.create(kundennummer=str(i + 1), ausweis_gueltig_bis=ende)
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster")
    seite = angemeldet(admin)
    seite.goto(reverse("listen:liste", args=["zahl_ausweis"]))
    monate = seite.locator("table.tabelle tbody td:first-child")
    folge = [f"Nov {jahr}", f"Dez {jahr}", f"Jan {jahr + 1}"]
    expect(monate).to_have_text(folge)
    kopf = seite.locator("table.tabelle thead button.sortieren").first
    kopf.click()
    expect(monate).to_have_text(folge)
    kopf.click()
    expect(monate).to_have_text(folge[::-1])
