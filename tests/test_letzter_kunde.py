"""Kopfzeile am Einlass: unter den Kundengruppen steht „Letzter Kunde vor … Minuten“."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe import stelle as stellen
from apps.konten import rollen
from apps.kunden.models import Abholung, Ausgabestelle, Haushalt, Kundengruppe

pytestmark = pytest.mark.django_db


@pytest.fixture
def stelle():
    return Ausgabestelle.objects.create(name="Ausgabestelle Mitte")


@pytest.fixture
def haushalt(stelle):
    gruppe = Kundengruppe.objects.create(kuerzel="X", name="Jeden Tag", ausgabestelle=stelle,
                                         wochentage="Mo, Di, Mi, Do, Fr, Sa, So")  # fmt: skip
    return Haushalt.objects.create(kundennummer="00042", kundengruppe=gruppe)


def _abholung(haushalt, stelle, vor_minuten, **mehr):
    return Abholung.objects.create(
        haushalt=haushalt, datum=timezone.localdate(), ausgabestelle=stelle,
        erfasst_am=timezone.now() - dt.timedelta(minutes=vor_minuten), **mehr,
    )  # fmt: skip


def _text(stelle):
    return stellen.fortschritt(stelle, timezone.localdate()).letzter_kunde


def test_noch_niemand_da(haushalt, stelle):
    assert _text(stelle) == ""


@pytest.mark.parametrize(
    ("vor", "text"),
    [(0, "gerade eben"), (1, "vor 1 Minute"), (4, "vor 4 Minuten"), (59, "vor 59 Minuten")],
)
def test_minuten(haushalt, stelle, vor, text):
    _abholung(haushalt, stelle, vor)
    assert _text(stelle) == text


def test_ab_einer_stunde_die_uhrzeit():
    wann = timezone.now() - dt.timedelta(minutes=75)
    f = stellen.Fortschritt(abgeholt=1, erwartet=1, gruppen=[], zeilen=[], letzte=wann)
    assert f.letzter_kunde == f"um {timezone.localtime(wann):%H:%M} Uhr"


def test_die_juengste_abholung_zaehlt_nachgetragene_nicht(haushalt, stelle):
    zweiter = Haushalt.objects.create(kundennummer="00043", kundengruppe=haushalt.kundengruppe)
    dritter = Haushalt.objects.create(kundennummer="00044", kundengruppe=haushalt.kundengruppe)
    _abholung(haushalt, stelle, 20)
    _abholung(zweiter, stelle, 7)
    _abholung(dritter, stelle, 1, nachgetragen=True)  # von der Papierliste, eben eingetippt
    assert _text(stelle) == "vor 7 Minuten"


def test_andere_ausgabestelle_zaehlt_nicht(haushalt, stelle):
    nord = Ausgabestelle.objects.create(name="Ausgabestelle Nord")
    _abholung(haushalt, nord, 2)
    assert _text(stelle) == ""


def test_steht_in_der_kopfzeile(client, admin, anmelden, benutzer_mit_rolle, haushalt, stelle):
    client = anmelden(client, benutzer_mit_rolle("ausgabe", rollen.AUSGABESTELLE))
    seite = client.get(reverse("ausgabe:empfang")).content.decode()
    assert "Letzter Kunde" not in seite
    _abholung(haushalt, stelle, 3)
    for adresse in (reverse("ausgabe:empfang"), reverse("ausgabe:fortschritt")):
        seite = client.get(adresse).content.decode()
        assert '<span class="blase-letzter">Letzter Kunde vor 3 Minuten</span>' in seite
