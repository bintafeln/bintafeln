"""Spenden, zu denen nie Geld fließt: Verzicht auf Erstattung von Auslagen oder auf eine
Rechnung. Sie werden wie eine Geldspende erfasst und bestätigt, gehören aber zu keinem
Kontoumsatz. Alle Daten sind erfunden."""

import datetime as dt
from decimal import Decimal

import pytest

from apps.adressen.models import Adresse
from apps.bank import doppelte, sammel
from apps.bank import spenden as bankspenden
from apps.bank.models import Umsatz
from apps.core.auswahl import ZAHLUNGSWEG_OHNE_GELD, ZAHLUNGSWEGE
from apps.spenden.forms import SpendeForm
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 6, 2)


@pytest.fixture
def erika():
    return Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")


def _formular(erika, **angaben):
    daten = {"art": "geld", "adresse": erika.pk, "datum": "02.06.2026", "betrag": "40,00"}
    return SpendeForm(daten | angaben)


def test_zahlungsweg_kein_geldfluss_steht_zur_wahl(erika):
    assert ZAHLUNGSWEG_OHNE_GELD in ZAHLUNGSWEGE
    form = _formular(erika, zahlungsweg=ZAHLUNGSWEG_OHNE_GELD)
    assert form.is_valid(), form.errors
    spende = form.save()
    # ohne das Häkchen bleibt auf der Bestätigung „Verzicht … Nein“
    assert spende.zahlungsweg == ZAHLUNGSWEG_OHNE_GELD and not spende.verzicht_aufwand


def test_verzicht_ohne_zahlungsweg_bekommt_kein_geldfluss(erika):
    form = _formular(erika, verzicht_aufwand="on")
    assert form.is_valid(), form.errors
    assert form.save().zahlungsweg == ZAHLUNGSWEG_OHNE_GELD


def test_gewaehlter_zahlungsweg_bleibt_und_ohne_verzicht_bleibt_er_leer(erika):
    form = _formular(erika, verzicht_aufwand="on", zahlungsweg="Bar")
    assert form.is_valid(), form.errors
    assert form.save().zahlungsweg == "Bar"
    form = _formular(erika)
    assert form.is_valid(), form.errors
    assert form.save().zahlungsweg == ""


@pytest.mark.parametrize(
    "angaben", [{"verzicht_aufwand": True}, {"zahlungsweg": ZAHLUNGSWEG_OHNE_GELD}]
)
def test_kontoumsaetze_schlagen_spende_ohne_geldfluss_nie_vor(erika, angaben):
    verzicht = Spende.objects.create(adresse=erika, datum=TAG, betrag=Decimal("40"), **angaben)
    umsatz = Umsatz.objects.create(schluessel="v1", datum=TAG, betrag=Decimal("40"), name="E")
    # nicht zum Zuordnen an einen Umsatz über denselben Betrag …
    assert bankspenden.aehnliche(umsatz, erika) == []
    assert sammel._vorhandene(erika, Decimal("40"), TAG) is None
    # … und nicht als doppelt, wenn derselbe Betrag auch wirklich überwiesen wurde
    aus_bank = bankspenden.uebernehmen(umsatz, erika, "karla")
    assert aus_bank != verzicht and doppelte.paare() == []
    assert Spende.objects.count() == 2


def test_gewoehnliche_spende_ohne_umsatz_wird_weiter_vorgeschlagen(erika):
    spende = Spende.objects.create(adresse=erika, datum=TAG, betrag=Decimal("40"))
    umsatz = Umsatz.objects.create(schluessel="g1", datum=TAG, betrag=Decimal("40"), name="E")
    assert bankspenden.aehnliche(umsatz, erika) == [spende]
    assert sammel._vorhandene(erika, Decimal("40"), TAG) == spende
