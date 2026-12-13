"""PayPal-Eingänge als Spende erkennen (ADR 0215): Die Person steht über ihre E-Mail-Adresse
oder ihren Namen fest; hat sie schon gespendet, ist der Eingang eindeutig. Gegenbuchungen zu
eigenen Zahlungen nimmt bintafeln von selbst aus den offenen."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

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
    ("157.09", "PayPal ERFUNDEN0002", 0),  # ohne Text, aber anderer Betrag
    ("157.08", "PayPal ERFUNDEN0002", 4),  # ohne Text, aber zu weit auseinander
    ("157.08", f"Spende zu {RECHNUNG} · PayPal ERFUNDEN0002", 0),  # „Spende“: nie automatisch
])  # fmt: skip
def test_was_keine_gegenbuchung_ist(paypal, betrag, zweck, tage):
    umsatz(paypal, 1, "-157.08", "Musterladen GmbH", f"{RECHNUNG} · PayPal ERFUNDEN0001")
    eingang = umsatz(paypal, 2, betrag, "", zweck, tag=TAG + dt.timedelta(days=tage))
    assert ausgleich.zuordnen(paypal) == 0
    eingang.refresh_from_db()
    assert eingang.stand == "offen" and not eingang.ausgleich


@pytest.mark.parametrize("name", ["", "–"])
def test_gegenbuchung_ohne_namen_und_text(paypal, name):
    """So schreibt PayPal die Gegenbuchung oft – auch bei Zahlungen aus dem Guthaben: kein Name,
    als Text nur die PayPal-Nummer. Auch wenn sie schon von Hand auf „keine Spende“ steht."""
    zahlung = umsatz(paypal, 1, "-393.60", "Musterladen GmbH",
                     "Bestellnummer 4711 · PayPal ERFUNDEN0001")  # fmt: skip
    gegen = umsatz(paypal, 2, "393.60", name, "PayPal ERFUNDEN0002")
    Umsatz.objects.filter(pk=gegen.pk).update(stand="uebergangen", bearbeitet_von="Karla Kasse",
                                              bearbeitet_am=timezone.now())  # fmt: skip
    # mit Namen ist es eine Zahlung von außen, auch ohne Text
    fremd = umsatz(paypal, 3, "393.60", "Erika Beispiel", "PayPal ERFUNDEN0003")
    assert ausgleich.zuordnen(paypal) == 1
    gegen.refresh_from_db()
    assert (gegen.stand, gegen.umbuchung, gegen.ausgleich) == ("uebergangen", True, True)
    assert gegen.bearbeitet_von == "Karla Kasse"  # die Entscheidung von Hand bleibt stehen
    for u in (zahlung, fremd):
        u.refresh_from_db()
        assert not u.ausgleich and not u.umbuchung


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
    zahlung = Umsatz.objects.get(betrag__lt=0)
    assert gegen.ausgleich_zu == zahlung
    # in der Liste steht sie bei der Zahlung, nicht als eigene Zeile, und ohne Warnung
    antwort = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"})
    html = antwort.content.decode()
    assert [u.pk for u in antwort.context["seite"]] == [zahlung.pk]
    assert "von PayPal ausgeglichen: +157,08 €" in html and ">ohne Gegenbuchung<" not in html
    # der Filter zeigt sie einzeln – mit dem Verweis auf die Zahlung statt einer Warnung
    einzeln = admin_client.get(reverse("bank:umsaetze"), {"kategorie": "paypal_ausgleich"})
    assert [u.pk for u in einzeln.context["seite"]] == [gegen.pk]
    html_einzeln = einzeln.content.decode()
    assert ">Gegenbuchung</span>" in html_einzeln and "gleicht die Zahlung vom" in html_einzeln
    assert ">ohne Gegenbuchung<" not in html_einzeln
    ohne = admin_client.get(reverse("bank:umsaetze"), {"kategorie": "umbuchung_ohne"})
    assert not list(ohne.context["seite"])
    assert reverse("bank:spende", args=[gegen.pk]) not in html  # kein „Als Spende“
    assert reverse("bank:umsatz_aendern", args=[gegen.pk]) in html  # zurücknehmen über „ändern“
    offene = [u.pk for u in admin_client.get(reverse("bank:umsaetze"),
                                              {"stand": "offen"}).context["seite"]]  # fmt: skip
    assert gegen.pk not in offene


# --- Die Abbuchung auf dem Bankkonto --------------------------------------------------------------


@pytest.fixture
def giro(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678",
                                       anmeldename="erfunden", stand="fertig")  # fmt: skip
    return Bankkonto.objects.create(zugang=zugang, aq_id="7", bezeichnung="Girokonto",
                                    iban="DE89370400440532013000")  # fmt: skip


def abbuchung(giro, nr, betrag, name="PayPal Europe S.a.r.l. et Cie S.C.A", tage=2, **mehr):
    return Umsatz.objects.create(
        konto=giro, konto_name="Girokonto", schluessel=f"b{nr}", datum=TAG + dt.timedelta(tage),
        betrag=D(betrag), name=name, zweck=mehr.pop("zweck", "PP.1234.PP/. Ihr Einkauf"),
        stand="uebergangen", **mehr,
    )  # fmt: skip


def test_abbuchung_durch_paypal_ist_umbuchung(paypal, giro):
    umsatz(paypal, 1, "-157.08", "Musterladen GmbH", f"{RECHNUNG} · PayPal ERFUNDEN0001")
    umsatz(paypal, 2, "157.08", "", f"{RECHNUNG} · PayPal ERFUNDEN0002")
    bank = abbuchung(giro, 1, "-157.08")
    miete = abbuchung(giro, 2, "-157.08", name="Hausverwaltung Muster", zweck="Miete Lager")
    assert ausgleich.zuordnen(paypal) == 1 and ausgleich.bankseite() == 1
    bank.refresh_from_db()
    miete.refresh_from_db()
    assert (bank.ausgleich, bank.umbuchung, bank.stand) == (True, True, "uebergangen")
    assert (miete.ausgleich, miete.umbuchung) == (None, False)  # andere Abbuchung gleicher Höhe
    assert ausgleich.bankseite() == 0  # nichts doppelt


def test_abbuchung_auch_ohne_erkannte_gegenbuchung(paypal, giro):
    """Es genügt die Zahlung bei PayPal über denselben Betrag – auch wenn PayPal die Gegenbuchung
    anders beschriftet oder gar nicht ausweist."""
    umsatz(paypal, 1, "-42.50", "Musterladen GmbH", "Bestellung 4711 · PayPal ERFUNDEN0001")
    bank = abbuchung(giro, 1, "-42.50", name="Musterbank", zweck="PAYPAL *MUSTERLADEN Einkauf")
    assert ausgleich.bankseite() == 1
    bank.refresh_from_db()
    assert bank.ausgleich and bank.umbuchung


@pytest.mark.parametrize(("betrag", "name", "tage"), [
    ("-42.51", "PayPal Europe", 2),  # anderer Betrag
    ("-42.50", "Musterladen GmbH", 2),  # nicht von PayPal abgebucht
    ("-42.50", "PayPal Europe", 12),  # viel später
    ("-42.50", "PayPal Europe", -4),  # deutlich vor der Zahlung
    ("42.50", "PayPal Europe", 2),  # ein Eingang, keine Abbuchung
])  # fmt: skip
def test_was_keine_abbuchung_dazu_ist(paypal, giro, betrag, name, tage):
    umsatz(paypal, 1, "-42.50", "Musterladen GmbH", "Bestellung 4711 · PayPal ERFUNDEN0001")
    bank = abbuchung(giro, 1, betrag, name=name, tage=tage)
    assert ausgleich.bankseite() == 0
    bank.refresh_from_db()
    assert bank.ausgleich is None and not bank.umbuchung


def test_ohne_paypal_konto_bleibt_die_abbuchung_eine_ausgabe(giro):
    bank = abbuchung(giro, 1, "-42.50")
    assert ausgleich.bankseite() == 0
    bank.refresh_from_db()
    assert not bank.umbuchung


def test_eine_zahlung_deckt_nur_eine_abbuchung(paypal, giro):
    umsatz(paypal, 1, "-42.50", "Musterladen GmbH", "Bestellung 4711 · PayPal ERFUNDEN0001")
    umsatz(paypal, 2, "42.50", "", "Bestellung 4711 · PayPal ERFUNDEN0002")
    abbuchung(giro, 1, "-42.50")
    abbuchung(giro, 2, "-42.50", tage=3)
    assert ausgleich.bankseite() == 1


def test_abbuchung_von_hand_zuruecknehmen(admin_client, paypal, giro):
    umsatz(paypal, 1, "-42.50", "Musterladen GmbH", "Bestellung 4711 · PayPal ERFUNDEN0001")
    bank = abbuchung(giro, 1, "-42.50")
    ausgleich.bankseite()
    liste = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    aendern = reverse("bank:umsatz_aendern", args=[bank.pk])
    assert ">Gegenbuchung</span>" in liste and aendern in liste
    html = admin_client.get(aendern).content.decode()
    assert "Das ist keine Gegenbuchung" in html
    admin_client.post(reverse("bank:umsatz", args=[bank.pk]), {"stand": "uebergangen"})
    bank.refresh_from_db()
    assert (bank.ausgleich, bank.umbuchung, bank.stand) == (False, False, "uebergangen")
    # „Nein“ bleibt: der nächste Abruf erkennt sie nicht wieder
    assert ausgleich.bankseite() == 0
    assert "Das ist keine Gegenbuchung" not in admin_client.get(aendern).content.decode()


def test_auch_mit_von_hand_gesetzter_kategorie(paypal, giro):
    """Wer die Abbuchungen von PayPal schon einmal eingeordnet hat: Die Kategorie bleibt stehen,
    die Abbuchung zählt aber als Umbuchung nicht mehr in deren Summe."""
    from apps.bank import kategorien
    from apps.bank.models import Kategorie

    kat = Kategorie.objects.get_or_create(name="Bürobedarf")[0]
    umsatz(paypal, 1, "-42.50", "Musterladen GmbH", "Bestellung 4711 · PayPal ERFUNDEN0001")
    bank = abbuchung(giro, 1, "-42.50")
    kategorien.setzen(bank, kat, "Karla Kasse")
    assert ausgleich.bankseite() == 1
    bank.refresh_from_db()
    assert bank.umbuchung and bank.kategorie == kat


def test_abruf_des_bankkontos_stoesst_es_an(paypal, giro):
    umsatz(paypal, 1, "-42.50", "Musterladen GmbH", "Bestellung 4711 · PayPal ERFUNDEN0001")
    zeile = {"datum": "22.11.2026", "betrag": "-42.50", "name": "PayPal Europe S.a.r.l.",
             "iban": "LU89751000135104200E", "zweck": "PP.1234.PP Ihr Einkauf"}  # fmt: skip
    ablauf.einlesen(giro.zugang, {"umsaetze": {"7": [zeile]}})
    assert Umsatz.objects.get(konto=giro).ausgleich is True


def test_buchungsart_von_paypal_wird_gemerkt_und_gezeigt(admin_client, paypal):
    zeilen = [
        {"datum": "20.11.2026", "betrag": "-20.00", "name": "Musterladen GmbH", "iban": "",
         "zweck": "PayPal ERFUNDEN0001", "art": "T0006"},
        {"datum": "20.11.2026", "betrag": "20.00", "name": "", "iban": "",
         "zweck": "PayPal ERFUNDEN0002", "art": "T0300"},
    ]  # fmt: skip
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": zeilen}})
    gegen = Umsatz.objects.get(betrag__gt=0)
    assert gegen.buchungsart == "T0300" and gegen.ausgleich_zu.buchungsart == "T0006"
    assert ausgleich.art_text("T0300") == "Einzug vom Bankkonto auf das PayPal-Konto (T0300)"
    assert ausgleich.art_text("T9999") == "T9999" and ausgleich.art_text("") == ""
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[gegen.pk])).content.decode()
    assert "Gegenbuchung bei PayPal" in seite and "(T0300)" in seite
    # früher abgerufen, als es die Angabe noch nicht gab: beim nächsten Abruf nachgetragen
    Umsatz.objects.update(buchungsart="")
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": zeilen}})
    gegen.refresh_from_db()
    assert gegen.buchungsart == "T0300"
    # von Hand zurückgenommen: wieder eine eigene Zeile
    ablauf.bearbeiten(gegen, "offen", "Karla Kasse")
    gegen.refresh_from_db()
    assert gegen.ausgleich_zu is None


def test_abbuchung_der_bank_und_eingang_bei_paypal_werden_verknuepft(paypal, giro):
    umsatz(paypal, 1, "-20.00", "Laden", "PayPal E1")
    gegen = umsatz(paypal, 2, "20.00", "", "PayPal E2")
    ausgleich.zuordnen()
    bank = abbuchung(giro, 1, "-20.00")
    assert ausgleich.bankseite() == 1
    bank.refresh_from_db()
    gegen.refresh_from_db()
    assert bank.gegenbuchung == gegen and gegen.gegenbuchung == bank


def test_schon_erkannte_gegenbuchungen_werden_beim_update_verknuepft(paypal):
    """Die Migration 0038 verknüpft, was vor dem Update erkannt wurde – jede Zahlung nur einmal."""
    from importlib import import_module

    from django.apps import apps

    z1 = umsatz(paypal, 1, "-20.00", "Laden", "PayPal E1")
    z2 = umsatz(paypal, 2, "-20.00", "Laden", "PayPal E2")
    g1 = umsatz(paypal, 3, "20.00", "", "PayPal E3", ausgleich=True, umbuchung=True)
    g2 = umsatz(paypal, 4, "20.00", "", "PayPal E4", ausgleich=True, umbuchung=True)
    allein = umsatz(paypal, 5, "33.00", "", "PayPal E5", ausgleich=True, umbuchung=True)
    import_module("apps.bank.migrations.0038_paypal_ausgleich_verknuepfen").verknuepfen(apps, None)
    for u in (g1, g2, allein):
        u.refresh_from_db()
    assert {g1.ausgleich_zu_id, g2.ausgleich_zu_id} == {z1.pk, z2.pk}
    assert allein.ausgleich_zu is None


def test_gegenbuchung_mit_kurzer_rechnungsnummer(paypal):
    """Die Gegenbuchung trägt nur die Rechnungsnummer, die Zahlung beginnt mit der Mitteilung des
    Händlers: Die Texte fangen nicht gleich an, gehören aber zusammen."""
    zahlung = umsatz(paypal, 1, "-119.00", "Musterhandel GmbH",
                     "Kundennr.: 10042 · 56501 · PayPal ERFUNDEN0001")  # fmt: skip
    gegen = umsatz(paypal, 2, "119.00", "", "56501 · PayPal ERFUNDEN0002")
    assert ausgleich.zuordnen(paypal) == 1
    gegen.refresh_from_db()
    assert gegen.ausgleich_zu == zahlung and gegen.ausgleich


def test_eingang_mit_namen_nicht_nach_teilen(paypal):
    """Hat der Eingang einen Namen, ist er eine Zahlung von jemandem – nie nach Textteilen."""
    umsatz(paypal, 1, "-119.00", "Musterhandel GmbH",
           "Kundennr.: 10042 · 56501 · PayPal ERFUNDEN0001")  # fmt: skip
    eingang = umsatz(paypal, 2, "119.00", "Erika Beispiel", "56501 · PayPal ERFUNDEN0002")
    assert ausgleich.zuordnen(paypal) == 0
    eingang.refresh_from_db()
    assert eingang.ausgleich_zu is None and eingang.stand == "offen"


@pytest.mark.parametrize(("eingang", "zahlung"), [
    ({"bezug": "ERFUNDEN0001"}, {}),  # PayPal nennt die Zahlung
    ({"rechnung": "565001"}, {"rechnung": "565001"}),  # dieselbe Rechnungsnummer
])  # fmt: skip
def test_gegenbuchung_nach_angaben_von_paypal(paypal, eingang, zahlung):
    """Die Texte passen nicht – PayPal nennt den Zusammenhang selbst. Von zwei gleichen
    Zahlungen bekommt die genannte den Eingang, nicht die erste."""
    umsatz(paypal, 1, "-119.00", "Laden Beispiel", "PayPal ERFUNDEN0005",
           tag=TAG - dt.timedelta(days=1))  # fmt: skip
    richtig = umsatz(paypal, 2, "-119.00", "Musterhandel GmbH",
                     "Bestellung · PayPal ERFUNDEN0001", angaben=zahlung)  # fmt: skip
    gegen = umsatz(paypal, 3, "119.00", "", "Etwas anderes · PayPal ERFUNDEN0002",
                   angaben=eingang)  # fmt: skip
    assert ausgleich.zuordnen(paypal) == 1
    gegen.refresh_from_db()
    assert gegen.ausgleich_zu == richtig


def test_andere_rechnungsnummer_verbindet_nicht(paypal):
    umsatz(paypal, 1, "-119.00", "Musterhandel GmbH", "Bestellung · PayPal ERFUNDEN0001",
           angaben={"rechnung": "565001"})  # fmt: skip
    eingang = umsatz(paypal, 2, "119.00", "", "Etwas anderes · PayPal ERFUNDEN0002",
                     angaben={"rechnung": "565002", "bezug": "ERFUNDEN0007"})  # fmt: skip
    assert ausgleich.zuordnen(paypal) == 0
    eingang.refresh_from_db()
    assert eingang.ausgleich_zu is None


def test_angaben_von_paypal_gemerkt_nachgetragen_und_gezeigt(admin_client, paypal):
    zeilen = [
        {"datum": "20.11.2026", "betrag": "-119.00", "name": "Musterhandel GmbH", "iban": "",
         "zweck": "Kundennr.: 10042 · 565001 · PayPal ERFUNDEN0001", "art": "T0006",
         "angaben": {"rechnung": "565001", "artikel": ["2 × Kiste", "Versand"],
                     "lieferung": "Tafel Musterstadt, Beispielweg 1, 12345 Musterstadt"}},
        {"datum": "20.11.2026", "betrag": "119.00", "name": "", "iban": "",
         "zweck": "Etwas anderes · PayPal ERFUNDEN0002", "art": "T0300",
         "angaben": {"rechnung": "565001", "bezug": "ERFUNDEN0001"}},
    ]  # fmt: skip
    ohne = [{k: v for k, v in z.items() if k != "angaben"} for z in zeilen]
    # früher abgerufen, als es die Angaben noch nicht gab: nicht verbunden
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": ohne}})
    gegen = Umsatz.objects.get(betrag__gt=0)
    assert gegen.ausgleich_zu is None and gegen.angaben == {}
    # beim nächsten Abruf nachgetragen – keine Buchung doppelt, der Zweck bleibt, jetzt verbunden
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": zeilen}})
    assert Umsatz.objects.count() == 2
    gegen.refresh_from_db()
    zahlung = Umsatz.objects.get(betrag__lt=0)
    assert gegen.angaben["bezug"] == "ERFUNDEN0001" and gegen.ausgleich_zu == zahlung
    assert zahlung.zweck == zeilen[0]["zweck"] and zahlung.angaben["rechnung"] == "565001"
    # Angaben, die schon da sind, überschreibt ein späterer Abruf nicht
    zeilen[0]["angaben"] = {"rechnung": "anders"}
    ablauf.einlesen(paypal.zugang, {"umsaetze": {"1": zeilen}})
    zahlung.refresh_from_db()
    assert zahlung.angaben["rechnung"] == "565001"
    # Ändern-Seite der Zahlung: Rechnungsnummer, Artikel, Lieferung
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[zahlung.pk])).content.decode()
    for text in ("Rechnungsnummer", "565001", "2 × Kiste", "Versand", "Lieferung an",
                 "Beispielweg 1"):  # fmt: skip
        assert text in seite
    # Ändern-Seite der Gegenbuchung: Name und Text der Zahlung, zu der sie gehört
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[gegen.pk])).content.decode()
    assert "Gehört zur Zahlung" in seite and "Musterhandel GmbH" in seite
    assert "Kundennr.: 10042" in seite and "Lieferung an" not in seite
    # Liste der Gegenbuchungen: Name und Text der Zahlung stehen dabei
    liste = admin_client.get(reverse("bank:umsaetze"), {"kategorie": ausgleich.FILTER})
    assert "zur Zahlung an Musterhandel GmbH" in liste.content.decode()


def test_teilweise_vom_bankkonto(paypal):
    """Das Guthaben reichte nur für einen Teil: Der Eingang ist kleiner als die Zahlung."""
    zahlung = umsatz(paypal, 1, "-268.30", "Musterhandel GmbH", "565001 · PayPal ERFUNDEN0001")
    gegen = umsatz(paypal, 2, "143.80", "", "565001 · PayPal ERFUNDEN0002")
    assert ausgleich.zuordnen(paypal) == 1
    gegen.refresh_from_db()
    assert gegen.ausgleich_zu == zahlung and gegen.umbuchung and gegen.stand == "uebergangen"


def test_teilweise_ohne_text_nur_bei_einer_zahlung_am_tag(paypal):
    zahlung = umsatz(paypal, 1, "-268.30", "Musterhandel GmbH", "PayPal ERFUNDEN0001")
    gegen = umsatz(paypal, 2, "143.80", "–", "PayPal ERFUNDEN0002")
    assert ausgleich.zuordnen(paypal) == 1
    gegen.refresh_from_db()
    assert gegen.ausgleich_zu == zahlung
    # zwei größere Zahlungen am selben Tag: nicht zu entscheiden
    umsatz(paypal, 3, "-300.00", "Laden Beispiel", "PayPal ERFUNDEN0003")
    umsatz(paypal, 4, "-400.00", "Werkstatt Beispiel", "PayPal ERFUNDEN0004")
    offen = umsatz(paypal, 5, "50.00", "", "PayPal ERFUNDEN0005")
    assert ausgleich.zuordnen(paypal) == 0
    offen.refresh_from_db()
    assert offen.ausgleich_zu is None and offen.stand == "offen"


@pytest.mark.parametrize(("betrag", "name", "zweck", "tage"), [
    ("143.80", "Musterhandel GmbH", "565001 · PayPal ERFUNDEN0002", 0),  # Erstattung des Händlers
    ("143.80", "", "Anderer Text · PayPal ERFUNDEN0002", 0),  # Text steht nicht bei der Zahlung
    ("143.80", "", "PayPal ERFUNDEN0002", 1),  # ohne Text an einem anderen Tag
    ("300.00", "", "565001 · PayPal ERFUNDEN0002", 0),  # größer als die Zahlung
])  # fmt: skip
def test_was_kein_teilausgleich_ist(paypal, betrag, name, zweck, tage):
    umsatz(paypal, 1, "-268.30", "Musterhandel GmbH", "565001 · PayPal ERFUNDEN0001")
    eingang = umsatz(paypal, 2, betrag, name, zweck, tag=TAG + dt.timedelta(days=tage))
    assert ausgleich.zuordnen(paypal) == 0
    eingang.refresh_from_db()
    assert eingang.ausgleich_zu is None and eingang.stand == "offen"


def test_erstattung_mit_bezug_ist_keine_gegenbuchung(paypal):
    """Der Händler erstattet den ganzen Betrag: PayPal nennt die Zahlung als Bezug – es bleibt
    eine Einnahme, weil ein Name dabeisteht."""
    umsatz(paypal, 1, "-119.00", "Musterhandel GmbH", "565001 · PayPal ERFUNDEN0001")
    zurueck = umsatz(paypal, 2, "119.00", "Musterhandel GmbH", "Erstattung · PayPal ERFUNDEN0002",
                     angaben={"bezug": "ERFUNDEN0001", "rechnung": "565001"})  # fmt: skip
    assert ausgleich.zuordnen(paypal) == 0
    zurueck.refresh_from_db()
    assert zurueck.ausgleich_zu is None
