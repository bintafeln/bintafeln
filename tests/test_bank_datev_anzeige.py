"""DATEV-Angaben an der einzelnen Buchung und erklärte Einstellungsseite (ADR 0242). Erfundene
Daten."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import datev
from apps.bank.models import Bankkonto, DatevEinstellungen, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def kasse():
    return Bankkonto.objects.create(
        bezeichnung="Barkasse", datev_konto="1000", stand_von_hand=D("0"),
        stand_von_hand_am=dt.date(2026, 1, 1),
    )  # fmt: skip


def _umsatz(konto, betrag, **mehr):
    mehr.setdefault("stand", Umsatz.Stand.UEBERGANGEN)
    return Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"a{betrag}",
                                 datum=dt.date(2026, 3, 4), betrag=D(betrag), von_hand=True,
                                 **mehr)  # fmt: skip


def test_gruende(kasse):
    e = DatevEinstellungen.laden()
    e.konto_spenden, e.konto_geldtransit, e.konto_ungeklaert = "8100", "1360", "1590"
    e.kost_zweck = "3"
    e.save()
    ober = Kategorie.objects.create(name="Raumkosten Test", datev_konto="4210", sphaere="zweck")
    unter = Kategorie.objects.create(name="Strom Test", ober=ober)
    (z,) = datev.fuer_umsatz(_umsatz(kasse, "-30.00", kategorie=unter))
    assert (z.konto, z.gegenkonto, z.soll_haben, z.kost1) == ("1000", "4210", "H", "3")
    assert z.sphaere_name == "Zweckbetrieb"
    assert "Konto von „Raumkosten Test“" in z.grund
    (z,) = datev.fuer_umsatz(_umsatz(kasse, "20.00", stand=Umsatz.Stand.SPENDE))
    assert z.soll_haben == "S" and "Spende" in z.grund and z.sphaere == "ideell"
    (z,) = datev.fuer_umsatz(_umsatz(kasse, "-5.00", umbuchung=True))
    assert z.gegenkonto == "1360" and "Geldtransit" in z.grund
    (z,) = datev.fuer_umsatz(_umsatz(kasse, "-7.00"))
    assert z.gegenkonto == "1590" and "Ohne Kategorie" in z.grund


def test_buchungsseite_zeigt_datev_nur_mit_recht(
    admin_client, client, benutzer_mit_rolle, anmelden, recht_geben, kasse
):
    u = _umsatz(kasse, "-9.00")
    seite = reverse("bank:kasse_buchung_aendern", args=[u.pk])
    html = admin_client.get(seite).content.decode()
    assert "So geht die Buchung an DATEV" in html and "Fehlt: Kategorie" in html
    html = admin_client.get(reverse("bank:umsatz_aendern", args=[u.pk])).content.decode()
    assert "So geht die Buchung an DATEV" in html
    anmelden(client, benutzer_mit_rolle("kasse", rollen.BUERO))
    recht_geben(rollen.BUERO, "bank.umsaetze", "bank.kasse")
    assert "So geht die Buchung an DATEV" not in client.get(seite).content.decode()
    recht_geben(rollen.BUERO, "bank.datev")
    assert "So geht die Buchung an DATEV" in client.get(seite).content.decode()


def test_vorschau_verlinkt_auf_die_buchung(admin_client, kasse):
    u = _umsatz(kasse, "-9.00")
    html = admin_client.get(
        reverse("bank:datev"), {"von": "2026-03-01", "bis": "2026-03-31"}
    ).content.decode()
    link = reverse("bank:kasse_buchung_aendern", args=[u.pk])
    assert f'href="{link}#datev"' in html
    assert admin_client.get(link).status_code == 200


def test_einstellungsseite_erklaert(admin_client):
    html = admin_client.get(reverse("bank:datev_einstellungen")).content.decode()
    for text in ("Vom Steuerbüro", "Feste Gegenkonten", "Sphären und Kostenstellen",
                 "Nach welcher Regel", "Gibt es Standardkonten?", "1360"):  # fmt: skip
        assert text in html
    e = DatevEinstellungen.laden()
    e.kontenrahmen = "42"
    e.save()
    html = admin_client.get(reverse("bank:datev_einstellungen")).content.decode()
    assert "schlägt bintafeln keine Nummern vor" in html
