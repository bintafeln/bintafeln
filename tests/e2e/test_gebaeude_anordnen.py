"""Gebäude → Batterien → „Anordnen“ (ADR 0220) im Browser: Kachel in eine andere Gruppe ziehen,
mit Pfeilen und „In Gruppe …“ verschieben, Breite und Titel ändern – alles bleibt nach dem
Neuladen."""

import re

import pytest
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import Abschnitt, GebaeudeEinstellungen, Geraet

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def _gruppe(seite, titel):
    return seite.locator(".abschnitt-bearbeiten").filter(
        has=seite.locator(f'.abschnitt-titel[value="{titel}"]')
    )


def _namen(gruppe):
    return gruppe.locator(".anordnen-name").all_inner_texts()


def test_batterien_anordnen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    for nr, (name, raum) in enumerate([("Anna", "Büro"), ("Berta", "Büro"), ("Carla", "Lager")]):
        Geraet.objects.create(kennung=f"sensor.muster_{nr}_batterie", name=name, raum=raum,
                              zustand="50", art=Geraet.Art.BATTERIE, anzeigen=True)  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("gebaeude:batterien"))
    seite.get_by_role("link", name="Anordnen").click()
    buero, lager = _gruppe(seite, "Büro"), _gruppe(seite, "Lager")
    # erst weiter, wenn das Skript der Seite läuft: es füllt zuletzt „In Gruppe …“ – vorher
    # hätte Ziehen keine Wirkung (auf einem langsamen Rechner wie in der CI)
    expect(buero.locator(".anordnen-gruppe").first.locator("option")).to_have_count(2)
    expect(buero.locator(".anordnen-name")).to_have_text(["Anna", "Berta"])
    expect(lager.locator(".anordnen-name")).to_have_text(["Carla"])
    bereich = seite.locator("#anordnen")

    def gespeichert(aktion):
        with seite.expect_response(lambda r: "anordnen/speichern" in r.url and r.status == 204):
            aktion()

    # Anna mit der Maus in die Gruppe Lager vor Carla ziehen
    anna = buero.locator(".anordnen-kachel", has_text="Anna").locator(".anordnen-name")
    carla = lager.locator(".anordnen-kachel", has_text="Carla").locator(".anordnen-name")
    a, c = anna.bounding_box(), carla.bounding_box()

    def ziehen():
        seite.mouse.move(a["x"] + 5, a["y"] + 5)
        seite.mouse.down()
        seite.mouse.move(c["x"] + 10, c["y"] + 5, steps=10)
        seite.mouse.move(c["x"] + 2, c["y"] + 5, steps=3)
        seite.mouse.up()

    gespeichert(ziehen)
    assert _namen(lager) == ["Anna", "Carla"] and _namen(buero) == ["Berta"]
    # Carla mit dem Pfeil nach vorn, Berta über „In Gruppe …“ ins Lager
    gespeichert(lambda: seite.get_by_role("button", name="Carla nach vorn").click())
    gespeichert(lambda: buero.locator(".anordnen-gruppe").select_option(label="Lager"))
    assert _namen(lager) == ["Carla", "Anna", "Berta"] and _namen(buero) == []
    # Breite und Titel
    gespeichert(lambda: lager.locator(".abschnitt-breite").select_option("halb"))
    expect(lager).to_have_class(re.compile("breite--halb"))
    titel = buero.locator(".abschnitt-titel")
    titel.fill("Leer")
    gespeichert(lambda: titel.press("Enter"))
    expect(bereich).to_have_attribute("data-gespeichert", re.compile(r"\d+"))
    # neue Überschrift, nach oben schieben
    seite.get_by_role("button", name="+ Überschrift").click()
    kopf = seite.locator(".abschnitt-bearbeiten.abschnitt-ueberschrift")
    expect(kopf).to_have_count(1)
    for _ in range(2):
        gespeichert(lambda: kopf.get_by_role("button", name="„Neue Überschrift“ nach oben").click())
    assert [a.titel for a in Abschnitt.objects.all()] == ["Neue Überschrift", "Leer", "Lager"]
    # freier Platz: nur Breite, kein Titel, keine Kacheln
    seite.get_by_role("button", name="+ Freier Platz").click()
    frei = seite.locator(".abschnitt-frei-bearbeiten")
    expect(frei).to_have_count(1)
    expect(frei.locator(".abschnitt-titel, .anordnen-liste")).to_have_count(0)
    gespeichert(lambda: frei.locator(".abschnitt-breite").select_option("schmal"))
    expect(frei).to_have_class(re.compile("breite--schmal"))
    gespeichert(lambda: frei.get_by_role("button", name="„Freier Platz“ nach oben").click())
    assert [a.art for a in Abschnitt.objects.all()][-2:] == ["frei", "gruppe"]
    seite.reload()
    assert _namen(_gruppe(seite, "Lager")) == ["Carla", "Anna", "Berta"]
    seite.get_by_role("link", name="← Batterien").click()
    expect(seite.locator(".abschnitt-gruppe.breite--halb h3")).to_have_text("Lager")
    expect(seite.locator(".abschnitt-frei.breite--schmal")).to_have_count(1)
