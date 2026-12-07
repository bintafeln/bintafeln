"""Regeln des Moduls Anrufbeantworter (ADR 0261).

Home Assistant holt die Nachrichten aus der Fritzbox und schickt sie an bintafeln – bintafeln ruft
nie ein Gerät im Netz der Tafel auf. Zuerst kommt die Liste der Nachrichten (``melden()``), die
Antwort nennt die Nachrichten, deren Aufnahme noch fehlt; die kommt dann einzeln
(``aufnahme_ablegen()``).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets

from django.utils import timezone

from apps.anrufbeantworter.models import (
    ORDNER,
    AnrufbeantworterEinstellungen,
    Geloescht,
    Nachricht,
)
from apps.core import privatdateien

HOECHSTENS = 200  # Nachrichten je Meldung
AUFNAHMEN_JE_MELDUNG = 5  # so viele fehlende Aufnahmen fordert eine Antwort an
AUFNAHME_MB = 20
VERBUNDEN_MINUTEN = 30  # Home Assistant meldet alle fünf Minuten


class AufnahmeFehler(ValueError):
    pass


# --- Schlüssel --------------------------------------------------------------------------------


def _hash(schluessel: str) -> str:
    return hashlib.sha256(schluessel.encode()).hexdigest()


def schluessel_neu() -> str:
    """Neuer Schlüssel für Home Assistant; der alte gilt sofort nicht mehr. Nur dieses eine Mal
    im Klartext."""
    schluessel = secrets.token_urlsafe(32)
    e = AnrufbeantworterEinstellungen.laden()
    e.schluessel_hash, e.schluessel_vom = _hash(schluessel), timezone.now()
    e.save()
    return schluessel


def schluessel_sperren() -> None:
    e = AnrufbeantworterEinstellungen.laden()
    e.schluessel_hash, e.schluessel_vom = "", None
    e.save()


def schluessel_gilt(schluessel: str) -> bool:
    erwartet = AnrufbeantworterEinstellungen.laden().schluessel_hash
    return bool(erwartet and schluessel) and hmac.compare_digest(_hash(schluessel), erwartet)


def verbunden() -> bool | None:
    """None = noch nie gemeldet, sonst ob die letzte Meldung frisch ist."""
    letzter = AnrufbeantworterEinstellungen.laden().letzter_kontakt
    if letzter is None:
        return None
    return timezone.now() - letzter < dt.timedelta(minutes=VERBUNDEN_MINUTEN)


# --- Melden -----------------------------------------------------------------------------------


def _text(wert, laenge: int) -> str:
    return str(wert or "").strip()[:laenge]


def zeitpunkt(text: str) -> dt.datetime | None:
    """Zeitpunkt, wie die Fritzbox ihn liefert („TT.MM.JJ HH:MM“), in der Zeitzone der Tafel."""
    for muster in ("%d.%m.%y %H:%M", "%d.%m.%Y %H:%M"):
        try:
            return timezone.make_aware(dt.datetime.strptime(text.strip(), muster))
        except (ValueError, AttributeError):
            continue
    return None


def kennung(zeile: dict) -> str:
    """Prüfwert einer Nachricht. Die laufende Nummer der Fritzbox taugt nicht: sie wird nach dem
    Löschen neu vergeben."""
    teile = [_text(zeile.get(k), 100) for k in ("anrufbeantworter", "datum", "nummer", "angerufen")]
    return hashlib.sha256("|".join(teile).encode()).hexdigest()[:40]


def melden(zeilen: list) -> list[dict]:
    """Nimmt die Liste der Nachrichten an und liefert die, deren Aufnahme noch fehlt (höchstens
    ``AUFNAHMEN_JE_MELDUNG``, älteste zuerst): Kennung und Stelle in der gemeldeten Liste."""
    e = AnrufbeantworterEinstellungen.laden()
    e.letzter_kontakt = timezone.now()
    e.save(update_fields=["letzter_kontakt"])
    grenze = timezone.now() - dt.timedelta(days=e.aufbewahrung_tage)
    gemeldet = {}
    geloescht = set(Geloescht.objects.values_list("kennung", flat=True))
    for nr, z in enumerate(zeilen[:HOECHSTENS]):
        if not isinstance(z, dict):
            continue
        empfangen = zeitpunkt(_text(z.get("datum"), 20))
        if empfangen is None or empfangen < grenze:
            continue  # ohne Zeitpunkt nicht zuzuordnen; zu alte wären gleich wieder gelöscht
        k = kennung(z)
        if k in geloescht:
            continue
        Nachricht.objects.get_or_create(kennung=k, defaults={
            "anrufbeantworter": _text(z.get("anrufbeantworter"), 100),
            "nummer": _text(z.get("nummer"), 40),
            "name": _text(z.get("name"), 100),
            "angerufen": _text(z.get("angerufen"), 40),
            "dauer": _text(z.get("dauer"), 10),
            "empfangen_am": empfangen,
        })  # fmt: skip
        gemeldet.setdefault(k, nr)
    fehlen = Nachricht.objects.filter(kennung__in=gemeldet, datei="").order_by("empfangen_am")
    return [{"kennung": k, "nr": gemeldet[k]}
            for k in fehlen.values_list("kennung", flat=True)[:AUFNAHMEN_JE_MELDUNG]]  # fmt: skip


def dateityp(daten: bytes) -> str:
    """Art der Aufnahme nach ihrem Inhalt – nie nach dem, was der Absender behauptet."""
    if daten[:4] == b"RIFF" and daten[8:12] == b"WAVE":
        return "audio/wav"
    if daten[:3] == b"ID3" or (len(daten) > 1 and daten[0] == 0xFF and daten[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    if daten[:4] == b"OggS":
        return "audio/ogg"
    return "application/octet-stream"


def aufnahme_ablegen(kennung_: str, daten: bytes) -> Nachricht:
    """Legt die Aufnahme einer gemeldeten Nachricht verschlüsselt ab (einmal; eine vorhandene
    bleibt)."""
    nachricht = Nachricht.objects.filter(kennung=kennung_).first()
    if nachricht is None:
        raise AufnahmeFehler("Diese Nachricht ist nicht gemeldet.")
    if not daten:
        raise AufnahmeFehler("Die Aufnahme ist leer.")
    if len(daten) > AUFNAHME_MB * 1024 * 1024:
        raise AufnahmeFehler(f"Die Aufnahme ist größer als {AUFNAHME_MB} MB.")
    if nachricht.datei:
        return nachricht
    nachricht.datei = privatdateien.ablegen(ORDNER, daten)
    nachricht.datei_typ = dateityp(daten)
    nachricht.save(update_fields=["datei", "datei_typ"])
    return nachricht


def aufnahme(nachricht: Nachricht) -> bytes | None:
    return privatdateien.lesen(ORDNER, nachricht.datei)


# --- Anzeigen und Fristen ---------------------------------------------------------------------


def loeschen(benutzer, nachricht: Nachricht) -> None:
    """In den Papierkorb; die Fritzbox meldet sie danach nicht wieder neu an."""
    from apps.core import papierkorb

    Geloescht.objects.get_or_create(kennung=nachricht.kennung,
                                    defaults={"empfangen_am": nachricht.empfangen_am})  # fmt: skip
    papierkorb.loeschen(benutzer, "Nachricht auf dem Anrufbeantworter", str(nachricht),
                        nachricht, recht="anrufbeantworter.loeschen")  # fmt: skip


def neue() -> int:
    return Nachricht.objects.filter(gehoert_am__isnull=True).count()


def fristen() -> None:
    """Nachrichten nach der eingestellten Zahl von Tagen löschen, mit Aufnahme."""
    tage = AnrufbeantworterEinstellungen.laden().aufbewahrung_tage
    grenze = timezone.now() - dt.timedelta(days=tage)
    alte = Nachricht.objects.filter(empfangen_am__lt=grenze)
    for n in alte:
        privatdateien.loeschen(ORDNER, n.datei)
    alte.delete()
    Geloescht.objects.filter(empfangen_am__lt=grenze).delete()
