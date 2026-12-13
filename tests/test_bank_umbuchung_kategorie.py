"""Umbuchung als Kategorie (ADR 0246): wählbar wie eine Kategorie, die Gegenbuchung im anderen
Konto kommt mit; nach dem Abruf von selbst für Umsätze von einer eigenen IBAN."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import ablauf, ausgleich, umbuchungen
from apps.bank.models import Bankkonto, Bankzugang, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)
IBAN_SPAR = "DE02120300000000202051"


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def konten(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678",
                                       anmeldename="erfunden", stand="fertig")  # fmt: skip
    giro = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Girokonto",
                                    iban="DE89370400440532013000")  # fmt: skip
    spar = Bankkonto.objects.create(zugang=zugang, aq_id="2", bezeichnung="Sparkonto",
                                    iban=IBAN_SPAR)  # fmt: skip
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse")
    return giro, spar, kasse


def umsatz(konto, nr, betrag, name="Muster", tage=0, **mehr):
    return Umsatz.objects.create(
        konto=konto, konto_name=konto.bezeichnung, schluessel=f"u{nr}",
        datum=TAG + dt.timedelta(days=tage), betrag=D(betrag), name=name,
        zweck=mehr.pop("zweck", f"Text {nr}"),
        stand=mehr.pop("stand", "offen" if D(betrag) > 0 else "uebergangen"), **mehr,
    )  # fmt: skip


def test_setzen_kennzeichnet_auch_die_gegenbuchung(admin_client, konten):
    giro, _, kasse = konten
    einzahlung = umsatz(giro, 1, "200.00", "Bareinzahlung")
    bar = umsatz(kasse, 2, "-200.00", "Bank", tage=1, von_hand=True)
    fremd = umsatz(kasse, 3, "-200.00", "Laden", tage=9, von_hand=True)  # zu weit weg
    spende = umsatz(kasse, 4, "200.00", "Erika", zweck="Spende")
    zurueck = reverse("bank:umsaetze")
    antwort = admin_client.post(reverse("bank:kategorie_setzen", args=[einzahlung.pk]),
                                {"kategorie": "umbuchung", "zurueck": zurueck},
                                follow=True)  # fmt: skip
    for u in (einzahlung, bar, fremd, spende):
        u.refresh_from_db()
    assert einzahlung.umbuchung and einzahlung.stand == "uebergangen"
    assert bar.umbuchung and not fremd.umbuchung and not spende.umbuchung
    html = antwort.content.decode()
    assert "die Gegenbuchung im Konto „Barkasse“ vom 21.11.2026 ebenso" in html
    assert '<span class="kategorie-fest" title="Geld zwischen eigenen Konten' in html
    # Filter: nur Umbuchungen; „ohne Kategorie“ zeigt sie nicht mehr
    seite = admin_client.get(zurueck, {"kategorie": "umbuchung", "stand": "alle"}).context["seite"]
    assert {u.pk for u in seite} == {einzahlung.pk, bar.pk}
    ohne = admin_client.get(zurueck, {"kategorie": "ohne", "stand": "alle"}).context["seite"]
    assert einzahlung.pk not in {u.pk for u in ohne}
    # zurück über eine andere Kategorie: beide wieder normal, der Eingang ist wieder offen
    kat = Kategorie.objects.create(name="Muster-Einnahmen")
    admin_client.post(reverse("bank:kategorie_setzen", args=[einzahlung.pk]),
                      {"kategorie": kat.pk, "zurueck": zurueck})  # fmt: skip
    einzahlung.refresh_from_db()
    bar.refresh_from_db()
    assert not einzahlung.umbuchung and einzahlung.kategorie == kat
    assert not bar.umbuchung


def test_ohne_gegenbuchung_und_keine_spende(admin_client, konten):
    giro, _, _ = konten
    u = umsatz(giro, 1, "-50.00")
    assert umbuchungen.setzen(u, "Karla") is None
    u.refresh_from_db()
    assert u.umbuchung and u.stand == "uebergangen"
    umbuchungen.aufheben(u, "Karla")
    u.refresh_from_db()
    assert not u.umbuchung
    s = umsatz(giro, 2, "50.00", stand="spende")
    with pytest.raises(ValueError):
        umbuchungen.setzen(s, "Karla")
    antwort = admin_client.post(reverse("bank:kategorie_setzen", args=[s.pk]),
                                {"kategorie": "umbuchung"}, follow=True)  # fmt: skip
    assert "keine Umbuchung" in antwort.content.decode()
    s.refresh_from_db()
    assert not s.umbuchung


def test_auswahl_in_liste_und_aendern_seite(admin_client, konten):
    giro, _, _ = konten
    u = umsatz(giro, 1, "-30.00")
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert '<option value="umbuchung">Umbuchung zwischen eigenen Konten</option>' in html
    umbuchungen.setzen(u, "Karla")
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[u.pk])).content.decode()
    assert '<option value="umbuchung" selected>' in seite
    # „– keine –“ nimmt es zurück
    admin_client.post(reverse("bank:kategorie_setzen", args=[u.pk]), {"kategorie": ""})
    u.refresh_from_db()
    assert not u.umbuchung


def test_nach_dem_abruf_von_der_eigenen_iban(konten):
    giro, spar, _ = konten
    rueck = umsatz(spar, 9, "-500.00", "Tafel")
    ablauf.einlesen(giro.zugang, {"umsaetze": {"1": [
        {"datum": "20.11.2026", "betrag": "500.00", "name": "Muster", "iban": IBAN_SPAR,
         "zweck": "Übertrag"},
        {"datum": "20.11.2026", "betrag": "500.00", "name": "Muster", "iban": "DE00999",
         "zweck": "Rechnung"},
    ]}})  # fmt: skip
    eigen = Umsatz.objects.get(iban=IBAN_SPAR)
    fremd = Umsatz.objects.get(iban="DE00999")
    rueck.refresh_from_db()
    assert eigen.umbuchung and eigen.bearbeitet_von == umbuchungen.WER
    assert rueck.umbuchung and not fremd.umbuchung
    assert umbuchungen.erkennen() == 0  # nichts doppelt


def test_paypal_gegenbuchung_von_hand_keine_spende(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, art="paypal", name="PayPal",
                                       anmeldename="erfundene-id", stand="fertig")  # fmt: skip
    paypal = Bankkonto.objects.create(zugang=zugang, aq_id="1", nummer="PayPal",
                                      bezeichnung="PayPal")  # fmt: skip
    umsatz(paypal, 1, "-15.00", "Mustertelefon GmbH", zweck="Rechnung 0815 · PayPal E1")
    gegen = umsatz(paypal, 2, "15.00", "", zweck="Rechnung 0815 · PayPal E2")
    ablauf.bearbeiten(gegen, "uebergangen", "Karla Kasse")  # von Hand „keine Spende“
    assert ausgleich.zuordnen(paypal) == 1
    gegen.refresh_from_db()
    assert gegen.ausgleich and gegen.umbuchung and gegen.bearbeitet_von == "Karla Kasse"
    # mit Kategorie hat jemand anders entschieden – bleibt
    k = umsatz(paypal, 3, "-9.00", "Muster", zweck="Bestellung 4711 · PayPal E3")
    g = umsatz(paypal, 4, "9.00", "", zweck="Bestellung 4711 · PayPal E4", stand="uebergangen",
               kategorie=Kategorie.objects.create(name="Erstattung"))  # fmt: skip
    assert k and ausgleich.zuordnen(paypal) == 0
    g.refresh_from_db()
    assert not g.ausgleich


def test_gegenbuchung_in_mehreren_buchungen(admin_client, konten):
    """Die andere Bank führt den Betrag in mehreren Buchungen: von Hand zusammen verknüpfen."""
    from apps.bank import umbuchungen

    giro, _, kasse = konten
    aus = umsatz(kasse, 1, "-281.50", "Bank", von_hand=True, umbuchung=True)
    a = umsatz(giro, 2, "26.50", "Bareinzahlung", umbuchung=True, stand="uebergangen")
    b = umsatz(giro, 3, "24.00", "Bareinzahlung", umbuchung=True, stand="uebergangen")
    c = umsatz(giro, 4, "218.00", "Bareinzahlung", tage=1)
    d = umsatz(giro, 5, "13.00", "Bareinzahlung", tage=1)
    fremd = umsatz(giro, 6, "10.00", "Erika Beispiel", tage=2)
    spende = umsatz(giro, 7, "20.00", "Erika Beispiel", zweck="Spende", stand="spende")
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[aus.pk]))
    wahl = {k.pk: k.vorgeschlagen for k in seite.context["gegen_mehrere"]}
    # schon als Umbuchung gekennzeichnet sind nur zwei – erst alle nahen zusammen ergeben den Betrag
    assert wahl == {a.pk: True, b.pk: True, c.pk: True, d.pk: True, fremd.pk: False}
    assert spende.pk not in wahl and "in mehreren Buchungen" in seite.content.decode()
    adresse = reverse("bank:gegenbuchung", args=[aus.pk])
    # Summe stimmt nicht: nichts wird verknüpft
    antwort = admin_client.post(adresse, {"aktion": "mehrere", "teil": [a.pk, b.pk]}, follow=True)
    assert "ergeben zusammen 50,50 €, nicht 281,50 €" in antwort.content.decode()
    aus.refresh_from_db()
    assert aus.gegenbuchung is None
    antwort = admin_client.post(
        adresse, {"aktion": "mehrere", "teil": [a.pk, b.pk, c.pk, d.pk]}, follow=True
    )
    html = antwort.content.decode()
    assert "Mit 4 Buchungen verknüpft." in html and "4 Buchungen im anderen Konto" in html
    for u in (aus, a, b, c, d, fremd):
        u.refresh_from_db()
    assert {u.gegenbuchung for u in (a, b, c, d)} == {aus} and aus.gegenbuchung == a
    assert c.umbuchung and c.stand == "uebergangen" and not fremd.umbuchung
    assert not umbuchungen.ohne_gegenbuchung().exists()
    liste = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert "und 3 weitere" in liste and ">ohne Gegenbuchung</span>" not in liste
    # ein Teil ist doch keine Umbuchung: Dann ist es bei allen keine mehr
    kat = Kategorie.objects.create(name="Muster-Einnahmen")
    admin_client.post(reverse("bank:kategorie_setzen", args=[d.pk]),
                      {"kategorie": kat.pk, "zurueck": reverse("bank:umsaetze")})  # fmt: skip
    for u in (aus, a, b, c, d):
        u.refresh_from_db()
        assert not u.umbuchung and u.gegenbuchung is None
    assert d.kategorie == kat


def test_teil_zeigt_auf_die_groessere_buchung(admin_client, konten):
    giro, _, kasse = konten
    aus = umsatz(kasse, 1, "-281.50", "Bank", von_hand=True, umbuchung=True)
    teil = umsatz(giro, 2, "26.50", "Bareinzahlung", umbuchung=True, stand="uebergangen")
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[teil.pk]))
    assert seite.context["gegen_groessere"] == [aus]
    assert "nur ein Teil einer größeren Umbuchung" in seite.content.decode()


def test_mehrdeutige_summe_wird_nicht_vorgeschlagen(konten):
    from apps.bank import umbuchungen

    giro, _, kasse = konten
    aus = umsatz(kasse, 1, "-30.00", "Bank", von_hand=True, umbuchung=True)
    for nr in (2, 3, 4):  # je zwei von dreien ergeben den Betrag
        umsatz(giro, nr, "15.00", "Bareinzahlung")
    liste = umbuchungen.teil_kandidaten(aus)
    assert len(liste) == 3 and umbuchungen.teil_vorschlag(aus, liste) == set()
    with pytest.raises(ValueError, match="mindestens zwei"):
        umbuchungen.verknuepfen_mehrere(aus, liste[:1], "Karla Kasse")
