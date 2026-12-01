"""Doppelte Einträge im Adressbuch finden (Filter „Nur doppelte Namen“).

Verglichen werden die Wörter des Namens, egal in welchem Feld und in welcher Reihenfolge sie
stehen: „Clara Mustermann“ als Vor- und Nachname, vertauscht („Mustermann“ / „Clara“), ganz im
Nachnamen („Clara Mustermann“ oder „Mustermann, Clara“) oder als Organisation ergeben denselben
Schlüssel. Groß-/Kleinschreibung, Umlaute (ä = ae, ß = ss), Akzente, Satzzeichen, Titel und
Anreden zählen nicht. Es wird nur gefunden, nichts zusammengelegt oder gelöscht.
"""

from __future__ import annotations

from collections import defaultdict

from apps.adressen.models import Adresse
from apps.kunden.namen import normal

# Wörter, die nichts über die Person sagen
OHNE = {"dr", "prof", "med", "dipl", "ing", "herr", "herrn", "frau", "familie", "fam",
        "eheleute", "und", "u"}  # fmt: skip


def schluessel(vorname: str, nachname: str, organisation: str = "") -> str:
    """Die Namenswörter sortiert und ohne Doppelte; leer, wenn kein Name da ist."""
    woerter = {w for w in normal(f"{vorname} {nachname} {organisation}").split()
               if w not in OHNE and len(w) > 1}  # fmt: skip
    return " ".join(sorted(woerter))


def gruppen() -> dict[str, list[dict]]:
    """Alle Schlüssel, die im ganzen Adressbuch mehr als einmal vorkommen, mit ihren Adressen
    (pk, Name, Nummer zum Anzeigen)."""
    alle: dict[str, list[dict]] = defaultdict(list)
    for pk, vor, nach, org, nummer in Adresse.objects.values_list(
        "pk", "vorname", "nachname", "organisation", "nummer"
    ):
        s = schluessel(vor, nach, org)
        if s:
            name = ", ".join(t for t in (nach or org, vor) if t)
            alle[s].append({"pk": pk, "name": name, "nummer": nummer})
    return {s: liste for s, liste in alle.items() if len(liste) > 1}


def zuordnung(gruppen_: dict[str, list[dict]]) -> dict[int, str]:
    """pk → Schlüssel für alle doppelten Adressen."""
    return {a["pk"]: s for s, liste in gruppen_.items() for a in liste}
