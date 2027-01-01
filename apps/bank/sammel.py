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


EINZUG = re.compile(r"\bDATUM\s*:?\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\b", re.IGNORECASE)
EINZUG_TAGE = 45  # so lange vor der Buchung darf das Einzugsdatum im Verwendungszweck liegen
MONATE_ZUR_WAHL = 3  # Monat der Buchung und die zwei davor


def _monat_davor(monat: dt.date) -> dt.date:
    return (monat.replace(day=1) - dt.timedelta(days=1)).replace(day=1)


def einzugsmonat(umsatz: Umsatz) -> dt.date:
    """Zu welchem Monat die Sammellastschrift gehört (als Monatserster): der Monat des
    Einzugsdatums im Verwendungszweck („DATUM 27.02.2025“), denn die Bank bucht den Einzug oft
    erst im Folgemonat. Steht keines da und die Buchung liegt vor dem Abbuchungstag der Tafel,
    der Vormonat; sonst der Monat der Buchung."""
    from apps.adressen.models import AdressEinstellungen

    treffer = EINZUG.search(umsatz.zweck or "")
    if treffer:
        tag, monat, jahr = (int(t) for t in treffer.groups())
        try:
            einzug = dt.date(jahr, monat, tag)
        except ValueError:
            einzug = None
        if einzug and dt.timedelta(0) <= umsatz.datum - einzug <= dt.timedelta(days=EINZUG_TAGE):
            return einzug.replace(day=1)
    erster = umsatz.datum.replace(day=1)
    if umsatz.datum.day < AdressEinstellungen.laden().abo_einzugstag:
        return _monat_davor(erster)
    return erster


def monate(umsatz: Umsatz) -> list[dt.date]:
    """Die Monate, die für diese Lastschrift zur Wahl stehen: der Monat der Buchung und die
    davor, neuester zuerst."""
    liste = [umsatz.datum.replace(day=1)]
    while len(liste) < MONATE_ZUR_WAHL:
        liste.append(_monat_davor(liste[-1]))
    return liste


def monat_lesen(umsatz: Umsatz, wert: str | None) -> dt.date:
    """Der gewählte Monat („2025-02“), wenn er zur Wahl steht; sonst der Einzugsmonat."""
    for m in monate(umsatz):
        if wert == f"{m:%Y-%m}":
            return m
    return einzugsmonat(umsatz)


def abos(am: dt.date | None = None) -> list[Bankverbindung]:
    """Alle Spenden-Abos, die im Monat von ``am`` (Vorgabe: heute) laufen, nach Namen. ``betrag``
    und ``abo`` sind Betrag und Rhythmus dieses Monats: Für Monate, die eine eingelesene
    Dauerspender-Liste abdeckt, gilt deren Stand, sonst das Abo zwischen erster und letzter
    Zahlung (``Bankverbindung.abo_im_monat()``, ADR 0272). Wer in dem Monat nicht spendet – noch
    nicht begonnen oder schon beendet –, steht nicht zur Wahl; wer mehrere Abos hat (je Rhythmus
    eines), steht mit jedem in einer eigenen Zeile. Angehakt wird über ``b.wahl``."""
    from apps.adressen import abos as dauerspender

    liste = dauerspender.im_monat(am or timezone.localdate())
    for b in liste:
        b.rhythmus_folge = RHYTHMEN.index(b.abo) if b.abo in RHYTHMEN else len(RHYTHMEN)
    return liste


@dataclass
class Vorschlag:
    gewaehlt: set[str]  # ``wahl`` der Zeilen aus ``abos()``
    passt: bool  # Summe (und Anzahl, wenn genannt) stimmen genau
    hinweis: str = ""


def vorschlagen(umsatz: Umsatz, liste: list[Bankverbindung],
                monat: dt.date | None = None) -> Vorschlag:  # fmt: skip
    """Welche Abos zu dem Eingang gehören: zuerst alle monatlichen; stimmt das nicht, dazu die
    vierteljährlichen, halbjährlichen und jährlichen in jeder Zusammenstellung. Passt nichts
    genau, bleiben die monatlichen angehakt und der Mensch wählt selbst."""
    soll_anzahl = anzahl(umsatz)
    gruppen = {art: [b for b in liste if b.abo == art] for art in ("monat", *SELTEN)}
    for n in range(len(SELTEN) + 1):
        for dazu in combinations(SELTEN, n):
            gewaehlt = [b for art in ("monat", *dazu) for b in gruppen[art]]
            if not gewaehlt or sum(b.betrag for b in gewaehlt) != umsatz.betrag:
                continue
            if soll_anzahl is None or len(gewaehlt) == soll_anzahl:
                return Vorschlag({b.wahl for b in gewaehlt}, True)
    return Vorschlag(
        {b.wahl for b in gruppen["monat"]}, False,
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


def wahl_lesen(werte) -> set[str]:
    """Angehakte Zeilen als ``wahl``-Schlüssel („12“ oder „12-jahr“ für ein weiteres Abo
    derselben Adresse); auch Zahlen (pk der Bankverbindung) gelten."""
    return {str(w) for w in werte if re.fullmatch(r"\d+(-[a-z]+)?", str(w))}


def gewaehlte_rhythmen(liste: list[Bankverbindung], gewaehlt) -> set[str]:
    gewaehlt = wahl_lesen(gewaehlt)
    return {b.abo for b in liste if b.wahl in gewaehlt}


def nach_rhythmus(liste: list[Bankverbindung], rhythmen: set[str]) -> set[str]:
    """Alle Abos der gewählten Rhythmen (z. B. monatlich und je Quartal)."""
    return {b.wahl for b in liste if b.abo in rhythmen}


def summe(liste: list[Bankverbindung], gewaehlt) -> Decimal:
    gewaehlt = wahl_lesen(gewaehlt)
    return sum((b.betrag for b in liste if b.wahl in gewaehlt), Decimal("0.00"))


def _vorhandene(adresse, betrag: Decimal, datum: dt.date, ohne=()) -> Spende | None:
    """Eine schon erfasste Spende dieses Spenders über denselben Betrag um denselben Tag, die
    noch keinem Umsatz zugeordnet ist – sie wird zugeordnet statt doppelt angelegt."""
    spanne = dt.timedelta(days=TAGE)
    return Spende.objects.filter(
        adresse=adresse, art=Spende.Art.GELD, betrag=betrag,
        datum__range=(datum - spanne, datum + spanne), kontoumsaetze__isnull=True,
        sammelteile__isnull=True, umsatzteile__isnull=True,
    ).exclude(Spende.ohne_geld_q()).exclude(pk__in=ohne).order_by("datum", "pk").first()  # noqa: E501  # fmt: skip


@dataclass
class Zeile:
    """Was ein Eingang für einen Zahler enthält: daraus wird ein ``Sammelteil`` mit Spende."""

    adresse: object | None  # None: gibt es im Adressbuch nicht mehr, dann ohne Spende
    name: str
    betrag: Decimal
    zweck: str = ZWECK
    posten: object | None = None  # eingereichte Lastschrift (ADR 0199, Schritt 3)


def summe_pruefen(umsatz: Umsatz, gesamt: Decimal, was: str) -> None:
    if gesamt != umsatz.betrag:
        raise BankFehler(
            f"Die angehakten {was} ergeben {gesamt:.2f} €, der Eingang beträgt "
            f"{umsatz.betrag:.2f} €. Aufgeteilt wird nur, wenn die Summe genau stimmt."
        )


def verbuchen(umsatz: Umsatz, zeilen: list[Zeile], wer: str) -> tuple[int, int, int]:
    """Legt je Zeile eine Spende an (oder ordnet eine vorhandene zu) und schließt den Umsatz ab –
    nur innerhalb einer Transaktion und mit geprüfter Summe. Liefert ``(neu angelegt, vorhandene
    zugeordnet, ohne Spende)``."""
    neu = zugeordnet = ohne = 0
    vergeben: set[int] = set()  # zwei gleich hohe Beträge derselben Adresse: nie dieselbe Spende
    for z in zeilen:
        spende, angelegt = None, False
        if z.adresse is not None:
            spende = _vorhandene(z.adresse, z.betrag, umsatz.datum, vergeben)
            angelegt = spende is None
            if angelegt:
                spende = Spende.objects.create(
                    art=Spende.Art.GELD, adresse=z.adresse, datum=umsatz.datum, betrag=z.betrag,
                    zahlungsweg=ZAHLUNGSWEG, zweck=z.zweck, eingetragen_von=wer[:150],
                )  # fmt: skip
            vergeben.add(spende.pk)
        Sammelteil.objects.create(umsatz=umsatz, spende=spende, name=z.name[:200],
                                  betrag=z.betrag, angelegt=angelegt, posten=z.posten)  # fmt: skip
        neu += angelegt
        zugeordnet += spende is not None and not angelegt
        ohne += spende is None
    umsatz.stand, umsatz.bearbeitet_von = Umsatz.Stand.SPENDE, wer[:150]
    umsatz.bearbeitet_am = timezone.now()
    umsatz.save(update_fields=["stand", "bearbeitet_von", "bearbeitet_am"])
    return neu, zugeordnet, ohne


@transaction.atomic
def aufteilen(umsatz: Umsatz, gewaehlt, wer: str,
              monat: dt.date | None = None) -> tuple[int, int]:  # fmt: skip
    """Legt je gewähltem Abo eine Spende an (oder ordnet eine vorhandene zu) und schließt den
    Umsatz ab. Es gelten die Abos und Beträge von ``monat`` (Vorgabe: der Einzugsmonat); die
    Spenden tragen das Datum der Buchung. Liefert ``(neu angelegt, vorhandene zugeordnet)``."""
    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    if umsatz.betrag <= 0 or (umsatz.stand == Umsatz.Stand.SPENDE
                              and (umsatz.spende_id or umsatz.teile.exists())):  # fmt: skip
        raise BankFehler("Dieser Umsatz lässt sich nicht aufteilen.")
    gewaehlt = wahl_lesen(gewaehlt)
    liste = [b for b in abos(monat or einzugsmonat(umsatz)) if b.wahl in gewaehlt]
    if not liste:
        raise BankFehler("Bitte mindestens ein Spenden-Abo anhaken.")
    summe_pruefen(umsatz, sum(b.betrag for b in liste), "Abos")
    zeilen = [Zeile(b.adresse, b.adresse.name, b.betrag) for b in liste]
    neu, zugeordnet, _ = verbuchen(umsatz, zeilen, wer)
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
