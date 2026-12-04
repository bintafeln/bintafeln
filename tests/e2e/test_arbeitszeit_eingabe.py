"""Eingaben am Arbeitsplatz halten die Arbeitszeit offen (ADR 0239): Maus und Tasten melden sich
höchstens einmal je Minute beim Server. Arbeitsplatz ist hier ein gemerktes Gerät, keine Adresse."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.konten import rollen
from apps.personal.models import Zeitbuchung

pytestmark = pytest.mark.e2e


def test_eingaben_melden_sich_beim_server(angemeldet, benutzer_mit_rolle, recht_geben):
    recht_geben(rollen.AUSGABESTELLE, "arbeitszeit.geraet")
    kim = benutzer_mit_rolle("kim", rollen.AUSGABESTELLE)
    kim.beschaeftigung = kim.Beschaeftigung.FEST
    kim.save()
    seite = angemeldet(kim)
    seite.clock.install()
    seite.goto(reverse("konten:mein_konto"))
    seite.get_by_role("button", name="Als Arbeitsplatz merken").click()
    seite.wait_for_load_state()
    Zeitbuchung.objects.filter(benutzer=kim).delete()
    frueher = timezone.now().replace(microsecond=0) - dt.timedelta(minutes=10)
    b = Zeitbuchung.objects.create(benutzer=kim, beginn=frueher - dt.timedelta(hours=1),
                                   automatisch=True, zuletzt_aktiv=frueher)  # fmt: skip
    assert seite.locator("script[src*='arbeitszeit_eingabe']").count() == 1

    # Gleich nach dem Laden meldet eine Eingabe noch nichts (der Aufruf selbst zählte schon)
    seite.mouse.move(100, 100)
    seite.keyboard.press("Shift")
    seite.wait_for_timeout(300)
    b.refresh_from_db()
    assert b.zuletzt_aktiv == frueher

    # Nach einer Minute meldet die nächste Eingabe
    seite.clock.fast_forward("01:05")
    with seite.expect_response(lambda r: r.url.endswith(reverse("personal:eingabe"))) as antwort:
        seite.mouse.move(200, 200)
    assert antwort.value.status == 204
    b.refresh_from_db()
    assert b.ende is None and b.zuletzt_aktiv > frueher
