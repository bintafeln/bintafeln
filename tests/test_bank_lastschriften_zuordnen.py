"""Sammelbuchung auf dem Konto den eingereichten Lastschriften zuordnen (ADR 0199, Schritt 3).
Alle Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import auswahl, kategorien, sammel
from apps.bank import lastschrift_eingang as le
from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.models import (
    Bankkonto,
    Kategorie,
    Kategorieteil,
    Lastschriftlauf,
    Lastschriftposten,
    Umsatz,
)
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.konten import rollen
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
FAELLIG = dt.date(2026, 11, 2)
ZAHLER = (("Anna", "Abel", "10.00"), ("Bert", "Bauer", "15.00"), ("Cora", "Conrad", "25.00"))


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def konto():
    return Bankkonto.objects.create(bezeichnung="Girokonto", iban="DE89370400440532013000")


def _lauf(konto, faellig=FAELLIG, stand="eingereicht", zahler=ZAHLER):
    lauf = Lastschriftlauf.objects.create(faellig_am=faellig, glaeubiger_id="DE98ZZZ09999999999",
                                          stand=stand, konto=konto)  # fmt: skip
    for vorname, nachname, betrag in zahler:
        a, _ = Adresse.objects.get_or_create(art="person", vorname=vorname, nachname=nachname)
        Lastschriftposten.objects.create(
            lauf=lauf, adresse=a, name=a.name, iban="DE02120300000000202051",
            mandatsreferenz=f"BT-{a.pk}", mandat_datum=dt.date(2025, 1, 1),
            betrag=Decimal(betrag), zweck="Spende November 2026",
        )  # fmt: skip
    return lauf


@pytest.fixture
def lauf(konto):
    return _lauf(konto)


def _eingang(konto, betrag="50.00", datum=FAELLIG, schluessel="u1", **mehr):
    mehr.setdefault("zweck", "SEPA Sammler")
    return Umsatz.objects.create(
        konto=konto, schluessel=schluessel, datum=datum, betrag=Decimal(betrag), **mehr
    )


def _pks(lauf):
    return [p.pk for p in lauf.posten.all()]


def test_vorschlag_nur_wenn_betrag_tag_konto_und_anzahl_passen(konto, lauf):
    anderes = Bankkonto.objects.create(bezeichnung="Sparkonto", iban="DE02120300000000202051")
    zweitzugang = Bankkonto.objects.create(bezeichnung="Giro", iban="DE89 3704 0044 0532 0130 00")
    tag = dt.timedelta(days=1)

    def passt(**mehr):
        k = mehr.pop("auf", konto)
        u = _eingang(k, schluessel=str(Umsatz.objects.count()), **mehr)
        return [o.lauf for o in le.passende(u)] == [lauf]

    assert passt() and passt(auf=zweitzugang) and passt(zweck="ANZAHL 3")
    assert passt(datum=FAELLIG - 3 * tag) and passt(datum=FAELLIG + 14 * tag)
    assert not passt(datum=FAELLIG - 4 * tag) and not passt(datum=FAELLIG + 15 * tag)
    assert not passt(betrag="49.99") and not passt(betrag="-50.00")
    assert not passt(auf=anderes) and not passt(zweck="ANZAHL 4")
    assert not passt(umbuchung=True)
    for stand in ("entwurf", "laeuft", "fehler"):
        Lastschriftlauf.objects.update(stand=stand)
        assert not passt(), stand


def test_zuordnen_und_zuruecknehmen(admin, konto, lauf):
    cora = Adresse.objects.get(nachname="Conrad")
    vorhanden = Spende.objects.create(art="geld", adresse=cora, datum=FAELLIG,
                                      betrag=Decimal("25.00"))  # fmt: skip
    k = Kategorie.objects.create(name="Beispiel")
    am = FAELLIG + dt.timedelta(days=1)
    u = _eingang(konto, datum=am, kategorie=k, stand="uebergangen")
    assert le.eingaenge_zum(lauf) == [u]
    assert le.zuordnen(u, lauf, _pks(lauf), "karla") == (2, 1, 0)
    u.refresh_from_db()
    assert u.stand == "spende" and u.kategorie is None and u.teile.count() == 3
    assert {t.posten.name for t in u.teile.all()} == {t.name for t in u.teile.all()}
    anna = Spende.objects.get(adresse__nachname="Abel")
    assert (anna.betrag, anna.datum) == (Decimal("10.00"), u.datum)
    assert (anna.zahlungsweg, anna.zweck) == ("Lastschrift", "Spende November 2026")
    assert Spende.objects.filter(adresse=cora).get() == vorhanden
    # erledigt: der Lauf steht nicht mehr zur Wahl, auch nicht für einen zweiten Eingang
    zweiter = _eingang(konto, schluessel="u2")
    assert not le.offene_laeufe() and not le.passende(zweiter) and not le.eingaenge_zum(lauf)
    with pytest.raises(BankFehler):
        le.zuordnen(zweiter, lauf, _pks(lauf), "karla")
    with pytest.raises(BankFehler):
        le.zuordnen(u, lauf, _pks(lauf), "karla")
    assert Spende.objects.count() == 3
    # zurücknehmen: alles wieder offen, die vorhandene Spende bleibt
    sammel.zuruecknehmen(u, admin)
    u.refresh_from_db()
    assert u.stand == "offen" and list(Spende.objects.all()) == [vorhanden]
    assert [o.lauf for o in le.passende(u)] == [lauf]


def test_nur_bei_genauer_summe_und_teilweise_ausgefuehrt(konto, lauf):
    """Die Bank hat eine Lastschrift nicht ausgeführt: ohne Haken stimmt die Summe, sie bleibt
    offen und passt später zu ihrem eigenen Eingang."""
    u = _eingang(konto, "40.00")
    assert le.passende(u) == [] and [o.lauf for o in le.zur_wahl(u)] == [lauf]
    with pytest.raises(BankFehler, match="Summe genau stimmt"):
        le.zuordnen(u, lauf, _pks(lauf), "karla")
    assert not Spende.objects.exists()
    bert = lauf.posten.get(betrag=Decimal("15.00"))
    u.betrag = Decimal("35.00")
    u.save()
    le.zuordnen(u, lauf, [p for p in _pks(lauf) if p != bert.pk], "karla")
    assert list(le.offene_posten(lauf)) == [bert]
    spaeter = _eingang(konto, "15.00", schluessel="u2")
    assert [o.lauf for o in le.passende(spaeter)] == [lauf]


def test_ohne_adresse_keine_spende(konto, lauf):
    Lastschriftposten.objects.filter(betrag=Decimal("10.00")).update(adresse=None)
    u = _eingang(konto)
    assert le.zuordnen(u, lauf, _pks(lauf), "karla") == (2, 0, 1)
    assert u.teile.count() == 3 and Spende.objects.count() == 2


def test_nicht_bei_aufgeteiltem_umsatz(konto, lauf):
    u = _eingang(konto)
    k = Kategorie.objects.create(name="Beispiel")
    Kategorieteil.objects.create(umsatz=u, kategorie=k, betrag=u.betrag)
    assert not le.passende(u)
    with pytest.raises(BankFehler):
        le.zuordnen(u, lauf, _pks(lauf), "karla")


def test_sammelbuchung_wird_nie_von_selbst_zu_etwas_anderem(konto, lauf):
    """Mit „Spende“ im Zweck und bekanntem Namen wäre der Eingang sonst die Spende einer Person."""
    u = _eingang(konto, name="Anna Abel", zweck="Spende November")
    for vorrat in (None, bankspenden.Vorrat()):
        p = bankspenden.pruefen_eindeutig(u, vorrat)
        assert p.adresse is None and "Lastschriften" in p.grund
    assert auswahl.zeilen()[0] == []
    k = Kategorie.objects.create(name="Erstattung Beispiel")
    _eingang(konto, "7.00", schluessel="alt", name="Musterbank", kategorie=k)
    Umsatz.objects.filter(pk=u.pk).update(name="Musterbank", zweck="Sammler")
    assert kategorien.lernen(Umsatz.objects.filter(pk=u.pk)) == 0
    Lastschriftlauf.objects.update(stand="entwurf")
    assert kategorien.lernen(Umsatz.objects.filter(pk=u.pk)) == 1


def test_seiten_von_der_liste_bis_zum_lauf(admin_client, konto, lauf):
    u = _eingang(konto, zweck="ANZAHL 3")
    seite = reverse("bank:lastschriften_zuordnen", args=[u.pk])
    seite_lauf = reverse("bank:lastschriftlauf", args=[lauf.pk])
    assert seite in admin_client.get(reverse("bank:umsaetze")).content.decode()
    assert seite in admin_client.get(seite_lauf).content.decode()
    assert seite in admin_client.get(
        reverse("bank:sammellastschrift", args=[u.pk])).content.decode()  # fmt: skip
    laeufe = reverse("bank:lastschriften")
    assert "noch nicht zugeordnet" in admin_client.get(laeufe).content.decode()
    html = admin_client.get(seite).content.decode()
    assert "passt genau" in html and "stimmt genau" in html and html.count(" checked") == 3
    daten = {"lauf": lauf.pk, "aktion": "zuordnen", "posten": _pks(lauf)}
    html = admin_client.post(seite, daten | {"posten": _pks(lauf)[:2]}).content.decode()
    assert "nur, wenn die Summe genau stimmt" in html and html.count(" checked") == 2
    antwort = admin_client.post(seite, daten, follow=True)
    html = antwort.content.decode()
    assert "Zugeordnet: 3 Spenden angelegt." in html and seite_lauf in html
    html = admin_client.get(seite_lauf).content.decode()
    assert "Eingang vom 02.11.2026" in html and html.count(">ansehen</a>") == 4
    assert "noch nicht zugeordnet" not in admin_client.get(laeufe).content.decode()
    # ein zugeordneter Lauf lässt sich nicht löschen, nach dem Zurücknehmen schon
    admin_client.post(seite_lauf, {"aktion": "verwerfen"})
    assert Lastschriftlauf.objects.exists()
    admin_client.post(reverse("bank:sammellastschrift", args=[u.pk]))
    assert PapierkorbEintrag.objects.filter(art="Spenden").exists() and not Spende.objects.exists()
    admin_client.post(seite_lauf, {"aktion": "verwerfen"})
    assert not Lastschriftlauf.objects.exists()


def test_mehrere_passende_laeufe_nichts_vorgewaehlt(admin_client, konto, lauf):
    zweiter = _lauf(konto, FAELLIG + dt.timedelta(days=2))
    u = _eingang(konto, datum=FAELLIG + dt.timedelta(days=3))
    seite = reverse("bank:lastschriften_zuordnen", args=[u.pk])
    html = admin_client.get(seite).content.decode()
    assert "Mehrere Läufe passen" in html and 'name="posten"' not in html
    html = admin_client.get(seite, {"lauf": zweiter.pk}).content.decode()
    assert html.count('name="posten"') == 3 and "Mehrere Läufe passen" not in html


def test_rechte(client, anmelden, benutzer_mit_rolle, recht_geben, konto, lauf):
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    u = _eingang(konto)
    seite = reverse("bank:lastschriften_zuordnen", args=[u.pk])
    recht_geben(rollen.BUERO, "bank.umsaetze", "spenden.erfassen")
    assert client.get(seite).status_code == 403
    assert seite not in client.get(reverse("bank:umsaetze")).content.decode()
    recht_geben(rollen.BUERO, "bank.lastschriften")
    assert client.get(seite).status_code == 200
    client.post(seite, {"lauf": lauf.pk, "aktion": "zuordnen", "posten": _pks(lauf)})
    # ohne „adressen.bankdaten“: die eigene Zuordnung ansehen und zurücknehmen geht, Abos nicht
    teile = reverse("bank:sammellastschrift", args=[u.pk])
    assert teile in client.get(reverse("bank:umsaetze")).content.decode()
    assert client.get(teile).status_code == 200
    assert client.post(teile).url == reverse("bank:umsaetze")
    assert not Spende.objects.exists() and client.get(teile).status_code == 403
