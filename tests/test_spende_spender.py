"""Auf der Seite einer Spende: die Angaben des Spenders für die Zuwendungsbestätigung ändern und –
bei Spenden aus einem Kontoumsatz – die Anschrift aus dem Verwendungszweck eintragen (ADR 0211)."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)
ZWECK = "SPENDE BITTE QUITTUNG AN MUSTERWEG 7 12345 MUSTERSTADT"


def _module(*namen):
    t = TafelEinstellungen.laden()
    t.module = list(namen)
    t.save()


@pytest.fixture
def spende():
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    return Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("500"))


def _daten(**mehr):
    return {"anrede": "Frau", "vorname": "Erika", "nachname": "Beispiel", "strasse": "Musterweg 7",
            "plz": "12345", "ort": "Musterstadt", "email": "erika@example.org"} | mehr  # fmt: skip


def test_spender_auf_der_seite_der_spende_aendern(admin_client, spende):
    seite = reverse("spenden:bearbeiten", args=[spende.pk])
    html = admin_client.get(seite).content.decode()
    assert "Erika Beispiel" in html and "spende-spender" in html and 'name="strasse"' in html
    assert 'name="email"' in html and 'name="anrede"' in html
    assert 'name="organisation"' not in html
    antwort = admin_client.post(reverse("spenden:spender_adresse", args=[spende.pk]), _daten())
    assert antwort.url == seite + "#spender"
    a = Adresse.objects.get()
    assert (a.anrede, a.strasse, a.plz, a.ort, a.email) == (
        "Frau", "Musterweg 7", "12345", "Musterstadt", "erika@example.org")  # fmt: skip
    assert a.geaendert_von
    # ohne Namen oder mit kaputter E-Mail wird nichts gespeichert, der Fehler steht am Formular
    antwort = admin_client.post(reverse("spenden:spender_adresse", args=[spende.pk]),
                                _daten(nachname="", email="keine adresse"))  # fmt: skip
    assert antwort.status_code == 200 and "Bitte einen Namen eintragen" in antwort.content.decode()
    a.refresh_from_db()
    assert a.nachname == "Beispiel"


def test_organisation_hat_ihren_namen_statt_anrede(admin_client):
    a = Adresse.objects.create(art="organisation", organisation="Musterladen GmbH")
    s = Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("50"))
    html = admin_client.get(reverse("spenden:bearbeiten", args=[s.pk])).content.decode()
    assert 'name="organisation"' in html and 'name="anrede"' not in html
    admin_client.post(reverse("spenden:spender_adresse", args=[s.pk]),
                      {"organisation": "Musterladen GmbH", "ort": "Musterstadt"})  # fmt: skip
    a.refresh_from_db()
    assert a.ort == "Musterstadt"


def test_neue_spende_hat_noch_keinen_abschnitt(admin_client):
    assert 'id="spender"' not in admin_client.get(reverse("spenden:neu")).content.decode()


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, recht_nehmen, spende):
    recht_geben(rollen.BUERO, "spenden.erfassen")
    recht_nehmen(rollen.BUERO, "adressen.bearbeiten", "adressen.sehen")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    seite = reverse("spenden:bearbeiten", args=[spende.pk])
    assert 'id="spender"' not in client.get(seite).content.decode()  # Adressbuch nicht sichtbar
    senden = reverse("spenden:spender_adresse", args=[spende.pk])
    assert client.post(senden, _daten()).status_code == 403
    recht_geben(rollen.BUERO, "adressen.sehen")  # sehen ja, ändern nein
    html = client.get(seite).content.decode()
    assert "Erika Beispiel" in html and "spende-spender" in html and 'name="strasse"' not in html
    assert client.post(senden, _daten()).status_code == 403
    assert Adresse.objects.get().strasse == ""


def test_anschrift_aus_dem_verwendungszweck(admin_client, spende):
    _module("bank")
    u = Umsatz.objects.create(schluessel="a", datum=TAG, betrag=D("500"), name="BEISPIEL ERIKA",
                              zweck=ZWECK, stand="spende", spende=spende)  # fmt: skip
    seite = reverse("spenden:bearbeiten", args=[spende.pk])
    html = admin_client.get(seite).content.decode()
    assert "Aus dem Kontoumsatz" in html and ZWECK in html and "BEISPIEL ERIKA" in html
    assert 'value="12345"' in html and 'value="Musterstadt"' in html
    eintragen = reverse("bank:anschrift_eintragen", args=[u.pk])
    antwort = admin_client.post(eintragen, {"strasse": "Musterweg 7", "plz": "", "ort": ""})
    assert antwort.url == seite + "#spender" and Adresse.objects.get().plz == ""
    admin_client.post(eintragen, {"strasse": "Musterweg 7", "plz": "12345", "ort": "Musterstadt"})
    a = Adresse.objects.get()
    assert (a.strasse, a.plz, a.ort) == ("Musterweg 7", "12345", "Musterstadt")
    # steht die Anschrift im Adressbuch, wird nichts mehr vorgeschlagen
    html = admin_client.get(seite).content.decode()
    assert "Aus dem Kontoumsatz" in html and "bank-anschrift-" not in html


def test_ohne_umsatz_oder_ohne_modul_kein_abschnitt(admin_client, spende):
    seite = reverse("spenden:bearbeiten", args=[spende.pk])
    _module("bank")
    assert "Aus dem Kontoumsatz" not in admin_client.get(seite).content.decode()
    Umsatz.objects.create(schluessel="a", datum=TAG, betrag=D("500"), zweck=ZWECK,
                          stand="spende", spende=spende)  # fmt: skip
    _module()
    assert "Aus dem Kontoumsatz" not in admin_client.get(seite).content.decode()


def test_kontoumsatz_nur_mit_recht(client, benutzer_mit_rolle, anmelden, recht_geben, spende):
    _module("bank")
    u = Umsatz.objects.create(schluessel="a", datum=TAG, betrag=D("500"), zweck=ZWECK,
                              stand="spende", spende=spende)  # fmt: skip
    recht_geben(rollen.BUERO, "spenden.erfassen", "adressen.sehen", "adressen.bearbeiten")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    seite = reverse("spenden:bearbeiten", args=[spende.pk])
    assert "Aus dem Kontoumsatz" not in client.get(seite).content.decode()
    eintragen = reverse("bank:anschrift_eintragen", args=[u.pk])
    assert client.post(eintragen, {"plz": "12345", "ort": "Musterstadt"}).status_code == 403
    offen = Umsatz.objects.create(schluessel="b", datum=TAG, betrag=D("5"), zweck=ZWECK)
    recht_geben(rollen.BUERO, "bank.umsaetze")
    assert "Aus dem Kontoumsatz" in client.get(seite).content.decode()
    # ein Umsatz ohne Spende hat keinen Spender
    assert client.post(reverse("bank:anschrift_eintragen", args=[offen.pk]),
                       {"plz": "12345", "ort": "Musterstadt"}).status_code == 404  # fmt: skip
