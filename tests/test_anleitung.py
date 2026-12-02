"""Betriebsanleitung als PDF und Übergabe-Notizen (ADR 0213)."""

import pytest
from django.urls import reverse

from apps.core import anleitung
from apps.core.models import PapierkorbEintrag, TafelEinstellungen, UebergabeNotiz
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("core:anleitung")
PDF = reverse("core:anleitung_pdf")


def test_auszeichnung_lesen():
    text = "# Eins\n\nErster\nAbsatz.\n\n- Punkt\n1. Schritt\n\n    befehl a\n    befehl b\n\nEnde."
    arten = [(b.art, b.text) for b in anleitung.bloecke(text)]
    assert arten == [("kapitel", "Eins"), ("absatz", "Erster Absatz."), ("punkt", "Punkt"),
                     ("nummer", "Schritt"), ("befehl", "befehl a\nbefehl b"),
                     ("absatz", "Ende.")]  # fmt: skip
    assert anleitung._satz("**fett** & `x`") == '<b>fett</b> &amp; <font face="Courier">x</font>'


def test_text_der_anleitung_ist_vollstaendig_und_ohne_geheimnisse():
    text = anleitung.QUELLE.read_text(encoding="utf-8")
    titel = anleitung.kapitel_titel()
    for thema in ("Neu installieren", "Sichern und Wiederherstellen", "Updates", "Bank und PayPal",
                  "Home Assistant", "Wenn etwas nicht geht", "Übergabe-Liste"):  # fmt: skip
        assert thema in titel, thema
    assert "AGE-SECRET-KEY-1" not in text and "installieren.sh" in text


def test_seite_und_pdf(admin_client, pdf_text):
    t = TafelEinstellungen.laden()
    t.name, t.email = "Tafel Musterstadt", "info@example.org"
    t.save()
    html = admin_client.get(SEITE).content.decode()
    assert "Betriebsanleitung als PDF" in html and "Tafel Musterstadt" in html
    assert "Noch keine Übergabe-Notizen" in html
    antwort = admin_client.get(PDF)
    assert antwort["Content-Type"] == "application/pdf"
    text = pdf_text(antwort)
    assert "Sichern und Wiederherstellen" in text and "Diese Installation" in text
    assert "Tafel Musterstadt" in text and "Noch keine Übergabe-Notizen" in text
    assert "http://testserver/" in text


def test_uebergabe_notiz_pflegen(admin_client, pdf_text):
    neu = reverse("core:anleitung_notiz_neu")
    assert "Keine Passwörter" in admin_client.get(neu).content.decode()
    notiz = "Server bei einem Hoster, Vertrag läuft auf den Verein."
    admin_client.post(neu, {"titel": "Server und Hoster", "reihenfolge": 1, "text": notiz})
    n = UebergabeNotiz.objects.get()
    assert n.text.startswith("Server bei") and "Hoster" not in n.text_verschluesselt
    assert n.geaendert_von
    assert "Vertrag läuft auf den Verein" in admin_client.get(SEITE).content.decode()
    text = pdf_text(admin_client.get(PDF))
    assert "Server und Hoster" in text and "Vertrag läuft auf den Verein" in text
    aendern = reverse("core:anleitung_notiz", args=[n.pk])
    assert "Vertrag läuft" in admin_client.get(aendern).content.decode()
    admin_client.post(aendern, {"titel": "Server", "reihenfolge": 1, "text": ""})
    n.refresh_from_db()
    assert (n.titel, n.text, n.text_verschluesselt) == ("Server", "", "")
    admin_client.post(reverse("core:anleitung_notiz_loeschen", args=[n.pk]))
    assert not UebergabeNotiz.objects.exists() and PapierkorbEintrag.objects.count() == 1


def test_bankzugang_ohne_anmeldename_im_pdf(admin_client, admin_user, pdf_text):
    from apps.bank.models import Bankkonto, Bankzugang

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678",
                              adresse="https://bank.example/fints",
                              anmeldename="geheimer-name", kunde="kundennr-4711")  # fmt: skip
    Bankzugang.objects.create(benutzer=admin_user, art="paypal", name="PayPal", sandbox=True,
                              anmeldename="erfundene-client-id")  # fmt: skip
    Bankkonto.objects.create(bezeichnung="Barkasse")
    text = pdf_text(admin_client.get(PDF))
    assert "Musterbank" in text and "12345678" in text and "bank.example/fints" in text
    assert "PayPal (Sandbox)" in text and "Barkasse" in text
    for geheim in ("geheimer-name", "kundennr-4711", "erfundene-client-id"):
        assert geheim not in text


def test_home_assistant_ohne_schluessel_im_pdf(admin_client, pdf_text):
    from apps.gebaeude import ablauf
    from apps.gebaeude.models import Geraet

    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    text = pdf_text(admin_client.get(PDF))
    assert "hat sich noch nie gemeldet" in text and "kann sich nicht anmelden" in text
    schluessel = ablauf.schluessel_neu()
    ablauf.melden([{"id": "binary_sensor.fenster_lager", "name": "Fenster Lager",
                    "zustand": "on", "klasse": "window"}])  # fmt: skip
    text = pdf_text(admin_client.get(PDF))
    assert "Home Assistant" in text and "letzte Meldung am" in text
    assert Geraet.objects.count() == 1 and "1 gemeldet" in text
    assert schluessel not in text and ablauf._hash(schluessel) not in text
    assert "Türfreigabe per Anruf" in text and "nicht eingerichtet" in text


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben):
    n = UebergabeNotiz.objects.create(titel="Domain")
    anmelden(client, benutzer_mit_rolle("vorstand", rollen.BUERO))
    adressen = [SEITE, PDF, reverse("core:anleitung_notiz_neu"),
                reverse("core:anleitung_notiz", args=[n.pk])]  # fmt: skip
    for adresse in adressen:
        assert client.get(adresse).status_code == 403, adresse
    recht_geben(rollen.BUERO, "system.anleitung")  # lesen ja, pflegen nein
    html = client.get(SEITE).content.decode()
    assert "Domain" in html and "+ Übergabe-Notiz" not in html
    assert client.get(PDF).status_code == 200
    assert client.get(adressen[2]).status_code == 403
    loeschen = reverse("core:anleitung_notiz_loeschen", args=[n.pk])
    assert client.post(loeschen).status_code == 403
    recht_geben(rollen.BUERO, "system.uebergabe")
    assert client.get(adressen[2]).status_code == 200
