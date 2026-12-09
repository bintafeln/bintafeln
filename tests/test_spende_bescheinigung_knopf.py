"""Knopf „Bescheinigung verschicken“ in der Spendenliste und beim Spender im Adressbuch; in den
Kontoumsätzen steht bei einer bescheinigten Spende „als Spende übernommen und bescheinigt“."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank.models import Bankkonto, Umsatz
from apps.core.models import TafelEinstellungen
from apps.spenden.models import Spende, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)
KNOPF = "Bescheinigung erstellen"


@pytest.fixture
def spende():
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                               strasse="Musterweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    return Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("50"))


def _bestaetigen(s):
    s.bestaetigung = Zuwendungsbestaetigung.objects.create(
        nummer=7, art="geld", adresse=s.adresse, ausgestellt_am=TAG, betrag=s.betrag
    )
    s.save()


def test_knopf_in_liste_und_beim_spender(admin_client, spende):
    ziel = reverse("spenden:versenden", args=[spende.pk])
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert KNOPF in liste and f'href="{ziel}"' in liste
    seite = admin_client.get(reverse("adressen:adresse", args=[spende.adresse_id])).content.decode()
    assert KNOPF in seite and f'href="{ziel}"' in seite
    # schon bescheinigt: kein Knopf mehr, sondern die Nummer
    _bestaetigen(spende)
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert KNOPF not in liste
    seite = admin_client.get(reverse("adressen:adresse", args=[spende.adresse_id])).content.decode()
    assert KNOPF not in seite and "Nr. 7" in seite


def test_anderswo_verschickt_ohne_knopf(admin_client, spende):
    spende.verschickt_von_hand = True
    spende.save()
    seite = admin_client.get(reverse("adressen:adresse", args=[spende.adresse_id])).content.decode()
    assert KNOPF not in seite and "schon verschickt" in seite


def test_kontoumsatz_zeigt_bescheinigt(admin_client, spende, settings):
    settings.BANK_SCHLUESSEL = "ein-langer-schluessel-nur-im-test"
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    konto = Bankkonto.objects.create(bezeichnung="Musterkonto")
    Umsatz.objects.create(schluessel="u1", konto=konto, datum=TAG, betrag=D("50"),
                          name="Erika Beispiel", stand="spende", spende=spende)  # fmt: skip
    seite = reverse("bank:umsaetze")
    html = admin_client.get(seite, {"stand": "alle"}).content.decode()
    assert "als Spende übernommen" in html and "und bescheinigt" not in html
    _bestaetigen(spende)
    html = admin_client.get(seite, {"stand": "alle"}).content.decode()
    assert "als Spende übernommen und bescheinigt" in html


def test_ohne_anschrift_kein_knopf(admin_client, spende):
    a = spende.adresse
    a.strasse = ""
    a.save()
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert KNOPF not in liste and "Anschrift fehlt" in liste
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "Zuwendungsbestätigung erstellen<" not in seite and "vollständige Anschrift" in seite

    # Filter: offen mit fehlender Anschrift / bereit
    def namen(wahl):
        werte = {"jahr": TAG.year, "bescheinigung": wahl}
        return admin_client.get(reverse("spenden:liste"), werte).content.decode()

    assert "Beispiel" in namen("anschrift") and "Beispiel" not in namen("bereit")
    # Anschrift nachgereicht: jetzt bereit
    a.strasse = "Musterweg 1"
    a.save()
    assert "Beispiel" in namen("bereit") and "Beispiel" not in namen("anschrift")
    a.plz = ""
    a.land = "Österreich"
    assert a.anschrift_vollstaendig
