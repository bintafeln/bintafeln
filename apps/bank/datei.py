"""Umsätze aus einer Datei in ein gewähltes Konto einlesen, ohne doppelte Buchungen (ADR 0264).

Gelesen wird die Tabelle wie bei den Konten ohne Bank (``kasse.lesen()``). Vor dem Übernehmen
vergleicht ``abgleichen()`` jede Zeile mit den Umsätzen, die schon im Konto stehen: Gleicher Betrag,
Datum höchstens ``TAGE`` daneben, gleicher Verwendungszweck und gleicher Auftraggeber/Empfänger
heißt „schon vorhanden“ (Leerzeichen, Groß- und Kleinschreibung, ä/ae und die Reihenfolge der
Namenswörter zählen nicht). Stimmen nur Betrag und Datum, ist die Zeile „fast gleich“ – übernommen
wird sie nur, wenn jemand sie anhakt. Jeder vorhandene Umsatz zählt nur einmal.

Jedes Einlesen ist eine ``Einlesung`` und lässt sich als Ganzes in den Papierkorb zurücknehmen.
Liefert die Bank später einen eingelesenen Umsatz selbst, wird er über ``von_der_bank()`` zum
abgerufenen (statt doppelt angelegt).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q

from apps.bank import kasse
from apps.bank.dienst import BankFehler
from apps.bank.models import Bankkonto, Einlesung, Kategorie, Umsatz

TAGE = 3  # so weit dürfen Datum in der Datei und bei der Bank auseinanderliegen
NEU, VORHANDEN, FAST = "neu", "vorhanden", "fast"


# Was Programme und Zahlungsdienste an den Verwendungszweck hängen, ohne dass er ein anderer wird:
# die Gebühr („…Gebühr: 1,85 EUR“, oft ohne Leerzeichen angehängt) und die Nummer der Zahlung bei
# PayPal („· PayPal 2AW27083RW059515R“, ADR 0207); dazu die Punkte zwischen den Teilen.
ZUSAETZE = re.compile(
    r"(?i:geb(?:ü|ue)hr)\s*:?\s*-?[\d.,]+\s*(?:EUR|€)?|(?i:paypal)\s+[A-Z0-9]{10,}|·"
)


# Die Gebühr, die ein Programm an den Zweck hängt, wenn es nur den Betrag nach Abzug festhält
GEBUEHR = re.compile(r"(?i:geb(?:ü|ue)hr)\s*:?\s*([\d.]*\d,\d{2}|\d+(?:\.\d{2})?)\s*(?:EUR|€)")


def gebuehr_im_zweck(zweck: str) -> Decimal | None:
    """Die Gebühr aus „…Gebühr: 0,43 EUR“ im Verwendungszweck – oder ``None``."""
    treffer = GEBUEHR.search(zweck or "")
    if not treffer:
        return None
    text = treffer.group(1)
    text = text.replace(".", "").replace(",", ".") if "," in text else text
    wert = Decimal(text)
    return wert if wert > 0 else None


def _zweck(text: str) -> str:
    from apps.bank.spenden import schreibweise

    return "".join(schreibweise(ZUSAETZE.sub(" ", text or "")).split())


def _name(text: str) -> list[str]:
    from apps.bank.spenden import schreibweise

    return sorted(re.findall(r"\w+", schreibweise(text)))


def gleich(name: str, zweck: str, umsatz) -> bool:
    """Ob Auftraggeber/Empfänger und Verwendungszweck zu einem vorhandenen Umsatz passen."""
    return _zweck(zweck) == _zweck(umsatz.zweck) and _name(name) == _name(umsatz.name)


@dataclass
class Treffer:
    art: str  # NEU, VORHANDEN oder FAST
    umsatz: Umsatz | None = None


def _mit_angekommen(umsaetze):
    """Umsätze mit ``angekommen``: Betrag samt zugeordneter Gebühr (PayPal, ADR 0209) – so steht
    die Zahlung in Dateien, die nur festhalten, was auf dem Konto ankam."""
    from django.db.models import DecimalField, Sum, Value
    from django.db.models.functions import Coalesce

    null = Value(Decimal("0"), output_field=DecimalField(max_digits=12, decimal_places=2))
    return umsaetze.annotate(angekommen=F("betrag") + Coalesce(Sum("gebuehren__betrag"), null))


def abgleichen(
    konto: Bankkonto, zeilen: list[dict], ohne: Einlesung | None = None
) -> list[Treffer]:
    """Je Zeile, ob sie neu ist, schon im Konto steht oder einem Umsatz fast gleicht. Der Betrag
    gilt als gleich, wenn er zum Umsatz passt oder zu dem, was nach Abzug der Gebühr ankam.
    ``ohne``: die Umsätze dieser Einlesung zählen nicht als vorhanden."""
    if not zeilen:
        return []
    tage = [dt.date.fromisoformat(z["datum"]) for z in zeilen]
    betraege = [Decimal(z["betrag"]) for z in zeilen]
    spanne = dt.timedelta(days=TAGE)
    vorhandene: dict[Decimal, list[Umsatz]] = {}
    alle = konto.umsaetze.filter(datum__gte=min(tage) - spanne, datum__lte=max(tage) + spanne)
    if ohne is not None:
        alle = alle.exclude(einlesung=ohne)
    gesucht = set(betraege)
    for u in (_mit_angekommen(alle).filter(Q(betrag__in=gesucht) | Q(angekommen__in=gesucht))
              .order_by("datum", "pk")):  # fmt: skip
        for wert in {u.betrag, u.angekommen}:
            vorhandene.setdefault(wert, []).append(u)
    ergebnis = [Treffer(NEU) for _ in zeilen]
    vergeben: set[int] = set()

    def kandidaten(i):
        nah = [u for u in vorhandene.get(betraege[i], [])
               if u.pk not in vergeben and abs((u.datum - tage[i]).days) <= TAGE]  # fmt: skip
        return sorted(nah, key=lambda u: abs((u.datum - tage[i]).days))

    # erst alle eindeutigen Paare, damit eine fast gleiche Zeile keinem echten Treffer zuvorkommt
    for i, z in enumerate(zeilen):
        passend = [u for u in kandidaten(i) if gleich(z["name"], z["zweck"], u)]
        if passend:
            ergebnis[i] = Treffer(VORHANDEN, passend[0])
            vergeben.add(passend[0].pk)
    for i in range(len(zeilen)):
        if ergebnis[i].art == NEU and (nah := kandidaten(i)):
            ergebnis[i] = Treffer(FAST, nah[0])
    return ergebnis


@dataclass
class Ergebnis:
    einlesung: Einlesung | None
    neu: int
    vorhanden: int
    fast_ausgelassen: int


def uebernehmen(konto: Bankkonto, zeilen: list[dict], wer: str, datei: str = "",
                nehmen: set[int] = frozenset(),
                anfang: Decimal | None = None) -> Ergebnis:  # fmt: skip
    """Legt die neuen Zeilen an (und die fast gleichen, deren Nummer in ``nehmen`` steht); die
    schon vorhandenen bleiben weg. ``anfang``: Bestand vor der ersten Buchung (nur ohne Bank)."""
    kategorien = {k.name: k for k in Kategorie.objects.all()}
    with transaction.atomic():
        treffer = abgleichen(konto, zeilen)  # erneut: seit der Vorschau kann sich etwas getan haben
        anlegen = [i for i, t in enumerate(treffer)
                   if t.art == NEU or (t.art == FAST and i in nehmen)]  # fmt: skip
        vorhanden = sum(t.art == VORHANDEN for t in treffer)
        fast = sum(t.art == FAST for t in treffer) - sum(treffer[i].art == FAST for i in anlegen)
        if not anlegen and anfang is None:
            return Ergebnis(None, 0, vorhanden, fast)
        einlesung = Einlesung.objects.create(
            konto=konto, konto_name=str(konto)[:80], datei=datei[:200], von=wer[:150],
            anzahl=len(anlegen),
        )  # fmt: skip
        for i in anlegen:
            z = zeilen[i]
            betrag = Decimal(z["betrag"])
            kategorie = kategorien.get(z.get("kategorie") or "")
            schluessel = hashlib.sha256(f"datei\x1f{einlesung.pk}\x1f{i}".encode()).hexdigest()
            gebuehr = gebuehr_im_zweck(z["zweck"]) if betrag > 0 else None
            zahlung = Umsatz.objects.create(
                schluessel=schluessel, konto=konto, konto_name=str(konto)[:80],
                datum=dt.date.fromisoformat(z["datum"]), betrag=betrag + (gebuehr or 0),
                name=z["name"][:200], zweck=z["zweck"], kategorie=kategorie,
                stand=kasse._stand(betrag, kategorie, False), von_hand=konto.ohne_bank,
                eingetragen_von=wer[:150], einlesung=einlesung,
            )  # fmt: skip
            if gebuehr:
                _gebuehr_buchen(zahlung, gebuehr, wer)
        if anfang is not None and konto.ohne_bank and anlegen:
            einlesung.anfang_gesetzt = True
            einlesung.stand_vorher = konto.stand_von_hand
            einlesung.stand_vorher_am = konto.stand_von_hand_am
            einlesung.save(update_fields=["anfang_gesetzt", "stand_vorher", "stand_vorher_am"])
            kasse.anfang_setzen(konto, anfang, [zeilen[i] for i in anlegen])
    return Ergebnis(einlesung, len(anlegen), vorhanden, fast)


def _gebuehr_buchen(zahlung: Umsatz, gebuehr: Decimal, wer: str) -> Umsatz:
    """Die Gebühr als eigene Buchung an der Zahlung (wie bei PayPal, ADR 0209): Die Zahlung trägt
    den vollen Betrag – über ihn geht die Zuwendungsbestätigung –, der Kontostand bleibt gleich."""
    from apps.bank import gebuehren

    schluessel = hashlib.sha256(f"datei-gebuehr\x1f{zahlung.pk}".encode()).hexdigest()
    return Umsatz.objects.create(
        schluessel=schluessel, konto=zahlung.konto, konto_name=zahlung.konto_name,
        datum=zahlung.datum, betrag=-gebuehr, name="Gebühr",
        zweck=f"Gebühr zur Zahlung von {zahlung.name}"[:500], kategorie=gebuehren.kategorie(),
        stand=Umsatz.Stand.UEBERGANGEN, von_hand=zahlung.von_hand, eingetragen_von=wer[:150],
        einlesung=zahlung.einlesung, gebuehr_zu=zahlung,
    )  # fmt: skip


@dataclass
class Gebuehrfall:
    umsatz: Umsatz
    gebuehr: Decimal
    hindernis: str = ""  # warum sich der Betrag nicht nachträglich ändern lässt

    @property
    def voll(self) -> Decimal:
        return self.umsatz.betrag + self.gebuehr


def gebuehren_offen(einlesung: Einlesung) -> list[Gebuehrfall]:
    """Eingelesene Zahlungen mit „Gebühr: …“ im Verwendungszweck, deren Betrag noch der nach Abzug
    der Gebühr ist (eingelesen, bevor bintafeln die Gebühr abtrennte)."""
    faelle = []
    for u in (einlesung.umsaetze.filter(betrag__gt=0, gebuehren__isnull=True)
              .select_related("spende__bestaetigung").order_by("datum", "pk")):  # fmt: skip
        gebuehr = gebuehr_im_zweck(u.zweck)
        if gebuehr is None:
            continue
        hindernis = ""
        if u.spende_id and u.spende.bestaetigung_id:
            hindernis = (f"Die Spende ist schon bestätigt (Nr. {u.spende.bestaetigung.nummer}) – "
                         "bitte die Bestätigung stornieren, dann hier erneut.")  # fmt: skip
        elif u.spende_id and u.spende.betrag != u.betrag:
            hindernis = "Die Spende hat einen anderen Betrag als der Umsatz."
        elif u.teile.exists():
            hindernis = "Der Umsatz ist auf mehrere Spenden aufgeteilt."
        faelle.append(Gebuehrfall(u, gebuehr, hindernis))
    return faelle


def gebuehren_nachtragen(einlesung: Einlesung, wer: str, nur: set[int]) -> int:
    """Für die gewählten Fälle aus ``gebuehren_offen()``: Betrag der Zahlung (und einer noch nicht
    bestätigten Spende daran) auf den vollen Betrag, die Gebühr als eigene Buchung."""
    anzahl = 0
    with transaction.atomic():
        for f in gebuehren_offen(einlesung):
            if f.hindernis or f.umsatz.pk not in nur:
                continue
            u = f.umsatz
            neu = u.betrag + f.gebuehr
            if u.spende_id:
                u.spende.betrag = neu
                u.spende.save(update_fields=["betrag"])
            Umsatz.objects.filter(pk=u.pk).update(betrag=neu)
            u.betrag = neu
            _gebuehr_buchen(u, f.gebuehr, wer)
            anzahl += 1
    return anzahl


def stand_vergleich(konto: Bankkonto, stand: str, am: str) -> dict | None:
    """Der letzte Kontostand laut Datei neben dem, den bintafeln für denselben Tag errechnet."""
    from apps.bank import konten

    if not stand or not am:
        return None
    tag = dt.date.fromisoformat(am)
    errechnet = konten.stand_am(konto, tag)
    if errechnet is None:
        return None
    datei = Decimal(stand)
    return {"am": tag, "datei": datei, "errechnet": errechnet, "differenz": errechnet - datei}


def _euro(betrag: Decimal) -> str:
    return f"{betrag:.2f} €".replace(".", ",")


def letzte(konto: Bankkonto, anzahl: int = 10):
    """Die letzten Einlesungen in dieses Konto mit der Zahl der Umsätze, die noch dazugehören."""
    from django.db.models import Count

    return (konto.einlesungen.annotate(noch=Count("umsaetze")).filter(noch__gt=0)
            .order_by("-am", "-pk")[:anzahl])  # fmt: skip


def zuruecknehmen(einlesung: Einlesung, benutzer) -> int:
    """Legt alle Umsätze dieses Einlesens (die die Bank nicht inzwischen selbst geliefert hat) als
    einen Eintrag in den Papierkorb und stellt den Bestand von davor wieder her. Nicht, solange an
    einem davon eine Spende, Aufteilung oder Zuordnung hängt."""
    from apps.bank import ablauf
    from apps.core import papierkorb

    umsaetze = list(einlesung.umsaetze.all())
    gesperrt = [u for u in umsaetze if not ablauf.loeschbar(u)]
    if gesperrt:
        tage = ", ".join(f"{u.datum:%d.%m.%Y} ({_euro(u.betrag)})" for u in gesperrt[:5])
        raise BankFehler(
            f"An {len(gesperrt)} dieser Umsätze hängt schon eine Spende oder eine Zuordnung, z. B. "
            f"{tage}. Bitte dort erst die Zuordnung zurücknehmen."
        )  # fmt: skip
    with transaction.atomic():
        konto = einlesung.konto
        if einlesung.anfang_gesetzt and konto is not None:
            konto.stand_von_hand = einlesung.stand_vorher
            konto.stand_von_hand_am = einlesung.stand_vorher_am
            konto.save(update_fields=["stand_von_hand", "stand_von_hand_am"])
        papierkorb.loeschen(
            benutzer, "Einlesen aus Datei",
            f"Einlesen „{einlesung.datei or 'Datei'}“ vom {einlesung.am:%d.%m.%Y} in "
            f"{einlesung.konto_name}: {len(umsaetze)} Umsätze",
            Umsatz.objects.filter(pk__in=[u.pk for u in umsaetze]), einlesung,
            recht="bank.kasse",
        )  # fmt: skip
    return len(umsaetze)


def doppelte(einlesung: Einlesung) -> list[tuple[Umsatz, Umsatz]]:
    """Die Umsätze dieses Einlesens, die schon anders im Konto stehen (gleiche Regel wie beim
    Einlesen) – z. B. weil der Abgleich sie früher nicht erkannt hat –, je mit dem vorhandenen."""
    if einlesung.konto is None:
        return []
    # eigene Gebühren nicht: sie gehören zu ihrer Zahlung und gehen mit ihr
    eigene = list(einlesung.umsaetze.filter(gebuehr_zu__isnull=True).order_by("datum", "pk"))
    zeilen = [{"datum": u.datum.isoformat(), "betrag": str(u.betrag), "name": u.name,
               "zweck": u.zweck} for u in eigene]  # fmt: skip
    treffer = abgleichen(einlesung.konto, zeilen, ohne=einlesung)
    return [(u, t.umsatz) for u, t in zip(eigene, treffer, strict=True) if t.art == VORHANDEN]


def doppelte_entfernen(einlesung: Einlesung, benutzer,
                       nur: set[int] | None = None) -> tuple[int, int]:  # fmt: skip
    """Legt die doppelt eingelesenen Umsätze (``nur``: nur die gewählten) als einen Eintrag in den
    Papierkorb, samt ihren Gebühren; solche mit Spende oder Zuordnung bleiben stehen. Liefert
    ``(entfernt, stehen geblieben)``."""
    from apps.bank import ablauf
    from apps.core import papierkorb

    gefunden = [u for u, _ in doppelte(einlesung) if nur is None or u.pk in nur]
    weg = [u for u in gefunden if ablauf.loeschbar(u)]
    if weg:
        papierkorb.loeschen(
            benutzer, "Doppelt eingelesen",
            f"Doppelt eingelesen aus „{einlesung.datei or 'Datei'}“ vom {einlesung.am:%d.%m.%Y} "
            f"in {einlesung.konto_name}: {len(weg)} Umsätze",
            Umsatz.objects.filter(Q(pk__in=[u.pk for u in weg])
                                  | Q(gebuehr_zu__in=[u.pk for u in weg], einlesung=einlesung)),
            recht="bank.kasse",
        )  # fmt: skip
    return len(weg), len(gefunden) - len(weg)


def von_der_bank(konto: Bankkonto, datum: dt.date, betrag: Decimal, name: str,
                 zweck: str, gebuehr: Decimal = Decimal("0")) -> Umsatz | None:  # fmt: skip
    """Ein eingelesener Umsatz, den die Bank jetzt selbst liefert (gleiche Regel wie beim
    Einlesen) – oder ``None``. ``gebuehr`` (negativ): die Gebühr des Zahlungsdienstes zu dieser
    Zahlung; eingelesen sein kann auch nur, was nach ihrem Abzug ankam."""
    spanne = dt.timedelta(days=TAGE)
    nah = [u for u in konto.umsaetze.filter(einlesung__isnull=False,
                                            betrag__in={betrag, betrag + gebuehr},
                                            datum__gte=datum - spanne, datum__lte=datum + spanne)
           if gleich(name, zweck, u)]  # fmt: skip
    return min(nah, key=lambda u: (abs((u.datum - datum).days), u.pk)) if nah else None
