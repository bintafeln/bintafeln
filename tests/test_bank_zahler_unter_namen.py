"""PayPal ohne E-Mail-Adresse: Wem frühere Eingänge unter genau diesem Namen zugeordnet wurden,
der ist beim nächsten Mal wieder gemeint – auch wenn der Name außerdem auf eine andere Adresse
passt. Man muss denselben Spender nicht jedes Mal neu anhaken."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import spenden as bankspenden
from apps.bank.models import Bankkonto, Bankzugang, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def paypal(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, art="paypal", name="PayPal",
                                       anmeldename="erfundene-id", stand="fertig")  # fmt: skip
    return Bankkonto.objects.create(zugang=zugang, aq_id="1", nummer="PayPal",
                                    bezeichnung="PayPal")  # fmt: skip


def umsatz(konto, nr, name, betrag="10.00", **mehr):
    return Umsatz.objects.create(
        konto=konto, konto_name="PayPal", schluessel=f"u{nr}", betrag=D(betrag), name=name,
        datum=TAG + dt.timedelta(days=nr), zweck=f"PayPal ERFUNDEN{nr:04d}", **mehr,
    )  # fmt: skip


@pytest.fixture
def zwei():
    """Der Name der Zahlerin passt auf zwei Adressen (die Suche findet auch „Beispielmann“)."""
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    andere = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispielmann")
    return erika, andere


def test_ohne_fruehere_zuordnung_nicht_eindeutig(paypal, zwei):
    pruefung = bankspenden.pruefen_eindeutig(umsatz(paypal, 1, "Erika Beispiel"))
    assert pruefung.adresse is None and "mehrere Adressen" in pruefung.grund


def test_nach_der_ersten_zuordnung_steht_fest_wer_es_ist(paypal, zwei):
    erika, _ = zwei
    bankspenden.uebernehmen(umsatz(paypal, 1, "Erika Beispiel"), erika, "Karla Kasse")
    naechste = umsatz(paypal, 2, "erika beispiel")  # Schreibweise egal
    pruefung = bankspenden.pruefen_eindeutig(naechste)
    assert pruefung.adresse == erika, pruefung.grund
    assert [u for u, _ in bankspenden.eindeutige()] == [naechste]
    assert bankspenden.eindeutige_uebernehmen([naechste], "Karla Kasse") == 1


def test_vorwahl_auf_der_seite_als_spende(admin_client, paypal, zwei):
    erika, andere = zwei
    bankspenden.uebernehmen(umsatz(paypal, 1, "Erika Beispiel"), erika, "Karla Kasse")
    naechste = umsatz(paypal, 2, "Erika Beispiel")
    liste = bankspenden.vorschlaege(naechste)
    assert liste[0] == erika and liste[0].grund == "frühere Spende unter diesem Namen"
    assert getattr(liste[0], "vorwahl", False) and not getattr(liste[1], "vorwahl", False)
    seite = admin_client.get(reverse("bank:spende", args=[naechste.pk])).content.decode()
    assert f'value="{erika.pk}" required checked' in seite
    assert f'value="{andere.pk}" required checked' not in seite


def test_mehreren_zugeordnet_bleibt_eine_entscheidung(paypal, zwei):
    erika, andere = zwei
    bankspenden.uebernehmen(umsatz(paypal, 1, "Erika Beispiel"), erika, "Karla Kasse")
    bankspenden.uebernehmen(umsatz(paypal, 2, "Erika Beispiel"), andere, "Karla Kasse")
    naechste = umsatz(paypal, 3, "Erika Beispiel")
    pruefung = bankspenden.pruefen_eindeutig(naechste)
    assert pruefung.adresse is None and "mehreren Adressen zugeordnet" in pruefung.grund
    assert not any(getattr(a, "vorwahl", False) for a in bankspenden.vorschlaege(naechste))


def test_keine_spende_unter_dem_namen_haelt_auf(paypal, zwei):
    erika, _ = zwei
    bankspenden.uebernehmen(umsatz(paypal, 1, "Erika Beispiel"), erika, "Karla Kasse")
    umsatz(paypal, 2, "Erika Beispiel", stand=Umsatz.Stand.UEBERGANGEN)
    naechste = umsatz(paypal, 3, "Erika Beispiel")
    assert "keine Spende" in bankspenden.pruefen_eindeutig(naechste).grund
    mit_wort = umsatz(paypal, 4, "Erika Beispiel")
    mit_wort.zweck = "Spende"
    mit_wort.save()
    assert bankspenden.pruefen_eindeutig(mit_wort).adresse == erika


def test_bankumsatz_mit_iban_lernt_nicht_ueber_den_namen(paypal, zwei):
    erika, _ = zwei
    bankspenden.uebernehmen(umsatz(paypal, 1, "Erika Beispiel"), erika, "Karla Kasse")
    bank = umsatz(paypal, 2, "Erika Beispiel", iban="DE02120300000000202051")
    assert bankspenden.frueher_unter_namen(bank) == set()
    assert bankspenden.pruefen_eindeutig(bank).adresse is None
