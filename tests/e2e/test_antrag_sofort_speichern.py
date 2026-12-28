"""Antrag bearbeiten speichert jede Eingabe sofort – auch neue Personen im Haushalt, ohne sie
doppelt anzulegen."""

import datetime as dt

from django.urls import reverse
from playwright.sync_api import expect

from apps.antraege.models import Antrag, AntragPerson


def test_antrag_bearbeiten_speichert_sofort(angemeldet, admin):
    a = Antrag.objects.create(vorname="Erika", nachname="Beispiel", email="e@example.org",
                              geburtsdatum=dt.date(1980, 2, 3))  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("antraege:bearbeiten", args=[a.pk]))
    expect(seite.locator(".autosave-hinweis")).to_have_text("Änderungen werden sofort gespeichert.")
    expect(seite.get_by_role("button", name="Speichern")).to_be_hidden()

    ort = seite.locator('[name="ort"]')
    ort.fill("Musterstadt")
    ort.blur()
    expect(seite.locator(".autosave-ok").first).to_have_text("✓ gespeichert")
    a.refresh_from_db()
    assert a.ort == "Musterstadt" and a.bearbeitet_von == admin.get_username()

    # eine weitere Person: entsteht einmal, auch wenn danach noch etwas geändert wird
    vorname = seite.locator('#antrag-personen [name="p-0-vorname"]')
    vorname.fill("Max")
    vorname.blur()
    expect(seite.locator('#antrag-personen [name="p-0-id"]')).not_to_have_value("")
    assert list(AntragPerson.objects.filter(antrag=a).values_list("vorname", flat=True)) == ["Max"]
    ort.fill("Probedorf")
    ort.blur()
    # das „✓ gespeichert“ vom ersten Mal kann noch dastehen – deshalb auf den gespeicherten Wert
    # selbst warten
    for _ in range(100):
        a.refresh_from_db()
        if a.ort == "Probedorf":
            break
        seite.wait_for_timeout(100)
    assert a.ort == "Probedorf"
    assert AntragPerson.objects.filter(antrag=a).count() == 1
