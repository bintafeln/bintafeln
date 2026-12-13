"""Belege zum DATEV-Export (ADR 0242, Nachtrag): ein ZIP mit allen Rechnungen und Belegen zu den
Buchungen eines Zeitraums. Jede Datei heißt nach dem Belegfeld ihrer Buchung (``U<Nummer>``), so
findet das Steuerbüro zu jeder Buchung der Datei den Beleg – ohne Verknüpfung in DATEV. Dazu eine
Liste ``belege.csv``. Die Verknüpfung in DATEV selbst (Beleglink) gehört nicht dazu.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass

from apps.bank.datev import Ergebnis
from apps.bank.models import Beleg, Umsatz
from apps.core import privatdateien


@dataclass
class Uebersicht:
    belege: int  # Belege zu Buchungen des Zeitraums
    mit: int  # Buchungen mit Beleg
    ohne: int  # Buchungen, zu denen ein Beleg zu erwarten wäre und keiner da ist


def _umsaetze(ergebnis: Ergebnis) -> dict[int, Umsatz]:
    return {z.umsatz.pk: z.umsatz for z in ergebnis.zeilen if z.umsatz is not None}


def _belegfeld(ergebnis: Ergebnis) -> dict[int, str]:
    """Je Umsatz das Belegfeld der Datei; bei mehreren Buchungen je Umsatz (aufgeteilt, Abrechnung)
    der gemeinsame Anfang ``U<Nummer>``, sonst das der ersten."""
    felder: dict[int, str] = {}
    for z in ergebnis.zeilen:
        if z.umsatz is None or z.umsatz.pk in felder:
            continue
        eigen = f"U{z.umsatz.pk}"
        felder[z.umsatz.pk] = eigen if z.beleg.startswith(eigen) else (z.beleg or eigen)
    return felder


def _erwartet(u: Umsatz) -> bool:
    """Zu Umbuchungen, Gebühren und übernommenen Spenden gibt es keine Rechnung."""
    return not (u.umbuchung or u.gebuehr_zu_id or u.stand == Umsatz.Stand.SPENDE)


def uebersicht(ergebnis: Ergebnis) -> Uebersicht:
    umsaetze = _umsaetze(ergebnis)
    nummern = list(
        Beleg.objects.filter(umsatz__in=list(umsaetze)).values_list("umsatz_id", flat=True)
    )
    mit = set(nummern)
    ohne = sum(1 for pk, u in umsaetze.items() if pk not in mit and _erwartet(u))
    return Uebersicht(len(nummern), len(mit), ohne)


def _sauber(text: str) -> str:
    """Ein Dateiname, den jedes Betriebssystem annimmt."""
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", text or "")
    return " ".join(text.split()).strip(". ")[:120]


def _name(feld: str, beleg: Beleg, vergeben: set[str]) -> str:
    stamm = _sauber(re.sub(r"\.[A-Za-z0-9]{2,5}$", "", beleg.dateiname or "")) or "Beleg"
    name = f"{feld} {stamm}.{beleg.endung}"
    nr = 2
    while name.lower() in vergeben:
        name = f"{feld} {stamm} ({nr}).{beleg.endung}"
        nr += 1
    vergeben.add(name.lower())
    return name


def archiv(ergebnis: Ergebnis) -> tuple[bytes, int, int]:
    """Das ZIP, die Zahl der Belege darin und die Zahl derer, deren Datei nicht lesbar war."""
    umsaetze, felder = _umsaetze(ergebnis), _belegfeld(ergebnis)
    belege = Beleg.objects.filter(umsatz__in=list(umsaetze)).order_by("umsatz__datum", "pk")
    puffer, liste = io.BytesIO(), io.StringIO()
    schreiber = csv.writer(liste, delimiter=";", lineterminator="\r\n")
    schreiber.writerow(["Belegfeld 1", "Datum", "Betrag", "Auftraggeber / Empfänger",
                        "Verwendungszweck", "Konto", "Datei"])  # fmt: skip
    vergeben: set[str] = set()
    anzahl = fehlen = 0
    # ohne Verdichten: PDFs und Fotos sind es schon
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_STORED) as z:
        for b in belege:
            u = umsaetze[b.umsatz_id]
            inhalt = privatdateien.lesen(Beleg.ORDNER, b.datei)
            datei = _name(felder[u.pk], b, vergeben) if inhalt is not None else ""
            if inhalt is None:
                fehlen += 1
            else:
                z.writestr(datei, inhalt)
                anzahl += 1
            schreiber.writerow([
                felder[u.pk], f"{u.datum:%d.%m.%Y}", f"{u.betrag:.2f}".replace(".", ","),
                u.name, " ".join((u.zweck or "").split()), u.konto_name,
                datei or "Datei nicht lesbar",
            ])  # fmt: skip
        z.writestr("belege.csv", liste.getvalue().encode("utf-8-sig"))
    return puffer.getvalue(), anzahl, fehlen


def dateiname(ergebnis: Ergebnis) -> str:
    return f"Belege_{ergebnis.von:%Y%m%d}_{ergebnis.bis:%Y%m%d}.zip"
