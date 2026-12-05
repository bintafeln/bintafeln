"""Gegenbuchungen bei PayPal (ADR 0215): Zu vielen Zahlungen der Tafel mit PayPal stehen zwei
Zeilen in den Buchungen – auch wenn Guthaben da ist: die Zahlung (Ausgang) und ein Eingang in
derselben Höhe, mit fast demselben Text oder ganz ohne Namen und Text (nur „PayPal <Nummer>“). Der
Eingang ist keine Einnahme und schon gar keine Spende – er gleicht nur die Zahlung aus.

bintafeln nimmt solche Eingänge von selbst aus den offenen: als Umbuchung (zählt in keiner Summe)
mit dem Stand „keine Spende“. Für den Kontostand bleiben beide Buchungen stehen.
"""

from __future__ import annotations

import datetime as dt
import re

from django.db.models import Q
from django.utils import timezone

from apps.bank.models import Bankkonto, Bankzugang, Umsatz

TAGE = 3  # so weit dürfen Zahlung und Gegenbuchung auseinanderliegen
BANK_TAGE = 7  # so viel später darf die Bank den Betrag abbuchen
MIN = 6  # so viele gleiche Zeichen am Anfang des Verwendungszwecks braucht es mindestens
WER = "bintafeln (Gegenbuchung einer Zahlung)"
_NUMMER = re.compile(r"\s*·?\s*PayPal\s+\S+\s*$")


def kern(zweck: str) -> str:
    """Der Verwendungszweck ohne die PayPal-Nummer am Ende, klein geschrieben."""
    return " ".join(_NUMMER.sub("", zweck or "").lower().split())


def ohne_angaben(eingang: Umsatz) -> bool:
    """Ein Eingang ohne Namen und ohne eigenen Text – nur die PayPal-Nummer. So schreibt PayPal
    die Gegenbuchung oft; eine Zahlung von außen hat immer einen Namen."""
    return (eingang.name or "").strip() in ("", "-", "–") and not kern(eingang.zweck)


def passt(eingang: Umsatz, zahlung: Umsatz) -> bool:
    """Gleicher Betrag mit umgekehrtem Vorzeichen, wenige Tage auseinander und ein
    Verwendungszweck, der gleich anfängt – oder ein Eingang ganz ohne Namen und Text."""
    if eingang.betrag != -zahlung.betrag or abs((eingang.datum - zahlung.datum).days) > TAGE:
        return False
    if ohne_angaben(eingang):
        return True
    a, b = kern(eingang.zweck), kern(zahlung.zweck)
    kurz, lang = sorted((a, b), key=len)
    if len(kurz) < MIN:
        return False
    gleich = 0
    while gleich < len(kurz) and kurz[gleich] == lang[gleich]:
        gleich += 1
    # fast derselbe Anfang: der kürzere Text ganz, oder wenigstens zwei Drittel davon
    return gleich >= max(MIN, len(kurz) * 2 // 3)


def zuordnen(konto: Bankkonto | None = None) -> int:
    """Nimmt offene Eingänge, die nur eine eigene Zahlung ausgleichen, aus den offenen; liefert,
    wie viele es waren. Nie einen Eingang mit „Spende“ im Verwendungszweck und nie einen, den
    schon jemand von Hand anders entschieden hat – „keine Spende“ ohne Kategorie passt dazu und
    wird mit erkannt (die Gegenbuchung bei PayPal hat oft nur „–“ als Namen). Jede Zahlung
    gleicht höchstens ein Eingang aus."""
    offen = Umsatz.objects.filter(
        Q(stand=Umsatz.Stand.OFFEN, bearbeitet_am__isnull=True)
        # von Hand auf „keine Spende“ gesetzt, sonst nichts: passt zur Gegenbuchung
        | Q(stand=Umsatz.Stand.UEBERGANGEN, kategorie__isnull=True, umbuchung=False),
        konto__zugang__art=Bankzugang.Art.PAYPAL, betrag__gt=0,
        gebuehr_zu__isnull=True, ausgleich__isnull=True,
    ).exclude(zweck__icontains="spende")  # fmt: skip
    if konto is not None:
        offen = offen.filter(konto=konto)
    anzahl, vergeben = 0, set()
    for eingang in offen.order_by("datum", "pk"):
        spanne = dt.timedelta(days=TAGE)
        zahlungen = Umsatz.objects.filter(
            konto_id=eingang.konto_id, betrag=-eingang.betrag, gebuehr_zu__isnull=True,
            datum__range=(eingang.datum - spanne, eingang.datum + spanne),
        ).exclude(pk__in=vergeben).order_by("datum", "pk")  # fmt: skip
        zahlung = next((z for z in zahlungen if passt(eingang, z)), None)
        if zahlung is None:
            continue
        vergeben.add(zahlung.pk)
        eingang.ausgleich = eingang.umbuchung = True
        if eingang.stand == Umsatz.Stand.OFFEN:
            eingang.bearbeitet_von, eingang.bearbeitet_am = WER, timezone.now()
        eingang.stand = Umsatz.Stand.UEBERGANGEN
        eingang.save(update_fields=["ausgleich", "umbuchung", "stand", "bearbeitet_von",
                                    "bearbeitet_am"])  # fmt: skip
        anzahl += 1
    return anzahl


def bankseite() -> int:
    """Die andere Hälfte derselben Sache: Auf dem Bankkonto steht der Betrag als Abbuchung durch
    PayPal. Die Ausgabe selbst steht schon beim PayPal-Konto (die Zahlung) – die Abbuchung ist
    nur Geld, das von einem eigenen Konto zum anderen geht, also eine Umbuchung. Sonst zählte
    dieselbe Ausgabe zweimal.

    Erkannt wird sie am Namen („PayPal“ im Auftraggeber oder Verwendungszweck) und an einer
    PayPal-Buchung über denselben Betrag in den Tagen davor. Ohne angeschlossenes PayPal-Konto
    geschieht nichts – dann ist die Abbuchung die einzige Spur der Ausgabe."""
    paypal = Umsatz.objects.filter(
        konto__zugang__art=Bankzugang.Art.PAYPAL, gebuehr_zu__isnull=True
    ).exclude(zweck__startswith="Gebühr zu PayPal ")
    if not paypal.exists():
        return 0
    offen = Umsatz.objects.filter(
        betrag__lt=0, ausgleich__isnull=True, umbuchung=False, von_hand=False,
        konto__zugang__isnull=False,
    ).exclude(konto__zugang__art=Bankzugang.Art.PAYPAL).filter(
        Q(name__icontains="paypal") | Q(zweck__icontains="paypal")
    )  # fmt: skip
    anzahl, vergeben = 0, set()
    for abbuchung in offen.order_by("datum", "pk"):
        # die Zahlung bei PayPal (gleicher Betrag) oder ihre Gegenbuchung (Betrag mit Plus)
        passend = paypal.filter(
            betrag__in=(abbuchung.betrag, -abbuchung.betrag),
            datum__range=(abbuchung.datum - dt.timedelta(days=BANK_TAGE),
                          abbuchung.datum + dt.timedelta(days=1)),
        ).exclude(pk__in=vergeben).order_by("-datum", "pk")  # fmt: skip
        # je Zahlung nur eine Abbuchung: Zahlung und Gegenbuchung gehören zusammen
        treffer = passend.filter(betrag__lt=0).first() or passend.first()
        if treffer is None:
            continue
        vergeben.update(
            paypal.filter(
                betrag__in=(treffer.betrag, -treffer.betrag),
                datum__range=(treffer.datum - dt.timedelta(days=TAGE),
                              treffer.datum + dt.timedelta(days=TAGE)),
            ).values_list("pk", flat=True)[:2]
        )  # fmt: skip
        abbuchung.ausgleich = abbuchung.umbuchung = True
        abbuchung.save(update_fields=["ausgleich", "umbuchung"])
        anzahl += 1
    return anzahl
