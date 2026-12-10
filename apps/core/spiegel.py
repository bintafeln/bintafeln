"""Notfall-Kopie (ADR 0270): eine zweite Installation, die jede Nacht die neueste Sicherung der
Hauptinstallation einliest.

Das Einlesen selbst macht ``./betrieb spiegel einlesen`` auf dem Server (gestartet vom Dienst
``updater``). Hier steht nur, was das Programm dazu wissen muss: ob diese Installation gerade
eine Kopie ist (dann bleibt sie still – keine Mails, kein Push, kein Bankabruf), von wann ihr
Stand ist und wie man sie aus der Oberfläche zur echten Installation macht und zurück.
"""

from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.core import update

SCHLUESSEL = "spiegel:stand"
DIENST = "spiegel"
STILL = "Diese Installation ist eine Notfall-Kopie und verschickt nichts nach außen."


def aktiv() -> bool:
    """Ist diese Installation gerade eine Notfall-Kopie?"""
    return bool(settings.SPIEGEL)


def bereit() -> bool:
    """Ist hier eine Notfall-Kopie eingerichtet (auch wenn sie gerade echte Installation ist)?"""
    return bool(settings.SPIEGEL_BEREIT)


@dataclass
class Stand:
    sicherung: str = ""  # Name der eingelesenen Sicherung, z. B. 2026-12-10_030000
    eingelesen: datetime | None = None
    fehler: str = ""

    @property
    def stand_von(self) -> datetime | None:
        """Zeitpunkt der Sicherung (Ortszeit des Servers), aus ihrem Namen."""
        try:
            roh = datetime.strptime(self.sicherung, "%Y-%m-%d_%H%M%S")
        except ValueError:
            return None
        return timezone.make_aware(roh)


def stand() -> Stand:
    daten = cache.get(SCHLUESSEL) or {}
    return Stand(
        sicherung=daten.get("sicherung", ""),
        eingelesen=daten.get("eingelesen"),
        fehler=daten.get("fehler", ""),
    )


def stand_setzen(sicherung: str = "", fehler: str = "") -> None:
    """Vom Server nach jedem Versuch (Befehl ``spiegel_stand``). Ein Fehler lässt den Stand der
    zuletzt eingelesenen Sicherung stehen."""
    daten = cache.get(SCHLUESSEL) or {}
    if sicherung:
        daten = {"sicherung": sicherung, "eingelesen": timezone.now(), "fehler": ""}
    else:
        daten["fehler"] = fehler[:300]
    cache.set(SCHLUESSEL, daten, None)


def schalten(zur_kopie: bool, von: str) -> None:
    """Auftrag an den Dienst ``updater``: zur echten Installation machen oder wieder zur Kopie.

    Nur, wo eine Kopie eingerichtet ist – eine gewöhnliche Installation lässt sich aus der
    Oberfläche nie zur Kopie machen (ihr Datenbestand würde in der Nacht ersetzt)."""
    if not bereit():
        raise update.UpdateFehler("Auf dieser Installation ist keine Notfall-Kopie eingerichtet.")
    if zur_kopie == aktiv():
        raise update.UpdateFehler("Das ist schon so eingestellt.")
    update.dienst_schalten(DIENST, zur_kopie, von)
