"""Seite „Übersetzungen“ (ADR 0290): Stand des Schlüssels und der eigenen Texte."""

import pytest
from django.urls import reverse

from apps.antraege import uebersetzen
from apps.antraege.models import AntragEinstellungen, AntragText
from apps.core import geheimnis, module, uebersetzungen
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db

SEITE = "core:uebersetzungen"


def _zeile(seite: str, titel: str) -> str:
    return seite.split(f"<strong>{titel}</strong>")[1].split("</tr>")[0]


def test_stand_des_schluessels(admin_client):
    assert uebersetzen.schluessel_stand() == "fehlt"
    assert "Kein API-Schlüssel gespeichert" in admin_client.get(reverse(SEITE)).content.decode()
    e = AntragEinstellungen.laden()
    e.ki_schluessel_verschluesselt = geheimnis.verschluesseln("sk-ant-erfunden-0000000000")
    e.save()
    assert uebersetzen.schluessel_stand() == "da"
    seite = admin_client.get(reverse(SEITE)).content.decode()
    assert "vorhanden" in seite and "sk-ant-erfunden" not in seite
    # mit einem anderen Geheimschlüssel verschlüsselt (anderer Server): nicht lesbar
    e.ki_schluessel_verschluesselt = "gAAAAAB-nicht-von-hier"
    e.save()
    assert uebersetzen.schluessel_stand() == "unlesbar" and not uebersetzen.verfuegbar()
    assert "ist nicht lesbar" in admin_client.get(reverse(SEITE)).content.decode()


def test_antragstexte_ohne_uebersetzung_stehen_da_und_auf_der_startseite(admin_client):
    seite = admin_client.get(reverse(SEITE)).content.decode()
    assert "mitgelieferte Texte" in _zeile(seite, "Antragsformular")
    assert "Übersetzungen fehlen" not in admin_client.get(reverse("core:start")).content.decode()
    AntragText.objects.create(sprache="de", einleitung="Eigene Einleitung")
    AntragText.objects.create(sprache="en", einleitung="Own introduction")
    fehlt = uebersetzen.luecken()
    assert "en" not in [s.code for s in fehlt] and "uk" in [s.code for s in fehlt]
    zeile = _zeile(admin_client.get(reverse(SEITE)).content.decode(), "Antragsformular")
    assert f"{len(fehlt)} Sprachen ohne Übersetzung" in zeile and "Ukrainisch" in zeile
    assert reverse("antraege:texte", args=["de"]) in zeile
    start = admin_client.get(reverse("core:start")).content.decode()
    assert "Übersetzungen fehlen" in start and f"Antragsformular ({len(fehlt)} Sprachen)" in start
    # ein weiteres eigenes Feld: die englische Fassung ist nicht mehr vollständig
    AntragText.objects.filter(sprache="de").update(mail_betreff="Ihr Antrag")
    assert "en" in [s.code for s in uebersetzen.luecken()]


def test_modul_meldet_seine_texte(admin_client):
    from apps.warteliste.models import WartelisteEinstellungen, WartelisteText

    titel = "Warteliste: Einladungen und Absagen"
    assert titel not in admin_client.get(reverse(SEITE)).content.decode()  # Modul aus
    t = TafelEinstellungen.laden()
    t.module = [*t.module, "warteliste"]
    t.save()
    assert "warteliste" in module.eingeschaltet()
    assert "mitgelieferte Texte" in _zeile(admin_client.get(reverse(SEITE)).content.decode(), titel)
    e = WartelisteEinstellungen.laden()
    e.gruss = "Bis bald in der Tafel Musterstadt"
    e.save()
    zeile = _zeile(admin_client.get(reverse(SEITE)).content.decode(), titel)
    assert "ohne Übersetzung" in zeile and reverse("warteliste:texte") in zeile
    WartelisteText.objects.create(sprache="en", gruss="See you soon")
    from apps.warteliste import ablauf

    assert "en" not in [s.code for s in ablauf.sprachen_mit_luecke()]
    assert [s.code for s in ablauf.sprachen_mit_luecke()] == [
        s.code for s in uebersetzen.sprachen_ohne_deutsch() if ablauf.fehlende(s.code)
    ]


def test_nur_mit_recht_und_nur_eigene_bereiche(client, anmelden, benutzer_mit_rolle, recht_geben):
    person = benutzer_mit_rolle("helferin", "Verteilung")
    anmelden(client, person)
    assert client.get(reverse(SEITE)).status_code == 403
    assert uebersetzungen.fehlend(person) == []
    recht_geben("Verteilung", "einstellungen.tafel")
    seite = client.get(reverse(SEITE)).content.decode()
    assert "API-Schlüssel" in seite and "Für Ihr Konto gibt es hier keine Texte" in seite
    recht_geben("Verteilung", "einstellungen.antraege")
    assert "Antragsformular" in client.get(reverse(SEITE)).content.decode()
