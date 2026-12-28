"""Beispieldateien zum Herunterladen neben den Seiten, die Tabellen einlesen.

Jede Seite, die eine CSV- oder Excel-Datei in einem eigenen Format erwartet, meldet in
``AppConfig.ready`` eine Beispieldatei an: genau die Kopfzeile, die die Seite liest, und **eine**
Zeile mit erfundenen Angaben. Die Datei entsteht bei jedem Abruf aus den Spaltenlisten des Codes –
so passt sie immer zum Programm. In der Vorlage: ``{% beispieldatei "kennung" %}``.
"""

import csv as csvmodul
import io
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Beispiel:
    dateiname: str
    rechte: tuple[str, ...]  # eines davon genügt
    erzeugen: Callable[[], bytes]


_BEISPIELE: dict[str, Beispiel] = {}


def registrieren(kennung: str, dateiname: str, rechte, erzeugen: Callable[[], bytes]) -> None:
    rechte = (rechte,) if isinstance(rechte, str) else tuple(rechte)
    _BEISPIELE[kennung] = Beispiel(dateiname, rechte, erzeugen)


def beispiel(kennung: str) -> Beispiel | None:
    if kennung not in _BEISPIELE:
        _aus_zielen()
    return _BEISPIELE.get(kennung)


def darf(benutzer, kennung: str) -> bool:
    from apps.konten import rollen

    b = beispiel(kennung)
    return bool(b) and any(rollen.hat_recht(benutzer, r) for r in b.rechte)


def csv(kopf: list[str], zeile: list) -> bytes:
    """CSV mit Semikolon und BOM – so öffnet Excel sie ohne Umwege, und bintafeln liest sie."""
    ziel = io.StringIO()
    schreiber = csvmodul.writer(ziel, delimiter=";", lineterminator="\r\n")
    schreiber.writerow(kopf)
    schreiber.writerow(zeile)
    return ziel.getvalue().encode("utf-8-sig")


def xlsx(blaetter: list[tuple[str, list[list]]]) -> bytes:
    """Excel-Datei: je Blatt (Titel, Zeilen)."""
    import openpyxl

    mappe = openpyxl.Workbook()
    mappe.remove(mappe.active)
    for titel, zeilen in blaetter:
        blatt = mappe.create_sheet(titel[:31])
        for zeile in zeilen:
            blatt.append(zeile)
    ziel = io.BytesIO()
    mappe.save(ziel)
    return ziel.getvalue()


MIME = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

# Erfundene Werte für die Ziele der Seite „Daten importieren“ – nach Feld, sonst nach Typ
_WERTE = {
    "vorname": "Erika", "nachname": "Beispiel", "name": "Erika Beispiel", "anrede": "Frau",
    "organisation": "Musterhandel GmbH", "strasse": "Musterweg 1", "plz": "12345",
    "ort": "Musterstadt", "telefon": "0123 456789", "mobil": "0170 1234567",
    "email": "erika.beispiel@example.org", "land": "Deutschland",
    "kundennummer": "1001", "nummer": "1001", "iban": "DE02120300000000202051",
}  # fmt: skip
_NACH_TYP = {"datum": "01.03.2026", "janein": "ja", "email": "erika.beispiel@example.org",
             "telefon": "0123 456789"}  # fmt: skip


def wert_fuer(feld) -> str:
    """Ein erfundener Wert für ein Feld des Datenimports."""
    if feld.schluessel in _WERTE:
        return _WERTE[feld.schluessel]
    return _NACH_TYP.get(feld.typ, "Beispiel")


def _aus_zielen() -> None:
    """Je Ziel der Seite „Daten importieren“ eine Excel-Datei: je Tabellenart ein Blatt mit den
    Bezeichnungen der Felder als Kopfzeile."""
    from apps.datenimport.ziele import ZIELE

    for z in ZIELE.values():
        kennung = f"import-{z.kennung}"
        if kennung in _BEISPIELE:
            continue

        def erzeugen(ziel=z):
            return xlsx([
                (a.titel, [[f.bezeichnung for f in a.felder], [wert_fuer(f) for f in a.felder]])
                for a in ziel.arten()
            ])  # fmt: skip

        registrieren(kennung, f"beispiel-{z.kennung}.xlsx", z.recht, erzeugen)
