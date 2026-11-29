"""Vorübergehende Sperre nach zu vielen falschen Passwörtern (ADR 0093, ADR 0120).

Gezählt wird je Benutzername im gemeinsamen Cache. Wie viele Fehlversuche erlaubt sind und wie
lange die Sperre dauert, stellt die Tafel unter „Einstellungen → Systemsteuerung → Anmeldung und
Zwei-Faktor“ ein
(``AnmeldeEinstellungen.fehlversuche`` / ``sperre_minuten``). Ein Admin kann die Sperre einer
Person sofort aufheben.
"""

from django.core.cache import cache


def _schluessel(benutzername: str) -> str:
    return f"anmelden-fehler:{benutzername.lower()}"


def _grenzen() -> tuple[int, int]:
    from apps.konten.models import AnmeldeEinstellungen

    e = AnmeldeEinstellungen.laden()
    return e.fehlversuche, e.sperre_minuten


def ist_gesperrt(benutzername: str) -> bool:
    """Hat der Benutzername die erlaubte Zahl falscher Passwörter erreicht?"""
    return (cache.get(_schluessel(benutzername)) or 0) >= _grenzen()[0]


def fehlversuch(benutzername: str) -> None:
    """Ein falsches Passwort zählen; die Zählung verfällt nach der eingestellten Sperrdauer."""
    # Nicht ``cache.incr``: Das schriebe den Zähler mit der Vorgabe-Dauer des Caches (5 Minuten)
    # zurück statt mit der eingestellten Sperrdauer.
    schluessel = _schluessel(benutzername)
    cache.set(schluessel, (cache.get(schluessel) or 0) + 1, _grenzen()[1] * 60)


def aufheben(benutzername: str) -> None:
    """Zählung löschen: nach erfolgreicher Anmeldung oder wenn ein Admin die Sperre aufhebt."""
    cache.delete(_schluessel(benutzername))


def minuten() -> int:
    return _grenzen()[1]


# Zusätzlich je Besucher-Adresse (IP): Die Sperre je Benutzername bremst nicht, wer ein Passwort
# an vielen Namen durchprobiert. Die Grenze liegt bewusst hoch – an einer Ausgabestelle teilen sich
# alle Geräte eine Adresse, und Vertipper mehrerer Personen sollen dort niemanden aussperren.
JE_ADRESSE = 30


def _adresse(request) -> str:
    from apps.core import besucher

    return f"anmelden-adresse:{besucher.ip(request) if request is not None else ''}"


def adresse_gesperrt(request) -> bool:
    return (cache.get(_adresse(request)) or 0) >= JE_ADRESSE


def adresse_fehlversuch(request) -> None:
    schluessel = _adresse(request)
    cache.set(schluessel, (cache.get(schluessel) or 0) + 1, _grenzen()[1] * 60)
