"""Bestätigte Abrechnungen der Ausgabestellen als Vorschlag in der Barkasse (ADR 0206)."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.abrechnung.models import Monatsabrechnung, Posten
from apps.bank import einnahmen, konten
from apps.bank.dienst import BankFehler
from apps.bank.models import Bankkonto, Bankzugang, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle

pytestmark = pytest.mark.django_db
HEUTE = timezone.localdate()
MONAT = dt.date(2026, 9, 1)


def _module(*namen):
    t = TafelEinstellungen.laden()
    t.module = list(namen)
    t.save()


@pytest.fixture(autouse=True)
def modul_an():
    _module("bank", "abrechnung")


@pytest.fixture
def barkasse():
    return Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=D("100"),
                                    stand_von_hand_am=HEUTE - dt.timedelta(days=30))  # fmt: skip


def _abrechnung(name, ein, aus=None, status="bestaetigt", **mehr):
    stelle = Ausgabestelle.objects.create(name=name)
    werte = {"beitraege_bar": ein, "einzahlungen": "0.00", "bar_gesamt": ein, "abholungen": 3,
             "beitraege": ein, "vom_konto": "0.00", "angeschrieben": "0.00"}  # fmt: skip
    abr = Monatsabrechnung.objects.create(
        stelle=stelle, monat=MONAT, status=status, einnahmen=werte,
        bestaetigt_am=timezone.now() - dt.timedelta(days=2), **mehr)  # fmt: skip
    if aus:
        Posten.objects.create(abrechnung=abr, datum=MONAT, betrag=D(aus), art="Müllsäcke")
    return abr


def test_vorschlag_buchen(admin_client, barkasse):
    abr = _abrechnung("Mitte", "240.00", "15.50")
    _abrechnung("Nord", "80.00", status="eingereicht")  # noch nicht bestätigt
    _abrechnung("Süd", "0.00")  # ohne Geld
    (v,) = einnahmen.vorschlaege()
    assert (v.einnahmen, v.ausgaben, v.saldo) == (D("240.00"), D("15.50"), D("224.50"))
    liste = admin_client.get(reverse("bank:umsaetze"),
                             {"stand": "alle", "konto": barkasse.pk}).content.decode()  # fmt: skip
    seite = reverse("bank:kasse_einnahmen", args=[barkasse.pk])
    assert seite in liste and "Abrechnungen der Ausgabestellen (1)" in liste
    html = admin_client.get(seite).content.decode()
    assert "Mitte" in html and "224,50" in html and "80,00" not in html
    assert not Umsatz.objects.exists()  # nur ein Vorschlag
    admin_client.post(seite, {"abrechnung": abr.pk, "buchen": "1"})
    ein, aus = Umsatz.objects.order_by("-betrag")
    assert (ein.betrag, aus.betrag) == (D("240.00"), D("-15.50"))
    assert ein.name == "Mitte" and "September 2026" in ein.zweck and ein.von_hand
    assert ein.stand == Umsatz.Stand.UEBERGANGEN  # Beiträge, keine Spende
    assert ein.datum == HEUTE - dt.timedelta(days=2)
    assert konten.stand_am(barkasse, HEUTE) == D("324.50")
    # gebucht ist gebucht: kein Vorschlag mehr, kein zweites Mal
    assert einnahmen.vorschlaege() == []
    admin_client.post(seite, {"abrechnung": abr.pk, "buchen": "1"})
    assert Umsatz.objects.count() == 2
    assert "keine bestätigte Abrechnung" in admin_client.get(seite).content.decode()
    liste = admin_client.get(reverse("bank:umsaetze"),
                             {"stand": "alle", "konto": barkasse.pk}).content.decode()  # fmt: skip
    assert seite not in liste


def test_nur_einnahmen_ist_eine_buchung(barkasse):
    abr = _abrechnung("Mitte", "50.00")
    abr.bestaetigt_am = None
    abr.save()
    (u,) = einnahmen.buchen(barkasse, abr.pk, "Test")
    assert u.betrag == D("50.00") and u.datum == HEUTE


def test_nicht_buchen_legt_beiseite(admin_client, barkasse):
    abr = _abrechnung("Mitte", "240.00")
    seite = reverse("bank:kasse_einnahmen", args=[barkasse.pk])
    admin_client.post(seite, {"abrechnung": abr.pk, "beiseite": "1"})
    assert einnahmen.vorschlaege() == [] and not Umsatz.objects.exists()
    antwort = admin_client.post(seite, {"abrechnung": abr.pk, "buchen": "1"}, follow=True)
    assert "nicht (mehr) zum Buchen" in antwort.content.decode()
    antwort = admin_client.post(seite, {"abrechnung": "x"}, follow=True)
    assert "Bitte eine Abrechnung wählen" in antwort.content.decode()


def test_nie_in_ein_bankkonto(admin_user, admin_client):
    abr = _abrechnung("Mitte", "240.00")
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678")
    giro = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Giro")
    with pytest.raises(BankFehler):
        einnahmen.buchen(giro, abr.pk, "Test")
    assert admin_client.get(reverse("bank:kasse_einnahmen", args=[giro.pk])).status_code == 404


def test_ohne_modul_abrechnung(admin_client, barkasse):
    _abrechnung("Mitte", "240.00")
    _module("bank")
    assert einnahmen.vorschlaege() == []
    html = admin_client.get(reverse("bank:kasse_einnahmen", args=[barkasse.pk])).content.decode()
    assert "nicht eingeschaltet" in html


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, recht_geben, barkasse):
    abr = _abrechnung("Mitte", "240.00")
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    seite = reverse("bank:kasse_einnahmen", args=[barkasse.pk])
    assert client.get(seite).status_code == 403
    assert client.post(seite, {"abrechnung": abr.pk, "buchen": "1"}).status_code == 403
    liste = client.get(reverse("bank:umsaetze"), {"stand": "alle", "konto": barkasse.pk})
    assert seite not in liste.content.decode() and not Umsatz.objects.exists()
