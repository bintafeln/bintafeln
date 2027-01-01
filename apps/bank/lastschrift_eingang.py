"""Die Sammelbuchung auf dem Konto den eingereichten Lastschriften zuordnen (ADR 0199, Schritt 3).

Ein eingereichter Lastschriftlauf kommt auf dem Konto als ein Eingang an, ohne die einzelnen Zahler.
bintafeln weiß aber genau, wen es eingereicht hat: Zum Eingang wird der Lauf vorgeschlagen, dessen
noch offene Lastschriften zusammen genau den Betrag ergeben. Ein Mensch prüft und bestätigt; dann
entsteht je Lastschrift eine Geldspende (``Sammelteil`` mit ``posten``). Zurückgenommen wird das wie
jede Aufteilung über ``sammel.zuruecknehmen()`` – danach sind die Lastschriften wieder offen.
"""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum

from apps.adressen.models import iban_normal
from apps.bank import sammel
from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.models import Lastschriftlauf, Lastschriftposten, Umsatz

# So weit darf die Buchung vom Fälligkeitstag entfernt sein: ein paar Tage davor (vorgemerkt oder
# vorgezogen), nach Feiertagen und Wochenenden auch später – aber nie bis zum nächsten Monatslauf.
TAGE_VORHER = 3
TAGE_NACHHER = 14


@dataclass
class OffenerLauf:
    """Ein eingereichter Lauf mit Lastschriften, die noch keinem Eingang zugeordnet sind."""

    lauf: Lastschriftlauf
    summe: Decimal
    anzahl: int


def offene_laeufe() -> list[OffenerLauf]:
    """Alle eingereichten Läufe mit offenen Lastschriften, neueste Fälligkeit zuerst. Wer viele
    Umsätze prüft, holt die Liste einmal und gibt sie weiter."""
    summen = {
        z["lauf"]: z
        for z in Lastschriftposten.objects.filter(
            teil__isnull=True, lauf__stand=Lastschriftlauf.Stand.EINGEREICHT
        ).order_by().values("lauf").annotate(summe=Sum("betrag"), anzahl=Count("pk"))
    }  # fmt: skip
    laeufe = Lastschriftlauf.objects.filter(pk__in=summen).select_related("konto")
    return [
        OffenerLauf(lauf, summen[lauf.pk]["summe"], summen[lauf.pk]["anzahl"])
        for lauf in laeufe.order_by("-faellig_am", "-pk")
    ]


def _im_zeitraum(umsatz: Umsatz, lauf: Lastschriftlauf) -> bool:
    abstand = umsatz.datum - lauf.faellig_am
    return dt.timedelta(days=-TAGE_VORHER) <= abstand <= dt.timedelta(days=TAGE_NACHHER)


def _selbes_konto(umsatz: Umsatz, lauf: Lastschriftlauf) -> bool:
    """Der Eingang liegt auf dem Konto, auf das eingezogen wurde – dasselbe Bankkonto kann über
    zwei Zugänge geführt werden, dann zählt die IBAN. Ist eines der Konten nicht mehr bekannt
    (Zugang gelöscht), spricht nichts dagegen."""
    if umsatz.konto_id is None or lauf.konto_id is None or umsatz.konto_id == lauf.konto_id:
        return True
    iban = iban_normal(lauf.konto.iban)
    return bool(iban) and iban == iban_normal(umsatz.konto.iban)


def zuordenbar(umsatz: Umsatz) -> bool:
    """Ein Eingang, der noch keine Spende, keine Umbuchung und nicht aufgeteilt ist."""
    return (umsatz.betrag > 0 and umsatz.stand != Umsatz.Stand.SPENDE and not umsatz.umbuchung
            and not umsatz.kategorieteile.exists())  # fmt: skip


def zur_wahl(umsatz: Umsatz, offen: list[OffenerLauf] | None = None) -> list[OffenerLauf]:
    """Die Läufe, die nach Konto und Tag zu dem Eingang gehören können."""
    offen = offene_laeufe() if offen is None else offen
    return [o for o in offen if _im_zeitraum(umsatz, o.lauf) and _selbes_konto(umsatz, o.lauf)]


def passende(umsatz: Umsatz, offen: list[OffenerLauf] | None = None) -> list[OffenerLauf]:
    """Davon die, deren offene Lastschriften genau den Betrag ergeben (und die Anzahl, wenn die
    Bank sie nennt)."""
    offen = offene_laeufe() if offen is None else offen
    if not any(o.summe == umsatz.betrag for o in offen) or not zuordenbar(umsatz):
        return []
    anzahl = sammel.anzahl(umsatz)
    return [o for o in zur_wahl(umsatz, offen)
            if o.summe == umsatz.betrag and anzahl in (None, o.anzahl)]  # fmt: skip


def eingaenge_zum(lauf: Lastschriftlauf) -> list[Umsatz]:
    """Umgekehrt: die Kontoumsätze, die zu den offenen Lastschriften dieses Laufs passen."""
    offen = [o for o in offene_laeufe() if o.lauf.pk == lauf.pk]
    if not offen:
        return []
    umsaetze = Umsatz.objects.select_related("konto").filter(
        betrag=offen[0].summe,
        datum__range=(lauf.faellig_am - dt.timedelta(days=TAGE_VORHER),
                      lauf.faellig_am + dt.timedelta(days=TAGE_NACHHER)),
    )  # fmt: skip
    return [u for u in umsaetze.order_by("datum", "pk") if passende(u, offen)]


def zugeordnet(lauf: Lastschriftlauf) -> list[Umsatz]:
    """Die Eingänge, denen Lastschriften dieses Laufs schon zugeordnet sind."""
    return list(Umsatz.objects.filter(teile__posten__lauf=lauf).distinct().order_by("datum", "pk"))


def offene_posten(lauf: Lastschriftlauf):
    return lauf.posten.filter(teil__isnull=True).select_related("adresse")


@transaction.atomic
def zuordnen(umsatz: Umsatz, lauf: Lastschriftlauf, gewaehlt, wer: str) -> tuple[int, int, int]:
    """Ordnet den Eingang den gewählten Lastschriften (pks) des Laufs zu: je Lastschrift eine
    Spende, eine schon vorhandene gleiche wird zugeordnet statt doppelt angelegt. Nur, wenn die
    Summe auf den Cent stimmt. Liefert ``(neu, vorhandene zugeordnet, ohne Spende)`` – ohne Spende
    bleibt, wessen Adresse es im Adressbuch nicht mehr gibt."""
    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    lauf = Lastschriftlauf.objects.select_for_update().get(pk=lauf.pk)
    if not zuordenbar(umsatz) or not bankspenden.moeglich(umsatz):
        raise BankFehler("Dieser Umsatz lässt sich keinen Lastschriften zuordnen.")
    if lauf.stand != Lastschriftlauf.Stand.EINGEREICHT:
        raise BankFehler("Dieser Lauf ist nicht bei der Bank eingereicht.")
    if not (_im_zeitraum(umsatz, lauf) and _selbes_konto(umsatz, lauf)):
        raise BankFehler("Dieser Lauf passt nach Tag oder Konto nicht zu diesem Eingang.")
    pks = {int(w) for w in gewaehlt if str(w).isdecimal()}
    posten = [p for p in offene_posten(lauf) if p.pk in pks]
    if not posten:
        raise BankFehler("Bitte mindestens eine Lastschrift anhaken.")
    sammel.summe_pruefen(umsatz, sum(p.betrag for p in posten), "Lastschriften")
    # eine Spende hat keine Kategorie – sonst zählte der Betrag zweimal (wie in spenden.py)
    umsatz.kategorie, umsatz.kategorie_gelernt = None, False
    umsatz.save(update_fields=["kategorie", "kategorie_gelernt"])
    return sammel.verbuchen(umsatz, [
        sammel.Zeile(p.adresse, p.adresse.name if p.adresse else p.name, p.betrag, p.zweck, p)
        for p in posten
    ], wer)  # fmt: skip
