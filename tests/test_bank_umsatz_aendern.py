"""Kontoumsätze: Abbuchungen stehen rot in der Liste, und jeder abgerufene Umsatz – auch eine
Ausgabe – hat eine Ändern-Seite, auf der sich die Kategorie wählen lässt."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import spenden as bankspenden
from apps.bank.models import Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def umsatz(nr, betrag, zweck, name="Hausverwaltung Muster", **mehr):
    stand = "offen" if D(betrag) > 0 else "uebergangen"
    return Umsatz.objects.create(schluessel=f"u{nr}", datum=TAG, betrag=D(betrag), name=name,
                                 zweck=zweck, konto_name="Girokonto",
                                 **{"stand": stand, **mehr})  # fmt: skip


def _zeile(html, zweck):
    start = html.index(zweck)
    return html[html.rindex("<tr", 0, start) : html.index("</tr>", start)]


def test_abbuchungen_stehen_rot(admin_client):
    umsatz(1, "-89.90", "Miete Lager")
    umsatz(2, "40.00", "Erstattung Porto")
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    assert 'class="zahl ohne-umbruch betrag-minus">-89,90 €' in _zeile(html, "Miete Lager")
    assert "betrag-minus" not in _zeile(html, "Erstattung Porto")


def test_jede_zeile_hat_aendern(admin_client):
    aus = umsatz(1, "-89.90", "Miete Lager")
    ein = umsatz(2, "40.00", "Erstattung Porto")
    kein = umsatz(3, "12.00", "Pfand zurueck", stand="uebergangen")
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    for u in (aus, ein, kein):
        assert reverse("bank:umsatz_aendern", args=[u.pk]) in _zeile(html, u.zweck)


def test_ausgabe_kategorie_ueber_die_aendern_seite(admin_client):
    miete = Kategorie.objects.get_or_create(name="Miete")[0]
    aus = umsatz(1, "-89.90", "Miete Lager")
    gleiche = umsatz(2, "-89.90", "Miete Lager Dezember")
    wo = LISTE + "?stand=alle&seite=1"
    seite = reverse("bank:umsatz_aendern", args=[aus.pk])
    html = admin_client.get(seite, {"zurueck": wo}).content.decode()
    assert "Kategorie speichern" in html and ">Miete</option>" in html
    assert "(Abbuchung)" in html and 'class="betrag-minus"' in html
    assert "Doch eine Spende" not in html  # Ausgänge sind nie Spenden
    antwort = admin_client.post(reverse("bank:kategorie_setzen", args=[aus.pk]),
                                {"kategorie": miete.pk, "zurueck": wo})  # fmt: skip
    assert antwort["Location"] == wo
    aus.refresh_from_db()
    gleiche.refresh_from_db()
    assert aus.kategorie == miete and gleiche.kategorie == miete  # gilt für denselben Empfänger
    # die gewählte Kategorie steht beim nächsten Öffnen da, und sie lässt sich wieder ändern
    html = admin_client.get(seite).content.decode()
    assert f'<option value="{miete.pk}" selected>Miete</option>' in html
    admin_client.post(reverse("bank:kategorie_setzen", args=[aus.pk]), {"kategorie": ""})
    aus.refresh_from_db()
    assert aus.kategorie is None and aus.stand == "uebergangen"


def test_eingang_keine_spende_bekommt_kategorie(admin_client):
    kat = Kategorie.objects.get_or_create(name="Erstattungen")[0]
    ein = umsatz(1, "12.00", "Pfand zurueck", name="Max Muster", stand="uebergangen")
    html = admin_client.get(reverse("bank:umsatz_aendern", args=[ein.pk])).content.decode()
    assert "Kategorie speichern" in html and "Doch eine Spende" in html
    admin_client.post(reverse("bank:kategorie_setzen", args=[ein.pk]), {"kategorie": kat.pk})
    ein.refresh_from_db()
    assert ein.kategorie == kat and ein.stand == "uebergangen"


def test_uebernommene_spende_ohne_kategorie_wahl(admin_client):
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    ein = umsatz(1, "40.00", "Spende", name="Erika Beispiel")
    bankspenden.uebernehmen(ein, erika, "Karla Kasse")
    html = admin_client.get(reverse("bank:umsatz_aendern", args=[ein.pk])).content.decode()
    assert "Kategorie speichern" not in html
    assert "als Spende übernommen" in html and reverse("bank:loesen", args=[ein.pk]) in html
