"""Zweite Person an einer Adresse (ADR 0203): Ehepaar oder Gemeinschaftskonto – eine Adresse, eine
Zuwendungsbestätigung, beide Namen, wählbare Reihenfolge."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank import spenden as bankspenden
from apps.bank.models import Umsatz
from apps.serienbriefe import empfaenger

pytestmark = pytest.mark.django_db


def _paar(**mehr):
    werte = {"art": "person", "anrede": "Herr", "vorname": "Max", "nachname": "Mustermann",
             "anrede2": "Frau", "vorname2": "Erika", "strasse": "Feldweg 2", "plz": "12345",
             "ort": "Musterstadt"} | mehr  # fmt: skip
    return Adresse.objects.create(**werte)


def test_name_und_anschrift_mit_zweiter_person():
    a = _paar()
    assert a.name == "Max und Erika Mustermann"
    assert a.anschrift_zeilen[0] == "Herr Max und Frau Erika Mustermann"
    a.zweite_zuerst = True  # die Frau zuerst
    assert a.name == "Erika und Max Mustermann"
    assert a.anschrift_zeilen[0] == "Frau Erika und Herr Max Mustermann"
    # eigener Nachname der zweiten Person: beide Namen ganz
    a.nachname2 = "Beispiel"
    assert a.name == "Erika Beispiel und Max Mustermann"
    # ohne zweite Person bleibt alles wie bisher
    allein = Adresse(art="person", anrede="Frau", titel="Dr.", vorname="Ute", nachname="Probe")
    assert allein.name == "Ute Probe" and allein.anschrift_zeilen[0] == "Frau Dr. Ute Probe"
    # „Eheleute“ steht vor beiden Namen
    eheleute = Adresse(art="person", anrede="Eheleute", vorname="Max", nachname="Mustermann",
                       vorname2="Erika")  # fmt: skip
    assert eheleute.anschrift_zeilen[0] == "Eheleute Max und Erika Mustermann"


def test_briefanrede_spricht_beide_an():
    jahr = timezone.localdate().year
    a = _paar(zweite_zuerst=True)
    werte = empfaenger.aus_adresse(a, jahr).werte
    assert werte["anrede"] == "Sehr geehrte Frau Mustermann, sehr geehrter Herr Mustermann,"
    assert werte["anrede_du"] == "Liebe Erika, lieber Max,"
    a.titel = "Dr."  # der Titel der ersten Person steht in der förmlichen Anrede
    mit = empfaenger.aus_adresse(a, jahr).werte["anrede"]
    assert mit == "Sehr geehrte Frau Mustermann, sehr geehrter Herr Dr. Mustermann,"
    assert werte["name"] == "Erika und Max Mustermann"
    ohne = _paar(anrede="", anrede2="", nachname="Probe")
    werte = empfaenger.aus_adresse(ohne, jahr).werte
    assert werte["anrede"] == "Guten Tag Max und Erika Probe,"
    assert werte["anrede_du"] == "Hallo Max und Erika,"


def test_umsatz_der_zweiten_person_findet_die_adresse():
    a = _paar(nachname2="Beispiel")
    assert bankspenden.nach_namen("BEISPIEL, ERIKA") == [a]
    assert bankspenden.nach_namen("Max Mustermann") == [a]
    u = Umsatz.objects.create(schluessel="z1", datum=timezone.localdate(), betrag=Decimal("25"),
                              name="Erika Beispiel", zweck="Spende")  # fmt: skip
    assert bankspenden.eindeutig(u) == a


def test_formular_liste_und_bestaetigung(admin_client, pdf_text):
    from apps.spenden import bestaetigung
    from apps.spenden.models import Spende

    a = _paar(zweite_zuerst=True)
    html = admin_client.get(reverse("adressen:bearbeiten", args=[a.pk])).content.decode()
    assert "Vorname der zweiten Person" in html and "Zweite Person zuerst nennen" in html
    html = admin_client.get(reverse("adressen:adresse", args=[a.pk])).content.decode()
    assert "Frau Erika und Herr Max Mustermann" in html
    # die Suche im Adressbuch findet auch die zweite Person
    liste = admin_client.get(reverse("adressen:liste"), {"q": "Erika"})
    assert a.pk in [x.pk for x in liste.context["seite"]]
    # die Empfängerzeilen der Zuwendungsbestätigung nennen beide
    Spende.objects.create(art="geld", adresse=a, datum=dt.date(2026, 3, 1), betrag=Decimal("50"))
    assert bestaetigung._zuwendender(a)[0] == "Frau Erika und Herr Max Mustermann"
