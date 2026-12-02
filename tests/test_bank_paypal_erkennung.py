"""PayPal-Eingänge als Spende erkennen (ADR 0215): Die Person steht über ihre E-Mail-Adresse
oder ihren Namen fest; hat sie schon gespendet, ist der Eingang eindeutig. Gegenbuchungen zu
eigenen Zahlungen nimmt bintafeln von selbst aus den offenen."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import ablauf, ausgleich
from apps.bank import spenden as bankspenden
from apps.bank.models import Bankkonto, Bankzugang, Umsatz
from apps.core.models import TafelEinstellungen
from apps.spenden.models import Spende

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


def umsatz(konto, nr, betrag, name="", zweck="", email="", tag=TAG, **mehr):
    return Umsatz.objects.create(
        konto=konto, konto_name="PayPal", schluessel=f"u{nr}", datum=tag, betrag=D(betrag),
        name=name, zweck=zweck or f"PayPal ERFUNDEN{nr:04d}", email=email,
        stand="offen" if D(betrag) > 0 else "uebergangen", **mehr,
    )  # fmt: skip


@pytest.fixture
def erika():
    return Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")


def _hat_gespendet(adresse):
    Spende.objects.create(art=Spende.Art.GELD, adresse=adresse, betrag=D("5"),
                          datum=TAG - dt.timedelta(days=90))  # fmt: skip


# --- Wer es ist und ob es eine Spende ist -------------------------------------------------------


def test_fruehere_spende_ueber_die_email_macht_es_eindeutig(paypal, erika):
    """Wer schon einmal über PayPal gespendet hat, wird an der E-Mail-Adresse wiedererkannt –
    auch wenn PayPal den Namen anders schreibt und „Spende“ nirgends steht."""
    erste = umsatz(paypal, 1, "10.00", "Erika Beispiel", email="erika@example.org")
    bankspenden.uebernehmen(erste, erika, "Karla Kasse")
    zweite = umsatz(paypal, 2, "25.00", "E. B.", email="Erika@Example.org",
                    tag=TAG + dt.timedelta(days=30))  # fmt: skip
    pruefung = bankspenden.pruefen_eindeutig(zweite)
    assert pruefung.adresse == erika, pruefung.grund
    assert [u for u, _ in bankspenden.eindeutige()] == [zweite]


def test_email_im_adressbuch_und_schon_gespendet(paypal, erika):
    erika.email = "erika@example.org"
    erika.save()
    eingang = umsatz(paypal, 1, "25.00", "Ganz Anders", email="erika@example.org")
    # im Adressbuch, aber noch nie gespendet und kein „Spende“: nicht eindeutig
    assert bankspenden.pruefen_eindeutig(eingang).adresse is None
    _hat_gespendet(erika)
    assert bankspenden.pruefen_eindeutig(eingang).adresse == erika


def test_name_passt_und_schon_gespendet_ohne_email(paypal, erika):
    """Spender aus dem Adressbuch (z. B. bisher per Überweisung) – ohne IBAN und ohne „Spende“
    war so ein PayPal-Eingang bisher gar kein Kandidat."""
    _hat_gespendet(erika)
    eingang = umsatz(paypal, 1, "25.00", "Erika Beispiel")
    assert bankspenden.pruefen_eindeutig(eingang).adresse == erika
    assert [u for u, _ in bankspenden.eindeutige()] == [eingang]


def test_unbekannte_person_und_mehrere_treffer_bleiben_offen(paypal, erika):
    fremd = umsatz(paypal, 1, "25.00", "Max Unbekannt", email="max@example.org")
    assert "Kein passender Spender" in bankspenden.pruefen_eindeutig(fremd).grund
    zweite = Adresse.objects.create(art="person", vorname="Erik", nachname="Beispiel",
                                    email="familie@example.org")  # fmt: skip
    erika.email = "familie@example.org"
    erika.save()
    eingang = umsatz(paypal, 2, "25.00", "Familie", email="familie@example.org")
    grund = bankspenden.pruefen_eindeutig(eingang).grund
    assert "mehrere" in grund and zweite.nachname in grund
    assert bankspenden.eindeutige() == []


def test_keine_spende_bei_dieser_email_haelt_auf(paypal, erika):
    erika.email = "erika@example.org"
    erika.save()
    _hat_gespendet(erika)
    umsatz(paypal, 1, "30.00", "Erika Beispiel", email="erika@example.org",
           tag=TAG - dt.timedelta(days=5))  # fmt: skip
    Umsatz.objects.filter(schluessel="u1").update(stand="uebergangen")  # war eine Erstattung
    eingang = umsatz(paypal, 2, "25.00", "Erika Beispiel", email="erika@example.org")
    assert "keine Spende" in bankspenden.pruefen_eindeutig(eingang).grund
    # steht „Spende“ ausdrücklich da, gilt es trotzdem
    mit_wort = umsatz(paypal, 3, "25.00", "Erika Beispiel", "Spende · PayPal ERFUNDEN0003",
                      email="erika@example.org")  # fmt: skip
    assert bankspenden.pruefen_eindeutig(mit_wort).adresse == erika


def test_hinweis_vermutlich_spende_auch_ueber_die_email(paypal, erika):
    erste = umsatz(paypal, 1, "10.00", "Erika Beispiel", email="erika@example.org")
    bankspenden.uebernehmen(erste, erika, "Karla Kasse")
    umsatz(paypal, 2, "25.00", "E. B.", email="erika@example.org")
    umsatz(paypal, 3, "25.00", "Max Unbekannt", email="max@example.org")
    umsatz(paypal, 4, "25.00", "Ohne Mail")
    liste = bankspenden.mit_vermutung(Umsatz.objects.filter(stand="offen").order_by("pk"))
    assert [(u.schluessel, u.vermutlich) for u in liste] == [
        ("u2", True), ("u3", False), ("u4", False)]  # fmt: skip


# --- Gegenbuchungen zu eigenen Zahlungen ---------------------------------------------------------

RECHNUNG = "Zahlung von Rechnung 26RE0001234"


def test_gegenbuchung_wird_aussortiert(paypal):
    zahlung = umsatz(paypal, 1, "-157.08", "Musterladen GmbH",
                     f"{RECHNUNG} · PayPal ERFUNDEN0001")  # fmt: skip
    gegen = umsatz(paypal, 2, "157.08", "", f"{RECHNUNG} · PayPal ERFUNDEN0002",
                   tag=TAG + dt.timedelta(days=1))  # fmt: skip
    spende = umsatz(paypal, 3, "157.08", "Erika Beispiel", "PayPal ERFUNDEN0003")
    assert ausgleich.zuordnen(paypal) == 1
    gegen.refresh_from_db()
    assert (gegen.stand, gegen.umbuchung, gegen.ausgleich) == ("uebergangen", True, True)
    assert gegen.bearbeitet_von == ausgleich.WER
    for u in (zahlung, spende):
        u.refresh_from_db()
        assert not u.ausgleich and not u.umbuchung
    assert spende.stand == "offen"
    # nie eine Spende – weder eindeutig noch in der Auswahl
    assert bankspenden.pruefen_eindeutig(gegen).adresse is None
    assert bankspenden.umbuchung(gegen)
    assert ausgleich.zuordnen(paypal) == 0  # nichts doppelt


@pytest.mark.parametrize(("betrag", "zweck", "tage"), [
    ("157.09", f"{RECHNUNG} · PayPal ERFUNDEN0002", 0),  # anderer Betrag
    ("157.08", f"{RECHNUNG} · PayPal ERFUNDEN0002", 9),  # zu weit auseinander
    ("157.08", "Ganz anderer Text · PayPal ERFUNDEN0002", 0),  # anderer Zweck
    ("157.08", "PayPal ERFUNDEN0002", 0),  # gar kein Text außer der Nummer
    ("157.08", f"Spende zu {RECHNUNG} · PayPal ERFUNDEN0002", 0),  # „Spende“: nie automatisch
])  # fmt: skip
def test_was_keine_gegenbuchung_ist(paypal, betrag, zweck, tage):
    umsatz(paypal, 1, "-157.08", "Musterladen GmbH", f"{RECHNUNG} · PayPal ERFUNDEN0001")
    eingang = umsatz(paypal, 2, betrag, "", zweck, tag=TAG + dt.timedelta(days=tage))
    assert ausgleich.zuordnen(paypal) == 0
    eingang.refresh_from_db()
    assert eingang.stand == "offen" and not eingang.ausgleich


def test_jede_zahlung_gleicht_nur_ein_eingang_aus(paypal):
    umsatz(paypal, 1, "-20.00", "Musterladen", "Bestellung 4711 Musterladen · PayPal E1")
    umsatz(paypal, 2, "20.00", "", "Bestellung 4711 Musterladen · PayPal E2")
    umsatz(paypal, 3, "20.00", "", "Bestellung 4711 Musterladen · PayPal E3")
    assert ausgleich.zuordnen(paypal) == 1
    assert Umsatz.objects.filter(ausgleich=True).count() == 1


def test_nur_paypal_und_nie_von_hand_bearbeitetes(paypal, admin_user):
    giro = Bankkonto.objects.create(bezeichnung="Girokonto", iban="DE89370400440532013000")
    umsatz(giro, 1, "-20.00", "Laden", "Bestellung 4711 Musterladen")
    umsatz(giro, 2, "20.00", "Laden", "Bestellung 4711 Musterladen")
    assert ausgleich.zuordnen() == 0
    umsatz(paypal, 3, "-20.00", "Laden", "Bestellung 4711 Musterladen · PayPal E3")
    gegen = umsatz(paypal, 4, "20.00", "", "Bestellung 4711 Musterladen · PayPal E4")
    assert ausgleich.zuordnen() == 1
    # von Hand zurückgeholt: die Kennzeichnung ist weg und kommt beim nächsten Abruf nicht wieder
    gegen.refresh_from_db()
    ablauf.bearbeiten(gegen, "offen", "Karla Kasse")
    gegen.refresh_from_db()
    assert (gegen.stand, gegen.umbuchung, gegen.ausgleich) == ("offen", False, False)
    assert ausgleich.zuordnen() == 0
    gegen.refresh_from_db()
    assert gegen.stand == "offen"


def test_beim_abruf_und_in_der_liste(admin_client, paypal):
    zeilen = [
        {"datum": "20.11.2026", "betrag": "-157.08", "name": "Musterladen GmbH", "iban": "",
         "zweck": f"{RECHNUNG} · PayPal ERFUNDEN0001"},
        {"datum": "20.11.2026", "betrag": "157.08", "name": "", "iban": "",
         "zweck": f"{RECHNUNG} · PayPal ERFUNDEN0002"},
    ]  # fmt: skip
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": zeilen}})
    gegen = Umsatz.objects.get(betrag__gt=0)
    assert gegen.ausgleich and gegen.stand == "uebergangen"
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert ">Gegenbuchung</span>" in html
    assert reverse("bank:spende", args=[gegen.pk]) not in html  # kein „Als Spende“
    assert reverse("bank:umsatz_aendern", args=[gegen.pk]) in html  # zurücknehmen über „ändern“
    offene = [u.pk for u in admin_client.get(reverse("bank:umsaetze"),
                                              {"stand": "offen"}).context["seite"]]  # fmt: skip
    assert gegen.pk not in offene
