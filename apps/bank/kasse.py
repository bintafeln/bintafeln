"""Konten ohne Bank, z. B. die Barkasse (ADR 0204).

Ein ``Bankkonto`` ohne Zugang wird von Hand geführt: Buchungen eintragen, ändern, aus einer Tabelle
einlesen. Sie sind gewöhnliche ``Umsatz``-Zeilen (``von_hand``) und stehen deshalb wie die der Bank
in Liste, Kontostand, Kategorien, Spenden und Personalkosten. Abgerufene Bankumsätze lassen sich
hier nie ändern. Buchen darf nur, wer das Recht ``bank.kasse`` hat (prüfen die Ansichten).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.bank.dienst import BankFehler
from apps.bank.models import Bankkonto, Beleg, Kategorie, Umsatz

NULL = Decimal("0.00")


def konten():
    """Alle Konten ohne Bank."""
    return Bankkonto.objects.filter(zugang__isnull=True).order_by("bezeichnung", "pk")


def _stand(betrag: Decimal, kategorie, umbuchung: bool) -> str:
    """Ein Eingang ohne Kategorie bleibt offen (er könnte eine Spende sein), alles andere ist
    erledigt – wie bei abgerufenen Umsätzen."""
    offen = betrag > 0 and kategorie is None and not umbuchung
    return Umsatz.Stand.OFFEN if offen else Umsatz.Stand.UEBERGANGEN


def _pruefen(konto: Bankkonto, datum: dt.date, betrag: Decimal) -> None:
    if not konto.ohne_bank:
        raise BankFehler("In ein Bankkonto lässt sich nicht von Hand buchen.")
    if not betrag:
        raise BankFehler("Bitte einen Betrag angeben.")
    if datum > timezone.localdate():
        raise BankFehler("Das Datum liegt in der Zukunft.")


def buchen(konto: Bankkonto, datum: dt.date, betrag: Decimal, name: str, zweck: str, wer: str,
           kategorie: Kategorie | None = None, umbuchung: bool = False) -> Umsatz:  # fmt: skip
    """Trägt eine Buchung ein. ``betrag`` mit Vorzeichen: Einnahme positiv, Ausgabe negativ."""
    _pruefen(konto, datum, betrag)
    umsatz = Umsatz.objects.create(
        konto=konto, konto_name=str(konto)[:80], schluessel=f"hand-{uuid.uuid4().hex}",
        datum=datum, betrag=betrag, name=name.strip()[:200], zweck=zweck.strip(),
        kategorie=kategorie, umbuchung=umbuchung, stand=_stand(betrag, kategorie, umbuchung),
        von_hand=True, eingetragen_von=wer[:150],
    )  # fmt: skip
    if umbuchung:
        _gegenbuchung(umsatz, wer)
    return umsatz


def _gegenbuchung(umsatz: Umsatz, wer: str) -> None:
    """Eine Umbuchung sucht ihre Gegenbuchung im anderen Konto und verknüpft sich mit ihr."""
    from apps.bank import umbuchungen

    umbuchungen.anbinden(umsatz, wer)


def aendern(umsatz: Umsatz, datum: dt.date, betrag: Decimal, name: str, zweck: str, wer: str,
            kategorie: Kategorie | None = None, umbuchung: bool = False) -> None:  # fmt: skip
    """Ändert eine von Hand eingetragene Buchung. Hängt eine Spende oder eine Zuordnung daran,
    bleiben Datum und Betrag, wie sie sind."""
    if not umsatz.von_hand or umsatz.konto is None:
        raise BankFehler("Nur von Hand eingetragene Buchungen lassen sich ändern.")
    _pruefen(umsatz.konto, datum, betrag)
    gebunden = umsatz.spende_id or umsatz.teile.exists() or umsatz.personalposten.exists()
    if gebunden and (datum != umsatz.datum or betrag != umsatz.betrag):
        raise BankFehler("An dieser Buchung hängt eine Spende oder eine Zuordnung: Datum "
                         "und Betrag lassen sich erst ändern, wenn sie zurückgenommen ist."
                         )  # fmt: skip
    if betrag != umsatz.betrag or umbuchung or kategorie != umsatz.kategorie:
        from apps.bank import aufteilen

        if aufteilen.mit_spende(umsatz):
            raise BankFehler(aufteilen.SPERRE)
        for teil in umsatz.kategorieteile.all():  # passt nicht mehr: Aufteilung aufheben
            teil.delete()
    umsatz.datum, umsatz.betrag = datum, betrag
    umsatz.name, umsatz.zweck = name.strip()[:200], zweck.strip()
    umsatz.kategorie, umsatz.umbuchung = kategorie, umbuchung
    umsatz.kategorie_gelernt = False
    if umsatz.stand != Umsatz.Stand.SPENDE:
        umsatz.stand = _stand(betrag, kategorie, umbuchung)
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    if not umbuchung and umsatz.gegenbuchung_id:
        from apps.bank import umbuchungen

        umbuchungen._loesen(umsatz)  # keine Umbuchung mehr: die andere Hälfte steht allein
    umsatz.gegenbuchung_extern = umsatz.gegenbuchung_extern and umbuchung
    umsatz.save()
    if umbuchung and not umsatz.gegenbuchung_id:
        _gegenbuchung(umsatz, wer)


# --- Einlesen aus einer Tabelle (CSV oder Excel) ---------------------------------------------

# Spaltenüberschriften, an denen die Spalten erkannt werden (klein, ohne Leerzeichen)
SPALTEN = {
    "datum": ("datum", "buchungstag", "buchungsdatum", "tag", "belegdatum", "wertstellung",
              "valuta", "valutadatum", "wertstellungsdatum"),
    "betrag": ("betrag", "umsatz", "summe", "betrag(eur)", "betrageur"),
    "einnahme": ("einnahme", "einnahmen", "eingang", "haben"),
    "ausgabe": ("ausgabe", "ausgaben", "ausgang", "soll"),
    "name": ("name", "von/an", "vonan", "empfänger", "empfaenger", "auftraggeber", "wer",
             "auftraggeber/empfänger", "empfänger/auftraggeber", "auftraggeber/empfaenger",
             "empfaenger/auftraggeber", "zahlungsempfänger", "zahlungspflichtiger"),
    "zweck": ("zweck", "verwendungszweck", "text", "buchungstext", "beschreibung", "bezeichnung",
              "vorgang"),
    "kategorie": ("kategorie", "konto", "art"),
    "stand": ("stand", "saldo", "kontostand"),  # nur zur Kontrolle, wird nicht gebucht
}  # fmt: skip
ANFANG = (
    "anfangsbestand",
    "saldovortrag",
    "vortrag",
    "anfangssaldo",
    "übertrag",
    "uebertrag",
    "eröffnungssaldo",
    "eroeffnungssaldo",
    "anfangsstand",
)  # erstes Wort im Zweck
HOECHSTENS = 50_000  # so viele Buchungen je Datei (die Vorschau liegt im Zwischenspeicher)


@dataclass
class Vorschau:
    """Was eine Datei enthält, bevor etwas gespeichert wird."""

    zeilen: list[dict] = field(default_factory=list)  # datum (ISO), betrag (Text), name, zweck …
    fehler: list[str] = field(default_factory=list)
    anfangsbestand: str = ""  # aus einer Zeile „Anfangsbestand“/„Saldovortrag“
    anfang_am: str = ""
    unbekannte_kategorien: list[str] = field(default_factory=list)
    # letzter Kontostand laut Datei (Spalte „Stand“) – zum Vergleich nach dem Einlesen
    stand_ende: str = ""
    stand_ende_am: str = ""

    @property
    def summe(self) -> Decimal:
        return sum((Decimal(z["betrag"]) for z in self.zeilen), NULL)

    def als_dict(self) -> dict:
        return {"zeilen": self.zeilen, "fehler": self.fehler, "anfangsbestand": self.anfangsbestand,
                "anfang_am": self.anfang_am,
                "unbekannte_kategorien": self.unbekannte_kategorien,
                "stand_ende": self.stand_ende, "stand_ende_am": self.stand_ende_am}  # fmt: skip


def _kopf(zeile: list[str]) -> dict[str, int]:
    spalten = {}
    for i, titel in enumerate(zeile):
        kurz = "".join(titel.lower().split())
        for feld, namen in SPALTEN.items():
            if kurz in namen and feld not in spalten:
                spalten[feld] = i
    return spalten


def lesen(name: str, roh: bytes) -> Vorschau:
    """Liest eine Tabelle mit Buchungen. Nötig sind die Spalten „Datum“ und entweder „Betrag“
    (Ausgaben mit Minus) oder „Einnahme“ und „Ausgabe“; dazu nach Wunsch „Von/An“,
    „Verwendungszweck“ und „Kategorie“. Eine Zeile „Anfangsbestand“ (oder „Saldovortrag“) im
    Verwendungszweck wird nicht gebucht, sondern als Bestand vor den Buchungen vorgeschlagen."""
    from apps.core import datumstext
    from apps.datenimport import lesen as tabellen
    from apps.kunden import werte

    v = Vorschau()
    try:
        tabelle = tabellen.lesen(name, roh)[0]
    except tabellen.LeseFehler as fehler:
        v.fehler.append(str(fehler))
        return v
    start = tabellen.kopfzeile_finden(tabelle.zeilen)
    spalten = _kopf(tabelle.zeilen[start])
    if "datum" not in spalten or not ({"betrag"} <= set(spalten)
                                      or {"einnahme", "ausgabe"} & set(spalten)):  # fmt: skip
        v.fehler.append("Die Datei braucht die Spalten „Datum“ und „Betrag“ (oder „Einnahme“ und "
                        "„Ausgabe“) mit diesen Überschriften.")  # fmt: skip
        return v
    bekannt = {k.name.lower(): k.name for k in Kategorie.objects.all()}
    unbekannt: Counter = Counter()

    def zelle(zeile, feld):
        i = spalten.get(feld)
        return zeile[i].strip() if i is not None and i < len(zeile) else ""

    if len(tabelle.zeilen) - start - 1 > HOECHSTENS:
        zahl = f"{HOECHSTENS:,}".replace(",", ".")
        v.fehler.append(
            f"Die Datei hat mehr als {zahl} Zeilen; gelesen werden nur die ersten {zahl}. "
            "Bitte den Rest als eigene Datei einlesen."
        )
    for nr, zeile in enumerate(tabelle.zeilen[start + 1 : start + 1 + HOECHSTENS], start + 2):
        if not any(zeile):
            continue
        datum = datumstext.lesen(zelle(zeile, "datum"))
        try:
            if "betrag" in spalten and zelle(zeile, "betrag"):
                betrag = werte.betrag(zelle(zeile, "betrag"))
            else:
                ein = werte.betrag(zelle(zeile, "einnahme")) or NULL
                aus = werte.betrag(zelle(zeile, "ausgabe")) or NULL
                betrag = abs(ein) - abs(aus)
        except werte.UngueltigerWert:
            betrag = None
        zweck = zelle(zeile, "zweck")
        try:
            stand = werte.betrag(zelle(zeile, "stand")) if zelle(zeile, "stand") else None
        except werte.UngueltigerWert:
            stand = None
        if (
            datum is not None
            and stand is not None
            and (not v.stand_ende_am or datum.isoformat() >= v.stand_ende_am)
        ):
            v.stand_ende, v.stand_ende_am = f"{stand:.2f}", datum.isoformat()
        anfang = stand if stand is not None and not betrag else betrag
        if re.split(r"[\s,;:.]+", zweck.strip().lower())[0] in ANFANG and anfang is not None:
            # Bestand am Tag davor: die Buchungen ab diesem Tag kommen dazu
            v.anfangsbestand = f"{anfang:.2f}"
            v.anfang_am = (datum - dt.timedelta(days=1)).isoformat() if datum else ""
            continue
        if datum is None or not betrag:
            v.fehler.append(f"Zeile {nr}: Datum oder Betrag fehlt oder ist nicht lesbar.")
            continue
        if datum > timezone.localdate():
            v.fehler.append(f"Zeile {nr}: Das Datum liegt in der Zukunft.")
            continue
        kategorie = zelle(zeile, "kategorie")
        if kategorie.lower() in ("keine", "ohne", "-", "–"):
            kategorie = ""
        if kategorie and kategorie.lower() not in bekannt:
            unbekannt[kategorie] += 1
        v.zeilen.append({
            "datum": datum.isoformat(), "betrag": f"{betrag:.2f}", "name": zelle(zeile, "name"),
            "zweck": zweck, "kategorie": bekannt.get(kategorie.lower(), ""),
        })  # fmt: skip
    v.unbekannte_kategorien = [f"{name} ({n} ×)" for name, n in unbekannt.most_common(20)]
    v.fehler = v.fehler[:50]
    return v


def _schluessel(konto: Bankkonto, z: dict, nummer: int) -> str:
    """Prüfsumme gegen doppeltes Einlesen derselben Datei; die laufende Nummer unterscheidet
    gleiche Buchungen desselben Tages."""
    teile = [f"ohne-bank-{konto.pk}", z["datum"], z["betrag"], z["name"].strip(),
             " ".join(z["zweck"].split()), str(nummer)]  # fmt: skip
    return hashlib.sha256("\x1f".join(teile).encode()).hexdigest()


def uebernehmen(konto: Bankkonto, zeilen: list[dict], wer: str) -> tuple[int, int]:
    """Legt die eingelesenen Buchungen an; liefert (neu, schon vorhanden). Dieselbe Datei noch
    einmal einzulesen legt nichts doppelt an."""
    if not konto.ohne_bank:
        raise BankFehler("In ein Bankkonto lässt sich nichts einlesen.")
    kategorien = {k.name: k for k in Kategorie.objects.all()}
    gleiche: Counter = Counter()
    neu = doppelt = 0
    with transaction.atomic():
        for z in zeilen:
            kern = (z["datum"], z["betrag"], z["name"], z["zweck"])
            gleiche[kern] += 1
            betrag = Decimal(z["betrag"])
            kategorie = kategorien.get(z.get("kategorie") or "")
            _, angelegt = Umsatz.objects.get_or_create(
                schluessel=_schluessel(konto, z, gleiche[kern]),
                defaults={
                    "konto": konto, "konto_name": str(konto)[:80],
                    "datum": dt.date.fromisoformat(z["datum"]), "betrag": betrag,
                    "name": z["name"][:200], "zweck": z["zweck"], "kategorie": kategorie,
                    "stand": _stand(betrag, kategorie, False), "von_hand": True,
                    "eingetragen_von": wer[:150],
                },
            )  # fmt: skip
            neu, doppelt = neu + angelegt, doppelt + (not angelegt)
    return neu, doppelt


def anfang_setzen(konto: Bankkonto, bestand: Decimal, zeilen: list[dict]) -> None:
    """Der alte Stand vor den eingelesenen Buchungen: Bestand am Tag vor der ersten Buchung."""
    if not zeilen:
        return
    erster = min(dt.date.fromisoformat(z["datum"]) for z in zeilen)
    konto.stand_von_hand, konto.stand_von_hand_am = bestand, erster - dt.timedelta(days=1)
    konto.save(update_fields=["stand_von_hand", "stand_von_hand_am"])


def entfernen(konto: Bankkonto, benutzer) -> None:
    """Ein Konto ohne Bank in den Papierkorb – nur solange nichts darin gebucht ist."""
    from apps.core import papierkorb

    if not konto.ohne_bank:
        raise BankFehler("Bankkonten verschwinden mit ihrem Bankzugang.")
    if konto.umsaetze.exists():
        raise BankFehler("In diesem Konto stehen Buchungen; es lässt sich nicht löschen.")
    papierkorb.loeschen(benutzer, "Konto ohne Bank", f"Konto ohne Bank „{konto}“", konto,
                        recht="bank.kasse")  # fmt: skip


# --- Belege (ADR 0205) -----------------------------------------------------------------------

BELEG_MB = 10
BELEGE_HOECHSTENS = 10  # je Buchung


def beleg_ablegen(umsatz: Umsatz, datei, wer: str) -> Beleg:
    """Legt ein Foto oder PDF als Beleg an eine von Hand eingetragene Buchung."""
    from apps.core import privatdateien

    if not umsatz.von_hand:
        raise BankFehler("Belege gibt es nur zu von Hand eingetragenen Buchungen.")
    if umsatz.belege.count() >= BELEGE_HOECHSTENS:
        raise BankFehler(f"An einer Buchung hängen höchstens {BELEGE_HOECHSTENS} Belege.")
    try:
        name = privatdateien.speichern(Beleg.ORDNER, datei, max_mb=BELEG_MB)
    except privatdateien.DateiFehler as grund:
        raise BankFehler(str(grund)) from grund
    return Beleg.objects.create(umsatz=umsatz, datei=name, datei_typ=datei.content_type,
                                dateiname=(datei.name or "")[:200],
                                hochgeladen_von_name=wer[:150])  # fmt: skip


def beleg_entfernen(beleg: Beleg, benutzer) -> None:
    from apps.core import papierkorb

    u = beleg.umsatz
    papierkorb.loeschen(benutzer, "Beleg zur Buchung",
                        f"Beleg zur Buchung vom {u.datum:%d.%m.%Y}, {u.name or u.zweck[:60]}",
                        beleg, recht="bank.kasse")  # fmt: skip


def beispieldatei() -> bytes:
    """Excel-Datei mit den Spalten, die ``lesen()`` erkennt, und einer erfundenen Buchung."""
    from apps.core import beispieldatei as bsp

    return bsp.xlsx([("Umsätze", [
        ["Datum", "Betrag", "Name", "Verwendungszweck", "Kategorie"],
        ["15.03.2026", "-12,50", "Musterhandel GmbH", "Rechnung 4711 Beispiel", ""],
    ])])  # fmt: skip
