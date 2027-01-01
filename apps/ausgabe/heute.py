"""Kachel „Ausgabe heute“ auf der Startseite (ADR 0279): alle Ausgabestellen, die heute Ausgabe
haben, mit ihrem Stand – wie viele Haushalte schon da waren und wann zuletzt jemand eingetragen
wurde. Die Zahlen kommen aus ``stelle.fortschritt()``; hier steht nur, was die Übersicht dazu
braucht. Nur Summen je Ausgabestelle, nie einzelne Kunden."""

import datetime as dt
from dataclasses import dataclass

from django.utils import timezone

from apps.ausgabe import ausgabetag
from apps.ausgabe import stelle as stelle_wahl
from apps.ausgabe.models import Schliesszeit
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle, Haushalt, KundenEinstellungen

RECHT = "ausgabe.uebersicht"
# So lange ohne neue Abholung, obwohl noch Haushalte fehlen: Die Karte wird dezent markiert
STILL_MINUTEN = 30
# So lange ohne neue Abholung: Die Ausgabe gilt als beendet, auch wenn noch Haushalte fehlen
BEENDET_MINUTEN = 60


@dataclass
class Karte:
    stelle: Ausgabestelle
    fortschritt: stelle_wahl.Fortschritt
    erwachsene: int
    kinder: int
    geschlossen: bool = False  # heute liegt in einer Schließzeit der Ausgabestelle
    feiertag: str = ""  # Name des gesetzlichen Feiertags, an dem keine Ausgabe ist
    beginn: dt.time | None = None  # früheste Uhrzeit der Kundengruppen, die heute dran sind

    @property
    def beginn_text(self) -> str:
        return f"{self.beginn:%H:%M}" if self.beginn else ""

    @property
    def prozent(self) -> int:
        f = self.fortschritt
        return round(100 * f.abgeholt / f.erwartet) if f.erwartet else 0

    @property
    def personen(self) -> int:
        return self.erwachsene + self.kinder

    @property
    def stand(self) -> str:
        f = self.fortschritt
        if not f.abgeholt:
            return "geschlossen" if self.geschlossen or self.feiertag else "offen"
        if not f.offen:
            return "fertig"
        if f.letzte and timezone.now() - f.letzte > dt.timedelta(minutes=BEENDET_MINUTEN):
            return "beendet"
        return "laeuft"

    @property
    def stand_text(self) -> str:
        return {
            "geschlossen": "heute geschlossen",
            "offen": "noch nicht begonnen",
            "laeuft": "läuft",
            "beendet": "beendet",
            "fertig": "fertig",
        }[self.stand]

    @property
    def still(self) -> bool:
        """Läuft, aber seit einer Weile ist niemand mehr eingetragen worden."""
        f = self.fortschritt
        if self.stand != "laeuft" or f.letzte is None:
            return False
        return timezone.now() - f.letzte > dt.timedelta(minutes=STILL_MINUTEN)

    @property
    def letzte_uhrzeit(self) -> str:
        f = self.fortschritt
        return f"{timezone.localtime(f.letzte):%H:%M}" if f.letzte else ""


def darf(benutzer) -> bool:
    return rollen.hat_recht(benutzer, RECHT)


def _personen(stelle, heute: dt.date) -> tuple[int, int]:
    """(Erwachsene, Kinder) der Haushalte, die heute hier abgeholt haben."""
    kind_bis = KundenEinstellungen.laden().kind_bis_alter
    haushalte = (
        Haushalt.objects.filter(abholungen__datum=heute, abholungen__ausgabestelle=stelle)
        .distinct()
        .prefetch_related("personen")
    )
    erwachsene = kinder = 0
    for h in haushalte:
        e, k = h.groesse(kind_bis, heute)
        erwachsene, kinder = erwachsene + e, kinder + k
    return erwachsene, kinder


def _beginn(stelle, heute: dt.date) -> dt.time | None:
    """Wann die Ausgabe heute beginnt: die früheste Uhrzeit der Kundengruppen, die heute hier
    dran sind (auch bei zusätzlichen Ausgaben). None, wenn bei keiner eine Uhrzeit steht."""
    zeiten = [g.uhrzeit for g in ausgabetag.gruppen_am(stelle, heute) if g.uhrzeit]
    return min(zeiten) if zeiten else None


def karten(heute: dt.date | None = None) -> list[Karte]:
    """Je Ausgabestelle mit Ausgabe heute (auch zusätzliche Ausgaben) eine Karte, nach Namen."""
    heute = heute or timezone.localdate()
    ergebnis = []
    for s in Ausgabestelle.objects.order_by("name"):
        if not stelle_wahl.noch_waehlbar(s, heute):
            continue
        f = stelle_wahl.fortschritt(s, heute)
        if f is None:
            continue
        erwachsene, kinder = _personen(s, heute) if f.abgeholt else (0, 0)
        geschlossen = Schliesszeit.am(s, heute) is not None
        frei = ausgabetag.feiertag(s, heute)
        ergebnis.append(Karte(s, f, erwachsene, kinder, geschlossen, frei, _beginn(s, heute)))
    return ergebnis
