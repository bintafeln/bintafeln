"""Teilnahmen nachtragen zeigt zuerst nur, wer fehlt (ADR 0241). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.ausgabe import sonderaktion_nachtragen as nachtragen
from apps.ausgabe.models import Teilnahme
from tests.test_sonderaktion_nachtragen import welt  # noqa: F401

pytestmark = pytest.mark.django_db


def _url(a):
    return reverse("ausgabe:sonderaktion_nachtragen", args=[a.pk])


def _seite(client, welt, **mehr):  # noqa: F811
    daten = {"datum": welt["gestern"].isoformat(), **mehr}
    return client.get(_url(welt["a"]), daten).content.decode()


def test_nur_fehlende(admin, welt):  # noqa: F811
    zeilen = nachtragen.liste(admin, welt["a"], welt["gestern"])
    assert [z.h.kundennummer for z in nachtragen.nur_fehlende(zeilen)] == ["101", "201"]


def test_vorgabe_zeigt_nur_wer_fehlt(admin_client, welt):  # noqa: F811
    # 201 hat schon an einem früheren Tag der Aktion teilgenommen
    Teilnahme.objects.create(aktion=welt["a"], kundennummer="201", ausgabestelle=welt["sued"],
                             zeitpunkt=dt.datetime.combine(welt["gestern"] - dt.timedelta(days=1),
                                                           dt.time(10, 0), dt.UTC))  # fmt: skip
    html = _seite(admin_client, welt)
    assert 'name="nummer" value="101"' in html
    assert ">201<" not in html and ">103<" not in html
    assert "Nur mit gültigem Ausweis" not in html
    assert "Gezeigt werden nur die fehlenden" in html
    alle = _seite(admin_client, welt, zeigen="alle")
    assert "Nur mit gültigem Ausweis" in alle and 'name="nummer" value="201"' not in alle


def test_niemand_fehlt(admin_client, welt):  # noqa: F811
    for nummer in ("101", "201"):
        Teilnahme.objects.create(aktion=welt["a"], kundennummer=nummer)
    assert "Niemand fehlt" in _seite(admin_client, welt)


def test_zeigen_bleibt_nach_dem_eintragen(admin_client, welt):  # noqa: F811
    antwort = admin_client.post(_url(welt["a"]), {"datum": welt["gestern"].isoformat(),
                                                  "zeigen": "alle", "nummer": ["101"]})  # fmt: skip
    assert antwort.status_code == 302 and "zeigen=alle" in antwort["Location"]
