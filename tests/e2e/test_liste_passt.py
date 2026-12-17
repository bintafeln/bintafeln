"""Listen: Alle gewählten Spalten sind zu sehen – am Tablet rutscht nichts rechts aus dem Bild
(lange Einträge wie E-Mail-Adressen brechen um). Namen erfunden."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.kunden.models import Haushalt, Person

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_anschriftenliste_zeigt_alle_spalten_am_tablet(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["listen"]
    t.save()
    for i in range(3):
        h = Haushalt.objects.create(
            kundennummer=f"0700{i}", strasse="Lange Musterstraße 123", plz="12345",
            ort="Musterstadt", telefon="01234 555000",
            email=f"eine.recht.lange.adresse{i}@beispiel-verein.example.org",
        )  # fmt: skip
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Eva", nachname="Muster")
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 1000, "height": 750})
    seite.goto(reverse("listen:liste", args=["anschriften"]))
    seite.wait_for_load_state("networkidle")
    # breitere Schrift als üblich: Die Liste muss auch mit einer anderen Schrift des Geräts passen
    seite.add_style_tag(
        content="* { font-family: 'DejaVu Sans', Verdana, sans-serif !important; "
        "letter-spacing: .03em; }"
    )
    masse = seite.evaluate("""() => {
        const rahmen = document.querySelector(".tabelle-rahmen");
        const kopf = [...rahmen.querySelectorAll("thead th")];
        return {breite: rahmen.clientWidth, inhalt: rahmen.scrollWidth,
                titel: kopf.map((th) => th.textContent.trim()),
                rechts: Math.round(kopf[kopf.length - 1].getBoundingClientRect().right),
                fenster: window.innerWidth};
    }""")
    assert masse["titel"][-2:] == ["Telefon", "E-Mail"], masse
    assert masse["inhalt"] <= masse["breite"] + 4, masse  # Rahmenlinien
    assert masse["rechts"] <= masse["fenster"], masse
