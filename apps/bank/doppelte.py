"""Doppelte Spenden: aus einem Kontoumsatz angelegt und zusätzlich aus einem anderen Programm
(z. B. WISO MeinVerein) eingelesen (ADR 0196).

Ein Paar ist eine Spende, die an einem Kontoumsatz (oder einem Teil einer Sammellastschrift)
hängt, und eine Geldspende desselben Spenders über denselben Betrag, höchstens ``TAGE`` entfernt,
die an keinem Umsatz hängt. Die zweite bleibt (mit Beleg und Versandvermerk aus dem anderen
Programm), der Kontoumsatz wird ihr zugeordnet, die erste geht in den Papierkorb. Der Kontoumsatz
selbst bleibt immer stehen.

PayPal: Die Spende aus dem Kontoumsatz trägt den vollen Betrag, eine anderswo erfasste oft den
Betrag nach Abzug der Gebühr. Unterscheiden sich die Beträge genau um die PayPal-Gebühr dieses
Umsatzes, ist es ebenfalls ein Paar (``Paar.gebuehr``). Gespendet wurde der volle Betrag – die
Gebühr ist eine Ausgabe der Tafel: Die bleibende Spende bekommt ihn, außer ihre Bescheinigung ist
schon verschickt oder ausgestellt (dann bleibt, was bescheinigt ist)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from apps.bank.models import Sammelteil, Umsatz
from apps.bank.spenden import TAGE
from apps.spenden.models import Spende


@dataclass
class Paar:
    weg: Spende  # aus dem Kontoumsatz angelegt – geht in den Papierkorb
    bleibt: Spende  # die andere, an keinem Umsatz – bleibt
    umsatz: Umsatz | None = None
    teil: Sammelteil | None = None
    gebuehr: Decimal | None = None  # die Beträge unterscheiden sich um diese PayPal-Gebühr

    @property
    def betrag_bleibt(self) -> bool:
        """Über den Betrag der bleibenden Spende ist schon bescheinigt – er wird nicht geändert."""
        return self.bleibt.anderswo_verschickt or self.bleibt.bestaetigung_id is not None

    @property
    def betrag_danach(self) -> Decimal:
        """Der Betrag der bleibenden Spende nach dem Bereinigen."""
        if self.gebuehr is None or self.betrag_bleibt:
            return self.bleibt.betrag
        return self.weg.betrag

    @property
    def abstand(self) -> int:
        return abs((self.weg.datum - self.bleibt.datum).days)

    @property
    def blockiert(self) -> str:
        if self.weg.bestaetigung_id:
            return ("Für die Spende aus dem Kontoumsatz gibt es schon eine Zuwendungsbestätigung "
                    "– bitte selbst prüfen.")  # fmt: skip
        return ""


def paare() -> list[Paar]:
    """Alle doppelten Paare, je Spende höchstens eines – das nächstliegende Datum zuerst."""
    frei = defaultdict(list)
    # Spenden ohne Geldfluss (Verzicht) gehören zu keinem Umsatz und sind deshalb nie doppelt
    ohne_umsatz = Spende.objects.filter(
        art=Spende.Art.GELD,
        kontoumsaetze__isnull=True,
        sammelteile__isnull=True,
        umsatzteile__isnull=True,
    ).exclude(Spende.ohne_geld_q())
    for s in ohne_umsatz.select_related("adresse"):
        frei[(s.adresse_id, s.betrag)].append(s)
    if not frei:
        return []
    kandidaten = []
    umsaetze = (Umsatz.objects.filter(spende__isnull=False).select_related("spende__adresse")
                .prefetch_related("gebuehren"))  # fmt: skip
    for u in umsaetze:
        for s in frei.get((u.spende.adresse_id, u.spende.betrag), []):
            if abs((u.spende.datum - s.datum).days) <= TAGE:
                kandidaten.append(Paar(weg=u.spende, bleibt=s, umsatz=u))
        # dieselbe Spende, anderswo ohne die PayPal-Gebühr erfasst
        gebuehr = -sum((g.betrag for g in u.gebuehren.all()), Decimal("0"))
        if gebuehr > 0 and u.spende.betrag == u.betrag:
            for s in frei.get((u.spende.adresse_id, u.betrag - gebuehr), []):
                if abs((u.spende.datum - s.datum).days) <= TAGE:
                    kandidaten.append(Paar(weg=u.spende, bleibt=s, umsatz=u, gebuehr=gebuehr))
    for t in Sammelteil.objects.filter(spende__isnull=False).select_related("spende__adresse"):
        for s in frei.get((t.spende.adresse_id, t.spende.betrag), []):
            if abs((t.spende.datum - s.datum).days) <= TAGE:
                kandidaten.append(Paar(weg=t.spende, bleibt=s, teil=t))
    kandidaten.sort(key=lambda p: (p.abstand, p.weg.datum, p.weg.pk, p.bleibt.pk))
    genommen_weg, genommen_bleibt, ergebnis = set(), set(), []
    for p in kandidaten:
        if p.weg.pk in genommen_weg or p.bleibt.pk in genommen_bleibt:
            continue
        genommen_weg.add(p.weg.pk)
        genommen_bleibt.add(p.bleibt.pk)
        ergebnis.append(p)
    ergebnis.sort(key=lambda p: (p.bleibt.datum, p.bleibt.pk))
    return ergebnis


def zusammenfuehren(gewaehlt: list[Paar], benutzer) -> int:
    """Ordnet je Paar den Kontoumsatz der bleibenden Spende zu und legt die andere in den
    Papierkorb. Liefert die Zahl der zusammengeführten Paare."""
    from apps.core import papierkorb

    anzahl = 0
    for p in gewaehlt:
        if p.blockiert:
            continue
        with transaction.atomic():
            weg = Spende.objects.select_for_update().get(pk=p.weg.pk)
            bleibt = Spende.objects.select_for_update().get(pk=p.bleibt.pk)
            if (bleibt.kontoumsaetze.exists() or bleibt.sammelteile.exists()
                    or bleibt.umsatzteile.exists()):  # fmt: skip
                continue  # inzwischen anders zugeordnet
            if p.umsatz is not None:
                Umsatz.objects.filter(pk=p.umsatz.pk, spende=weg).update(spende=bleibt)
            else:
                Sammelteil.objects.filter(pk=p.teil.pk, spende=weg).update(
                    spende=bleibt, angelegt=False
                )
            if p.gebuehr is not None and not p.betrag_bleibt:
                bleibt.betrag = weg.betrag  # gespendet wurde der volle Betrag
                bleibt.save(update_fields=["betrag"])
            if not bleibt.zweck and weg.zweck:
                bleibt.zweck = weg.zweck
                bleibt.save(update_fields=["zweck"])
            if not bleibt.zahlungsweg and weg.zahlungsweg:
                bleibt.zahlungsweg = weg.zahlungsweg
                bleibt.save(update_fields=["zahlungsweg"])
            papierkorb.loeschen(
                benutzer, "Spende", f"{weg} ({weg.adresse}) – doppelt, Kontoumsatz zugeordnet zu "
                f"der Spende vom {bleibt.datum:%d.%m.%Y}", weg, recht="spenden.erfassen",
            )  # fmt: skip
        anzahl += 1
    return anzahl
