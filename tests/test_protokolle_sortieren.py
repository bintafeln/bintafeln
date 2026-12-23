"""Geblätterte Protokoll-Listen sortiert der Server: Klick auf die Spaltenüberschrift (ADR 0285)."""

import pytest
from django.urls import reverse

from apps.core.models import GesendeteMail
from apps.konten.models import AnmeldeProtokoll
from apps.kunden.models import Zugriff

pytestmark = pytest.mark.django_db


def _folge(seite: str, *werte: str) -> list[str]:
    return sorted(werte, key=seite.index)


def test_gesendete_mails_sortieren(admin_client):
    for an, betreff in (
        ("b@example.org", "Zweite"),
        ("c@example.org", "Erste"),
        ("a@example.org", "Dritte"),
    ):
        GesendeteMail.objects.create(an=an, betreff=betreff)
    url = reverse("core:mails")
    seite = admin_client.get(url).content.decode()
    assert _folge(seite, "Zweite", "Erste", "Dritte") == [
        "Dritte",
        "Erste",
        "Zweite",
    ]  # neueste zuerst
    assert "sort=gesendet" in seite and 'class="sortieren ab"' in seite
    seite = admin_client.get(url, {"sort": "an"}).content.decode()
    assert _folge(seite, "Zweite", "Erste", "Dritte") == ["Dritte", "Zweite", "Erste"]
    seite = admin_client.get(url, {"sort": "-betreff"}).content.decode()
    assert _folge(seite, "Zweite", "Erste", "Dritte") == ["Zweite", "Erste", "Dritte"]
    # Unbekanntes sortiert wie gewohnt
    assert admin_client.get(url, {"sort": "text"}).status_code == 200


def test_anmeldeprotokoll_sortieren(admin_client):
    for name in ("berta.beispiel", "clara.muster", "anton.probe"):
        AnmeldeProtokoll.objects.create(benutzername=name, erfolg=name != "clara.muster")
    url = reverse("konten:anmeldeprotokoll")
    namen = ("berta.beispiel", "clara.muster", "anton.probe")
    seite = admin_client.get(url, {"sort": "benutzername"}).content.decode()
    assert _folge(seite, *namen) == ["anton.probe", "berta.beispiel", "clara.muster"]
    seite = admin_client.get(url, {"sort": "ergebnis"}).content.decode()
    assert _folge(seite, *namen)[0] == "clara.muster"  # Fehlversuche zuerst
    assert 'name="sort" value="ergebnis"' in seite  # der Filter behält die Sortierung


def test_zugriffsprotokoll_sortieren(admin_client):
    for nummer, wer in (("K200", "berta"), ("K100", "clara"), ("K300", "anton")):
        Zugriff.objects.create(benutzername=wer, kundennummer=nummer)
    url = reverse("kunden:zugriffe")
    nummern = ("K200", "K100", "K300")
    seite = admin_client.get(url, {"sort": "kundennummer"}).content.decode()
    assert _folge(seite, *nummern) == ["K100", "K200", "K300"]
    seite = admin_client.get(url, {"sort": "-benutzer"}).content.decode()
    assert _folge(seite, *nummern) == ["K100", "K200", "K300"]
