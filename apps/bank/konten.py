"""Kontenübersicht: Kontostand je Konto und sein Verlauf (ADR 0193).

Der Kontostand kommt von der Bank (beim Abruf mitgeliefert) oder, wenn sie ihn nicht liefert, aus
einem von Hand eingetragenen Stand. Für jeden anderen Tag wird von diesem Bezugspunkt aus mit den
gespeicherten Buchungen gerechnet. Das stimmt nur, wenn auch die Ausgänge gespeichert werden
(``BankEinstellungen.nur_eingaenge`` aus) und der Zeitraum abgerufen ist.
"""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.bank.models import Bankkonto, Umsatz

NULL = Decimal("0.00")
OHNE_BANK = "Ohne Bank"  # so heißt die „Bank“ der von Hand geführten Konten (Barkasse)
PUNKTE = 45  # so viele Punkte zeigt der Verlauf höchstens


@dataclass
class Stand:
    konto: Bankkonto
    betrag: Decimal | None  # None: kein Bezugspunkt bekannt
    vom: dt.date | None
    quelle: str  # "bank", "hand" oder ""
    abgerufen: dt.datetime | None = None  # Ende des letzten erfolgreichen Abrufs (ADR 0259)

    @property
    def bank(self) -> str:
        return self.konto.zugang.name if self.konto.zugang_id else OHNE_BANK

    @property
    def name(self) -> str:
        return self.konto.bezeichnung or "Konto"

    @property
    def nummer(self) -> str:
        """IBAN-Ende oder Kontonummer; leer, wenn sie nur die Bezeichnung wiederholt (PayPal)."""
        kurz = self.konto.iban_kurz
        return "" if kurz.lower() in self.name.lower() else kurz

    @property
    def bank_anders(self) -> str:
        """Der Name der Bank, wenn er nicht schon in Bezeichnung oder Nummer steht."""
        schon = f"{self.name} {self.nummer}".lower()
        return "" if self.bank.lower() in schon else self.bank

    @property
    def unterzeile(self) -> str:
        """Zeile unter dem Kontostand der Karte: Bank und woher der Stand kommt."""
        if self.konto.ohne_bank:
            herkunft = f"gerechnet ab {self.vom:%d.%m.%Y}" if self.vom else ""
        elif self.quelle == "bank":
            herkunft = f"laut Bank am {self.vom:%d.%m.%Y}"
            if self._zeit_oben:
                herkunft += f", {timezone.localtime(self.abgerufen):%H:%M} Uhr"
        elif self.quelle == "hand":
            herkunft = f"gerechnet ab {self.vom:%d.%m.%Y}"
        else:
            herkunft = "Kontostand unbekannt"
        return " · ".join(t for t in (self.bank_anders, herkunft) if t)

    @property
    def _zeit_oben(self) -> bool:
        """Die Uhrzeit des Abrufs passt zum Datum des Kontostands und steht deshalb dort."""
        return bool(self.abgerufen and self.vom
                    and timezone.localtime(self.abgerufen).date() == self.vom)  # fmt: skip

    @property
    def abruf_zeile(self) -> str:
        """Kleine Zusatzzeile: wann zuletzt abgerufen – wenn die Zeit nicht schon oben steht."""
        if not self.abgerufen or (self.quelle == "bank" and self._zeit_oben):
            return ""
        return f"zuletzt abgerufen am {timezone.localtime(self.abgerufen):%d.%m.%Y, %H:%M} Uhr"


def _bezug(konto: Bankkonto) -> tuple[Decimal | None, dt.date | None, str]:
    """Der Bezugspunkt des Kontos: der jüngere von Bank und Hand; die Bank gewinnt am selben Tag."""
    bank = (konto.saldo, konto.saldo_am, "bank") if konto.saldo is not None else None
    hand = ((konto.stand_von_hand, konto.stand_von_hand_am, "hand")
            if konto.stand_von_hand is not None and konto.stand_von_hand_am else None)  # fmt: skip
    if bank and hand:
        return bank if bank[1] >= hand[1] else hand
    return bank or hand or (None, None, "")


def stand_am(konto: Bankkonto, tag: dt.date) -> Decimal | None:
    """Kontostand am Ende von ``tag``: vom Bezugspunkt aus mit den Buchungen gerechnet."""
    betrag, vom, _ = _bezug(konto)
    if betrag is None:
        return None
    if tag >= vom:
        dazu = konto.umsaetze.filter(datum__gt=vom, datum__lte=tag).aggregate(s=Sum("betrag"))["s"]
        return betrag + (dazu or NULL)
    weg = konto.umsaetze.filter(datum__gt=tag, datum__lte=vom).aggregate(s=Sum("betrag"))["s"]
    return betrag - (weg or NULL)


def differenz(konto: Bankkonto) -> Decimal | None:
    """Kassensturz: gezählter Bestand minus errechneter Stand am selben Tag (0 = stimmt; positiv =
    mehr in der Kasse als gebucht). ``None`` ohne Zählung oder ohne Bezugspunkt."""
    if konto.gezaehlt is None or not konto.gezaehlt_am:
        return None
    errechnet = stand_am(konto, konto.gezaehlt_am)
    return None if errechnet is None else konto.gezaehlt - errechnet


def geordnet():
    """Alle Konten in der Reihenfolge der Karten (Finanzen → Einstellungen → Kontoumsätze), bei
    gleichem Platz nach Bank und Bezeichnung."""
    return Bankkonto.objects.select_related("zugang").order_by(
        "reihenfolge", "zugang__name", "bezeichnung", "iban", "pk"
    )


def uebersicht(heute: dt.date | None = None) -> list[Stand]:
    """Alle Konten mit ihrem heutigen Stand, in der eingestellten Reihenfolge, sonst nach Bank und
    Bezeichnung."""
    heute = heute or timezone.localdate()
    konten = geordnet()
    from apps.bank.models import Abruf

    abgerufen = {}  # je Zugang das Ende des letzten erfolgreichen Abrufs
    erfolgreich = Abruf.objects.filter(stand=Abruf.Stand.EINGELESEN, zugang__isnull=False)
    for zugang, ende in erfolgreich.order_by("zugang", "-beendet_am").values_list(
        "zugang", "beendet_am"
    ):
        abgerufen.setdefault(zugang, ende)
    liste = []
    for konto in konten:
        _, vom, quelle = _bezug(konto)
        liste.append(Stand(konto, stand_am(konto, heute), vom, quelle,
                           abgerufen.get(konto.zugang_id)))  # fmt: skip
    return liste


def gesamt(staende: list[Stand]) -> Decimal | None:
    bekannt = [s.betrag for s in staende if s.betrag is not None]
    return sum(bekannt, NULL) if bekannt else None


def verlauf(konten: list[Bankkonto], von: dt.date, bis: dt.date) -> tuple[list[str], list[float]]:
    """Kontostand (Summe der Konten mit Bezugspunkt) über die Zeit: Beschriftungen und Werte für
    das Diagramm, höchstens ``PUNKTE`` gleichmäßig verteilte Tage, der letzte ist ``bis``."""
    konten = [k for k in konten if _bezug(k)[0] is not None]
    tage = (bis - von).days
    if not konten or tage < 1:
        return [], []
    schritt = max(1, -(-tage // (PUNKTE - 1)))
    stichtage = [bis - dt.timedelta(days=schritt * i) for i in range(tage // schritt + 1)][::-1]
    # je Konto einmal die Buchungen laden und vom Bezugspunkt aus fortschreiben
    werte = [NULL] * len(stichtage)
    for konto in konten:
        betrag, vom, _ = _bezug(konto)
        buchungen = list(konto.umsaetze.filter(datum__gt=min(von, vom))
                         .values_list("datum", "betrag"))  # fmt: skip
        for i, tag in enumerate(stichtage):
            if tag >= vom:
                werte[i] += betrag + sum((b for d, b in buchungen if vom < d <= tag), NULL)
            else:
                werte[i] += betrag - sum((b for d, b in buchungen if tag < d <= vom), NULL)
    return [f"{t:%d.%m.}" for t in stichtage], [float(w) for w in werte]


def bewegung(umsaetze) -> dict:
    """Eingänge und Ausgänge einer Auswahl von Umsätzen."""
    from django.db.models import Q

    s = umsaetze.aggregate(ein=Sum("betrag", filter=Q(betrag__gt=0)),
                           aus=Sum("betrag", filter=Q(betrag__lt=0)))  # fmt: skip
    return {"ein": s["ein"] or NULL, "aus": s["aus"] or NULL}


def ohne_konto() -> bool:
    """Gibt es Umsätze, deren Konto nicht mehr existiert (Zugang gelöscht)?"""
    return Umsatz.objects.filter(konto__isnull=True).exists()
