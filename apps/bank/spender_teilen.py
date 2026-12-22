"""Einen Eingang in einem Schritt auf mehrere Spender aufteilen (ADR 0247, Nachtrag).

Eine Bareinzahlung mit den Spenden mehrerer Personen: je Zeile Spender und Betrag, mehr nicht.
Gespeichert wird alles zusammen – die Aufteilung (``aufteilen.aufteilen()``, jede Zeile ein
Spendenteil) und zu jedem Teil die Spende. Wer nicht im Adressbuch steht, wird mit dem getippten
Namen angelegt (wie beim Eintragen einer Spende). Gibt es von einem Spender schon eine passende
Spende ohne Umsatz, entscheidet der Mensch: zuordnen oder eine neue anlegen."""

from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank import aufteilen
from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.models import Umsatz
from apps.spenden import spender
from apps.spenden.models import Spende

ZEILEN = 6  # so viele Zeilen stehen am Anfang da
ZEILEN_MAX = 40
NEU = "neu"


@dataclass
class Zeile:
    name: str = ""
    pk: str = ""  # die angeklickte Adresse aus den Vorschlägen
    betrag_text: str = ""
    wahl: str = ""  # bei einer ähnlichen Spende: ``NEU`` oder deren Nummer; leer = offen
    betrag: Decimal | None = None
    adresse: Adresse | None = None
    neu: bool = False  # steht noch nicht im Adressbuch
    fehler: str = ""
    aehnliche: list[Spende] = field(default_factory=list)

    @property
    def leer(self) -> bool:
        return not (self.name or self.betrag_text)

    @property
    def zusatz(self) -> str:
        """Kleingedruckt unter dem Namen: die Anschrift der gewählten Adresse."""
        return spender.zusatz(self.adresse) if self.adresse and not self.neu else ""


def moeglich(umsatz: Umsatz) -> bool:
    """Nur ein Eingang, der noch keine Spende und noch nicht aufgeteilt ist."""
    return (umsatz.betrag > 0 and aufteilen.aufteilbar(umsatz) and bankspenden.moeglich(umsatz)
            and not umsatz.kategorieteile.exists())  # fmt: skip


def lesen(post) -> list[Zeile]:
    """Alle Zeilen der Maske, auch die leeren (damit die Seite gleich viele wieder zeigt)."""
    namen, pks = post.getlist("spender"), post.getlist("adresse")
    betraege, wahlen = post.getlist("betrag"), post.getlist("vorhanden")
    if not (len(namen) == len(pks) == len(betraege) == len(wahlen)):
        raise BankFehler("Die Eingaben sind unvollständig angekommen. Bitte noch einmal.")
    return [
        Zeile(name=" ".join(n.split()), pk=p.strip(), betrag_text=b.strip(), wahl=w.strip())
        for n, p, b, w in list(zip(namen, pks, betraege, wahlen, strict=True))[:ZEILEN_MAX]
    ]


def _adresse(z: Zeile) -> None:
    if z.pk.isdigit():
        gewaehlt = Adresse.objects.filter(pk=int(z.pk)).first()
        if gewaehlt is not None and spender.gleich(z.name, gewaehlt.name):
            z.adresse = gewaehlt
            return
    z.pk = ""
    adresse, fehler = spender.finden(z.name)
    if fehler:
        z.fehler = fehler
    elif adresse is not None:
        z.adresse, z.pk = adresse, str(adresse.pk)
    else:
        z.adresse, z.neu = spender.neue_adresse(z.name), True


def pruefen(umsatz: Umsatz, zeilen: list[Zeile]) -> list[str]:
    """Füllt die Zeilen (Betrag, Adresse, ähnliche Spenden) und nennt, was dem Speichern im Weg
    steht – an der Zeile (``fehler``) oder für die ganze Maske (Rückgabe)."""
    from apps.kunden import werte

    voll = [z for z in zeilen if not z.leer]
    gesehen: set[str] = set()
    for z in voll:
        if not z.name:
            z.fehler = "Bitte den Spender angeben."
            continue
        try:
            z.betrag = werte.betrag(z.betrag_text) if z.betrag_text else None
        except werte.UngueltigerWert:
            z.fehler = f"„{z.betrag_text}“ ist kein Betrag."
        _adresse(z)
        if z.fehler:
            continue
        if z.betrag is None or z.betrag <= 0:
            z.fehler = "Bitte den Betrag dieser Spende eintragen."
            continue
        schluessel = f"neu:{z.name.casefold()}" if z.neu else f"pk:{z.adresse.pk}"
        if schluessel in gesehen:
            z.fehler = "Dieser Spender steht schon in einer anderen Zeile."
            continue
        gesehen.add(schluessel)
        if not z.neu:
            z.aehnliche = bankspenden.aehnliche(umsatz, z.adresse, z.betrag)
        if not z.aehnliche:
            z.wahl = ""
        elif z.wahl != NEU and z.wahl not in {str(s.pk) for s in z.aehnliche}:
            z.wahl = ""
            z.fehler = ("Von diesem Spender gibt es schon eine Spende über diesen Betrag ohne "
                        "Kontoumsatz. Bitte wählen: zuordnen oder neu anlegen.")  # fmt: skip
    if any(z.fehler for z in voll):
        return ["Bitte die markierten Zeilen prüfen."]
    if len(voll) < 2:
        return ["Für mehrere Spender braucht es mindestens zwei Zeilen. Hat eine Person den "
                "ganzen Betrag gespendet, nehmen Sie „Als Spende übernehmen“."]  # fmt: skip
    summe = sum((z.betrag for z in voll), Decimal(0))
    if summe != umsatz.betrag:
        return [f"Die Beträge ergeben {aufteilen._euro(summe)}, der Umsatz hat aber "
                f"{aufteilen._euro(umsatz.betrag)}."]  # fmt: skip
    return []


def speichern(umsatz: Umsatz, zeilen: list[Zeile], wer: str, benutzer=None) -> list[Zeile]:
    """Teilt den Umsatz auf und legt zu jeder Zeile die Spende an (oder ordnet die gewählte
    vorhandene zu). Nur mit geprüften Zeilen (``pruefen()`` ohne Beanstandung)."""
    voll = [z for z in zeilen if not z.leer]
    with transaction.atomic():
        if not moeglich(Umsatz.objects.select_for_update().get(pk=umsatz.pk)):
            raise BankFehler("Dieser Umsatz ist inzwischen schon Spende oder aufgeteilt.")
        for z in voll:
            if z.neu:
                z.adresse.geaendert_am, z.adresse.geaendert_von = timezone.now(), wer[:150]
                z.adresse.save()
        aufteilen.aufteilen(umsatz, [(aufteilen.SPENDE, z.betrag) for z in voll], wer, benutzer)
        offen = list(umsatz.kategorieteile.filter(ist_spende=True, spende__isnull=True))
        for z in voll:
            teil = next(t for t in offen if t.betrag == z.betrag)
            offen.remove(teil)
            if z.wahl and z.wahl != NEU:
                bankspenden.teil_zuordnen(teil, Spende.objects.get(pk=int(z.wahl)), wer)
            else:
                bankspenden.teil_uebernehmen(teil, z.adresse, wer, email=False)
    return voll
