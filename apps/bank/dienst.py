"""Verbindung zum Dienst „bank“ (ADR 0186). bintafeln spricht nie selbst mit einer Bank; es
schickt dem Dienst Aufträge und fragt den Stand ab. In Tests ``dienst._anfrage`` ersetzen."""

import json
import urllib.error
import urllib.request

from django.conf import settings

from apps.core import spiegel

AKTIV = ("laeuft", "warte_auf_freigabe")


class BankFehler(Exception):
    """Meldung für die Oberfläche."""


def verfuegbar() -> bool:
    """Ist der Dienst für diese Installation eingeschaltet (gemeinsamer Schlüssel gesetzt)?"""
    return bool(settings.BANK_SCHLUESSEL)


def _anfrage(pfad: str, daten: dict) -> dict:
    if spiegel.aktiv():  # Notfall-Kopie (ADR 0270): kein Abruf, keine Lastschrift
        raise BankFehler(spiegel.STILL)
    anfrage = urllib.request.Request(  # noqa: S310 – feste Adresse des eigenen Dienstes
        settings.BANK_URL + pfad,
        data=json.dumps(daten).encode(),
        headers={"X-Bank-Schluessel": settings.BANK_SCHLUESSEL,
                 "Content-Type": "application/json"},
        method="POST",
    )  # fmt: skip
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:  # noqa: S310
            return json.loads(antwort.read())
    except urllib.error.HTTPError as fehler:
        try:
            meldung = json.loads(fehler.read()).get("fehler") or ""
        except ValueError:
            meldung = ""
        raise BankFehler(
            meldung or f"Der Bank-Dienst meldet einen Fehler ({fehler.code})."
        ) from None
    except (OSError, ValueError) as fehler:
        raise BankFehler(
            "Der Bank-Dienst ist nicht erreichbar. Auf dem Server einschalten: sudo ./betrieb bank"
        ) from fehler


def auftrag(art: str, kennung: str, **daten) -> dict:
    return _anfrage(f"/{art}", {"kennung": kennung, **daten})


def stand(kennung: str) -> dict:
    """Stand des Auftrags dieses Zugangs; bei einer Störung ``{"stand": "stoerung", …}``."""
    try:
        return _anfrage("/stand", {"kennung": kennung})
    except BankFehler as fehler:
        return {"stand": "stoerung", "schritt": "", "fehler": str(fehler), "art": "",
                "ergebnis": {}}  # fmt: skip
