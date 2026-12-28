"""Alle Übersetzungen eigener Texte an einer Stelle (ADR 0290).

Eigene Texte der Tafel gibt es an mehreren Stellen (Antragsformular, Einladungen der Warteliste,
Einladung zu einer zusätzlichen Ausgabe). Jede Stelle pflegt ihre Übersetzungen selbst; hier steht
nur zusammen, wo etwas fehlt, und der eine API-Schlüssel, mit dem alle übersetzen. Module melden
ihre Texte über den Haken ``Modul.uebersetzungen``.
"""

from dataclasses import dataclass

from django.urls import reverse

from apps.konten import rollen

RECHTE = ("einstellungen.tafel", "einstellungen.antraege")  # wer die Seite sieht


@dataclass
class Bereich:
    titel: str
    wofuer: str  # ein Satz: welche Texte, wer bekommt sie
    recht: str  # wer die Texte pflegt – nur diese Person bekommt Zeile und Link
    adresse: str
    link: str  # Beschriftung des Links zur Seite, auf der übersetzt wird
    fehlt: tuple = ()  # Namen der Sprachen ohne Übersetzung der eigenen Texte
    eigene: bool = True  # gibt es eigene Texte, die eine Übersetzung brauchen?
    hinweis: str = ""  # statt des Stands, z. B. „wird je Einladung übersetzt“


def _antraege() -> Bereich:
    from apps.antraege import uebersetzen

    return Bereich(
        "Antragsformular",
        "Überschrift, Einleitung, Seite nach dem Absenden und Antwortmail des Online-Antrags.",
        "einstellungen.antraege", reverse("antraege:texte", args=["de"]), "Texte: Deutsch",
        fehlt=tuple(s.deutsch for s in uebersetzen.luecken()),
        eigene=bool(uebersetzen.deutsche_texte()),
    )  # fmt: skip


def _einladung() -> Bereich:
    return Bereich(
        "Kunden einladen",
        "Einladung der Kunden zu einer zusätzlichen Ausgabe.",
        "ausgabe.einladen", reverse("ausgabe:einladungen"), "Kunden einladen",
        hinweis="Ein eigener Text wird je Einladung im Entwurf übersetzt; ohne eigenen Text "
        "gehen die mitgelieferten Sätze der Sprache hinaus.",
    )  # fmt: skip


def bereiche(benutzer) -> list[Bereich]:
    """Die Bereiche mit eigenen Texten, die ``benutzer`` pflegen darf."""
    from apps.core import module

    alle = [_antraege(), _einladung()]
    an = module.eingeschaltet()
    for m in module.alle():
        if m.kennung in an and m.uebersetzungen:
            alle.extend(m.uebersetzungen())
    return [b for b in alle if rollen.hat_recht(benutzer, b.recht)]


def fehlend(benutzer) -> list[Bereich]:
    """Bereiche, in denen eigenen Texten eine Übersetzung fehlt (für den Hinweis der Startseite)."""
    if not rollen.hat_recht(benutzer, *RECHTE):
        return []
    return [b for b in bereiche(benutzer) if b.fehlt]
