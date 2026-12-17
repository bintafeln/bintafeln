"""Wechselwünsche: „Neue Kundengruppe“ und „Wechsel ab“ stehen auf einer Linie, gleich hoch, und die
Kundengruppe ist breit genug zum Lesen. Namen erfunden."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.ausgabe.models import Ausgabestelle
from apps.kunden.models import Haushalt, Kundengruppe, Person, Wechselwunsch

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


@pytest.mark.parametrize("breite", [1024, 1500])
def test_gruppe_und_datum_auf_einer_linie(angemeldet, admin, breite):
    stelle = Ausgabestelle.objects.create(name="Ausgabe Beispielweg im Musterviertel")
    alt = Kundengruppe.objects.create(name="Mi 12:00", ausgabestelle=stelle, wochentage="Mi",
                                      uhrzeit=dt.time(12, 0), maximum=5)  # fmt: skip
    neu = Kundengruppe.objects.create(name="Mi 14:00", ausgabestelle=stelle, wochentage="Mi",
                                      uhrzeit=dt.time(14, 0), maximum=5)  # fmt: skip
    h = Haushalt.objects.create(kundennummer="07003", kundengruppe=alt, email="eva@example.org")
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Eva", nachname="Muster")
    w = Wechselwunsch.objects.create(kundennummer="07003", art="uhrzeit", wunsch="später",
                                     wunsch_gruppe=neu)  # fmt: skip
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": breite, "height": 900})
    seite.goto(reverse("kunden:wechselwuensche"))
    seite.wait_for_load_state("networkidle")
    masse = seite.evaluate(f"""() => {{
        const form = document.querySelector("#gruppe-{w.pk}").closest("form");
        const k = (el) => {{
            const r = el.getBoundingClientRect();
            return [r.top, r.height, r.width].map(Math.round);
        }};
        const datum = form.querySelector(".datum-feld .datum") || form.querySelector("[name=ab]");
        return {{gruppe: k(form.querySelector("select")), datum: k(datum),
                 labels: [...form.querySelectorAll(".filter-kompakt label")].map((l) => k(l)[0])}};
    }}""")
    assert abs(masse["gruppe"][0] - masse["datum"][0]) <= 1, masse
    assert abs(masse["gruppe"][1] - masse["datum"][1]) <= 1, masse
    assert abs(masse["labels"][0] - masse["labels"][1]) <= 1, masse
    assert masse["gruppe"][2] >= 300, masse
    karte = seite.locator(".wechsel-karte").first
    assert "5 freie Plätze" in karte.inner_text() and "0 von 5 belegt" in karte.inner_text()
