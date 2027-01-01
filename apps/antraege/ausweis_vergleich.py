"""Probe: Liest fastmrz die vorhandenen Ausweise besser als PassportEye? (ADR 0107)

Liest vorhandene Nachweise mit dem heutigen Ablauf und mit demselben Ablauf, in dem nur die erste
Stufe ausgetauscht ist. Heraus kommen **nur Anzahlen** – keine Namen, Nummern, Länder oder Bilder –,
und es wird nichts gespeichert oder an Anträgen geändert. Als Anhaltspunkt für „richtig“ dient die
im Antrag angegebene Staatsangehörigkeit.

Jeder Nachweis wird in einem **eigenen Prozess** gelesen: Große Fotos brauchen mit dem heutigen
Programm über 1 GB Arbeitsspeicher; auf einem kleinen Server beendet das Betriebssystem den Prozess
dann. Das zählt als Abbruch dieses Lesers, die Probe läuft weiter.

``fastmrz`` gehört nicht zu den Abhängigkeiten von bintafeln; ``./betrieb ausweisvergleich`` holt es
nur für die Dauer der Probe.
"""

import contextlib
import multiprocessing
import os
import signal
import time
from collections import Counter

from apps.antraege import ausweis_pruefung as ap
from apps.antraege.ausweis_scan import angegebene_staaten
from apps.antraege.models import ANHANG_ORDNER, AntragAnhang
from apps.core import privatdateien

ZEIT_JE_LESER = 90  # Sekunden je Nachweis, wie ``ausweis_scan.ZEIT_JE_ANTRAG``
# fastmrz zuerst: Es braucht wenig Speicher, sein Ergebnis liegt dann schon vor.
LESER = ("fastmrz", "heute")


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


def _im_kindprozess(leitung, namen, inhalt: bytes, typ: str, leser: dict) -> None:
    """Die genannten Leser der Reihe nach anwenden und jedes Ergebnis sofort melden. Läuft in einem
    abgespaltenen Prozess: Die ausgetauschten Stufen gelten nur dort, die Datenbank bleibt außen
    vor, und gemeldet wird nur, was zum Zählen nötig ist."""
    os.setsid()  # eigene Gruppe: Ein Abbruch trifft auch das gerade laufende Tesseract
    try:  # Wird der Speicher knapp, trifft es diesen Prozess und nie den Webserver
        with open("/proc/self/oom_score_adj", "w") as datei:
            datei.write("1000")
    except OSError:
        pass
    ap._rueckfall, ap._staat_aus_text = _gemerkt(ap._rueckfall), _gemerkt(ap._staat_aus_text)
    for name in namen:
        stufe1 = leser[name]()
        messung = Counter()

        def gemessen(bild_bytes, stufe1=stufe1, messung=messung):
            beginn = time.monotonic()
            try:
                return stufe1(bild_bytes)
            finally:
                messung["dauer"] += time.monotonic() - beginn
                messung["bilder"] += 1

        ap._passporteye = gemessen
        try:
            b = ap.pruefen_datei(inhalt, typ)
        except Exception:  # noqa: BLE001 – wie in ausweis_scan: nicht lesbar
            b = {}
        staat = b.get("staatsangehoerigkeit") or ""
        leitung.send((staat, bool(b.get("gueltig")), messung["dauer"], messung["bilder"]))
    leitung.close()


def _beenden(prozess) -> None:
    for gruppe in (True, False):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            (os.killpg if gruppe else os.kill)(prozess.pid, signal.SIGKILL)
    prozess.join()


def _nachweis_lesen(inhalt: bytes, typ: str, leser: dict) -> dict:
    """Je Leser (Staat, Prüfziffern, Dauer, Bilder) – oder „speicher“ bzw. „zeit“, wenn der Prozess
    beendet wurde oder zu lange brauchte. Die übrigen Leser bekommen dann einen neuen Prozess."""
    umgebung = multiprocessing.get_context("fork")
    ergebnis, offen = {}, list(LESER)
    while offen:
        hier, dort = umgebung.Pipe(duplex=False)
        prozess = umgebung.Process(
            target=_im_kindprozess, args=(dort, tuple(offen), inhalt, typ, leser), daemon=True
        )
        prozess.start()
        dort.close()
        try:
            while offen:
                if not hier.poll(ZEIT_JE_LESER):
                    ergebnis[offen.pop(0)] = "zeit"
                    break
                try:
                    ergebnis[offen[0]] = hier.recv()
                except EOFError:
                    ergebnis[offen.pop(0)] = "speicher"
                    break
                offen.pop(0)
        finally:
            _beenden(prozess)
            hier.close()
    return ergebnis


def _urteil(ergebnis, angegeben: set[str]) -> str:
    if isinstance(ergebnis, str):
        return ergebnis
    staat = ergebnis[0].casefold()
    if not staat:
        return "nichts"
    return "passt" if staat in angegeben else "anders"


def vergleichen(anzahl: int, melden=lambda fertig, gesamt: None) -> dict:
    """Die neuesten ``anzahl`` Foto- und PDF-Nachweise mit beiden Lesern prüfen; nur Anzahlen."""
    from django.db.models import Q

    heute = ap._passporteye  # vorab festhalten: im Kindprozess wird es ausgetauscht
    leser = {"heute": lambda: heute, "fastmrz": fastmrz_leser}
    nachweise = list(
        AntragAnhang.objects.filter(Q(typ__icontains="image") | Q(typ__icontains="pdf"))
        .select_related("antrag")
        .prefetch_related("antrag__personen")
        .order_by("-pk")[:anzahl]
    )
    zahlen, dauer = Counter(), Counter()
    for nummer, nachweis in enumerate(nachweise, 1):
        angegeben = angegebene_staaten(nachweis.antrag)
        inhalt = privatdateien.lesen(ANHANG_ORDNER, nachweis.datei) if angegeben else None
        if inhalt is None:
            zahlen["ausgelassen"] += 1
        else:
            _zaehlen(zahlen, dauer, _nachweis_lesen(inhalt, nachweis.typ, leser), angegeben)
        melden(nummer, len(nachweise))
    for name in LESER:
        bilder = dauer[name + "_bilder"]
        zahlen[name + "_ms"] = round(1000 * dauer[name] / bilder) if bilder else 0
    return dict(zahlen)


def _zaehlen(zahlen: Counter, dauer: Counter, ergebnis: dict, angegeben: set[str]) -> None:
    zahlen["geprueft"] += 1
    urteile = {name: _urteil(ergebnis[name], angegeben) for name in LESER}
    for name in LESER:
        zahlen[f"{name}_{urteile[name]}"] += 1
        if not isinstance(ergebnis[name], str):
            _, gueltig, sekunden, bilder = ergebnis[name]
            zahlen[name + "_pruefziffern"] += gueltig
            dauer[name] += sekunden
            dauer[name + "_bilder"] += bilder
    for name, anderer in (("heute", "fastmrz"), ("fastmrz", "heute")):
        if urteile[name] == "passt" and urteile[anderer] != "passt":
            zahlen["nur_" + name] += 1


def bericht(z: dict) -> str:
    """Die Anzahlen als kleine Tabelle für das Terminal."""

    def zeile(text, schluessel):
        return (
            f"{text:<42}{z.get('heute' + schluessel, 0):>8}{z.get('fastmrz' + schluessel, 0):>10}"
        )

    return "\n".join([
        f"Geprüfte Nachweise: {z.get('geprueft', 0)}",
        f"Ausgelassen (ohne Angabe oder Datei): {z.get('ausgelassen', 0)}",
        "",
        f"{'':<42}{'heute':>8}{'fastmrz':>10}",
        zeile("Land erkannt, passt zum Antrag", "_passt"),
        zeile("Land erkannt, steht nicht im Antrag", "_anders"),
        zeile("kein Land erkannt", "_nichts"),
        zeile("abgebrochen: zu wenig Arbeitsspeicher", "_speicher"),
        zeile(f"abgebrochen: länger als {ZEIT_JE_LESER} Sekunden", "_zeit"),
        zeile("alle Prüfziffern stimmen", "_pruefziffern"),
        zeile("Millisekunden je gelesenem Bild", "_ms"),
        "",
        f"Passend nur mit dem heutigen Programm: {z.get('nur_heute', 0)}",
        f"Passend nur mit fastmrz: {z.get('nur_fastmrz', 0)}",
    ])  # fmt: skip
