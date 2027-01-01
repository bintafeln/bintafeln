"""Liest den Status der Sicherung, den der Dienst "backup" schreibt."""

import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from bintafeln import arbeitsprozess

# Bis 5 Tage grün, bis 10 Tage gelb (älter), darüber rot (veraltet)
GELB_AB = timedelta(days=5)
MAX_ALTER = timedelta(days=10)

OK = "ok"
ALT = "alt"
VERALTET = "veraltet"
FEHLER = "fehler"
NICHT_EINGERICHTET = "nicht_eingerichtet"
UNBEKANNT = "unbekannt"


@dataclass(frozen=True)
class SicherungsStatus:
    zustand: str
    letzte_erfolgreiche: datetime | None = None
    meldung: str = ""

    @property
    def in_ordnung(self) -> bool:
        return self.zustand == OK


def _zeitpunkt(text: str) -> datetime | None:
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None


def lese_status(pfad: Path | None = None, jetzt: datetime | None = None) -> SicherungsStatus:
    pfad = Path(pfad or settings.SICHERUNG_STATUSDATEI)
    jetzt = jetzt or timezone.now()
    try:
        text = pfad.read_text(encoding="utf-8")
    except OSError:
        return SicherungsStatus(UNBEKANNT)

    werte = dict(zeile.split("=", 1) for zeile in text.splitlines() if "=" in zeile)
    erfolgreich = _zeitpunkt(werte.get("letzte_erfolgreiche", ""))
    meldung = werte.get("meldung", "")
    ergebnis = werte.get("ergebnis", "")

    if ergebnis == NICHT_EINGERICHTET:
        zustand = NICHT_EINGERICHTET
    elif ergebnis == FEHLER:
        zustand = FEHLER
    elif erfolgreich is None:
        zustand = UNBEKANNT
    elif jetzt - erfolgreich > MAX_ALTER:
        zustand = VERALTET
    elif jetzt - erfolgreich > GELB_AB:
        zustand = ALT
    else:
        zustand = OK
    return SicherungsStatus(zustand, erfolgreich, meldung)


# --- Sicherungsaufträge und Dienst (ADR 0042) ---------------------------------------------------

DIENST_STILL = timedelta(minutes=2)  # Der Dienst meldet sich alle 15 Sekunden
# wie LAUF_HOECHSTENS in docker/backup/sicherung.sh: danach gilt ein Lauf als hängengeblieben
LAUF_HOECHSTENS = timedelta(minutes=180)


@dataclass(frozen=True)
class DienstStatus:
    erreichbar: bool
    letzter_kontakt: datetime | None
    schluessel_ok: bool


def dienst_status(jetzt: datetime | None = None) -> DienstStatus:
    from apps.core.models import SicherungsDienst

    dienst = SicherungsDienst.objects.filter(pk=SicherungsDienst.EINZIGE_ID).first()
    if dienst is None or dienst.letzter_kontakt is None:
        return DienstStatus(False, None, False)
    jetzt = jetzt or timezone.now()
    erreichbar = jetzt - dienst.letzter_kontakt <= DIENST_STILL
    if not erreichbar:
        # Während eine Sicherung läuft, meldet sich der Dienst nicht – er arbeitet. Das ist kein
        # Ausfall, solange der Lauf nicht länger dauert, als der Dienst selbst ihm zugesteht.
        from apps.core.models import SicherungsAuftrag

        erreichbar = SicherungsAuftrag.objects.filter(
            laeuft_seit__gte=jetzt - LAUF_HOECHSTENS, laeuft_seit__lte=jetzt
        ).exists()
    return DienstStatus(erreichbar, dienst.letzter_kontakt, dienst.schluessel_ok)


def auftraege_mit_fehler():
    """Weitere Aufträge, deren letzter Lauf fehlgeschlagen ist (für die Startseite); den
    Standard-Auftrag zeigt dort schon der Sicherungsstand aus status.txt."""
    from apps.core.models import SicherungsAuftrag

    return list(SicherungsAuftrag.objects.filter(ergebnis=FEHLER, standard=False))


def anfordern(auftrag, von: str) -> None:
    """Sofort-Sicherung: Der Dienst führt den Auftrag innerhalb von etwa 15 Sekunden aus."""
    auftrag.angefordert_am = timezone.now()
    auftrag.angefordert_von = von
    auftrag.save(update_fields=["angefordert_am", "angefordert_von"])


NAME = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")


def _ordner() -> Path:
    return Path(settings.SICHERUNG_STATUSDATEI).parent


@dataclass(frozen=True)
class Stand:
    """Eine Sicherung im Sicherungsordner des Servers."""

    name: str
    zeitpunkt: datetime
    groesse: int


def _dateien(name: str) -> list[Path]:
    """Die Dateien einer vollständigen Sicherung (``info.txt`` schreibt der Dienst zuletzt)."""
    ordner = _ordner() / name
    try:
        if not NAME.match(name) or not (ordner / "info.txt").is_file():
            return []
        return sorted(d for d in ordner.iterdir() if d.is_file() and not d.name.startswith("."))
    except OSError:
        return []


def staende() -> list[Stand]:
    """Die Sicherungen auf dem Server zum Herunterladen, neueste zuerst."""
    try:
        namen = sorted((p.name for p in _ordner().iterdir()), reverse=True)
    except OSError:
        return []
    ergebnis = []
    for name in namen:
        try:
            groesse = sum(d.stat().st_size for d in _dateien(name))
            zeitpunkt = datetime.strptime(name, "%Y-%m-%d_%H%M%S")
        except (OSError, ValueError):  # gerade aufgeräumt oder ein anderer Ordner
            continue
        if groesse:
            ergebnis.append(Stand(name, timezone.make_aware(zeitpunkt), groesse))
    return ergebnis


class _Puffer:
    """Nimmt auf, was ``zipfile`` schreibt, bis das Stück ausgeliefert ist."""

    def __init__(self):
        self.stuecke: list[bytes] = []

    def write(self, daten) -> int:
        self.stuecke.append(bytes(daten))
        return len(daten)

    def flush(self) -> None:
        pass

    def leeren(self) -> bytes:
        daten = b"".join(self.stuecke)
        self.stuecke.clear()
        return daten


STUECK = 1024 * 1024


def als_zip(name: str) -> Iterator[bytes] | None:
    """Eine Sicherung als ZIP, Stück für Stück und ohne Zwischendatei: Sie kann größer sein als der
    Arbeitsspeicher. Gepackt wird nicht, Verschlüsseltes wird dadurch nicht kleiner. ``None``,
    wenn es die Sicherung nicht (mehr) gibt."""
    dateien = _dateien(name)
    if not dateien:
        return None
    return _zip_stuecke(name, dateien)


def _zip_stuecke(name: str, dateien: list[Path]) -> Iterator[bytes]:
    puffer = _Puffer()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_STORED) as archiv:
        for datei in dateien:
            angaben = zipfile.ZipInfo.from_file(datei, f"{name}/{datei.name}")
            with datei.open("rb") as quelle, archiv.open(angaben, "w") as ziel:
                while stueck := quelle.read(STUECK):
                    ziel.write(stueck)
                    yield puffer.leeren()
                    arbeitsprozess.lebenszeichen()
    yield puffer.leeren()


def belegt(ordner: Path | None = None) -> tuple[int, int] | None:
    """Anzahl und Größe (Bytes) der Sicherungen, die auf dem Server liegen – für die Seite
    „Speicher und Fotos“. ``None``, wenn der Ordner hier nicht zu sehen ist."""
    ordner = Path(ordner or _ordner())
    try:
        staende = [p for p in ordner.iterdir() if p.is_dir() and NAME.match(p.name)]
    except OSError:
        return None
    groesse = 0
    for stand in staende:
        try:
            groesse += sum(d.stat().st_size for d in stand.iterdir() if d.is_file())
        except OSError:
            continue
    return len(staende), groesse
