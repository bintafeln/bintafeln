"""Die Wahl im Auswahlmenü einer Vorlage ist gemerkt, auch ohne den Knopf daneben zu drücken."""

import pytest
from django.urls import reverse
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_wahl_bleibt_nach_seitenwechsel(angemeldet, admin, live_server):
    from apps.serienbriefe.models import Vorlage

    for name in ("Einladung Versammlung", "Rundbrief"):
        Vorlage.objects.create(name=name, betreff=name, text="Guten Tag")
    seite = angemeldet(admin)
    adresse = live_server.url + reverse("mitglieder:versammlung")
    seite.goto(adresse)
    with seite.expect_response(lambda r: r.url.endswith("/vorlagen/merken/")) as antwort:
        seite.locator("#vorlage").select_option(label="Rundbrief – ohne Tagesordnung")
    assert antwort.value.status == 204
    seite.goto(live_server.url + reverse("core:start"))
    seite.goto(adresse)
    expect(seite.locator("#vorlage option:checked")).to_have_text("Rundbrief – ohne Tagesordnung")
