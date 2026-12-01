"""Getippte Daten großzügig lesen (ADR 0198): „30.06.2026“, „30062026“, „30.06.26“, „300626“,
„30.6.26“, „30/06/2026“, „30-06-2026“ oder „30 06 2026“ meinen alle den 30. Juni 2026.

Dieselbe Regel steht in ``static/js/datum.js`` (``tolerant()``), damit das Feld schon beim
Verlassen die übliche Schreibweise zeigt; hier greift sie auch ohne JavaScript."""

from __future__ import annotations

import datetime as dt
import re

_GETRENNT = re.compile(r"^(\d{1,2})[.\-/ ]+(\d{1,2})[.\-/ ]+(\d{2}|\d{4})\.?$")
_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
SPANNE = 20  # zweistellige Jahre: bis heute + 20 Jahre 20xx, sonst 19xx („15.03.80“ = 1980)


def jahr(zweistellig: int, heute: dt.date | None = None) -> int:
    heute = heute or dt.date.today()
    jahr = 2000 + zweistellig
    return jahr if jahr <= heute.year + SPANNE else jahr - 100


def lesen(text: str, heute: dt.date | None = None) -> dt.date | None:
    """Das Datum zu einem getippten Text, oder None, wenn es keins ist."""
    text = " ".join((text or "").split())
    if m := _ISO.match(text):
        j, mo, t = (int(x) for x in m.groups())
    elif m := _GETRENNT.match(text):
        t, mo, j = (int(x) for x in m.groups())
        if len(m.group(3)) == 2:
            j = jahr(j, heute)
    elif text.isdigit() and len(text) in (6, 8):
        t, mo, j = int(text[:2]), int(text[2:4]), int(text[4:])
        if len(text) == 6:
            j = jahr(j, heute)
    else:
        return None
    try:
        return dt.date(j, mo, t)
    except ValueError:
        return None


def deutsch(text: str) -> str:
    """Getippter Text in der üblichen Schreibweise TT.MM.JJJJ; was kein Datum ist, bleibt, wie es
    ist (dann meldet das Formular den Fehler wie gewohnt)."""
    datum = lesen(text)
    return f"{datum:%d.%m.%Y}" if datum else text
