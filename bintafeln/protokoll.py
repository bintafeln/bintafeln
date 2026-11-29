"""Zugriffsprotokoll des Webservers ohne geheime Schlüssel.

Geräte ohne Anmeldung (Monitor, Kiosk), Angebote und Einladungen öffnen ihre Seite über einen
langen Zufallsschlüssel in der Adresse. Im Zugriffsprotokoll (``docker compose logs``) stünde er
im Klartext. Diese Klasse ersetzt solche Schlüssel durch „…“, bevor die Zeile geschrieben wird.
"""

import re

from gunicorn.glogging import Logger

# Ab 20 Zeichen aus Buchstaben, Ziffern, „-“ und „_“ am Stück: so sehen die Schlüssel aus
# (secrets.token_urlsafe, signierte Marken), gewöhnliche Adressen nicht.
_SCHLUESSEL = re.compile(r"[A-Za-z0-9_-]{20,}")
_FELDER = ("r", "U", "q", "f")  # Anfragezeile, Pfad, Abfrage, verweisende Seite


def ohne_schluessel(text: str) -> str:
    return _SCHLUESSEL.sub("…", text)


class Zugriffsprotokoll(Logger):
    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        for feld in _FELDER:
            wert = atoms.get(feld)
            if isinstance(wert, str):
                atoms[feld] = ohne_schluessel(wert)
        return atoms
