"""Kontenplan der Tafel für den DATEV-Export (ADR 0243): einlesen, zur Wahl stellen und die
Zuordnung nach den Namen der Konten vorschlagen.

Das Steuerbüro bucht mit seinem eigenen Kontenplan – welche Nummer für „Geldspenden“ oder
„Telefon“ gilt, steht in keinem Kontenrahmen fest. Liegt die Liste in bintafeln, wählt die Tafel
überall Nummer und Namen statt Ziffern zu tippen, und bintafeln kann über die Namen vorschlagen,
welches Konto wohin gehört. Übernommen wird ein Vorschlag nur, wenn ihn jemand abhakt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from django.db import transaction

from apps.bank.models import Bankkonto, DatevEinstellungen, DatevKonto, Kategorie

# Feste Gegenkonten: Feld der Einstellungen, Anzeige, Wortteile im Kontonamen (Vorrang in dieser
# Reihenfolge) und Wortteile, die das Konto ausschließen
FESTE = [
    ("konto_spenden", "Gegenkonto für Geldspenden", ["geldspende", "spende"],
     ["dauer", "sonder", "sach", "erbschaft", "zahlung"]),
    ("konto_dauerspenden", "Gegenkonto für Dauerspenden", ["dauerspende"], []),
    ("konto_beitraege", "Gegenkonto für Mitgliedsbeiträge", ["mitgliedsbeitr", "mitgliederbeitr"],
     []),
    ("konto_geldtransit", "Geldtransit", ["geldtransit"], []),
    ("konto_ungeklaert", "Gegenkonto, wenn nichts passt", ["ungeklaert", "klaerung"], []),
    ("konto_abrechnung_ein", "Einnahmen der Ausgabestellen",
     ["ausgabestelle", "verteilerstelle", "ausgabe"], ["kosten", "aufwand"]),
]  # fmt: skip

# Wörter, die beim Vergleichen der Namen nichts sagen
LEER = {"und", "der", "die", "das", "des", "aus", "fuer", "von", "mit", "ohne", "ggb", "sonstige",
        "sonstiger", "andere", "betrieblich", "betriebl", "kosten", "konto", "laufende",
        "lfd"}  # fmt: skip
# gleiche Bedeutung, andere Wörter
GLEICH = {"kfz": "fahrzeug", "auto": "fahrzeug", "pkw": "fahrzeug", "buero": "buerobedarf",
          "miet": "miete", "telefonkosten": "telefon", "handy": "telefon", "internet": "telefon",
          "porto": "porto", "briefmarken": "porto", "versicherung": "versicherungen",
          "bankgebuehren": "geldverkehrs", "gebuehren": "geldverkehrs", "gehalt": "gehaelter",
          "lohn": "loehne", "loehne": "loehne", "werbung": "werbekosten", "reparatur": "reparatur",
          "muell": "abfallbeseitigung", "abfall": "abfallbeseitigung"}  # fmt: skip


class KontenFehler(ValueError):
    pass


def normal(text: str) -> str:
    text = (text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    return text


def woerter(text: str) -> list[str]:
    liste = []
    for w in re.split(r"[^a-z0-9]+", normal(text)):
        if len(w) < 3 or w in LEER or w.isdigit():
            continue
        liste.append(GLEICH.get(w, w))
    return liste


# --- Liste einlesen ---


def nummer(text: str) -> str:
    """„4040 1“ → „40401“: die abgesetzte Ziffer gehört zur Nummer. Leer, wenn es keine ist."""
    wert = "".join(str(text or "").split()).strip('"')
    return wert if re.fullmatch(r"\d{1,8}", wert) else ""


_ZEILE = re.compile(r"^\s*(\d{1,7}(?:\s\d)?)\s+(\S.*)$")  # „4040 1 Geldspenden“ in einer Zelle


def lesen(name: str, roh: bytes) -> list[tuple[str, str]]:
    """Kontonummer und Bezeichnung aus einer CSV- oder Excel-Datei: eine Tabelle mit Spalten
    „Konto“ und „Beschriftung“ (auch die Datei „Kontenbeschriftungen“ aus DATEV), zwei Spalten
    ohne Kopf oder je Zeile „Nummer Bezeichnung“ in einer Zelle."""
    from apps.datenimport import lesen as tabellen

    try:
        zeilen = tabellen.lesen(name, roh)[0].zeilen
    except tabellen.LeseFehler as fehler:
        raise KontenFehler(str(fehler)) from fehler
    if zeilen and zeilen[0] and zeilen[0][0].strip('"').upper() in ("EXTF", "DTVF"):
        zeilen = zeilen[1:]  # Kopfzeile des DATEV-Formats
    spalte_nr, spalte_name, start = 0, 1, 0
    for i, z in enumerate(zeilen[:30]):
        klein = [normal(w) for w in z]
        nr = next((j for j, w in enumerate(klein) if w in (
            "konto", "kontonummer", "konto-nr.", "konto nr", "kontonr", "nummer", "sachkonto",
            "konto nr.")), None)  # fmt: skip
        bez = next(
            (
                j
                for j, w in enumerate(klein)
                if "beschrift" in w or "bezeichn" in w or w in ("name", "kontoname")
            ),
            None,
        )
        if nr is not None and bez is not None:
            spalte_nr, spalte_name, start = nr, bez, i + 1
            break
    ergebnis: dict[str, str] = {}
    for z in zeilen[start:]:
        z = [*z, "", ""]
        nr, bezeichnung = nummer(z[spalte_nr]), z[spalte_name].strip()
        if not nr:
            treffer = _ZEILE.match(z[0] or "")
            if not treffer:
                continue
            nr, bezeichnung = nummer(treffer.group(1)), treffer.group(2).strip()
        if nr and not bezeichnung.lower().startswith("summe"):
            ergebnis[nr] = bezeichnung[:120]
    if not ergebnis:
        raise KontenFehler(f"{name}: keine Kontonummern gefunden. Erwartet wird eine Tabelle mit "
                           "den Spalten „Konto“ und „Beschriftung“.")  # fmt: skip
    return sorted(ergebnis.items())


@dataclass
class Uebernahme:
    neu: int
    geaendert: int
    laenge: int | None = None  # neue Länge der Sachkonten, wenn sie erhöht wurde


@transaction.atomic
def uebernehmen(eintraege: list[tuple[str, str]]) -> Uebernahme:
    """Legt neue Konten an und ändert die Bezeichnung vorhandener. Es wird nichts gelöscht.
    Sind die Nummern länger als die eingestellten Sachkonten, wird die Länge angepasst."""
    vorhanden = {k.nummer: k for k in DatevKonto.objects.all()}
    neu = geaendert = 0
    for nr, bezeichnung in eintraege:
        konto = vorhanden.get(nr)
        if konto is None:
            DatevKonto.objects.create(nummer=nr, bezeichnung=bezeichnung)
            neu += 1
        elif bezeichnung and konto.bezeichnung != bezeichnung:
            konto.bezeichnung = bezeichnung
            konto.save(update_fields=["bezeichnung"])
            geaendert += 1
    ergebnis = Uebernahme(neu, geaendert)
    e = DatevEinstellungen.laden()
    laenge = max((len(nr) for nr, _ in eintraege), default=0)
    if 4 <= laenge <= 8 and laenge > e.sachkontenlaenge:
        e.sachkontenlaenge = laenge
        e.save(update_fields=["sachkontenlaenge"])
        ergebnis.laenge = laenge
    return ergebnis


def auswahl(*dazu: str) -> list[tuple[str, str]]:
    """Die Konten zur Wahl („40401 Geldspenden“). Gespeicherte Nummern, die nicht (mehr) in der
    Liste stehen, bleiben wählbar."""
    liste = [(k.nummer, str(k)) for k in DatevKonto.objects.all()]
    bekannt = {nr for nr, _ in liste}
    for nr in dazu:
        if nr and nr not in bekannt:
            liste.append((nr, f"{nr} (nicht in der Kontenliste)"))
            bekannt.add(nr)
    return liste


def vorhanden() -> bool:
    return DatevKonto.objects.exists()


def namen() -> dict[str, str]:
    return dict(DatevKonto.objects.values_list("nummer", "bezeichnung"))


# --- Zuordnung vorschlagen ---


@dataclass
class Vorschlag:
    kennung: str  # wie ``datev.Zeile.quelle`` und „b:<pk>“ für ein Geldkonto
    was: str
    konto: str
    grund: str
    bereich: str  # Gruppe in der Anzeige


def _treffer(muster: list[str], ohne: list[str], konten) -> DatevKonto | None:
    for m in muster:
        passend = [k for k in konten if m in normal(k.bezeichnung).replace(" ", "")
                   and not any(o in normal(k.bezeichnung) for o in ohne)]  # fmt: skip
        if passend:
            return min(passend, key=lambda k: (len(k.bezeichnung), k.nummer))
    return None


def _aehnlichstes(name: str, konten, ausser=frozenset()) -> tuple[DatevKonto | None, str]:
    """Das Konto, dessen Name am besten zu ``name`` passt, und welches Wort gepasst hat."""
    gesucht = woerter(name)
    if not gesucht:
        return None, ""
    bestes, wert, wort = None, (0, 0.0), ""
    for k in konten:
        if k.nummer in ausser:
            continue
        haben = woerter(k.bezeichnung)
        kette = "".join(haben)
        passend = [w for w in gesucht if w in haben or (len(w) >= 5 and w in kette)
                   or any(len(h) >= 5 and h in w for h in haben)]  # fmt: skip
        if not passend:
            continue
        # mehr passende Wörter vor weniger überflüssigen im Kontonamen
        neu = (len(passend), -len(haben) / 10)
        if neu > wert:
            bestes, wert, wort = k, neu, passend[0]
    return bestes, wort


def vorschlaege() -> list[Vorschlag]:
    """Vorschläge für alle noch leeren Zuordnungen, ermittelt aus den Namen der Konten."""
    from apps.bank.forms_datev import ausgabe_arten

    konten = list(DatevKonto.objects.all())
    if not konten:
        return []
    e = DatevEinstellungen.laden()
    liste: list[Vorschlag] = []
    for feld, was, muster, ohne in FESTE:
        if getattr(e, feld):
            continue
        k = _treffer(muster, ohne, konten)
        if k:
            liste.append(Vorschlag(f"e:{feld}", was, k.nummer, f"Name „{k.bezeichnung}“",
                                   "Feste Gegenkonten"))  # fmt: skip
    belegt = set(Bankkonto.objects.exclude(datev_konto="").values_list("datev_konto", flat=True))
    for b in Bankkonto.objects.filter(datev_konto="").order_by("pk"):
        name = b.bezeichnung or str(b)
        if b.ohne_bank and "kasse" in normal(name):
            k = _treffer(["kasse"], ["sparkasse", "krankenkasse"], konten)
            wort = "Kasse"
        else:
            k, wort = _aehnlichstes(name, konten, belegt)
        if k and k.nummer not in belegt:
            belegt.add(k.nummer)
            liste.append(Vorschlag(f"b:{b.pk}", str(b), k.nummer,
                                   f"„{wort}“ im Namen", "Konten der Tafel"))  # fmt: skip
    for kat in Kategorie.objects.filter(datev_konto="", aktiv=True).select_related("ober"):
        k, wort = _aehnlichstes(kat.name, konten)
        if k:
            liste.append(Vorschlag(f"k:{kat.pk}", f"Kategorie „{kat.voll}“", k.nummer,
                                   f"„{wort}“ im Namen", "Kategorien"))  # fmt: skip
    for art in ausgabe_arten():
        if e.art_konten.get(art):
            continue
        k, wort = _aehnlichstes(art, konten)
        if k:
            liste.append(Vorschlag(f"a:{art}", f"Ausgabe „{art}“", k.nummer, f"„{wort}“ im Namen",
                                   "Ausgaben der Ausgabestellen"))  # fmt: skip
    return liste


FELDER = {feld for feld, *_ in FESTE} | {"konto_abrechnung_aus"}


def anwenden(kennung: str, konto: str) -> bool:
    """Trägt ein Konto an der Stelle ein, die ``kennung`` bezeichnet (siehe ``Vorschlag``).
    Einzelne Umsätze („u:“) macht ``datev_lernen.konto_setzen``."""
    art, _, wert = kennung.partition(":")
    konto = nummer(konto)
    if not konto:
        return False
    if art == "e" and wert in FELDER:
        e = DatevEinstellungen.laden()
        setattr(e, wert, konto)
        e.save(update_fields=[wert])
        return True
    if art == "b" and wert.isdigit():
        b = Bankkonto.objects.filter(pk=int(wert)).first()
        if b is None:
            return False
        b.datev_konto = konto
        b.save(update_fields=["datev_konto"])
        return True
    if art == "k" and wert.isdigit():
        kat = Kategorie.objects.filter(pk=int(wert)).first()
        if kat is None:
            return False
        kat.datev_konto = konto
        kat.save(update_fields=["datev_konto"])  # über save(), damit das Protokoll es sieht
        return True
    if art == "a" and wert:
        e = DatevEinstellungen.laden()
        e.art_konten = {**e.art_konten, wert: konto}
        e.save(update_fields=["art_konten"])
        return True
    return False
