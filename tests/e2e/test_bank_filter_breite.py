"""Kontoumsätze: Die Filter stehen am PC in einer Zeile, jedes Feld nur so breit wie sein Inhalt –
kein Suchfeld über die ganze Seite, keine überbreiten Auswahlfelder."""

import datetime as dt
import os
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_filter_in_einer_zeile(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    heute = dt.date.today()
    namen = ("Barkasse der Ausgabestelle Musterstadt-Mitte", "Handkasse Fahrt")
    for i, name in enumerate(namen):
        konto = Bankkonto.objects.create(
            bezeichnung=name, stand_von_hand=Decimal("100"),
            stand_von_hand_am=heute - dt.timedelta(days=30),
        )  # fmt: skip
        Umsatz.objects.create(
            konto=konto, schluessel=f"f{i}", datum=heute, betrag=Decimal("12"),
            name="Greta Garten", zweck="Kuchenverkauf", von_hand=True,
        )  # fmt: skip
    ober = Kategorie.objects.create(name="Versicherungen und Beiträge der Tafel")
    Kategorie.objects.create(name="Haftpflichtversicherung der Fahrzeuge", ober=ober)
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 1600, "height": 900})
    seite.goto(reverse("bank:umsaetze"))
    if os.environ.get("BINTAFELN_BILD"):
        seite.locator("form.filter-eng").screenshot(path=os.environ["BINTAFELN_BILD"])
    # alle Maße auf einmal, nachdem die Seite fertig geladen ist (sonst verschiebt sich die Zeile
    # zwischen zwei Messungen)
    seite.wait_for_load_state("networkidle")
    unten = seite.evaluate("""() => {
        const form = document.querySelector("form.filter-eng");
        const u = (el) => Math.round(el.getBoundingClientRect().bottom);
        return {felder: [...form.querySelectorAll(".filter-feld")].map(u),
                knoepfe: [form.querySelector("button.knopf"),
                          form.querySelector(".filter-zuruecksetzen")].map(u)};
    }""")
    assert len(unten["felder"]) >= 8
    # alle Felder und die Knöpfe enden auf derselben Höhe: eine Zeile
    alle = unten["felder"] + unten["knoepfe"]
    assert max(alle) - min(alle) <= 2, unten
    # das Suchfeld und die Auswahlfelder bleiben schmal, auch mit langen Namen in der Auswahl
    assert seite.locator("form.filter-eng .filter-suche").bounding_box()["width"] <= 200
    for feld in ("#konto", "#kategorie"):
        assert seite.locator(feld).bounding_box()["width"] <= 200, feld
