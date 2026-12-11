"""Eine Sammellastschrift auf die Spenden-Abos aufteilen (ADR 0192).

Zieht die Tafel die Spenden-Abos als Sammellastschrift ein, steht auf dem Konto nur ein Eingang
(„… ANZAHL 69“), ohne die einzelnen Spender. Für die jährlichen Zuwendungsbestätigungen muss er auf
die Personen aufgeteilt werden. bintafeln schlägt die Abos vor, deren Summe genau den Betrag
ergibt; ein Mensch prüft die Liste und bestätigt. Aufgeteilt wird nur, wenn die Summe auf den Cent
stimmt.
"""

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

from django.db import transaction
from django.utils import timezone

from apps.adressen.models import Bankverbindung
from apps.bank.dienst import BankFehler
from apps.bank.models import Sammelteil, Umsatz
from apps.bank.spenden import TAGE
from apps.spenden.models import Spende

ANZAHL = re.compile(r"\bANZAHL\s*:?\s*(\d{1,4})\b", re.IGNORECASE)
ZAHLUNGSWEG = "Lastschrift"
ZWECK = "Spenden-Abo (Sammellastschrift)"
SELTEN = ("quartal", "halbjahr", "jahr")  # nicht jeden Monat fällig
RHYTHMEN = ("monat", *SELTEN)


def anzahl(umsatz: Umsatz) -> int | None:
    """Wie viele Lastschriften der Eingang bündelt („ANZAHL 69“ im Verwendungszweck); None, wenn
    es keine Sammellastschrift ist."""
    treffer = ANZAHL.search(umsatz.zweck or "") if umsatz.betrag > 0 else None
    return int(treffer.group(1)) if treffer else None


def abos(am: dt.date | None = None) -> list[Bankverbindung]:
    """Alle Spenden-Abos mit Betrag, nach Namen. ``betrag`` ist der Betrag im Monat von ``am``
    (neuer Betrag ab dem Stichtag, ``Bankverbindung.abo_betrag_am()``)."""
    monat = (am or timezone.localdate()).replace(day=1)
    liste = Bankverbindung.objects.exclude(abo="").filter(abo_betrag__gt=0)
    # beendete Abos, deren letzte Zahlung vor diesem Monat lag, stehen nicht mehr zur Wahl –
    # im Monat der letzten Zahlung selbst sind sie noch dabei
    liste = [b for b in liste.select_related("adresse") if not b.abo_beendet(monat)]
    liste.sort(key=lambda b: b.adresse.name.lower())
    for b in liste:
        b.betrag = b.abo_betrag_am(monat)
        # zum Sortieren nach Rhythmus: monatlich, Quartal, Halbjahr, Jahr
        b.rhythmus_folge = RHYTHMEN.index(b.abo) if b.abo in RHYTHMEN else len(RHYTHMEN)
    return liste


@dataclass
class Vorschlag:
    gewaehlt: set[int]  # Bankverbindungen
    passt: bool  # Summe (und Anzahl, wenn genannt) stimmen genau
    hinweis: str = ""


def vorschlagen(umsatz: Umsatz, liste: list[Bankverbindung]) -> Vorschlag:
    """Welche Abos zu dem Eingang gehören: zuerst alle monatlichen; stimmt das nicht, dazu die
    vierteljährlichen, halbjährlichen und jährlichen in jeder Zusammenstellung. Passt nichts
    genau, bleiben die monatlichen angehakt und der Mensch wählt selbst."""
    soll_anzahl = anzahl(umsatz)
    # beendete Abos lässt schon abos() weg; hier noch einmal, falls die Liste für einen anderen
    # Monat geholt wurde
    liste = [b for b in liste if not b.abo_beendet(umsatz.datum.replace(day=1))]
    gruppen = {art: [b for b in liste if b.abo == art] for art in ("monat", *SELTEN)}
    for n in range(len(SELTEN) + 1):
        for dazu in combinations(SELTEN, n):
            gewaehlt = [b for art in ("monat", *dazu) for b in gruppen[art]]
            if not gewaehlt or sum(b.betrag for b in gewaehlt) != umsatz.betrag:
                continue
            if soll_anzahl is None or len(gewaehlt) == soll_anzahl:
                return Vorschlag({b.pk for b in gewaehlt}, True)
    return Vorschlag(
        {b.pk for b in gruppen["monat"]}, False,
        "Die Abos ergeben nicht genau diesen Betrag. Bitte haken Sie an, wer in dieser "
        "Lastschrift enthalten war.",
    )  # fmt: skip


def rhythmen(liste: list[Bankverbindung]) -> list[tuple[str, str]]:
    """Die Rhythmen, die bei den Abos vorkommen, als (Schlüssel, Name) – zum Wählen, welche in der
    Lastschrift enthalten sind."""
    from apps.core.auswahl import SPENDEN_ABOS

    namen = dict(SPENDEN_ABOS)
    da = {b.abo for b in liste}
    return [(r, namen[r]) for r in RHYTHMEN if r in da]


def gewaehlte_rhythmen(liste: list[Bankverbindung], gewaehlt: set[int]) -> set[str]:
    return {b.abo for b in liste if b.pk in gewaehlt}


def nach_rhythmus(liste: list[Bankverbindung], rhythmen: set[str]) -> set[int]:
    """Alle Abos der gewählten Rhythmen (z. B. monatlich und je Quartal)."""
    return {b.pk for b in liste if b.abo in rhythmen}


def summe(liste: list[Bankverbindung], gewaehlt: set[int]) -> Decimal:
    return sum((b.betrag for b in liste if b.pk in gewaehlt), Decimal("0.00"))


def _vorhandene(adresse, betrag: Decimal, datum: dt.date) -> Spende | None:
    """Eine schon erfasste Spende dieses Spenders über denselben Betrag um denselben Tag, die
    noch keinem Umsatz zugeordnet ist – sie wird zugeordnet statt doppelt angelegt."""
    spanne = dt.timedelta(days=TAGE)
    return Spende.objects.filter(
        adresse=adresse, art=Spende.Art.GELD, betrag=betrag,
        datum__range=(datum - spanne, datum + spanne), kontoumsaetze__isnull=True,
        sammelteile__isnull=True, umsatzteile__isnull=True,
    ).exclude(Spende.ohne_geld_q()).order_by("datum", "pk").first()  # fmt: skip


@transaction.atomic
def aufteilen(umsatz: Umsatz, gewaehlt: set[int], wer: str) -> tuple[int, int]:
    """Legt je gewähltem Abo eine Spende an (oder ordnet eine vorhandene zu) und schließt den
    Umsatz ab. Liefert ``(neu angelegt, vorhandene zugeordnet)``."""
    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    if umsatz.betrag <= 0 or (umsatz.stand == Umsatz.Stand.SPENDE
                              and (umsatz.spende_id or umsatz.teile.exists())):  # fmt: skip
        raise BankFehler("Dieser Umsatz lässt sich nicht aufteilen.")
    liste = [b for b in abos(umsatz.datum) if b.pk in gewaehlt]
    if not liste:
        raise BankFehler("Bitte mindestens ein Spenden-Abo anhaken.")
    gesamt = sum(b.betrag for b in liste)
    if gesamt != umsatz.betrag:
        raise BankFehler(
            f"Die angehakten Abos ergeben {gesamt:.2f} €, der Eingang beträgt "
            f"{umsatz.betrag:.2f} €. Aufgeteilt wird nur, wenn die Summe genau stimmt."
        )
    neu = zugeordnet = 0
    for b in liste:
        spende = _vorhandene(b.adresse, b.betrag, umsatz.datum)
        angelegt = spende is None
        if angelegt:
            spende = Spende.objects.create(
                art=Spende.Art.GELD, adresse=b.adresse, datum=umsatz.datum, betrag=b.betrag,
                zahlungsweg=ZAHLUNGSWEG, zweck=ZWECK, eingetragen_von=wer[:150],
            )  # fmt: skip
        Sammelteil.objects.create(umsatz=umsatz, spende=spende, name=b.adresse.name[:200],
                                  betrag=b.betrag, angelegt=angelegt)  # fmt: skip
        neu, zugeordnet = neu + angelegt, zugeordnet + (not angelegt)
    umsatz.stand, umsatz.bearbeitet_von = Umsatz.Stand.SPENDE, wer[:150]
    umsatz.bearbeitet_am = timezone.now()
    umsatz.save(update_fields=["stand", "bearbeitet_von", "bearbeitet_am"])
    return neu, zugeordnet


@transaction.atomic
def zuruecknehmen(umsatz: Umsatz, benutzer) -> int:
    """Nimmt die Aufteilung zurück: Die dabei angelegten Spenden gehen in den Papierkorb, nur
    zugeordnete bleiben; der Umsatz ist wieder offen. Nicht, wenn eine der Spenden schon bestätigt
    ist. Liefert die Zahl der gelöschten Spenden."""
    from apps.core import papierkorb

    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    teile = list(umsatz.teile.select_related("spende__adresse", "spende__bestaetigung"))
    if not teile:
        raise BankFehler("Dieser Umsatz ist nicht aufgeteilt.")
    bestaetigt = [t.name for t in teile if t.spende and t.angelegt and t.spende.bestaetigt]
    if bestaetigt:
        raise BankFehler(
            "Für diese Spenden gibt es schon Zuwendungsbestätigungen – bitte zuerst stornieren: "
            + ", ".join(bestaetigt[:10])
        )
    weg = [t.spende for t in teile if t.spende and t.angelegt]
    umsatz.teile.all().delete()
    if weg:
        papierkorb.loeschen(
            benutzer, "Spenden", f"{len(weg)} Spenden aus der Sammellastschrift vom "
            f"{umsatz.datum:%d.%m.%Y}", *weg, recht="spenden.erfassen",
        )  # fmt: skip
    umsatz.stand = Umsatz.Stand.OFFEN
    umsatz.bearbeitet_von = (benutzer.get_full_name() or benutzer.get_username())[:150]
    umsatz.bearbeitet_am = timezone.now()
    umsatz.save(update_fields=["stand", "bearbeitet_von", "bearbeitet_am"])
    return len(weg)
