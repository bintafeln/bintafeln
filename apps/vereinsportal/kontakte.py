"""Die Kontaktliste aus WISO MeinVerein ins Adressbuch (ADR 0191).

Die Excel-Datei „Kontakte“ wird hier nur umgeschrieben: in die Spalten, die der Abgleich unter
„Daten importieren → Adressbuch“ kennt (ADR 0078). Prüfen, Vergleichen mit dem Bestand, Wahl je
Feld und Übernehmen macht dann dieser Abgleich – hier wird nichts gespeichert.

Die Nummer des Kontakts aus dem anderen Programm wird nicht übernommen.
"""

import datetime as dt
import re

from apps.vereinsportal.einlesen import MAX_ZEILEN, EinleseFehler, _mappe

BLATT = "Kontakte"
PFLICHT = ("Vorname", "Nachname")
LEER = {"", "-", "–", "keine angabe"}
UNSICHTBAR = re.compile(r"[​‌‍⁠﻿ ]")

# Spalten der Adressbuch-Übernahme (Bezeichnungen wie in apps/datenimport/ziele.py)
KOPF = [
    "Art (Person oder Organisation)", "Organisation", "Anrede", "Titel", "Vorname", "Nachname",
    "Geburtsdatum", "Ansprechperson", "Straße und Hausnummer", "Zweite Adresszeile", "PLZ", "Ort",
    "Telefon", "Mobil", "E-Mail", "Post nicht zustellbar seit", "Einwilligung E-Mail seit", "IBAN",
    "Zahlungsart", "Art des Mandats", "Mandat erteilt am", "Mandat gültig bis", "Spenden-Abo",
    "Betrag des Spenden-Abos", "Mandatsreferenz",
]  # fmt: skip


def _text(wert) -> str:
    """Zelle als Text: ohne unsichtbare Zeichen, Platzhalter „-“ wird leer, Datum JJJJ-MM-TT."""
    if isinstance(wert, dt.datetime | dt.date):
        return f"{wert:%Y-%m-%d}"
    text = " ".join(UNSICHTBAR.sub(" ", str(wert if wert is not None else "")).split())
    return "" if text.lower() in LEER else text


def _ja(text: str) -> bool:
    return text.strip().lower() == "ja"


class _Zeile:
    """Eine Zeile der Datei, nach Spaltennamen. Gibt es eine Spalte zweimal (Mobil), gilt der
    erste gefüllte Wert."""

    def __init__(self, spalten: dict[str, list[int]], werte):
        self.spalten, self.werte = spalten, werte

    def __getitem__(self, name: str) -> str:
        for i in self.spalten.get(name, []):
            text = _text(self.werte[i]) if i < len(self.werte) else ""
            if text:
                return text
        return ""


def _umschreiben(z: _Zeile) -> list[str] | None:
    vorname, nachname = z["Vorname"], z["Nachname"]
    if not vorname and not nachname:
        return None
    firma = _ja(z["Firma"])
    email = z["E-Mail"] or z["Kommunikations-E-Mail"]
    abo = z["Spenden-Abo"]
    betrag = z["Mitgliedsbeitrag (Betrag)"] if abo else ""
    iban, erteilt = z["IBAN"], z["Erteilt am"]
    referenz = z["Mandatsreferenz"] or z["Mandatsreferenz (SEPA)"]
    mandat = z["Art des Mandats"]
    zahlungsart = z["Zahlungsart"]
    # „per Rechnung“ steht bei jedem Kontakt; als Angabe zählt es nur mit Bankdaten oder Abo
    if (
        not (iban or erteilt or abo or mandat or referenz)
        and "lastschrift" not in zahlungsart.lower()
    ):
        zahlungsart = ""
    return [
        "Organisation" if firma else "Person",
        " ".join(t for t in (vorname, nachname) if t) if firma else "",
        "" if firma else z["Anrede"], "" if firma else z["Titel"],
        "" if firma else vorname, "" if firma else nachname,
        "" if firma else z["Geburtstag"], z["Ansprechpartner"],
        z["Straße"], z["2. Adresszeile"], z["PLZ"], z["Ort"],
        z["Telefon"] or z["Telefon2"], z["Mobil"], email, z["nicht zustellbar"],
        "ja" if email and not _ja(z["immer per Post"]) else "",
        iban, zahlungsart, mandat, erteilt, z["Gültig bis"], abo, betrag,
        referenz,
    ]  # fmt: skip


def umschreiben(inhalt: bytes) -> list[list[str]]:
    """Liest die Kontaktliste und liefert die Tabelle für den Adressbuch-Abgleich (erste Zeile =
    Kopf). Zeilen ganz ohne Namen entfallen."""
    mappe = _mappe(inhalt)
    blatt = mappe[BLATT] if BLATT in mappe.sheetnames else mappe.worksheets[0]
    zeilen = blatt.iter_rows(values_only=True)
    kopf = [str(k or "").strip() for k in next(zeilen, ())]
    fehlt = [s for s in PFLICHT if s not in kopf]
    if fehlt:
        raise EinleseFehler(
            "Das ist nicht die Kontaktliste aus WISO MeinVerein: In der ersten Zeile fehlt "
            f"{' und '.join(f'„{s}“' for s in fehlt)}."
        )
    spalten: dict[str, list[int]] = {}
    for i, name in enumerate(kopf):
        spalten.setdefault(name, []).append(i)
    tabelle = [list(KOPF)]
    for nummer, werte in enumerate(zeilen, start=2):
        if nummer > MAX_ZEILEN + 1:
            raise EinleseFehler(f"Mehr als {MAX_ZEILEN} Zeilen.")
        zeile = _umschreiben(_Zeile(spalten, werte))
        if zeile:
            tabelle.append(zeile)
    if len(tabelle) == 1:
        raise EinleseFehler("In der Kontaktliste steht kein Kontakt mit Namen.")
    return tabelle
