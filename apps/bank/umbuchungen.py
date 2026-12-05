"""Umbuchungen zwischen eigenen Konten als Kategorie (ADR 0246): Geld, das von einem Konto der
Tafel auf ein anderes geht (Bargeld zur Bank, Sparkasse → PayPal), ist weder Einnahme noch Ausgabe
und nie eine Spende. In der Liste lässt es sich wie eine Kategorie wählen; bintafeln sucht dann im
anderen Konto die Buchung über denselben Betrag mit umgekehrtem Vorzeichen und kennzeichnet sie
gleich mit. Nach jedem Abruf geschieht das von selbst für Umsätze von einer eigenen IBAN.
"""

from __future__ import annotations

import datetime as dt

from django.utils import timezone

from apps.bank.models import Umsatz

TAGE = 5  # so weit dürfen die beiden Hälften einer Umbuchung auseinanderliegen
WER = "bintafeln (Umbuchung zwischen eigenen Konten)"
WAHL = "umbuchung"  # Wert in den Auswahlmenüs der Kategorie


def gegenstueck(umsatz: Umsatz, gekennzeichnet: bool = False) -> Umsatz | None:
    """Die andere Hälfte: in einem anderen eigenen Konto, gleicher Betrag mit umgekehrtem
    Vorzeichen, wenige Tage auseinander, keine Spende und ohne Kategorie. Mit ``gekennzeichnet``
    nur eine, die schon als Umbuchung gilt (zum Zurücknehmen)."""
    spanne = dt.timedelta(days=TAGE)
    kandidaten = (
        Umsatz.objects.filter(
            betrag=-umsatz.betrag, kategorie__isnull=True, gebuehr_zu__isnull=True,
            datum__range=(umsatz.datum - spanne, umsatz.datum + spanne),
            umbuchung=gekennzeichnet,
        )
        .exclude(konto_id=umsatz.konto_id)
        .exclude(stand=Umsatz.Stand.SPENDE)
        .exclude(betrag__gt=0, zweck__icontains="spende")  # eine Spende wird nie Umbuchung
    )  # fmt: skip
    if not gekennzeichnet:
        # eine Entscheidung „keine Gegenbuchung“ (ausgleich = Nein) bleibt stehen
        kandidaten = kandidaten.exclude(ausgleich=False)
    return min(kandidaten, key=lambda u: (abs((u.datum - umsatz.datum).days), u.pk), default=None)


def _kennzeichnen(umsatz: Umsatz, wer: str) -> None:
    for teil in umsatz.kategorieteile.all():  # eine Umbuchung hat keine Kategorien
        teil.delete()
    umsatz.umbuchung, umsatz.kategorie, umsatz.kategorie_gelernt = True, None, False
    if umsatz.stand == Umsatz.Stand.OFFEN:
        umsatz.stand = Umsatz.Stand.UEBERGANGEN
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    umsatz.save(update_fields=["umbuchung", "kategorie", "kategorie_gelernt", "stand",
                               "bearbeitet_von", "bearbeitet_am"])  # fmt: skip


def setzen(umsatz: Umsatz, wer: str) -> Umsatz | None:
    """Kennzeichnet den Umsatz als Umbuchung und – wenn es sie gibt – die Gegenbuchung im
    anderen Konto ebenso; liefert die Gegenbuchung. Nie bei einer übernommenen Spende."""
    if umsatz.stand == Umsatz.Stand.SPENDE:
        raise ValueError("Ein als Spende übernommener Umsatz ist keine Umbuchung.")
    _kennzeichnen(umsatz, wer)
    anderer = gegenstueck(umsatz)
    if anderer is not None:
        _kennzeichnen(anderer, wer)
    return anderer


def _aufheben(umsatz: Umsatz, wer: str) -> None:
    umsatz.umbuchung = False
    if umsatz.ausgleich:
        umsatz.ausgleich = False  # „Nein“ bleibt, damit der nächste Abruf es nicht neu erkennt
    if umsatz.stand == Umsatz.Stand.UEBERGANGEN and umsatz.betrag > 0:
        umsatz.stand = Umsatz.Stand.OFFEN  # wieder neu zu entscheiden, z. B. doch eine Spende
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    umsatz.save(update_fields=["umbuchung", "ausgleich", "stand", "bearbeitet_von",
                               "bearbeitet_am"])  # fmt: skip


def aufheben(umsatz: Umsatz, wer: str) -> Umsatz | None:
    """Nimmt die Kennzeichnung zurück, auch an der Gegenbuchung im anderen Konto; liefert sie."""
    anderer = gegenstueck(umsatz, gekennzeichnet=True)
    _aufheben(umsatz, wer)
    if anderer is not None:
        _aufheben(anderer, wer)
    return anderer


def erkennen() -> int:
    """Nach jedem Abruf: Umsätze von oder an ein eigenes Konto (gleiche IBAN wie ein abgerufenes
    Konto, oder der Name der Tafel) bekommen die Kategorie „Umbuchung“, ihre Gegenbuchung
    ebenso. Nie, wenn schon jemand von Hand entschieden hat; liefert die Anzahl."""
    from apps.bank import spenden

    eigen = spenden.eigene()
    anzahl, erledigt = 0, set()
    offen = Umsatz.objects.filter(
        umbuchung=False, kategorie__isnull=True, bearbeitet_am__isnull=True, von_hand=False,
        gebuehr_zu__isnull=True, stand=Umsatz.Stand.OFFEN,
    ).exclude(ausgleich=False)  # fmt: skip
    for umsatz in offen.order_by("datum", "pk"):
        # eben schon als Gegenbuchung drangewesen?
        if umsatz.pk in erledigt or not spenden.umbuchung(umsatz, eigen):
            continue
        anderer = setzen(umsatz, WER)
        if anderer is not None:
            erledigt.add(anderer.pk)
        anzahl += 1
    return anzahl
