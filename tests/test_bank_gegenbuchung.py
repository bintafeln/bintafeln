"""Umbuchungen kennen ihre Gegenbuchung (ADR 0246, Nachtrag): beide Hälften sind verknüpft, die
Liste zeigt das andere Konto, ohne Gegenbuchung gibt es einen Filter und eine Wahl von Hand, und
der Finanzbericht warnt vor allem, was Einnahmen und Ausgaben doppelt zählen könnte."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import kasse, umbuchungen
from apps.bank.models import Bankkonto, Bankzugang, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)
LISTE = reverse("bank:umsaetze")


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
                                    iban="DE02120300000000202051")  # fmt: skip
    bar = Bankkonto.objects.create(bezeichnung="Barkasse")
    return giro, spar, bar


def umsatz(konto, nr, betrag, tage=0, **mehr):
    return Umsatz.objects.create(
        konto=konto, konto_name=konto.bezeichnung, schluessel=f"g{nr}",
        datum=TAG + dt.timedelta(days=tage), betrag=D(betrag), name=mehr.pop("name", "Muster"),
        zweck=mehr.pop("zweck", f"Text {nr}"),
        stand=mehr.pop("stand", "offen" if D(betrag) > 0 else "uebergangen"), **mehr,
    )  # fmt: skip


def neu(u):
    return Umsatz.objects.get(pk=u.pk)


def test_setzen_verknuepft_beide_haelften(konten):
    giro, spar, _ = konten
    aus = umsatz(giro, 1, "-500.00")
    ein = umsatz(spar, 2, "500.00", tage=2)
    assert umbuchungen.setzen(aus, "Admin").pk == ein.pk
    assert neu(aus).gegenbuchung_id == ein.pk and neu(ein).gegenbuchung_id == aus.pk
    assert neu(ein).umbuchung

    umbuchungen.aufheben(neu(aus), "Admin")
    for u in (aus, ein):
        u = neu(u)
        assert not u.umbuchung and u.gegenbuchung_id is None


def test_paaren_verbindet_schon_gekennzeichnete(konten):
    giro, spar, _ = konten
    aus = umsatz(giro, 1, "-80.00", umbuchung=True)
    ein = umsatz(spar, 2, "80.00", tage=1, umbuchung=True, stand="uebergangen")
    allein = umsatz(giro, 3, "-7.00", umbuchung=True)
    assert umbuchungen.paaren() == 1
    assert neu(aus).gegenbuchung_id == ein.pk and neu(ein).gegenbuchung_id == aus.pk
    assert list(umbuchungen.ohne_gegenbuchung()) == [allein]


def test_von_hand_verknuepfen_und_ablehnen(konten):
    giro, spar, bar = konten
    aus = umsatz(giro, 1, "-200.00", umbuchung=True)
    kategorie = Kategorie.objects.create(name="Bargeld Muster")
    ein = umsatz(bar, 2, "200.00", tage=12, kategorie=kategorie, stand="uebergangen")
    falsch = umsatz(spar, 3, "199.00", tage=1)
    assert ein in umbuchungen.kandidaten(aus) and falsch not in umbuchungen.kandidaten(aus)
    with pytest.raises(ValueError):
        umbuchungen.verknuepfen(aus, falsch, "Admin")
    umbuchungen.verknuepfen(aus, ein, "Admin")
    ein = neu(ein)
    assert ein.umbuchung and ein.kategorie_id is None and ein.gegenbuchung_id == aus.pk


def test_eingang_mit_geloeschter_spende_steht_zur_wahl(konten):
    """„Als Spende übernommen“, die Spende aber gelöscht: der Eingang ist die Gegenbuchung."""
    giro, spar, _bar = konten
    aus = umsatz(giro, 1, "-10000.00", umbuchung=True)
    ein = umsatz(spar, 2, "10000.00", tage=-2, stand="spende")  # Spende inzwischen gelöscht
    spaeter = umsatz(spar, 3, "10000.00", tage=31, stand="uebergangen")
    assert umbuchungen.kandidaten(aus) == [ein, spaeter]  # die nächstliegende zuerst
    umbuchungen.verknuepfen(aus, ein, "Admin")
    ein = neu(ein)
    assert ein.umbuchung and ein.stand == "uebergangen" and ein.gegenbuchung_id == aus.pk
    assert neu(aus).gegenbuchung_id == ein.pk


def test_echte_spende_steht_nicht_zur_wahl(konten):
    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende

    giro, spar, _bar = konten
    aus = umsatz(giro, 1, "-50.00", umbuchung=True)
    adresse = Adresse.objects.create(nachname="Beispiel", vorname="Erika")
    spende = Spende.objects.create(adresse=adresse, betrag=D("50.00"), datum=TAG)
    ein = umsatz(spar, 2, "50.00", stand="spende", spende=spende)
    assert umbuchungen.kandidaten(aus) == []
    with pytest.raises(ValueError):
        umbuchungen.verknuepfen(aus, ein, "Admin")


def test_extern_und_zurueck(konten):
    giro, _, _ = konten
    aus = umsatz(giro, 1, "-50.00", umbuchung=True)
    umbuchungen.extern(aus, True, "Admin")
    assert not umbuchungen.ohne_gegenbuchung().exists()
    umbuchungen.extern(neu(aus), False, "Admin")
    assert umbuchungen.ohne_gegenbuchung().exists()
    with pytest.raises(ValueError):
        umbuchungen.extern(umsatz(giro, 2, "-3.00"), True, "Admin")


def test_liste_zeigt_gegenbuchung_und_filter(admin_client, konten):
    giro, spar, _ = konten
    aus = umsatz(giro, 1, "-500.00")
    umsatz(spar, 2, "500.00", tage=1)
    umbuchungen.setzen(aus, "Admin")
    allein = umsatz(giro, 3, "-42.00", umbuchung=True, zweck="Allein Muster")
    seite = admin_client.get(LISTE).content.decode()
    assert "↔ Sparkonto, 21.11.2026" in seite and "ohne Gegenbuchung" in seite

    gefiltert = admin_client.get(LISTE, {"kategorie": umbuchungen.OHNE_WAHL}).content.decode()
    assert "Allein Muster" in gefiltert and "Text 1" not in gefiltert
    assert "Umbuchungen ohne Gegenbuchung" in gefiltert
    assert allein.pk


def test_seite_des_umsatzes_waehlen_und_extern(admin_client, konten):
    giro, _, bar = konten
    aus = umsatz(giro, 1, "-200.00", umbuchung=True)
    ein = umsatz(bar, 2, "200.00", tage=3, von_hand=True)
    adresse = reverse("bank:umsatz_aendern", args=[aus.pk])
    seite = admin_client.get(adresse).content.decode()
    assert "Gegenbuchung der Umbuchung" in seite and "Als Gegenbuchung verknüpfen" in seite

    ziel = reverse("bank:gegenbuchung", args=[aus.pk])
    antwort = admin_client.post(ziel, {"aktion": "waehlen", "anderer": ein.pk,
                                       "zurueck": adresse})  # fmt: skip
    assert antwort.status_code == 302 and antwort["Location"] == adresse
    assert neu(aus).gegenbuchung_id == ein.pk and neu(ein).umbuchung

    # fremde Rückkehr-Adresse wird nicht befolgt
    andere = umsatz(giro, 3, "-9.00", umbuchung=True)
    antwort = admin_client.post(
        reverse("bank:gegenbuchung", args=[andere.pk]),
        {"aktion": "extern", "zurueck": "https://beispiel.invalid/"},
    )
    assert antwort["Location"] == reverse("bank:umsatz_aendern", args=[andere.pk])
    assert neu(andere).gegenbuchung_extern
    admin_client.post(reverse("bank:gegenbuchung", args=[andere.pk]), {"aktion": "nicht_extern"})
    assert not neu(andere).gegenbuchung_extern


def test_falsche_wahl_meldet_fehler(admin_client, konten):
    giro, spar, _ = konten
    aus = umsatz(giro, 1, "-200.00", umbuchung=True)
    falsch = umsatz(spar, 2, "150.00")
    antwort = admin_client.post(
        reverse("bank:gegenbuchung", args=[aus.pk]),
        {"aktion": "waehlen", "anderer": falsch.pk},
        follow=True,
    )
    assert "passt nicht als Gegenbuchung" in antwort.content.decode()
    assert neu(aus).gegenbuchung_id is None


def test_kassenbuchung_als_umbuchung_findet_die_gegenbuchung(konten):
    giro, _, bar = konten
    abhebung = umsatz(giro, 1, "-300.00")
    eingang = kasse.buchen(bar, TAG, D("300.00"), "Bank", "Bargeld geholt", "Admin",
                           umbuchung=True)  # fmt: skip
    assert neu(eingang).gegenbuchung_id == abhebung.pk
    assert neu(abhebung).umbuchung and neu(abhebung).gegenbuchung_id == eingang.pk

    kasse.aendern(neu(eingang), TAG, D("300.00"), "Bank", "Bargeld geholt", "Admin")
    assert neu(eingang).gegenbuchung_id is None and neu(abhebung).gegenbuchung_id is None


def test_moegliche_umbuchungen(konten):
    giro, spar, _ = konten
    aus = umsatz(giro, 1, "-120.00")
    ein = umsatz(spar, 2, "120.00", tage=3)
    umsatz(giro, 3, "-60.00")
    umsatz(spar, 4, "60.00", tage=9)  # zu weit auseinander
    umsatz(giro, 5, "-30.00")
    umsatz(spar, 6, "30.00", zweck="Spende Muster")  # eine Spende ist nie Umbuchung
    umsatz(giro, 7, "-15.00")
    umsatz(giro, 8, "15.00")  # dasselbe Konto
    paare = umbuchungen.moegliche(dt.date(2026, 1, 1), dt.date(2026, 12, 31))
    assert [(a.pk, e.pk) for a, e in paare] == [(aus.pk, ein.pk)]
    assert umbuchungen.moegliche(dt.date(2025, 1, 1), dt.date(2025, 12, 31)) == []


def test_finanzbericht_warnt(admin_client, konten):
    giro, spar, _ = konten
    adresse = reverse("bank:finanzbericht")
    umsatz(giro, 1, "-10.00", kategorie=Kategorie.objects.create(name="Muster"))
    assert (
        "finanzbericht-umbuchungen"
        not in admin_client.get(adresse, {"jahr": 2026}).content.decode()
    )

    umsatz(giro, 2, "-120.00")
    umsatz(spar, 3, "120.00", tage=1)
    umsatz(giro, 4, "-42.00", umbuchung=True)
    seite = admin_client.get(adresse, {"jahr": 2026}).content.decode()
    assert "finanzbericht-umbuchungen" in seite
    assert "1 Umbuchung ohne Gegenbuchung" in seite
    assert "kategorie=umbuchung_ohne&amp;von=2026-01-01&amp;bis=2026-12-31" in seite
    assert "1 mögliche Umbuchung, die nicht gekennzeichnet" in seite
    assert "Sparkonto, 21.11.2026" in seite


def test_ansicht_braucht_recht(client, benutzer_mit_rolle, anmelden, konten):
    giro, _, _ = konten
    aus = umsatz(giro, 1, "-9.00", umbuchung=True)
    anmelden(client, benutzer_mit_rolle("Verteilung"))
    antwort = client.post(reverse("bank:gegenbuchung", args=[aus.pk]), {"aktion": "extern"})
    assert antwort.status_code in (302, 403)
    assert not neu(aus).gegenbuchung_extern


def test_moegliche_umbuchung_ist_keine(admin_client, konten):
    """Von Hand „Keine Umbuchung“: Die Warnung kommt nicht wieder, sonst ändert sich nichts."""
    giro, spar, _ = konten
    kat = Kategorie.objects.create(name="Muster")
    aus = umsatz(giro, 1, "-120.00", kategorie=kat)
    ein = umsatz(spar, 2, "120.00", tage=1)
    adresse = reverse("bank:finanzbericht")
    ziel = reverse("bank:finanzbericht_keine_umbuchung")
    assert "Keine Umbuchung</button>" in admin_client.get(adresse, {"jahr": 2026}).content.decode()
    antwort = admin_client.post(ziel, {"jahr": "2026", "aus": aus.pk, "ein": ein.pk}, follow=True)
    seite = antwort.content.decode()
    assert "Gemerkt: keine Umbuchung." in seite and "finanzbericht-umbuchungen" not in seite
    aus.refresh_from_db()
    ein.refresh_from_db()
    assert aus.ausgleich is False and ein.ausgleich is False
    assert aus.kategorie == kat and not aus.umbuchung and ein.stand == "offen"
    assert umbuchungen.moegliche(dt.date(2026, 1, 1), dt.date(2026, 12, 31)) == []
    # doch eine Umbuchung: von Hand über die Kategorie geht es weiter
    umbuchungen.setzen(ein, "Karla Kasse")
    ein.refresh_from_db()
    assert ein.umbuchung and ein.ausgleich is None
    # eine gekennzeichnete Umbuchung lässt sich so nicht abwählen; Unsinn wird abgewiesen
    antwort = admin_client.post(ziel, {"jahr": "2026", "aus": aus.pk, "ein": ein.pk}, follow=True)
    assert "als Umbuchung gekennzeichnet" in antwort.content.decode()
    antwort = admin_client.post(reverse("bank:finanzbericht_keine_umbuchung"),
                                {"aus": "x", "ein": "0"}, follow=True)  # fmt: skip
    assert "gibt es nicht mehr" in antwort.content.decode()
