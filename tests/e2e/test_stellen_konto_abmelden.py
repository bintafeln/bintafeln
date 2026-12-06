"""Tablet einer Ausgabestelle (ADR 0059, 0249): Nur Abfragen, die ein Mensch auslöst, tragen das
Kennzeichen „X-Eingabe“ und halten die Anmeldung; Abfragen im Hintergrund nicht. Erfundene Daten."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.konten import rollen
from apps.kunden.models import Ausgabestelle


def test_nur_eingaben_bekommen_das_kennzeichen(angemeldet):
    stelle = Ausgabestelle.objects.create(name="Musterecke")
    konto = get_user_model().objects.create_user(username="musterecke", stelle=stelle)
    konto.groups.set(Group.objects.filter(name=rollen.AUSGABESTELLE))
    seite = angemeldet(konto)
    seite.goto("/")
    zahlen = reverse("core:menue_zahlen")
    gesehen = []
    seite.on("request", lambda r: zahlen in r.url and gesehen.append(r.headers.get("x-eingabe")))

    def abfragen():
        n = len(gesehen)
        seite.evaluate(f"htmx.ajax('GET', '{zahlen}', {{target: 'body', swap: 'none'}})")
        seite.wait_for_timeout(300)
        assert len(gesehen) > n
        return gesehen[-1]

    seite.wait_for_timeout(3500)  # keine Eingabe in den letzten Sekunden
    assert abfragen() is None  # wie die Zähler alle 30 Sekunden: keine Eingabe
    seite.keyboard.press("Shift")  # gerade getippt …
    assert abfragen() == "1"  # … dann zählt die Abfrage als Eingabe
