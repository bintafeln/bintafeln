"""Getippte Daten großzügig lesen (ADR 0198)."""

import datetime as dt

import pytest

from apps.core import datumstext

HEUTE = dt.date(2026, 12, 1)
JUNI = dt.date(2026, 6, 30)


@pytest.mark.parametrize("text", [
    "30.06.2026", "30062026", "30.06.26", "300626", "30.6.26", "30/06/2026", "30-06-2026",
    "30 06 2026", " 30.06.2026 ", "2026-06-30", "30.6.2026.",
])  # fmt: skip
def test_viele_schreibweisen_ein_datum(text):
    assert datumstext.lesen(text, HEUTE) == JUNI


def test_zweistellige_jahre():
    assert datumstext.lesen("15.03.80", HEUTE) == dt.date(1980, 3, 15)  # Geburtstag
    assert datumstext.lesen("01.01.40", HEUTE) == dt.date(2040, 1, 1)  # bis heute + 20 Jahre
    assert datumstext.lesen("01.01.47", HEUTE) == dt.date(1947, 1, 1)


@pytest.mark.parametrize(
    "text", ["31.06.2026", "10/31/2026", "3006", "30.06", "abc", "", "1234567"]
)
def test_kein_datum(text):
    assert datumstext.lesen(text, HEUTE) is None
    assert datumstext.deutsch(text) == text  # bleibt stehen, das Formular meldet den Fehler


def test_formular_nimmt_ziffern_ohne_punkte(db):
    from django import forms

    from apps.konten.forms import DatumEingabe

    class Form(forms.Form):
        datum = forms.DateField(widget=DatumEingabe())

    for text in ("30062026", "30.06.26", "30-6-2026"):
        f = Form({"datum": text})
        assert f.is_valid(), text
        assert f.cleaned_data["datum"] == JUNI
    assert not Form({"datum": "31062026"}).is_valid()
