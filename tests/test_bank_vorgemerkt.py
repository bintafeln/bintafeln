"""Vorgemerkte Umsätze: Die Bank nennt eine Buchung erst als vorgemerkt und später mit anderem
Datum als gebucht. Der Dienst holt nur gebuchte; früher mit abgeholte Vormerkungen räumt das
Einlesen weg, sobald dieselbe Buchung gebucht ankommt."""

import datetime as dt
from decimal import Decimal

import pytest

from apps.bank import ablauf
from apps.bank.models import Bankkonto, Bankzugang, Umsatz
from apps.core.models import PapierkorbEintrag
from apps.konten.models import Benutzer

pytestmark = pytest.mark.django_db
ZWECK = "DATUM 27.11.2026, 11.27 UHR ANZAHL 69"


def _zeile(datum, betrag="2502.51", name="", zweck=ZWECK):
    return {"datum": datum, "betrag": betrag, "name": name, "iban": "", "zweck": zweck}


@pytest.fixture
def zugang():
    z = Bankzugang.objects.create(benutzer=Benutzer.objects.create_user("karla"), name="Bank",
                                  blz="12345678", adresse="https://bank.example/fints",
                                  anmeldename="muster", stand=Bankzugang.Stand.FERTIG)  # fmt: skip
    Bankkonto.objects.create(zugang=z, aq_id="2", iban="DE02120300000000202051")
    return z


def test_vorgemerkter_umsatz_verschwindet_wenn_er_gebucht_ist(zugang):
    # früherer Abruf: die Sammellastschrift stand als vorgemerkt am 27.11. da
    andere = _zeile("26.11.2026", "0.18", "Firma", "X1")
    ablauf.einlesen(zugang, {"umsaetze": {"2": [_zeile("27.11.2026"), andere]}})
    assert Umsatz.objects.count() == 2
    # jetzt: gebucht am 01.12., die Vormerkung nennt die Bank nicht mehr
    ablauf.einlesen(zugang, {"umsaetze": {"2": [_zeile("01.12.2026"), andere]}})
    assert sorted(Umsatz.objects.values_list("datum", flat=True)) == [
        dt.date(2026, 11, 26), dt.date(2026, 12, 1)]  # fmt: skip
    assert "vorgemerkte" in PapierkorbEintrag.objects.get().bezeichnung


def test_echte_gleiche_buchungen_und_bearbeitete_bleiben(zugang):
    # zwei gleiche Buchungen an verschiedenen Tagen, die die Bank beide nennt: beide bleiben
    beide = [_zeile("27.11.2026", "10.00", "Erika Beispiel", "Spende"),
             _zeile("01.12.2026", "10.00", "Erika Beispiel", "Spende")]  # fmt: skip
    ablauf.einlesen(zugang, {"umsaetze": {"2": beide}})
    ablauf.einlesen(zugang, {"umsaetze": {"2": beide}})
    assert Umsatz.objects.count() == 2
    # eine Vormerkung, die schon jemand bearbeitet hat, bleibt stehen
    ablauf.einlesen(zugang, {"umsaetze": {"2": [_zeile("20.11.2026", "5.00", "Max Probe", "A")]}})
    Umsatz.objects.filter(betrag=Decimal("5.00")).update(bearbeitet_von="karla")
    ablauf.einlesen(zugang, {"umsaetze": {"2": [_zeile("22.11.2026", "5.00", "Max Probe", "A")]}})
    assert Umsatz.objects.filter(betrag=Decimal("5.00")).count() == 2
    assert not PapierkorbEintrag.objects.exists()


def test_vormerkung_mit_anderen_leerzeichen_und_vor_dem_ersten_umsatz(zugang):
    """Die Bank schreibt Vormerkung und Buchung nicht immer zeichengleich, und im abgeholten
    Zeitraum kann vor der Vormerkung nichts liegen: Beides darf das Aufräumen nicht verhindern."""
    ablauf.einlesen(zugang, {"umsaetze": {"2": [_zeile("27.11.2026", zweck="DATUM 27.11.2026,  "
                                                       "11.27 UHR\nANZAHL 69")]}})  # fmt: skip
    # der Abruf reicht bis zum 20.11. zurück, die Bank nennt aber nur die Buchung vom 01.12.
    ablauf.einlesen(zugang, {"umsaetze": {"2": [_zeile("01.12.2026")]}}, ab=dt.date(2026, 11, 20))
    assert list(Umsatz.objects.values_list("datum", flat=True)) == [dt.date(2026, 12, 1)]
