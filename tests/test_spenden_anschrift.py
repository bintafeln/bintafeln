"""Spender ohne vollständige Anschrift per E-Mail um ihre Adresse bitten (ADR 0278). Daten
erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.core import mail as django_mail
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import geheimnis
from apps.core.models import MailEinstellungen
from apps.konten import rollen
from apps.serienbriefe.models import ANSCHRIFT, Vorlage
from apps.spenden import anschrift
from apps.spenden.models import AnschriftAnfrage, Spende

pytestmark = pytest.mark.django_db
JAHR = 2026
TAG = dt.date(JAHR, 11, 20)
LISTE = reverse("spenden:anschrift") + f"?jahr={JAHR}"


def _spender(nachname, email="", zweck="", **anschrift_):
    a = Adresse.objects.create(art="person", vorname="Erika", nachname=nachname, email=email,
                               **anschrift_)  # fmt: skip
    Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("50"), zweck=zweck)
    return a


@pytest.fixture
def lage():
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    return {
        "mit": _spender("Beispiel", email="erika@example.org"),
        "zweck": _spender("Muster", zweck="Spende paula.muster@example.org bitte Quittung"),
        "ohne": _spender("Probe"),
        "voll": _spender("Fertig", email="fertig@example.org", strasse="Musterweg 1",
                         plz="12345", ort="Musterstadt"),
    }  # fmt: skip


def test_mitgelieferte_vorlage_und_betroffene(lage):
    v = anschrift.vorlage()
    assert v is not None and v.verwendung == ANSCHRIFT and "{anrede}" in v.text
    zeilen = {z["adresse"].nachname: z for z in anschrift.betroffene(JAHR)}
    assert set(zeilen) == {"Beispiel", "Muster", "Probe"}  # mit voller Anschrift nicht
    assert zeilen["Muster"]["vorschlag"] == "paula.muster@example.org"
    assert zeilen["Beispiel"]["vorschlag"] == "" and zeilen["Probe"]["vorschlag"] == ""
    assert anschrift.betroffene(JAHR - 1) == []


def test_email_aus_dem_zweck_nur_eindeutig_und_nur_auf_knopfdruck(admin_client, lage):
    a = lage["zweck"]
    Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("5"),
                          zweck="andere@example.org")  # fmt: skip
    assert anschrift.email_im_zweck(a, JAHR) == ""  # zwei verschiedene: kein Vorschlag
    Spende.objects.filter(zweck="andere@example.org").delete()
    seite = admin_client.get(LISTE).content.decode()
    assert "im Zweck: paula.muster@example.org" in seite
    a.refresh_from_db()
    assert a.email == ""  # von selbst wird nichts eingetragen
    admin_client.post(reverse("spenden:anschrift_email", args=[a.pk]), {"jahr": JAHR})
    a.refresh_from_db()
    assert a.email == "paula.muster@example.org" and not a.einwilligung_email
    # eine vorhandene Adresse wird nie überschrieben
    assert anschrift.email_uebernehmen(lage["mit"], JAHR, "Test") == ""


def test_vorschau_und_senden(admin_client, lage):
    mit, ohne = lage["mit"], lage["ohne"]
    seite = admin_client.get(LISTE).content.decode()
    assert (
        f'value="{mit.pk}"' in seite and f'value="{ohne.pk}"' not in seite
    )  # ohne Mail kein Haken
    wahl = {"jahr": JAHR, "wahl": [mit.pk, ohne.pk]}
    vorschau = admin_client.post(reverse("spenden:anschrift_vorschau"), wahl).content.decode()
    assert "Jetzt senden" in vorschau and "erika@example.org" in vorschau
    assert not django_mail.outbox and not AnschriftAnfrage.objects.exists()  # noch nichts gesendet
    antwort = admin_client.post(reverse("spenden:anschrift_senden"), wahl, follow=True)
    assert "per E-Mail um die Anschrift gebeten" in antwort.content.decode()
    (post,) = django_mail.outbox
    assert post.to == ["erika@example.org"] and "Anschrift" in post.subject
    assert "Guten Tag Erika Beispiel," in post.body and "{" not in post.body
    (frage,) = AnschriftAnfrage.objects.all()
    assert frage.adresse == mit and frage.an == "erika@example.org"
    # danach steht das Datum da, und die Person ist nicht mehr vorgehakt
    seite = admin_client.get(LISTE).content.decode()
    assert f"{frage.am:%d.%m.%Y}" in seite
    assert f'value="{mit.pk}" form="anschrift-form" aria-label="{mit.name} auswählen">' in seite


def test_ohne_vorlage_und_ohne_auswahl_geht_nichts(admin_client, lage):
    leer = admin_client.post(reverse("spenden:anschrift_vorschau"), {"jahr": JAHR}, follow=True)
    assert "Bitte mindestens einen Spender" in leer.content.decode()
    Vorlage.objects.filter(verwendung=ANSCHRIFT).update(verwendung="")
    wahl = {"jahr": JAHR, "wahl": [lage["mit"].pk]}
    ohne = admin_client.post(reverse("spenden:anschrift_vorschau"), wahl, follow=True)
    assert "noch keine Vorlage" in ohne.content.decode()
    admin_client.post(reverse("spenden:anschrift_senden"), wahl)
    assert not django_mail.outbox


def test_links_und_rechte(client, admin_client, benutzer_mit_rolle, anmelden, lage):
    ziel = f"{reverse('spenden:anschrift')}?jahr={JAHR}"
    bst = admin_client.get(reverse("spenden:bestaetigungen") + f"?jahr={JAHR}").content.decode()
    assert ziel in bst
    s = lage["ohne"].spenden.get()
    assert ziel in admin_client.get(reverse("spenden:bearbeiten", args=[s.pk])).content.decode()
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert client.get(LISTE).status_code == 403
    assert client.post(reverse("spenden:anschrift_senden"),
                       {"jahr": JAHR, "wahl": [lage["mit"].pk]}).status_code == 403  # fmt: skip
    assert not django_mail.outbox
