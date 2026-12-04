"""Zuwendungsbestätigung zu einer Spende erstellen und verschicken (ADR 0236). Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core import mail as postfach
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import geheimnis
from apps.core.models import MailEinstellungen
from apps.serienbriefe.models import SPENDENDANK, Vorlage
from apps.spenden import versand
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
JAHR = 2026


@pytest.fixture
def einstellungen():
    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von = "Erika Muster, Kassenwartin"
    e.save()
    return e


@pytest.fixture
def mailserver():
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()


@pytest.fixture
def vorlage():
    return Vorlage.objects.create(name="Dank für Spende", betreff="Danke für Ihre Spende",
                                  verwendung=SPENDENDANK,
                                  text="{anrede}\n\nvielen Dank für Ihre Spende über "
                                       "{spendensumme}.")  # fmt: skip


@pytest.fixture
def spende():
    a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Muster",
                               strasse="Weg 3", plz="12345", ort="Musterstadt",
                               email="erika@example.org")  # fmt: skip
    return Spende.objects.create(adresse=a, datum=dt.date(JAHR, 3, 1), betrag=Decimal("50"))


def test_planen_einzeln_und_sammel(einstellungen, spende):
    p = versand.planen(spende)
    assert not p.hindernis and p.spenden == [spende] and not p.sammel
    Spende.objects.create(adresse=spende.adresse, datum=dt.date(JAHR, 5, 1), betrag=Decimal("20"))
    p = versand.planen(spende)
    assert p.sammel and p.summe == Decimal("70")


def test_planen_hindernisse(spende, einstellungen):
    spende.verschickt_von_hand = True
    spende.save()
    assert "anderem Weg" in versand.planen(spende).hindernis
    spende.verschickt_von_hand = False
    spende.save()
    SpendenEinstellungen.objects.update(finanzamt="")
    assert "Finanzamt" in versand.planen(spende).hindernis


def test_vorschau_stellt_nichts_aus(admin_client, einstellungen, mailserver, vorlage, spende):
    seite = admin_client.get(reverse("spenden:versenden", args=[spende.pk])).content.decode()
    assert "Weiter zur Vorschau" in seite and "Dank für Spende (Vorgabe)" in seite
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    seite = admin_client.get(url, {"weg": "email", "vorlage": ""}).content.decode()
    assert "erika@example.org" in seite and "Danke für Ihre Spende" in seite
    assert "Zuwendungsbestaetigung-1.pdf" in seite and "data:image/png;base64," in seite
    assert "Jetzt per E-Mail senden" in seite
    assert not Zuwendungsbestaetigung.objects.exists()
    seite = admin_client.get(url, {"weg": "brief", "vorlage": vorlage.pk}).content.decode()
    assert "Dankesbrief" in seite and seite.count("data:image/png;base64,") >= 2
    assert not Zuwendungsbestaetigung.objects.exists()


def test_senden_per_mail(admin_client, einstellungen, mailserver, vorlage, spende):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    antwort = admin_client.post(url, {"weg": "email", "vorlage": vorlage.pk, "aktion": "senden"})
    b = Zuwendungsbestaetigung.objects.get()
    assert antwort.url.endswith(f"?stand=email&nummer={b.nummer}")
    nachricht = postfach.outbox[0]
    assert nachricht.to == ["erika@example.org"] and "Sehr geehrte Frau Muster" in nachricht.body
    assert nachricht.attachments[0][0] == f"Zuwendungsbestaetigung-{b.nummer}.pdf"
    assert b.versandt_weg == "email" and b.versandt_an == "erika@example.org"
    spende.refresh_from_db()
    assert spende.bestaetigt and spende.bedankt_am
    seite = admin_client.get(antwort.url).content.decode()
    assert "Verschickt: Zuwendungsbestätigung Nr." in seite
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "Erneut verschicken" in seite and "per E-Mail an erika@example.org" in seite


def test_ohne_vorlage_kurzer_text(admin_client, einstellungen, mailserver, spende):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    admin_client.post(url, {"weg": "email", "vorlage": "0", "aktion": "senden"})
    assert "anbei erhalten Sie Ihre Zuwendungsbestätigung" in postfach.outbox[0].body
    assert not Spende.objects.get().bedankt_am  # ohne Dankesbrief kein Dank vermerkt


def test_drucken(admin_client, einstellungen, vorlage, spende, pdf_text):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    # ohne Mailserver geht nur der Brief, auch wenn E-Mail gewählt war
    antwort = admin_client.post(url, {"weg": "email", "vorlage": vorlage.pk, "aktion": "drucken"})
    b = Zuwendungsbestaetigung.objects.get()
    assert b.versandt_weg == "brief" and not postfach.outbox
    seite = admin_client.get(antwort.url).content.decode()
    assert "PDF zum Drucken öffnen" in seite
    pdf = admin_client.get(reverse("spenden:versand_brief", args=[b.nummer]),
                           {"vorlage": vorlage.pk})  # fmt: skip
    assert pdf["Content-Type"] == "application/pdf"
    text = pdf_text(pdf)
    assert "vielen Dank für Ihre Spende" in text and "Zuwendungen" in text


def test_abbrechen(admin_client, einstellungen, spende):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    antwort = admin_client.post(url, {"weg": "brief", "vorlage": "0", "aktion": "abbrechen"})
    seite = admin_client.get(antwort.url).content.decode()
    assert "Es wurde nichts ausgestellt" in seite
    assert not Zuwendungsbestaetigung.objects.exists()


def test_mailfehler(admin_client, einstellungen, mailserver, spende, monkeypatch):
    from apps.core import mail

    def kaputt(*a, **k):
        raise mail.MailFehler("Mailserver nicht erreichbar.")

    monkeypatch.setattr(mail, "senden", kaputt)
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    seite = admin_client.post(url, {"weg": "email", "vorlage": "0", "aktion": "senden"})
    seite = seite.content.decode()
    assert "Mailserver nicht erreichbar" in seite and "Stattdessen ausdrucken" in seite
    b = Zuwendungsbestaetigung.objects.get()
    assert b.versandt_am is None  # ausgestellt, aber nicht verschickt


def test_hindernis_ohne_knopf(admin_client, spende):
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "erstellen und verschicken" not in seite  # Angaben für Bestätigungen fehlen
    antwort = admin_client.get(reverse("spenden:versand_vorschau", args=[spende.pk]))
    assert antwort.status_code == 302


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, spende):
    from apps.konten import rollen

    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    for name in ("spenden:versenden", "spenden:versand_vorschau", "spenden:versand_ergebnis"):
        assert client.get(reverse(name, args=[spende.pk])).status_code == 403


def test_auskunft_nennt_versand(admin_client, einstellungen, mailserver, spende, pdf_text):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    admin_client.post(url, {"weg": "email", "vorlage": "0", "aktion": "senden"})
    text = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[spende.adresse_id])))
    assert "Zuwendungsbestätigung Nr. 1 verschickt am" in " ".join(text.split())
    assert "erika@example.org" in text
