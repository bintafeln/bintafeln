"""Personen zuordnen im Browser (ADR 0201): der ganze Betrag steht oben, beim Tippen rechnet die
Seite mit und trägt den fehlenden Betrag in die letzte Zeile mit Person ein. Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten.models import Benutzer

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_rechner_traegt_den_rest_ein(angemeldet, admin):
    from apps.personal.models import Arbeitsvertrag

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    leute = []
    for name, vor, nach in (("ute", "Ute", "Beispiel"), ("jan", "Jan", "Probe")):
        p = Benutzer.objects.create_user(name, first_name=vor, last_name=nach)
        Arbeitsvertrag.objects.create(benutzer=p, beginn=dt.date(2025, 1, 1), wochenstunden=20,
                                      urlaubstage=24)  # fmt: skip
        leute.append(p)
    ute, jan = leute
    u = Umsatz.objects.create(schluessel="k1", datum=dt.date(2026, 3, 15), betrag=Decimal("-700"),
                              name="Kasse Erfunden", kategorie=Kategorie.objects.get(
                                  name="Krankenversicherung"))  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:personen_zuordnen", args=[u.pk]))
    betrag = [seite.get_by_label(f"Betrag {i}") for i in (1, 2, 3)]
    person = [seite.get_by_label(f"Person {i}") for i in (1, 2, 3)]
    anzeige = seite.locator(".aufteilen-rechner")
    expect(betrag[0]).to_have_value("700,00")
    expect(anzeige).to_contain_text("stimmt.")
    # aufteilen: oben 400, die zweite Person bekommt den Rest
    person[0].select_option(str(ute.pk))
    betrag[0].fill("400")
    expect(anzeige).to_contain_text("es fehlen noch 300,00 €")
    person[1].select_option(str(jan.pk))
    expect(betrag[1]).to_have_value("300,00")
    expect(anzeige).to_contain_text("Zugeordnet 700,00 € von 700,00 € – stimmt.")
    # oben ändern: der Rest rechnet mit
    betrag[0].fill("450")
    expect(betrag[1]).to_have_value("250,00")
    # selbst getippt: nichts wird mehr eingetragen, die Anzeige sagt, was fehlt
    betrag[1].fill("200")
    expect(anzeige).to_contain_text("es fehlen noch 50,00 €")
    betrag[1].fill("300")
    expect(anzeige).to_contain_text("50,00 € zu viel")
    betrag[1].fill("250")
    expect(person[2]).to_have_value("")
    seite.get_by_role("button", name="Speichern").click()
    expect(seite.locator(".meldungen")).to_contain_text("Zuordnung gespeichert.")
    assert sorted(abs(p.betrag) for p in u.personalposten.all()) == [Decimal("250"),
                                                                     Decimal("450")]  # fmt: skip
