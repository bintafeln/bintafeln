"""Einen Kontoumsatz als Spende übernehmen (ADR 0188). Nichts entsteht von selbst: Ein Mensch
wählt den Spender und bestätigt. Dieselbe Spende kann schon da sein – von Hand erfasst oder aus
einem anderen Programm eingelesen –, deshalb wird vorher nach ähnlichen Spenden gesucht; statt
eine zweite anzulegen, lässt sich der Umsatz der vorhandenen zuordnen."""

import datetime as dt
import re

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank.dienst import BankFehler
from apps.bank.models import Umsatz
from apps.spenden.models import Spende

TAGE = 7  # so weit darf das Datum einer vorhandenen Spende vom Umsatz abweichen
ZAHLUNGSWEG = "Überweisung"
# Woran man eine Organisation erkennt; alles andere gilt als Person
ORGANISATION = re.compile(
    r"&|\b(gmbh|mbh|ag|kg|ohg|ug|gbr|e\.\s?v\.?|ev|e\.\s?k\.?|stiftung|verein|firma|gemeinde|"
    r"kirche|kirchengemeinde|pfarrei|schule|apotheke|praxis|bank|sparkasse|club|genossenschaft)\b",
    re.IGNORECASE,
)


def moeglich(umsatz: Umsatz) -> bool:
    """Nur ein Eingang, der noch nicht als Spende übernommen ist."""
    return umsatz.betrag > 0 and not (umsatz.stand == Umsatz.Stand.SPENDE and umsatz.spende_id)


def _pruefen(umsatz: Umsatz) -> None:
    if not moeglich(umsatz):
        raise BankFehler("Dieser Umsatz lässt sich nicht als Spende übernehmen.")


def nach_namen(text: str, grenze: int = 10) -> list[Adresse]:
    """Adressen, in deren Namen alle Wörter von ``text`` vorkommen (ab drei Buchstaben)."""
    woerter = [w for w in re.split(r"[\s,;.]+", text) if len(w) >= 3][:6]
    if not woerter:
        return []
    adressen = Adresse.objects.all()
    for wort in woerter:
        adressen = adressen.filter(Q(organisation__icontains=wort) | Q(vorname__icontains=wort)
                                   | Q(nachname__icontains=wort))  # fmt: skip
    return list(adressen[:grenze])


def vorschlaege(umsatz: Umsatz) -> list[Adresse]:
    """Wer es sein könnte: zuerst, wem frühere Umsätze von derselben IBAN zugeordnet wurden,
    dann Adressen mit passendem Namen."""
    gefunden: dict[int, Adresse] = {}
    if umsatz.iban:
        fruehere = (Umsatz.objects.filter(iban=umsatz.iban, spende__isnull=False)
                    .exclude(pk=umsatz.pk).select_related("spende__adresse")[:20])  # fmt: skip
        for u in fruehere:
            gefunden.setdefault(u.spende.adresse_id, u.spende.adresse)
    for adresse in nach_namen(umsatz.name):
        gefunden.setdefault(adresse.pk, adresse)
    return list(gefunden.values())


def aehnliche(umsatz: Umsatz, adresse: Adresse) -> list[Spende]:
    """Spenden dieses Spenders mit demselben Betrag um denselben Tag, die noch keinem Umsatz
    zugeordnet sind – vermutlich dieselbe Spende."""
    spanne = dt.timedelta(days=TAGE)
    return list(Spende.objects.filter(
        adresse=adresse, art=Spende.Art.GELD, betrag=umsatz.betrag,
        datum__range=(umsatz.datum - spanne, umsatz.datum + spanne), kontoumsaetze__isnull=True,
    ))  # fmt: skip


def namensteile(name: str) -> dict:
    """Vorbelegung für eine neue Adresse aus dem Namen im Umsatz. Banken schreiben Namen
    unterschiedlich, deshalb ist das nur ein Vorschlag zum Ändern."""
    name = " ".join((name or "").replace(",", " ").split())
    if name.isupper():
        name = name.title()
    if ORGANISATION.search(name):
        return {"art": Adresse.Art.ORGANISATION, "organisation": name[:200]}
    *vorn, nachname = name.split() or [""]
    return {"art": Adresse.Art.PERSON, "vorname": " ".join(vorn)[:100], "nachname": nachname[:100]}


def _abschliessen(umsatz: Umsatz, spende: Spende, wer: str) -> None:
    umsatz.stand, umsatz.spende = Umsatz.Stand.SPENDE, spende
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    umsatz.save(update_fields=["stand", "spende", "bearbeitet_von", "bearbeitet_am"])


@transaction.atomic
def uebernehmen(umsatz: Umsatz, adresse: Adresse, wer: str) -> Spende:
    """Legt aus dem Umsatz eine Geldspende an."""
    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    _pruefen(umsatz)
    spende = Spende.objects.create(
        art=Spende.Art.GELD, adresse=adresse, datum=umsatz.datum, betrag=umsatz.betrag,
        zahlungsweg=ZAHLUNGSWEG, zweck=" ".join(umsatz.zweck.split())[:200],
        eingetragen_von=wer[:150],
    )  # fmt: skip
    _abschliessen(umsatz, spende, wer)
    return spende


@transaction.atomic
def zuordnen(umsatz: Umsatz, spende: Spende, wer: str) -> None:
    """Ordnet den Umsatz einer vorhandenen Spende zu, statt eine zweite anzulegen."""
    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    _pruefen(umsatz)
    if spende.art != Spende.Art.GELD or spende.betrag != umsatz.betrag:
        raise BankFehler("Die Spende passt nicht zu diesem Umsatz (Betrag).")
    if spende.kontoumsaetze.exists():
        raise BankFehler("Dieser Spende ist schon ein Umsatz zugeordnet.")
    _abschliessen(umsatz, spende, wer)
