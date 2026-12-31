"""Wechselwünsche: „Neue Kundengruppe“ und „Wechsel ab“ stehen auf einer Linie, gleich hoch, und die
Kundengruppe ist breit genug zum Lesen. Namen erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from playwright.sync_api import expect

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


def test_datum_springt_auf_das_ende_der_schliesszeit(angemeldet, admin, live_server):
    """Wechselwünsche: Wählt man eine Kundengruppe, deren Ausgabestelle gerade geschlossen hat,
    steht „Wechsel ab“ auf dem letzten Tag der Schließzeit, mit Hinweis; bei einer anderen Gruppe
    wieder auf heute, und ein selbst gewähltes Datum bleibt (static/js/wechsel_schliesszeit.js)."""
    from django.utils import timezone

    from apps.ausgabe.models import Schliesszeit

    heute = timezone.localdate()
    bis = heute + dt.timedelta(days=6)
    offen = Ausgabestelle.objects.create(name="Musterweg")
    zu = Ausgabestelle.objects.create(name="Beispielplatz")
    Schliesszeit.objects.create(ausgabestelle=zu, von=heute - dt.timedelta(days=1), bis=bis)
    alt = Kundengruppe.objects.create(name="Mi 12:00", ausgabestelle=offen, wochentage="Mi",
                                      uhrzeit=dt.time(12, 0), maximum=5)  # fmt: skip
    frei = Kundengruppe.objects.create(name="Mi 14:00", ausgabestelle=offen, wochentage="Mi",
                                       uhrzeit=dt.time(14, 0), maximum=5)  # fmt: skip
    dort = Kundengruppe.objects.create(name="Do 10:00", ausgabestelle=zu, wochentage="Do",
                                       uhrzeit=dt.time(10, 0), maximum=5)  # fmt: skip
    h = Haushalt.objects.create(kundennummer="07004", kundengruppe=alt, email="eva@example.org")
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Eva", nachname="Muster")
    w = Wechselwunsch.objects.create(kundennummer="07004", art="uhrzeit", wunsch="später",
                                     wunsch_gruppe=frei)  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("kunden:wechselwuensche"))
    form = seite.locator(f"#gruppe-{w.pk}").locator("xpath=ancestor::form")
    datum = form.locator('[name="ab"]')
    hinweis = form.locator("[data-schliesszeit-hinweis]")
    assert datum.input_value() == f"{heute:%Y-%m-%d}"
    expect(hinweis).to_be_hidden()
    seite.locator(f"#gruppe-{w.pk}").select_option(str(dort.pk))
    expect(datum).to_have_value(f"{bis:%Y-%m-%d}")
    expect(seite.locator(f"#ab-{w.pk}")).to_have_value(f"{bis:%d.%m.%Y}")
    expect(hinweis).to_contain_text(f"Beispielplatz“ hat bis zum {bis:%d.%m.%Y} geschlossen")
    seite.locator(f"#gruppe-{w.pk}").select_option(str(frei.pk))
    expect(datum).to_have_value(f"{heute:%Y-%m-%d}")
    expect(hinweis).to_be_hidden()
    # selbst gewähltes Datum bleibt, der Hinweis sagt es
    eigen = heute + dt.timedelta(days=2)
    sichtbar = seite.locator(f"#ab-{w.pk}")
    sichtbar.fill(f"{eigen:%d.%m.%Y}")
    sichtbar.blur()
    seite.locator(f"#gruppe-{w.pk}").select_option(str(dort.pk))
    expect(datum).to_have_value(f"{eigen:%Y-%m-%d}")
    expect(hinweis).to_contain_text("würde schon vorher gelten")
