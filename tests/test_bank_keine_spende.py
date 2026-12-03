"""Kontoumsätze: Ein Eingang, der als „keine Spende“ eingeordnet ist, hat in der Liste keine
Knöpfe mehr. Zurück zu „offen“ geht nur noch über die Ändern-Seite."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def eingang():
    return Umsatz.objects.create(schluessel="e1", datum=TAG, betrag=D("40.00"),
                                 name="Erika Beispiel", zweck="Erstattung Porto",
                                 konto_name="Girokonto")  # fmt: skip


def _zeile(html, zweck="Erstattung Porto"):
    start = html.index(zweck)
    return html[start : html.index("</tr>", start)]


def test_offen_zeigt_beide_knoepfe(admin_client, eingang):
    zeile = _zeile(admin_client.get(LISTE, {"stand": "alle"}).content.decode())
    assert reverse("bank:spende", args=[eingang.pk]) in zeile and ">Keine Spende</button>" in zeile
    assert reverse("bank:umsatz_aendern", args=[eingang.pk]) in zeile  # „ändern“ hat jede Zeile


def test_keine_spende_ohne_knoepfe_nur_aendern(admin_client, eingang):
    admin_client.post(reverse("bank:umsatz", args=[eingang.pk]), {"stand": "uebergangen"})
    zeile = _zeile(admin_client.get(LISTE, {"stand": "alle"}).content.decode())
    assert reverse("bank:spende", args=[eingang.pk]) not in zeile  # kein „Als Spende“
    assert "Zurück zu" not in zeile and ">Keine Spende</button>" not in zeile
    assert reverse("bank:umsatz_aendern", args=[eingang.pk]) in zeile and ">ändern</a>" in zeile
    assert "löschen</button>" not in zeile  # gelöscht wird nur auf der Seite des Umsatzes


def test_zurueck_zu_offen_ueber_die_aendern_seite(admin_client, eingang):
    admin_client.post(reverse("bank:umsatz", args=[eingang.pk]), {"stand": "uebergangen"})
    seite = reverse("bank:umsatz_aendern", args=[eingang.pk])
    gefiltert = LISTE + "?stand=uebergangen"
    html = admin_client.get(seite, {"zurueck": gefiltert}).content.decode()
    assert "Erstattung Porto" in html and "Doch eine Spende: zurück zu „offen“" in html
    assert 'name="zurueck" value="/bank/?stand=uebergangen"' in html
    antwort = admin_client.post(reverse("bank:umsatz", args=[eingang.pk]),
                                {"stand": "offen", "zurueck": gefiltert})  # fmt: skip
    assert antwort.status_code == 302 and antwort["Location"] == gefiltert
    eingang.refresh_from_db()
    assert eingang.stand == "offen"
    # wieder offen: die Knöpfe sind zurück, auf der Ändern-Seite gibt es nichts mehr zu tun
    zeile = _zeile(admin_client.get(LISTE, {"stand": "alle"}).content.decode())
    assert reverse("bank:spende", args=[eingang.pk]) in zeile
    assert "Doch eine Spende" not in admin_client.get(seite).content.decode()
    # eine fremde Rücksprungadresse wird nicht übernommen
    html = admin_client.get(seite, {"zurueck": "https://boese.example/"}).content.decode()
    assert "boese.example" not in html


def test_mit_kategorie_und_ausgang_kein_zurueck_zu_offen(admin_client, eingang):
    kat = Kategorie.objects.get_or_create(name="Erstattungen")[0]
    Umsatz.objects.filter(pk=eingang.pk).update(stand="uebergangen", kategorie=kat)
    ausgang = Umsatz.objects.create(schluessel="a1", datum=TAG, betrag=D("-12.00"),
                                    zweck="Abschlag Strom", stand="uebergangen")  # fmt: skip
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    # „ändern“ gibt es bei jedem Umsatz (dort die Kategorie) – „Doch eine Spende“ aber nicht
    for u in (eingang, ausgang):
        assert reverse("bank:umsatz_aendern", args=[u.pk]) in html
        seite = admin_client.get(reverse("bank:umsatz_aendern", args=[u.pk])).content.decode()
        assert "Doch eine Spende" not in seite and "Kategorie speichern" in seite


def test_von_hand_gebuchtes_auf_der_buchungsseite(admin_client):
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse")
    buchung = Umsatz.objects.create(schluessel="h1", konto=kasse, datum=TAG, betrag=D("15.00"),
                                    zweck="Pfand zurück", von_hand=True,
                                    stand="uebergangen")  # fmt: skip
    zeile = _zeile(admin_client.get(LISTE, {"stand": "alle"}).content.decode(), "Pfand zurück")
    assert reverse("bank:kasse_buchung_aendern", args=[buchung.pk]) in zeile
    assert reverse("bank:spende", args=[buchung.pk]) not in zeile and "Zurück zu" not in zeile
    html = admin_client.get(reverse("bank:kasse_buchung_aendern", args=[buchung.pk]))
    assert "Doch eine Spende: zurück zu „offen“" in html.content.decode()


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, eingang):
    anmelden(client, benutzer_mit_rolle("abends", rollen.AUSGABESTELLE))
    seite = reverse("bank:umsatz_aendern", args=[eingang.pk])
    assert client.get(seite).status_code == 403
    assert client.get(reverse("bank:umsatz_aendern", args=[99999])).status_code == 403
    recht_geben(rollen.AUSGABESTELLE, "bank.umsaetze")
    assert client.get(seite).status_code == 200
