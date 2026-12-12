"""Gegenbuchungen bei PayPal (ADR 0215): Zu vielen Zahlungen der Tafel mit PayPal stehen zwei
Zeilen in den Buchungen – auch wenn Guthaben da ist: die Zahlung (Ausgang) und ein Eingang in
derselben Höhe, mit fast demselben Text oder ganz ohne Namen und Text (nur „PayPal <Nummer>“). Der
Eingang ist keine Einnahme und schon gar keine Spende – er gleicht nur die Zahlung aus.

bintafeln nimmt solche Eingänge von selbst aus den offenen: als Umbuchung (zählt in keiner Summe)
mit dem Stand „keine Spende“. Für den Kontostand bleiben beide Buchungen stehen. In der Liste
steht der Eingang bei seiner Zahlung (`Umsatz.ausgleich_zu`), nicht als eigene Zeile, und er gilt
nie als „Umbuchung ohne Gegenbuchung“ – was er ausgleicht, ist bekannt.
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
FILTER = "paypal_ausgleich"  # Wert im Filter „Kategorie“: die Gegenbuchungen einzeln zeigen
# Was PayPal mit der Art einer Buchung meint – nach den ersten Zeichen des Kürzels. Nur die
# Gruppen, die bei Gegenbuchungen vorkommen; das Kürzel selbst steht immer dabei.
ARTEN = {
    "T00": "Zahlung",
    "T02": "Währungsumrechnung",
    "T03": "Einzug vom Bankkonto auf das PayPal-Konto",
    "T04": "Abbuchung vom PayPal-Konto auf das Bankkonto",
    "T11": "Rückbuchung oder Erstattung",
    "T21": "einbehaltener oder wieder freigegebener Betrag",
}


def art_text(kuerzel: str) -> str:
    """Die Buchungsart im Klartext, mit dem Kürzel von PayPal; leer ohne Angabe."""
    kuerzel = (kuerzel or "").strip()
    if not kuerzel:
        return ""
    klar = ARTEN.get(kuerzel[:3].upper())
    return f"{klar} ({kuerzel})" if klar else kuerzel


def eingaenge_q() -> Q:
    """Die Eingänge bei PayPal, die nur eine eigene Zahlung ausgleichen."""
    return Q(ausgleich=True, betrag__gt=0, konto__zugang__art=Bankzugang.Art.PAYPAL)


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
        eingang.ausgleich_zu = zahlung
        if eingang.stand == Umsatz.Stand.OFFEN:
            eingang.bearbeitet_von, eingang.bearbeitet_am = WER, timezone.now()
        eingang.stand = Umsatz.Stand.UEBERGANGEN
        eingang.save(update_fields=["ausgleich", "umbuchung", "stand", "bearbeitet_von",
                                    "bearbeitet_am", "ausgleich_zu"])  # fmt: skip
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
    _bank_verbinden()
    return anzahl


def _bank_verbinden() -> None:
    """Abbuchung auf dem Bankkonto und Eingang bei PayPal sind die zwei Hälften derselben
    Umbuchung: miteinander verknüpfen, wo beide da und noch frei sind."""
    from apps.bank import umbuchungen

    frei = Umsatz.objects.filter(ausgleich=True, gegenbuchung__isnull=True)
    for abbuchung in frei.filter(betrag__lt=0).exclude(
            konto__zugang__art=Bankzugang.Art.PAYPAL).order_by("datum", "pk"):  # fmt: skip
        eingang = frei.filter(
            eingaenge_q(), betrag=-abbuchung.betrag,
            datum__range=(abbuchung.datum - dt.timedelta(days=BANK_TAGE),
                          abbuchung.datum + dt.timedelta(days=1)),
        ).order_by("-datum", "pk").first()  # fmt: skip
        if eingang is not None:
            umbuchungen._verbinden(abbuchung, eingang)
