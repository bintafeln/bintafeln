"""Länge und Fahrzeit einer Tour für die Planung (ADR 0245).

Berechnet einmal über die Routes API von Google und merkt sich das Ergebnis als ``Strecke``
unter einem Prüfwert der Adressfolge (Zentrale → Stationen → Zentrale). Neu gerechnet wird nur,
wenn sich diese Folge ändert – andere Stationen, andere Reihenfolge, andere Anschrift oder eine
andere Zentrale. Touren mit gleicher Folge teilen sich das Ergebnis."""

import datetime as dt
import hashlib
import json
import urllib.error
from dataclasses import dataclass
from urllib.request import Request, urlopen

from django.utils import timezone

from apps.touren.models import Strecke

ADRESSE = "https://routes.googleapis.com/directions/v2:computeRoutes"
MAX_ZWISCHEN = 25  # Zwischenziele je Anfrage, die die Routes API annimmt
ZEIT = 15  # Sekunden je Anfrage
UNBENUTZT_TAGE = 180  # danach wird eine gemerkte Strecke vergessen


class StreckeFehler(Exception):
    pass


@dataclass
class Ergebnis:
    meter: int
    sekunden: int

    @property
    def km(self) -> str:
        return f"{self.meter / 1000:.1f}".replace(".", ",")

    @property
    def fahrzeit(self) -> str:
        minuten = round(self.sekunden / 60)
        stunden, minuten = divmod(minuten, 60)
        if not stunden:
            return f"{minuten} Min."
        return f"{stunden} Std. {minuten} Min." if minuten else f"{stunden} Std."


def kette(ziele: list[str], zentrale: str = "") -> list[str]:
    """Die Adressfolge, wie die Routenvorschau sie fährt."""
    if not ziele:
        return []
    return ([zentrale] if zentrale else []) + list(ziele) + ([zentrale] if zentrale else [])


def kennung(folge: list[str]) -> str:
    return hashlib.sha256("\n".join(a.strip() for a in folge).encode()).hexdigest()


def gemerkt(folge: list[str]) -> Ergebnis | None:
    """Das gespeicherte Ergebnis zu dieser Folge – ohne Google zu fragen."""
    if len(folge) < 2:
        return None
    s = Strecke.objects.filter(kennung=kennung(folge)).first()
    if s is None:
        return None
    if s.benutzt_am < timezone.now() - dt.timedelta(days=1):
        Strecke.objects.filter(pk=s.pk).update(benutzt_am=timezone.now())
    return Ergebnis(s.meter, s.sekunden)


def _anfrage(daten: dict, schluessel: str) -> dict:
    # Nur die feste https-Adresse oben, nie Eingaben von außen
    anfrage = Request(ADRESSE, data=json.dumps(daten).encode(), method="POST", headers={  # noqa: S310
        "Content-Type": "application/json",
        "X-Goog-Api-Key": schluessel,
        "X-Goog-FieldMask": "routes.distanceMeters,routes.duration",
    })  # fmt: skip
    try:
        with urlopen(anfrage, timeout=ZEIT) as antwort:  # noqa: S310
            return json.load(antwort)
    except urllib.error.HTTPError as fehler:
        if fehler.code in (401, 403):
            raise StreckeFehler(
                "Google lehnt den Schlüssel ab. Im Google-Projekt die „Routes API“ einschalten; "
                "ein Schlüssel, der auf die Adresse der Webseite beschränkt ist, geht dafür nicht "
                "– dann einen eigenen Schlüssel für die Entfernung eintragen."
            ) from fehler
        raise StreckeFehler(f"Google antwortet mit Fehler {fehler.code}.") from fehler
    except (OSError, ValueError) as fehler:
        raise StreckeFehler("Google ist gerade nicht erreichbar.") from fehler


def _teile(folge: list[str]) -> list[list[str]]:
    # Abschnitte, die sich an den Enden überlappen: Ziel des einen = Start des nächsten
    teile, anfang = [], 0
    while anfang < len(folge) - 1:
        teile.append(folge[anfang : anfang + MAX_ZWISCHEN + 2])
        anfang += MAX_ZWISCHEN + 1
    return teile


def berechnen(folge: list[str], schluessel: str) -> Ergebnis:
    """Gemerktes Ergebnis oder neu bei Google berechnet und gemerkt."""
    vorhanden = gemerkt(folge)
    if vorhanden:
        return vorhanden
    if len(folge) < 2:
        raise StreckeFehler("Für eine Strecke braucht es mindestens zwei Adressen.")
    if not schluessel:
        raise StreckeFehler("Es ist kein Google-Schlüssel eingetragen.")
    meter = sekunden = 0
    for teil in _teile(folge):
        daten = {
            "origin": {"address": teil[0]},
            "destination": {"address": teil[-1]},
            "intermediates": [{"address": a} for a in teil[1:-1]],
            "travelMode": "DRIVE",
            "languageCode": "de",
        }
        routen = _anfrage(daten, schluessel).get("routes") or []
        if not routen:
            raise StreckeFehler("Google findet für diese Adressen keine Route.")
        meter += int(routen[0].get("distanceMeters") or 0)
        sekunden += int(str(routen[0].get("duration") or "0s").rstrip("s") or 0)
    Strecke.objects.update_or_create(kennung=kennung(folge),
                                     defaults={"meter": meter, "sekunden": sekunden})  # fmt: skip
    return Ergebnis(meter, sekunden)


def fristen_anwenden() -> int:
    """Lange nicht mehr gebrauchte Strecken vergessen."""
    grenze = timezone.now() - dt.timedelta(days=UNBENUTZT_TAGE)
    return Strecke.objects.filter(benutzt_am__lt=grenze).delete()[0]
