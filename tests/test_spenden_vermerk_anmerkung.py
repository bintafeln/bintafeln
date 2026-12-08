"""An der Spende von Hand vermerken, dass die Bescheinigung schon verschickt ist, eine interne
Anmerkung eintragen, und eine bestätigte Spende ansehen statt abgewiesen zu werden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.konten import rollen
from apps.spenden import bestaetigung, dank
from apps.spenden.models import Spende, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 11, 20)


@pytest.fixture
def spende():
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                               strasse="Musterweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    return Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("50"))


def _bestaetigen(s):
    s.bestaetigung = Zuwendungsbestaetigung.objects.create(
        nummer=7, art="geld", adresse=s.adresse, ausgestellt_am=TAG, betrag=s.betrag
    )
    s.save()


def _vermerk(client, s, wahl):
    return client.post(reverse("spenden:versand_vermerk", args=[s.pk]), {"vermerk": wahl})


def test_vermerk_setzen_und_zuruecknehmen(admin_client, spende):
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert 'value="versendet"' in seite

    antwort = _vermerk(admin_client, spende, "versendet")
    assert antwort.url.endswith("#versand")
    spende.refresh_from_db()
    assert spende.verschickt_von_hand and spende.anderswo_verschickt and not spende.fremdbeleg
    # keine Bestätigung, kein Dankesbrief mehr aus bintafeln
    assert not bestaetigung.offene_geldspenden(spende.adresse, TAG.year).exists()
    assert dank.auswahl(TAG.year) == []
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert "Schon verschickt (von Hand vermerkt)" in liste
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "Doch noch nicht verschickt" in seite

    _vermerk(admin_client, spende, "offen")
    spende.refresh_from_db()
    assert not spende.verschickt_von_hand and not spende.anderswo_verschickt
    assert bestaetigung.offene_geldspenden(spende.adresse, TAG.year).count() == 1
    assert len(dank.auswahl(TAG.year)) == 1


def test_filter_bescheinigung_kennt_den_vermerk(admin_client, spende):
    spende.verschickt_von_hand = True
    spende.save()
    adresse = reverse("spenden:liste")
    daten = {"jahr": TAG.year}
    assert "Beispiel" in admin_client.get(adresse, daten | {"b": "verschickt"}).content.decode()
    assert Spende.objects.filter(Spende.verschickt_q()).count() == 1
    assert Spende.objects.exclude(Spende.verschickt_q()).count() == 0


def test_vermerk_nur_bei_geldspenden_und_gueltiger_wahl(admin_client, spende):
    _vermerk(admin_client, spende, "unsinn")
    spende.refresh_from_db()
    assert not spende.verschickt_von_hand
    sach = Spende.objects.create(
        art="sach", adresse=spende.adresse, datum=TAG, beschreibung="Regal", betrag=D("20")
    )
    _vermerk(admin_client, sach, "versendet")
    sach.refresh_from_db()
    assert not sach.verschickt_von_hand
    assert (
        'value="versendet"'
        not in admin_client.get(reverse("spenden:bearbeiten", args=[sach.pk])).content.decode()
    )


def test_beleg_aus_anderem_programm_behaelt_seinen_eigenen_vermerk(admin_client, spende):
    spende.fremdbeleg = Spende.Fremdbeleg.OFFEN
    spende.save()
    _vermerk(admin_client, spende, "versendet")
    spende.refresh_from_db()
    assert spende.fremdbeleg == Spende.Fremdbeleg.VERSENDET and spende.fremdbeleg_von_hand
    assert not spende.verschickt_von_hand and spende.anderswo_verschickt


def test_bestaetigte_spende_bekommt_keinen_vermerk(admin_client, spende):
    _bestaetigen(spende)
    _vermerk(admin_client, spende, "versendet")
    spende.refresh_from_db()
    assert not spende.verschickt_von_hand


def test_anmerkung_im_formular_und_in_der_auskunft(admin_client, spende, pdf_text):
    from apps.adressen import auskunft

    daten = {"art": "geld", "adresse": spende.adresse_id, "datum": "20.11.2026", "betrag": "50",
             "anmerkung": "Spender wünscht keine Post"}  # fmt: skip
    admin_client.post(reverse("spenden:bearbeiten", args=[spende.pk]), daten)
    spende.refresh_from_db()
    assert spende.anmerkung == "Spender wünscht keine Post"
    spende.verschickt_von_hand = True
    spende.save()
    from django.http import HttpResponse

    antwort = HttpResponse(auskunft.adresse_pdf(spende.adresse), content_type="application/pdf")
    text = pdf_text(antwort)
    assert "Spender wünscht keine Post" in text and "von Hand als verschickt vermerkt" in text


def test_bestaetigte_spende_ansehen_und_nur_die_anmerkung_aendern(admin_client, spende):
    _bestaetigen(spende)
    adresse = reverse("spenden:bearbeiten", args=[spende.pk])
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": TAG.year}).content.decode()
    assert adresse in liste  # das Datum führt auch bei bestätigten Spenden zur Spende

    antwort = admin_client.get(adresse)
    seite = antwort.content.decode()
    assert antwort.status_code == 200 and "Zuwendungsbestätigung Nr. 7" in seite
    assert "data-autosave" not in seite.split("<main", 1)[-1].split("spende-bestaetigt")[0]
    assert "Spende löschen" not in seite and "Anmerkung speichern" in seite

    # Ändern wird abgelehnt
    admin_client.post(adresse, {"art": "geld", "adresse": spende.adresse_id,
                                "datum": "20.11.2026", "betrag": "999"})  # fmt: skip
    spende.refresh_from_db()
    assert spende.betrag == D("50")

    # die Anmerkung geht weiter
    antwort = admin_client.post(
        reverse("spenden:anmerkung", args=[spende.pk]), {"anmerkung": "  Dank telefonisch  "}
    )
    assert antwort.url.endswith("#anmerkung")
    spende.refresh_from_db()
    assert spende.anmerkung == "Dank telefonisch"
    assert "Dank telefonisch" in admin_client.get(adresse).content.decode()


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, recht_nehmen, spende):
    recht_nehmen(rollen.BUERO, "spenden.erfassen")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    for name in ("anmerkung", "versand_vermerk"):
        antwort = client.post(reverse(f"spenden:{name}", args=[spende.pk]), {"anmerkung": "x"})
        assert antwort.status_code == 403
    recht_geben(rollen.BUERO, "spenden.erfassen")
    client.post(reverse("spenden:anmerkung", args=[spende.pk]), {"anmerkung": "x"})
    spende.refresh_from_db()
    assert spende.anmerkung == "x"
