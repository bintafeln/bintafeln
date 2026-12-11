"""Einen Kontoumsatz auf mehrere Kategorien aufteilen (ADR 0247): eine Rechnung über
Lebensmittel und Reinigungsmittel, ein Einkauf für zwei Zwecke. Jeder Teil zählt in den Summen,
im Filter und im DATEV-Export mit seinem eigenen Betrag bei seiner Kategorie.

``Umsatz.kategorie`` bleibt die Kategorie des größten Teils – alles, was nur eine Kategorie kennt
(Lernen, Personalkosten, die Spalte in der Liste), arbeitet damit weiter. Wer dem Umsatz wieder
eine einzige Kategorie gibt, hebt die Aufteilung auf (``kategorien.setzen()``).
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.db import transaction

from apps.bank.dienst import BankFehler
from apps.bank.models import Kategorieteil, Umsatz

NULL = Decimal("0.00")
ZEILEN_MAX = 20


def aufteilbar(umsatz: Umsatz, sammelteile: bool | None = None,
               personen: bool | None = None) -> bool:  # fmt: skip
    """Nur gewöhnliche Einnahmen und Ausgaben: keine Spende, keine Sammellastschrift, keine
    Umbuchung, keine PayPal-Gebühr (die hat ihre Kategorie von selbst) und nichts, was schon auf
    Personen aufgeteilt ist (ADR 0201). Die Liste der Umsätze weiß schon, ob es Sammelteile und
    Personalposten gibt, und gibt das mit – sonst fragte jede Zeile zweimal nach."""
    if not (
        umsatz.betrag
        and umsatz.stand != Umsatz.Stand.SPENDE
        and not umsatz.spende_id
        and not umsatz.umbuchung
        and not umsatz.ausgleich
        and not umsatz.gebuehr_zu_id
    ):
        return False
    if umsatz.teile.exists() if sammelteile is None else sammelteile:
        return False
    # schon auf Personen aufgeteilt (Gehalt, Krankenkasse): dabei bleibt es
    return not (umsatz.personalposten.exists() if personen is None else personen)


def teile(umsatz: Umsatz) -> list[Kategorieteil]:
    return list(umsatz.kategorieteile.select_related("kategorie__ober"))


def _euro(betrag: Decimal) -> str:
    return f"{betrag:.2f} €".replace(".", ",")


def aufteilen(umsatz: Umsatz, zeilen: list[tuple[int, Decimal]], wer: str) -> None:
    """Ersetzt die Aufteilung. ``zeilen``: (Kategorie, Betrag ohne Vorzeichen). Gespeichert wird
    nur bei mindestens zwei verschiedenen Kategorien und wenn die Summe auf den Cent stimmt."""
    from apps.bank import kategorien

    if not aufteilbar(umsatz):
        raise BankFehler("Dieser Umsatz lässt sich nicht nach Kategorien aufteilen (Spende, "
                         "Umbuchung oder Gebühr).")  # fmt: skip
    erlaubt = {k.pk: k for k in kategorien.waehlbar()}
    for t in teile(umsatz):  # inzwischen abgeschaltete bleiben wählbar
        if t.kategorie_id:
            erlaubt.setdefault(t.kategorie_id, t.kategorie)
    summen: dict[int, Decimal] = defaultdict(Decimal)
    for kategorie, betrag in zeilen:
        if kategorie not in erlaubt:
            raise BankFehler("Bitte für jeden Betrag eine Kategorie wählen.")
        if betrag is None or betrag <= 0:
            raise BankFehler("Jeder Betrag muss größer als 0 sein.")
        summen[kategorie] += betrag
    if len(summen) < 2:
        raise BankFehler("Zum Aufteilen braucht es mindestens zwei verschiedene Kategorien. "
                         "Für eine einzige wählen Sie die Kategorie direkt.")  # fmt: skip
    gesamt = sum(summen.values(), NULL)
    if gesamt != abs(umsatz.betrag):
        raise BankFehler(f"Die Beträge ergeben {_euro(gesamt)}, der Umsatz hat aber "
                         f"{_euro(abs(umsatz.betrag))}.")  # fmt: skip
    vorzeichen = -1 if umsatz.betrag < 0 else 1
    # die Kategorie des größten Teils (bei gleichen Beträgen die zuerst genannte)
    haupt = max(summen, key=lambda k: (summen[k], -list(summen).index(k)))
    with transaction.atomic():
        kategorien.setzen(umsatz, erlaubt[haupt], wer)  # hebt eine alte Aufteilung auf
        for k, b in summen.items():
            Kategorieteil.objects.create(umsatz=umsatz, kategorie_id=k, betrag=b * vorzeichen)


def aufheben(umsatz: Umsatz) -> None:
    """Nimmt die Aufteilung zurück; der Umsatz behält die Kategorie des größten Teils."""
    with transaction.atomic():
        for t in umsatz.kategorieteile.all():  # einzeln, damit das Protokoll es festhält
            t.delete()


def summen(umsaetze) -> dict[int | None, dict[str, Decimal]]:
    """Eingänge, Ausgänge und Saldo je Kategorie aus den Teilen der aufgeteilten Umsätze."""
    from django.db.models import Q, Sum

    zeilen = (
        Kategorieteil.objects.filter(umsatz__in=umsaetze.order_by().values("pk"))
        .values("kategorie")
        .annotate(ein=Sum("betrag", filter=Q(betrag__gt=0)),
                  aus=Sum("betrag", filter=Q(betrag__lt=0)), summe=Sum("betrag"))
        .order_by()
    )  # fmt: skip
    return {z["kategorie"]: {"ein": z["ein"] or NULL, "aus": z["aus"] or NULL,
                             "summe": z["summe"] or NULL} for z in zeilen}  # fmt: skip


def mit_kategorie(kategorie_pk: int):
    """Die Umsätze, von denen ein Teil in dieser Kategorie oder einer Unterkategorie steht."""
    from django.db.models import Q

    return Kategorieteil.objects.filter(
        Q(kategorie_id=kategorie_pk) | Q(kategorie__ober_id=kategorie_pk)
    ).values("umsatz_id")


def text(umsatz: Umsatz) -> str:
    """„Lebensmittel 300,00; Reinigung 93,60“ – für den Export."""
    return "; ".join(
        (t.kategorie.voll if t.kategorie else "ohne Kategorie") + " " + _euro(abs(t.betrag))[:-2]
        for t in umsatz.kategorieteile.all()
    )
