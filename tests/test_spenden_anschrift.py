"""Spender ohne vollständige Anschrift per E-Mail um ihre Adresse bitten (ADR 0278). Daten
erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.core import mail as django_mail
from django.urls import reverse
from django.utils import timezone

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
    # und der Versand steht in der Liste „Versände“ der Serienbriefe – auch als Beispiel
    from apps.serienbriefe.models import Versand

    (versand,) = Versand.objects.all()
    assert versand.art == Versand.Art.EMAIL and versand.anzahl == 1
    assert versand.empfaenger == [f"a:{mit.pk}"] and "Anschrift" in versand.auswahl
    assert versand.text and versand.von == "chefin"
    assert (
        "Bitte um die Anschrift"
        in admin_client.get(reverse("serienbriefe:vorlagen")).content.decode()
    )
    # danach steht das Datum da, und die Person ist nicht mehr vorgehakt
    seite = admin_client.get(LISTE).content.decode()
    # die Seite zeigt die Ortszeit – kurz nach Mitternacht ist das schon der nächste Tag
    assert f"{timezone.localtime(frage.am):%d.%m.%Y}" in seite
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


def test_suche_und_nur_eine_person(lage, admin_client):
    """Die Liste lässt sich durchsuchen; von der Spende aus steht nur diese eine Person da."""
    mit, zweck, ohne = lage["mit"], lage["zweck"], lage["ohne"]
    alle = anschrift.betroffene(JAHR)
    assert [z["adresse"] for z in anschrift.eingrenzen(alle, q="muster")] == [
        zweck
    ]  # auch Zweck-Mail
    assert [z["adresse"] for z in anschrift.eingrenzen(alle, q="erika probe")] == [ohne]
    assert len(anschrift.eingrenzen(alle, q="")) == 3
    seite = admin_client.get(LISTE + "&q=beispiel").content.decode()
    assert mit.name in seite and ohne.name not in seite and "1 von 2 Spendern" in seite
    assert (
        'name="q"' in seite
        and "Kein Spender passt" in admin_client.get(LISTE + "&q=xyz").content.decode()
    )
    # von der Seite der Spende: nur die eine Person, kein Suchfeld, Weg zur ganzen Liste
    spende = Spende.objects.get(adresse=mit)
    bearbeiten = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert f"jahr={JAHR}&adresse={mit.pk}" in bearbeiten
    nur = admin_client.get(LISTE + f"&adresse={mit.pk}").content.decode()
    assert mit.name in nur and ohne.name not in nur and zweck.name not in nur
    assert 'id="q"' not in nur and "Alle 2 mit E-Mail-Adresse anzeigen" in nur
    # Vorschau und Senden bleiben bei der einen Person
    wahl = {"jahr": JAHR, "wahl": [mit.pk], "adresse": mit.pk}
    assert (
        f"adresse={mit.pk}"
        in admin_client.post(reverse("spenden:anschrift_vorschau"), wahl).content.decode()
    )
    antwort = admin_client.post(reverse("spenden:anschrift_senden"), wahl)
    assert antwort.url.endswith(f"?jahr={JAHR}&adresse={mit.pk}")


def test_liste_sortieren(lage, admin_client):
    """Nach Name, Vorname und Summe der offenen Spenden – große Beträge nach oben."""
    Spende.objects.create(art="geld", adresse=lage["ohne"], datum=TAG, betrag=D("500"))
    alle = anschrift.betroffene(JAHR)

    def namen(sort):
        zeilen, verwendet = anschrift.sortieren(alle, sort)
        return [z["adresse"].nachname for z in zeilen], verwendet

    assert namen("") == (["Beispiel", "Muster", "Probe"], "name")
    assert namen("-name") == (["Probe", "Muster", "Beispiel"], "-name")
    assert namen("-summe")[0][0] == "Probe" and namen("summe")[0][-1] == "Probe"
    assert namen("-anzahl")[0][0] == "Probe" and namen("unsinn")[1] == "name"
    Spende.objects.create(art="geld", adresse=lage["zweck"], datum=TAG, betrag=D("300"))
    seite = admin_client.get(LISTE + "&sort=-summe").content.decode()
    assert seite.index("Muster") < seite.index("Beispiel") and "sort=summe" in seite


def test_seite_der_spende_vermerkt_die_frage(admin_client, lage):
    """Nach der Bitte um die Anschrift steht das deutlich an der Spende; erneut fragen geht nur
    noch über den eingeklappten Abschnitt."""
    adresse = lage["mit"]
    spende = Spende.objects.get(adresse=adresse)
    seite = reverse("spenden:bearbeiten", args=[spende.pk])
    html = admin_client.get(seite).content.decode()
    assert ">Anschrift per E-Mail erfragen</a>" in html
    assert "anschrift-erfragt" not in html
    AnschriftAnfrage.objects.create(adresse=adresse, an="erika@example.org", von="Eva Muster")
    html = admin_client.get(seite).content.decode()
    assert "Anschrift per E-Mail erfragt</strong>" in html
    assert "an erika@example.org (von Eva Muster)" in html
    assert ">Anschrift per E-Mail erfragen</a>" not in html  # nicht mehr offen daneben
    assert "<details><summary>Noch einmal fragen</summary>" in html
    assert ">Anschrift erneut per E-Mail erfragen</a>" in html


def test_nur_wer_per_email_erreichbar_ist(lage, admin_client):
    """Liste und Zahl am Knopf zählen nur Spender mit E-Mail-Adresse (beim Spender oder im
    Zweck) – wer keine hat, lässt sich so nicht fragen."""
    alle = anschrift.betroffene(JAHR)
    assert {z["adresse"].nachname for z in anschrift.erreichbare(alle)} == {"Beispiel", "Muster"}
    seite = admin_client.get(LISTE).content.decode()
    assert "Beispiel" in seite and "Muster" in seite and ">Probe<" not in seite
    assert "1 weitere Spender ohne vollständige Anschrift steht nicht" in seite
    # von der Seite der Spende aus steht die Person trotzdem da – mit „keine E-Mail-Adresse“
    nur = admin_client.get(LISTE + f"&adresse={lage['ohne'].pk}").content.decode()
    assert "Probe" in nur and "keine E-Mail-Adresse" in nur
    uebersicht = admin_client.get(reverse("spenden:bestaetigungen") + f"?jahr={JAHR}")
    assert uebersicht.context["ohne_anschrift"] == 3
    assert "Anschrift per E-Mail erfragen (2)" in uebersicht.content.decode()
    # niemand erreichbar: kein Knopf
    lage["mit"].email = ""
    lage["mit"].save()
    Spende.objects.filter(adresse=lage["zweck"]).update(zweck="")
    ohne = admin_client.get(reverse("spenden:bestaetigungen") + f"?jahr={JAHR}").content.decode()
    assert "Anschrift per E-Mail erfragen (" not in ohne
    assert "fehlt keinem" not in admin_client.get(LISTE).content.decode()
