"""Statistik: Abschnitte stehen ohne Löcher untereinander (ADR 0225, Nachtrag)."""

import pytest
from django.utils import timezone

from apps.kunden.models import Abholung, Haushalt

pytestmark = pytest.mark.e2e

LUECKEN = """() => {
  const karten = [...document.querySelectorAll('.statistik-raster > *')]
    .map(k => k.getBoundingClientRect()).filter(r => r.height > 0);
  const oben = Math.min(...karten.map(r => r.top));
  // je Karte: Abstand zur nächsten Karte darüber in derselben Spalte (oder zum Anfang des Rasters)
  return karten.map(r => {
    const darueber = karten.filter(a => Math.abs(a.left - r.left) < 2 && a.bottom <= r.top + 1);
    const kante = darueber.length ? Math.max(...darueber.map(a => a.bottom)) : oben;
    return Math.round(r.top - kante);
  });
}"""


def test_abschnitte_ohne_loecher(angemeldet, admin):
    for i in range(3):
        h = Haushalt.objects.create(kundennummer=f"71{i:02d}")
        Abholung.objects.create(haushalt=h, datum=timezone.localdate())
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 1400, "height": 900})
    seite.goto("/statistik/")
    seite.wait_for_selector(".statistik-raster.raster-dicht")
    spalten = seite.evaluate(
        "new Set([...document.querySelectorAll('.statistik-raster > *')]"
        ".map(k => Math.round(k.getBoundingClientRect().left))).size"
    )
    assert spalten >= 2  # sonst prüft der Test nichts
    luecken = seite.evaluate(LUECKEN)
    assert len(luecken) > 3 and max(luecken) <= 24, luecken
    # eine Karte wird höher („Zahlen als Tabelle“): die darunter rückt nach, nichts überlappt
    seite.locator(".statistik-raster details summary").first.click()
    seite.wait_for_timeout(300)
    luecken = seite.evaluate(LUECKEN)
    assert min(luecken) >= 0 and max(luecken) <= 24, luecken
