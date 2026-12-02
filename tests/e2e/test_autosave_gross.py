"""Sofort speichern auf einer Seite mit sehr vielen Feldern (hier: die Geräteliste des Moduls
Gebäude). Der Browser lässt im Hintergrund abgeschickte Anfragen („keepalive“) nur bis 64 KB zu;
ein größeres Formular scheiterte daran mit „Nicht gespeichert – keine Verbindung“."""

from django.urls import reverse
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import Geraet


def test_grosse_geraeteliste_speichert_sofort(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    Geraet.objects.bulk_create(
        Geraet(kennung=f"sensor.muster_raum_{nr:03d}_thermostat_batterie",
               name=f"Musterraum {nr:03d} Thermostat Batterie", art=Geraet.Art.BATTERIE,
               raum="Erdgeschoss links", reihenfolge=nr)
        for nr in range(160)
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("gebaeude:einrichten"))
    zeile = seite.locator("#gebaeude-geraete tbody tr").nth(120)
    haken = zeile.locator('input[type="checkbox"]').first  # „Auf der Seite zeigen“
    expect(haken).not_to_be_checked()
    haken.check()
    expect(zeile.locator(".autosave-ok")).to_have_text("✓ gespeichert")
    assert Geraet.objects.get(reihenfolge=120).anzeigen is True
    assert Geraet.objects.filter(anzeigen=True).count() == 1
