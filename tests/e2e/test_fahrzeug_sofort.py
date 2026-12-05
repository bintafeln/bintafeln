"""Fahrzeug und Fahrt ohne Speichern-Knopf (ADR 0145): Angaben und Kilometerstand speichern sofort,
ein Papier wird gleich nach der Dateiauswahl hinterlegt. Alle Daten sind erfunden."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.touren.models import Fahrzeug, FahrzeugDokument

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def test_fahrzeug_speichert_sofort(angemeldet, admin, tmp_path):
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    wagen = Fahrzeug.objects.create(name="Kühlwagen", kennzeichen="MU-ST 1", kilometerstand=1000)
    seite = angemeldet(admin)
    seite.goto(reverse("touren:fahrzeug", args=[wagen.pk]))
    expect(seite.get_by_role("button", name="Speichern")).to_be_hidden()
    expect(seite.get_by_text("Änderungen werden sofort gespeichert.")).to_be_visible()
    # Kilometerstand erst beim Verlassen des Feldes
    seite.get_by_label("Kilometerstand").fill("1250")
    seite.wait_for_timeout(1600)
    wagen.refresh_from_db()
    assert wagen.kilometerstand == 1000
    seite.get_by_label("Kilometerstand").press("Tab")
    expect(seite.locator(".autosave-ok").first).to_be_visible()
    seite.get_by_label("Kennzeichen").fill("MU-ST 9")
    expect(seite.locator(".autosave-ok").first).to_be_visible()
    seite.wait_for_timeout(1800)
    wagen.refresh_from_db()
    assert (wagen.kilometerstand, wagen.kennzeichen) == (1250, "MU-ST 9")
    # Papier: Art wählen, Datei wählen – schon hinterlegt
    datei = tmp_path / "schein.pdf"
    datei.write_bytes(PDF)
    expect(seite.get_by_role("button", name="Hinterlegen")).to_have_count(0)
    seite.locator("#papiere select").select_option(index=1)
    with seite.expect_navigation():
        seite.locator('#papiere input[type="file"]').set_input_files(str(datei))
    expect(seite.locator("#papiere table")).to_be_visible()
    assert FahrzeugDokument.objects.filter(fahrzeug=wagen).count() == 1
