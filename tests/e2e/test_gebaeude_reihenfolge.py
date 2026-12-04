"""Reihenfolge der Geräte unter „Home Assistant und Geräte“ mit ↑/↓ statt Zahlenfeld."""

from django.urls import reverse
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import Geraet


def test_geraete_mit_pfeilen_ordnen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    for nr, name in enumerate(["Erstes", "Zweites", "Drittes"]):
        Geraet.objects.create(kennung=f"switch.muster_{nr}", name=name,
                              art=Geraet.Art.LICHT, raum="Flur", reihenfolge=nr)  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("gebaeude:einrichten"))
    tabelle = seite.locator("#gebaeude-geraete")
    expect(tabelle.locator('input[name$="reihenfolge"]').first).to_be_hidden()
    with seite.expect_response(lambda r: r.request.method == "POST"):
        tabelle.locator("tbody tr").first.locator(".reihenfolge-runter").click()
    expect(tabelle.locator("tbody tr").first).to_contain_text("switch.muster_1")
    reihe = list(Geraet.objects.order_by("reihenfolge").values_list("name", flat=True))
    assert reihe == ["Zweites", "Erstes", "Drittes"]
    seite.reload()
    expect(tabelle.locator("tbody tr").first).to_contain_text("switch.muster_1")
