"""„Keine Bescheinigung gewünscht“ je Spende (ADR 0266): nur von Hand vermerkt, gilt nur für diese
Spende; der Verwendungszweck gibt nur einen Hinweis."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.spenden import bestaetigung, dank, versand
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture
def einstellungen():
    e = SpendenEinstellungen.laden()
    e.koerperschaft, e.anschrift = "Tafel Musterstadt e. V.", "Marktweg 1, 12345 Musterstadt"
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von, e.ort = "Erika Muster, Kassenwartin", "Musterstadt"
    e.save()
    return e


@pytest.fixture
def adresse():
    return Adresse.objects.create(
        art="person", vorname="Erika", nachname="Beispiel", strasse="Musterweg 1", plz="12345",
        ort="Musterstadt",
    )  # fmt: skip


@pytest.fixture
def spende(adresse):
    return Spende.objects.create(art="geld", adresse=adresse, datum=TAG, betrag=D("50"),
                                 zweck="Spende, keine Spendenbescheinigung bitte")  # fmt: skip


def _vermerk(client, s, wahl):
    return client.post(reverse("spenden:versand_vermerk", args=[s.pk]), {"vermerk": wahl})


def test_vermerk_setzen_und_zuruecknehmen(admin_client, spende, adresse):
    andere = Spende.objects.create(art="geld", adresse=adresse, datum=TAG, betrag=D("20"))
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert 'value="ohne_bescheinigung"' in seite

    antwort = _vermerk(admin_client, spende, "ohne_bescheinigung")
    assert antwort.url.endswith("#versand")
    spende.refresh_from_db()
    assert spende.ohne_bescheinigung
    # nur diese Spende: die andere des Spenders bleibt offen (Einzel- statt Sammelbestätigung)
    assert list(bestaetigung.offene_geldspenden(adresse, TAG.year)) == [andere]
    # Dankesbrief bleibt möglich
    assert {s.pk for d in dank.auswahl(TAG.year) for s in d.spenden} == {spende.pk, andere.pk}
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "keine Bescheinigung gewünscht" in seite
    assert "Doch eine Bescheinigung ausstellen" in seite
    assert "Zuwendungsbestätigung erstellen" not in seite
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert "Keine Bescheinigung gewünscht" in liste

    _vermerk(admin_client, spende, "mit_bescheinigung")
    spende.refresh_from_db()
    assert not spende.ohne_bescheinigung
    assert bestaetigung.offene_geldspenden(adresse, TAG.year).count() == 2


def test_sammelbestaetigung_laesst_sie_aus(einstellungen, spende, adresse):
    andere = Spende.objects.create(art="geld", adresse=adresse, datum=TAG, betrag=D("20"))
    spende.ohne_bescheinigung = True
    spende.save()
    assert versand.planen(spende).hindernis == bestaetigung.OHNE_BESCHEINIGUNG
    assert bestaetigung.jahresliste(TAG.year) == [(adresse, D("20"), 1)]
    zeile = bestaetigung.spenderuebersicht(TAG.year)[0]
    assert zeile["unerwuenscht"] == 1 and zeile["offen"] == 1
    b = bestaetigung.geld_ausstellen(adresse, TAG.year, "Test", ausfertigen=False)
    assert list(b.spenden.all()) == [andere]


def test_sachspende_wird_nicht_bestaetigt(einstellungen, adresse):
    s = Spende.objects.create(art="sach", adresse=adresse, datum=TAG, betrag=D("30"),
                              beschreibung="Kisten Obst", ohne_bescheinigung=True)  # fmt: skip
    with pytest.raises(bestaetigung.BestaetigungsFehler, match="keine Bescheinigung"):
        bestaetigung.sach_ausstellen(s, "Test", ausfertigen=False)


def test_bestaetigte_spende_laesst_sich_nicht_vermerken(admin_client, spende):
    spende.bestaetigung = Zuwendungsbestaetigung.objects.create(
        nummer=7, art="geld", adresse=spende.adresse, ausgestellt_am=TAG, betrag=spende.betrag
    )
    spende.save()
    _vermerk(admin_client, spende, "ohne_bescheinigung")
    spende.refresh_from_db()
    assert not spende.ohne_bescheinigung


@pytest.mark.parametrize(
    "text, erwartet",
    [
        ("Spende, keine Spendenbescheinigung bitte", True),
        ("ohne Quittung", True),
        ("KEINE ZUWENDUNGSBESTAETIGUNG", True),
        ("Spendenbescheinigung nicht nötig", True),
        ("Bitte Spendenbescheinigung schicken", False),
        ("Spende für die Tafel", False),
    ],
)
def test_hinweis_aus_dem_zweck(adresse, text, erwartet):
    s = Spende.objects.create(art="geld", adresse=adresse, datum=TAG, betrag=D("5"), zweck=text)
    assert s.keine_bescheinigung_im_text is erwartet
    treffer = Spende.objects.filter(Spende.keine_bescheinigung_im_text_q(), pk=s.pk)
    assert treffer.exists() is erwartet


def test_filter_und_hinweis_in_der_liste(admin_client, spende, adresse):
    ohne_text = Spende.objects.create(art="geld", adresse=adresse, datum=TAG, betrag=D("9"),
                                      zweck="Spende")  # fmt: skip
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert 'title="Im Zweck oder' in liste

    def treffer(wert):
        antwort = admin_client.get(reverse("spenden:liste"),
                                   {"jahr": TAG.year, "bescheinigung": wert})  # fmt: skip
        return {s.pk for s in antwort.context["seite"].object_list}

    assert treffer("im_zweck") == {spende.pk}
    assert treffer("unerwuenscht") == set()
    spende.ohne_bescheinigung = True
    spende.save()
    assert treffer("im_zweck") == set()
    assert treffer("unerwuenscht") == {spende.pk}
    assert treffer("offen") == {ohne_text.pk}
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert 'title="Im Zweck oder' not in liste
