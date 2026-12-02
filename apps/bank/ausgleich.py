"""Gegenbuchungen bei PayPal (ADR 0215): Zahlt die Tafel etwas mit PayPal und hat dort kein
Guthaben, holt PayPal den Betrag vom Bankkonto. In den Buchungen stehen dann zwei Zeilen: die
Zahlung (Ausgang) und ein Eingang in derselben Höhe mit fast demselben Text. Der Eingang ist keine
Einnahme und schon gar keine Spende – er gleicht nur die Zahlung aus.

bintafeln nimmt solche Eingänge von selbst aus den offenen: als Umbuchung (zählt in keiner Summe)
mit dem Stand „keine Spende“. Für den Kontostand bleiben beide Buchungen stehen.
"""

from __future__ import annotations

import datetime as dt
import re

from django.utils import timezone

from apps.bank.models import Bankkonto, Bankzugang, Umsatz

TAGE = 3  # so weit dürfen Zahlung und Gegenbuchung auseinanderliegen
MIN = 6  # so viele gleiche Zeichen am Anfang des Verwendungszwecks braucht es mindestens
WER = "bintafeln (Gegenbuchung einer Zahlung)"
_NUMMER = re.compile(r"\s*·?\s*PayPal\s+\S+\s*$")


def kern(zweck: str) -> str:
    """Der Verwendungszweck ohne die PayPal-Nummer am Ende, klein geschrieben."""
    return " ".join(_NUMMER.sub("", zweck or "").lower().split())


def passt(eingang: Umsatz, zahlung: Umsatz) -> bool:
    """Gleicher Betrag mit umgekehrtem Vorzeichen, wenige Tage auseinander und ein
    Verwendungszweck, der gleich anfängt."""
    if eingang.betrag != -zahlung.betrag or abs((eingang.datum - zahlung.datum).days) > TAGE:
        return False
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
    schon jemand von Hand bearbeitet hat. Jede Zahlung gleicht höchstens ein Eingang aus."""
    offen = Umsatz.objects.filter(
        konto__zugang__art=Bankzugang.Art.PAYPAL, stand=Umsatz.Stand.OFFEN, betrag__gt=0,
        bearbeitet_am__isnull=True, gebuehr_zu__isnull=True,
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
        eingang.stand = Umsatz.Stand.UEBERGANGEN
        eingang.bearbeitet_von, eingang.bearbeitet_am = WER, timezone.now()
        eingang.save(update_fields=["ausgleich", "umbuchung", "stand", "bearbeitet_von",
                                    "bearbeitet_am"])  # fmt: skip
        anzahl += 1
    return anzahl
