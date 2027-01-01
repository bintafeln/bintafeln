"""Probe: Liest fastmrz die vorhandenen Ausweise besser als PassportEye? (ADR 0107)

Liest vorhandene Nachweise mit dem heutigen Ablauf und mit demselben Ablauf, in dem nur die erste
Stufe ausgetauscht ist. Heraus kommen **nur Anzahlen** – keine Namen, Nummern, Länder oder Bilder –,
und es wird nichts gespeichert oder an Anträgen geändert. Als Anhaltspunkt für „richtig“ dient die
im Antrag angegebene Staatsangehörigkeit.

``fastmrz`` gehört nicht zu den Abhängigkeiten von bintafeln; ``./betrieb ausweisvergleich`` holt es
nur für die Dauer der Probe.
"""

import signal
import time
from collections import Counter

from apps.antraege import ausweis_pruefung as ap
from apps.antraege.ausweis_scan import angegebene_staaten
from apps.antraege.models import ANHANG_ORDNER, AntragAnhang
from apps.core import privatdateien

ZEIT_JE_NACHWEIS = 120
LESER = ("heute", "fastmrz")


class Zeitlimit(BaseException):
    """Kein ``Exception``: Die Lesestufen fangen jede ``Exception`` ab und liefen sonst weiter."""


def fastmrz_leser():
    """Stufe 1 mit fastmrz, gleiche Form wie ``ausweis_pruefung._passporteye``. Wirft
    ``ImportError``, wenn fastmrz nicht da ist."""
    from fastmrz import FastMRZ

    geraet = FastMRZ()

    def lesen(bild_bytes: bytes) -> dict | None:
        try:
            d = geraet.get_details(bild_bytes, "bytes")
        except Exception:  # noqa: BLE001 – unlesbares Bild: wie „nichts gefunden“
            return None
        if not (d.get("nationality_code") or d.get("issuer_code")):
            return None
        return {
            "dokument": ap._dokumentart(d.get("document_code")),
            "country": d.get("issuer_code") or "",
            "nationality": d.get("nationality_code") or "",
            "name": "",
            "gueltig": d.get("status") == "SUCCESS",
        }

    return lesen


def _gemerkt(funktion):
    """Die für beide gleichen, langsamen Stufen je Bild nur einmal rechnen."""
    ergebnisse = {}

    def lesen(bild_bytes):
        if bild_bytes not in ergebnisse:
            ergebnisse[bild_bytes] = funktion(bild_bytes)
        return ergebnisse[bild_bytes]

    return lesen


def _nachweis_lesen(inhalt: bytes, typ: str, stufe1: dict, dauer: Counter) -> dict:
    """Bericht je Leser. Die ausgetauschten Stufen werden danach immer zurückgestellt."""
    vorher = (ap._passporteye, ap._rueckfall, ap._staat_aus_text)
    ap._rueckfall, ap._staat_aus_text = _gemerkt(vorher[1]), _gemerkt(vorher[2])
    berichte = {}
    try:
        for name in LESER:

            def gemessen(bild_bytes, name=name):
                beginn = time.monotonic()
                try:
                    return stufe1[name](bild_bytes)
                finally:
                    dauer[name] += time.monotonic() - beginn
                    dauer[name + "_bilder"] += 1

            ap._passporteye = gemessen
            berichte[name] = ap.pruefen_datei(inhalt, typ)
    finally:
        ap._passporteye, ap._rueckfall, ap._staat_aus_text = vorher
    return berichte


def _urteil(bericht: dict, angegeben: set[str]) -> str:
    staat = (bericht.get("staatsangehoerigkeit") or "").casefold()
    if not staat:
        return "nichts"
    return "passt" if staat in angegeben else "anders"


def vergleichen(anzahl: int, fastmrz, melden=lambda fertig, gesamt: None) -> dict:
    """Die neuesten ``anzahl`` Foto- und PDF-Nachweise mit beiden Lesern prüfen; nur Anzahlen."""
    from django.db.models import Q

    stufe1 = {"heute": ap._passporteye, "fastmrz": fastmrz}
    nachweise = list(
        AntragAnhang.objects.filter(Q(typ__icontains="image") | Q(typ__icontains="pdf"))
        .select_related("antrag")
        .prefetch_related("antrag__personen")
        .order_by("-pk")[:anzahl]
    )
    zahlen, dauer = Counter(), Counter()

    def _wecker(signum, rahmen):
        raise Zeitlimit

    alter_wecker = signal.signal(signal.SIGALRM, _wecker)
    try:
        for nummer, nachweis in enumerate(nachweise, 1):
            angegeben = angegebene_staaten(nachweis.antrag)
            inhalt = privatdateien.lesen(ANHANG_ORDNER, nachweis.datei) if angegeben else None
            if inhalt is None:
                zahlen["ausgelassen"] += 1
            else:
                try:
                    signal.alarm(ZEIT_JE_NACHWEIS)
                    berichte = _nachweis_lesen(inhalt, nachweis.typ, stufe1, dauer)
                    signal.alarm(0)
                except Zeitlimit:
                    zahlen["zeitlimit"] += 1
                else:
                    _zaehlen(zahlen, berichte, angegeben)
            melden(nummer, len(nachweise))
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, alter_wecker)
    for name in LESER:
        bilder = dauer[name + "_bilder"]
        zahlen[name + "_ms"] = round(1000 * dauer[name] / bilder) if bilder else 0
    return dict(zahlen)


def _zaehlen(zahlen: Counter, berichte: dict, angegeben: set[str]) -> None:
    zahlen["geprueft"] += 1
    urteile = {name: _urteil(berichte[name], angegeben) for name in LESER}
    for name in LESER:
        zahlen[f"{name}_{urteile[name]}"] += 1
        if berichte[name].get("gueltig"):
            zahlen[name + "_pruefziffern"] += 1
    if urteile["heute"] == "passt" != urteile["fastmrz"]:
        zahlen["nur_heute"] += 1
    if urteile["fastmrz"] == "passt" != urteile["heute"]:
        zahlen["nur_fastmrz"] += 1


def bericht(z: dict) -> str:
    """Die Anzahlen als kleine Tabelle für das Terminal."""

    def zeile(text, schluessel):
        return (
            f"{text:<42}{z.get('heute' + schluessel, 0):>8}{z.get('fastmrz' + schluessel, 0):>10}"
        )

    return "\n".join([
        f"Geprüfte Nachweise: {z.get('geprueft', 0)}",
        f"Ausgelassen (ohne Angabe oder Datei): {z.get('ausgelassen', 0)}",
        f"Abgebrochen nach {ZEIT_JE_NACHWEIS} Sekunden: {z.get('zeitlimit', 0)}",
        "",
        f"{'':<42}{'heute':>8}{'fastmrz':>10}",
        zeile("Land erkannt, passt zum Antrag", "_passt"),
        zeile("Land erkannt, steht nicht im Antrag", "_anders"),
        zeile("kein Land erkannt", "_nichts"),
        zeile("alle Prüfziffern stimmen", "_pruefziffern"),
        zeile("Millisekunden je gelesenem Bild", "_ms"),
        "",
        f"Passend nur mit dem heutigen Programm: {z.get('nur_heute', 0)}",
        f"Passend nur mit fastmrz: {z.get('nur_fastmrz', 0)}",
    ])  # fmt: skip
