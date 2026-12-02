"""Bestätigte Abrechnungen der Ausgabestellen als Vorschlag für die Barkasse (ADR 0206).

Was eine Ausgabestelle laut bestätigter Abrechnung eingenommen und ausgegeben hat, lässt sich mit
einem Klick in ein Konto ohne Bank buchen. bintafeln schlägt nur vor: Gebucht wird erst auf Knopf,
und nie doppelt (fester Schlüssel je Abrechnung). Nur mit eingeschaltetem Modul „Abrechnung“.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.bank.dienst import BankFehler
from apps.bank.models import BankEinstellungen, Bankkonto, Umsatz

NULL = Decimal("0.00")


@dataclass
class Vorschlag:
    abrechnung: object
    zeitraum: str
    einnahmen: Decimal
    ausgaben: Decimal

    @property
    def saldo(self) -> Decimal:
        return self.einnahmen - self.ausgaben


def verfuegbar() -> bool:
    from apps.core import module

    return module.aktiv("abrechnung")


def _schluessel(abr, teil: str) -> str:
    return f"abrechnung-{abr.pk}-{teil}"


def _vorschlag(abr) -> Vorschlag:
    from apps.abrechnung import ablauf

    zahlen = ablauf.zahlen(abr)
    return Vorschlag(abr, ablauf.zeitraum_name(abr), zahlen["einnahmen_summe"],
                     zahlen["ausgaben_summe"])  # fmt: skip


def vorschlaege() -> list[Vorschlag]:
    """Bestätigte Abrechnungen mit Geld, die weder gebucht noch beiseitegelegt sind; die
    ältesten zuerst."""
    if not verfuegbar():
        return []
    from apps.abrechnung.models import Monatsabrechnung

    gebucht = {int(s.split("-")[1]) for s in Umsatz.objects.filter(
        schluessel__startswith="abrechnung-").values_list("schluessel", flat=True)}  # fmt: skip
    weg = gebucht | set(BankEinstellungen.laden().abrechnungen_ohne)
    offen = (Monatsabrechnung.objects.filter(status=Monatsabrechnung.Status.BESTAETIGT)
             .exclude(pk__in=weg).select_related("stelle")
             .order_by("monat", "stelle__name"))  # fmt: skip
    liste = [_vorschlag(a) for a in offen]
    return [v for v in liste if v.einnahmen or v.ausgaben]


def _holen(pk: int) -> Vorschlag:
    treffer = [v for v in vorschlaege() if v.abrechnung.pk == pk]
    if not treffer:
        raise BankFehler("Diese Abrechnung steht nicht (mehr) zum Buchen an.")
    return treffer[0]


def buchen(konto: Bankkonto, pk: int, wer: str) -> list[Umsatz]:
    """Bucht Einnahmen und Ausgaben einer bestätigten Abrechnung in ein Konto ohne Bank – als zwei
    Buchungen, am Tag der Bestätigung. Die Einnahmen sind Beiträge der Kunden, keine Spende."""
    if not konto.ohne_bank:
        raise BankFehler("In ein Bankkonto lässt sich nicht von Hand buchen.")
    v = _holen(pk)
    abr = v.abrechnung
    tag = timezone.localtime(abr.bestaetigt_am).date() if abr.bestaetigt_am else None
    tag = min(tag or timezone.localdate(), timezone.localdate())
    teile = [("ein", v.einnahmen, "Einnahmen bar"), ("aus", -v.ausgaben, "Ausgaben")]
    neu = []
    with transaction.atomic():
        for teil, betrag, text in teile:
            if not betrag:
                continue
            neu.append(Umsatz.objects.create(
                konto=konto, konto_name=str(konto)[:80], schluessel=_schluessel(abr, teil),
                datum=tag, betrag=betrag, name=abr.stelle.name[:200],
                zweck=f"Abrechnung {v.zeitraum}: {text}", stand=Umsatz.Stand.UEBERGANGEN,
                von_hand=True, eingetragen_von=wer[:150],
            ))  # fmt: skip
    return neu


def beiseite(pk: int) -> None:
    """Diese Abrechnung nicht in der Kasse buchen (z. B. weil das Geld direkt zur Bank ging)."""
    _holen(pk)
    e = BankEinstellungen.laden()
    e.abrechnungen_ohne = sorted({*e.abrechnungen_ohne, pk})
    e.save(update_fields=["abrechnungen_ohne"])
