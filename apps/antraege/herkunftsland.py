"""Aus welchem Land wird das Antragsformular aufgerufen? (ADR 0281)

Das Land des Internetanschlusses kommt aus einer gemeinfreien Länderliste der Internetadressen
(PDDL), die der Server selbst holt und als kompakte Datei ablegt. Die Adresse der Besucher geht
dabei an keinen fremden Dienst und wird nicht gespeichert – gemerkt wird höchstens das Land.

Im Zweifel für die Antragstellenden: Ohne Liste, bei unbekannter Adresse oder im eigenen Netz
gibt es kein Land, und dann wird weder gesperrt noch markiert.
"""

import contextlib
import csv
import datetime as dt
import io
import ipaddress
import logging
import mmap
import os
import struct
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.db.models import F, Sum
from django.utils import timezone

from apps.antraege import sprachen
from apps.antraege.models import AntragEinstellungen, AuslandAbweisung
from apps.core import spiegel
from bintafeln import programm

log = logging.getLogger(__name__)

INLAND = "DE"
ALTER = dt.timedelta(days=7)  # so oft wird die Liste erneuert
PAUSE = 6 * 3600  # Sekunden bis zum nächsten Versuch nach einem Fehler
ZEIT = 60  # Sekunden je Abruf
HOECHSTENS = 80 * 1024 * 1024  # mehr liest der Abruf nie – die Listen haben zusammen rund 30 MB
KENNUNG = b"BTLAND1\n"
FEHLER_SCHLUESSEL = "antraege-laenderliste-fehler"
ZAEHLUNG_TAGE = 365

Pruefung = AntragEinstellungen.Gebiet

# Datei: KENNUNG, Zahl der IPv4-Bereiche, Zahl der IPv6-Bereiche, dann je Bereich Anfang, Ende
# und Land (zwei Buchstaben) – IPv4 mit ganzen Adressen, IPv6 mit den vorderen 64 Bit.
_V4 = struct.Struct(">II2s")
_V6 = struct.Struct(">QQ2s")
_KOPF = struct.Struct(">II")

_offen: dict = {}  # je Prozess: (Änderungszeit, mmap, Zahl v4, Zahl v6)


def datei() -> Path:
    return Path(settings.MEDIA_ROOT) / "laenderliste" / "laender.bin"


def stand() -> dt.datetime | None:
    """Von wann ist die Liste? ``None`` = es gibt noch keine."""
    with contextlib.suppress(OSError):
        return dt.datetime.fromtimestamp(datei().stat().st_mtime, tz=dt.UTC)
    return None


def fehler() -> str:
    return cache.get(FEHLER_SCHLUESSEL) or ""


# --- Liste bauen ----------------------------------------------------------------------------


def _bereiche(text, v6: bool) -> list[tuple[int, int, bytes]]:
    """CSV „Anfang,Ende,Land“ → sortierte Bereiche; benachbarte desselben Landes zusammengelegt."""
    adresse = ipaddress.IPv6Address if v6 else ipaddress.IPv4Address
    schieben = 64 if v6 else 0
    bereiche: list[list] = []
    for zeile in csv.reader(text):
        if len(zeile) < 3 or len(zeile[2]) != 2 or not zeile[2].isalpha():
            continue
        try:
            a, b = int(adresse(zeile[0])) >> schieben, int(adresse(zeile[1])) >> schieben
        except ValueError:
            continue
        bereiche.append([a, b, zeile[2].upper().encode()])
    bereiche.sort()
    fertig: list[list] = []
    for a, b, land in bereiche:
        if fertig and fertig[-1][2] == land and a <= fertig[-1][1] + 1:
            fertig[-1][1] = max(fertig[-1][1], b)
        else:
            fertig.append([a, b, land])
    return [tuple(x) for x in fertig]


def bauen(v4_text, v6_text) -> int:
    """Schreibt die Datei aus den beiden CSV-Texten (Dateiobjekte); liefert die Zahl der Bereiche.
    Die alte Datei bleibt, bis die neue ganz geschrieben ist."""
    v4, v6 = _bereiche(v4_text, v6=False), _bereiche(v6_text, v6=True)
    if not v4:
        raise ValueError("Die Länderliste ist leer oder hat ein unbekanntes Format.")
    ziel = datei()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    fd, vorlaeufig = tempfile.mkstemp(dir=ziel.parent, suffix=".neu")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(KENNUNG + _KOPF.pack(len(v4), len(v6)))
            f.writelines(_V4.pack(*x) for x in v4)
            f.writelines(_V6.pack(*x) for x in v6)
        os.replace(vorlaeufig, ziel)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(vorlaeufig)
    return len(v4) + len(v6)


def _laden(adresse: str) -> str:
    """Holt eine der beiden Listen (in Tests ersetzt). Nur https, begrenzte Größe."""
    if not adresse.startswith("https://"):
        raise ValueError("Die Länderliste wird nur über https geholt.")
    anfrage = Request(adresse, headers={"User-Agent": programm.NAME})  # noqa: S310
    with urlopen(anfrage, timeout=ZEIT) as antwort:  # noqa: S310
        roh = antwort.read(HOECHSTENS + 1)
    if len(roh) > HOECHSTENS:
        raise ValueError("Die Länderliste ist unerwartet groß.")
    return roh.decode("ascii", errors="replace")


def aktualisieren() -> int:
    """Holt beide Listen und baut die Datei neu. Fehler steigen auf."""
    v4 = _laden(settings.LAENDERLISTE_V4)
    v6 = _laden(settings.LAENDERLISTE_V6)
    anzahl = bauen(io.StringIO(v4), io.StringIO(v6))
    cache.delete(FEHLER_SCHLUESSEL)
    return anzahl


def faellig_aktualisieren(jetzt=None) -> bool:
    """Für den regelmäßigen Lauf: holt die Liste, wenn die Prüfung eingeschaltet und die Liste
    älter als eine Woche ist (oder fehlt). Nach einem Fehler erst nach ``PAUSE`` wieder. Eine
    Notfall-Kopie (ADR 0270) holt nichts."""
    if AntragEinstellungen.laden().ausland == Pruefung.AUS or spiegel.aktiv():
        return False
    jetzt = jetzt or timezone.now()
    von = stand()
    if (von and jetzt - von < ALTER) or cache.get(FEHLER_SCHLUESSEL):
        return False
    try:
        aktualisieren()
    except Exception as e:  # Netz, Format, Platte: nie den regelmäßigen Lauf abbrechen
        log.warning("Länderliste nicht geholt: %s", e)
        cache.set(FEHLER_SCHLUESSEL, str(e)[:200] or type(e).__name__, PAUSE)
        return False
    return True


# --- Nachschlagen ---------------------------------------------------------------------------


def _liste():
    pfad = datei()
    try:
        zeit = pfad.stat().st_mtime_ns
    except OSError:
        return None
    if _offen.get("zeit") != zeit:
        try:
            with pfad.open("rb") as f:
                karte = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            return None
        if karte[: len(KENNUNG)] != KENNUNG:
            return None
        n4, n6 = _KOPF.unpack_from(karte, len(KENNUNG))
        _offen.update(zeit=zeit, karte=karte, n4=n4, n6=n6)
    return _offen


def _suchen(karte, form, ab: int, anzahl: int, wert: int) -> str:
    unten, oben = 0, anzahl
    while unten < oben:  # letzter Bereich, dessen Anfang <= wert
        mitte = (unten + oben) // 2
        if form.unpack_from(karte, ab + mitte * form.size)[0] <= wert:
            unten = mitte + 1
        else:
            oben = mitte
    if not unten:
        return ""
    _, ende, land = form.unpack_from(karte, ab + (unten - 1) * form.size)
    return land.decode() if wert <= ende else ""


def land(ip: str) -> str:
    """Ländercode (z. B. „DE“) zur Adresse, „“ wenn unbekannt, privat oder ohne Liste."""
    try:
        adresse = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return ""
    if adresse.version == 6 and adresse.ipv4_mapped:
        adresse = adresse.ipv4_mapped
    if adresse.is_private or adresse.is_loopback or adresse.is_link_local:
        return ""
    liste = _liste()
    if not liste:
        return ""
    ab = len(KENNUNG) + _KOPF.size
    if adresse.version == 4:
        return _suchen(liste["karte"], _V4, ab, liste["n4"], int(adresse))
    ab += liste["n4"] * _V4.size
    return _suchen(liste["karte"], _V6, ab, liste["n6"], int(adresse) >> 64)


def ausland(ip: str) -> str:
    """Ländercode, wenn die Adresse sicher nicht aus Deutschland kommt, sonst „“."""
    code = land(ip)
    return "" if code in ("", INLAND) else code


# --- Anzeige und Zählung --------------------------------------------------------------------


def landname(code: str) -> str:
    from apps.core.auswahl import STAATEN

    return dict(STAATEN).get(code, code)


def hinweis_sprachen(code: str, formular: str) -> list[str]:
    """Sprachen des Hinweises: immer Deutsch, dazu die Sprache des Landes – ohne passende die des
    Formulars, sonst Englisch."""
    zweite = sprachen.LAND_SPRACHE.get(code) or (formular if formular != "de" else "en")
    return ["de"] if zweite == "de" else ["de", zweite]


def zaehlen(code: str, heute=None) -> None:
    """Ein abgewiesener Aufruf – nur Tag, Land und Zahl, nie die Adresse."""
    heute = heute or timezone.localdate()
    zeile, neu = AuslandAbweisung.objects.get_or_create(tag=heute, land=code[:2])
    AuslandAbweisung.objects.filter(pk=zeile.pk).update(anzahl=F("anzahl") + 1)


def abgewiesen(tage: int = 30, heute=None) -> list[tuple[str, int]]:
    """Abgewiesene Aufrufe der letzten Tage je Land, die meisten zuerst."""
    heute = heute or timezone.localdate()
    zeilen = (
        AuslandAbweisung.objects.filter(tag__gt=heute - dt.timedelta(days=tage))
        .values("land").annotate(n=Sum("anzahl")).order_by("-n", "land")
    )  # fmt: skip
    return [(landname(z["land"]), z["n"]) for z in zeilen]


def fristen_anwenden(heute=None) -> None:
    heute = heute or timezone.localdate()
    AuslandAbweisung.objects.filter(tag__lt=heute - dt.timedelta(days=ZAEHLUNG_TAGE)).delete()
