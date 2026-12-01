"""Doppelte Einträge im Adressbuch finden (Filter „Nur doppelte Namen“).

Verglichen werden die Wörter des Namens, egal in welchem Feld und in welcher Reihenfolge sie
stehen: „Clara Mustermann“ als Vor- und Nachname, vertauscht („Mustermann“ / „Clara“), ganz im
Nachnamen („Clara Mustermann“ oder „Mustermann, Clara“) oder als Organisation ergeben denselben
Schlüssel. Groß-/Kleinschreibung, Umlaute (ä = ae, ß = ss), Akzente, Satzzeichen, Titel und
Anreden zählen nicht. Es wird nur gefunden, nichts zusammengelegt oder gelöscht.

Organisationen (Märkte, Firmen …) heißen oft gleich und sind doch verschiedene Standorte: Bei ihnen
muss auch die Anschrift (PLZ, Straße mit Hausnummer) übereinstimmen. Personen gelten schon bei
gleichem Namen als doppelt – sie können umgezogen sein.
"""

from __future__ import annotations

import re
from collections import defaultdict

from apps.adressen.models import Adresse
from apps.kunden.namen import UMLAUTE, normal

# Wörter, die nichts über die Person sagen
OHNE = {"dr", "prof", "med", "dipl", "ing", "herr", "herrn", "frau", "familie", "fam",
        "eheleute", "und", "u"}  # fmt: skip


def schluessel(vorname: str, nachname: str, organisation: str = "") -> str:
    """Die Namenswörter sortiert und ohne Doppelte; leer, wenn kein Name da ist."""
    woerter = {w for w in normal(f"{vorname} {nachname} {organisation}").split()
               if w not in OHNE and len(w) > 1}  # fmt: skip
    return " ".join(sorted(woerter))


def anschrift(strasse: str, plz: str, ort: str) -> str:
    """Anschrift zum Vergleichen: PLZ (sonst Ort) und Straße mit Hausnummer, ohne Leer- und
    Satzzeichen; „Straße“, „Strasse“ und „Str.“ sind dasselbe."""
    weg = (strasse or "").lower().translate(UMLAUTE)
    weg = re.sub(r"[^a-z0-9]+", "", re.sub(r"strasse|str\.", "str", weg))
    wo = re.sub(r"\s+", "", plz or "") or normal(ort)
    return f"{wo}|{weg}" if (wo or weg) else ""


def gruppen() -> dict[str, list[dict]]:
    """Alle Schlüssel, die im ganzen Adressbuch mehr als einmal vorkommen, mit ihren Adressen
    (pk, Name, Nummer zum Anzeigen)."""
    alle: dict[str, list[dict]] = defaultdict(list)
    for pk, art, vor, nach, org, nummer, strasse, plz, ort in Adresse.objects.values_list(
        "pk", "art", "vorname", "nachname", "organisation", "nummer", "strasse", "plz", "ort"
    ):
        s = schluessel(vor, nach, org)
        if s and art == Adresse.Art.ORGANISATION:
            # gleicher Name an anderer Anschrift ist ein anderer Standort, kein Doppelter
            s = f"{s} @ {anschrift(strasse, plz, ort)}"
        if s:
            name = ", ".join(t for t in (nach or org, vor) if t)
            alle[s].append({"pk": pk, "name": name, "nummer": nummer})
    return {s: liste for s, liste in alle.items() if len(liste) > 1}


def zuordnung(gruppen_: dict[str, list[dict]]) -> dict[int, str]:
    """pk → Schlüssel für alle doppelten Adressen."""
    return {a["pk"]: s for s, liste in gruppen_.items() for a in liste}
