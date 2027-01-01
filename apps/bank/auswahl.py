"""Viele Spenden auf einmal auswählen (ADR 0197): alle offenen Eingänge mit „Spende“ im
Verwendungszweck, je Zeile mit einem vorgewählten Spender und einem Haken.

Vorbelegung: eindeutig (``spenden.pruefen_eindeutig``) → dieser Spender, angehakt; kein passender
Spender im Adressbuch → „neu anlegen“ (Name laut Bank, Anschrift aus dem Verwendungszweck),
angehakt; genau ein Vorschlag ohne Bedenken → dieser, angehakt; mehrere Vorschläge oder Bedenken
(Anschrift weicht ab, mehrere gleiche Spenden) → der erste Vorschlag, nicht angehakt. Gibt es die
Spende schon genau einmal, wird der Umsatz ihr zugeordnet statt eine zweite anzulegen."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank import lastschrift_eingang, sammel
from apps.bank import spenden as bs
from apps.bank.dienst import BankFehler
from apps.bank.models import Umsatz

NEU = "neu"
JE_SEITE = 100


@dataclass
class Zeile:
    umsatz: Umsatz
    vorschlaege: list = field(default_factory=list)
    vorwahl: str = NEU  # pk eines Vorschlags als Text oder NEU
    angehakt: bool = True
    hinweis: str = ""
    neu_name: str = ""
    neu_anschrift: str = ""  # Anschrift aus dem Verwendungszweck, die ein neuer Spender bekäme
    sicher: bool = False  # eindeutig: Spender steht fest, nichts zu entscheiden


def offene():
    """Offene Eingänge mit „Spende“ im Verwendungszweck, älteste zuerst."""
    ibans, _ = bs.eigene()
    return (Umsatz.objects.filter(stand=Umsatz.Stand.OFFEN, betrag__gt=0, zweck__icontains="spende")
            .exclude(iban__in=ibans).order_by("datum", "pk"))  # fmt: skip


# Sortierbare Spalten (?sort=…); „spender“ sortiert die Zeilen der Seite nach dem vorgewählten
# Spender, alle anderen die ganze Liste in der Datenbank
SORTIERUNG = {
    "datum": ("datum", "pk"),
    "betrag": ("betrag", "datum", "pk"),
    "name": (Lower("name"), "datum", "pk"),
    "zweck": (Lower("zweck"), "datum", "pk"),
}


def angehakte(pks) -> models.QuerySet:
    """In den Kontoumsätzen angehakte Umsätze, die noch als Spende übernommen werden können:
    offene Eingänge, keine Umbuchung von eigenen Konten – auch ohne „Spende“ im Zweck."""
    ibans, _ = bs.eigene()
    return (Umsatz.objects.filter(pk__in=pks, stand=Umsatz.Stand.OFFEN, betrag__gt=0,
                                  umbuchung=False)
            .exclude(iban__in=ibans).order_by("datum", "pk"))  # fmt: skip


def zeilen(seite: int = 1, sort: str = "", nur=None) -> tuple[list[Zeile], int, str]:
    """Die Zeilen einer Seite (ohne Sammellastschriften), die Zahl aller offenen Eingänge und die
    verwendete Sortierung. Mit ``nur`` (Umsatz-pks) nur diese, angehakt in den Kontoumsätzen
    (``angehakte()``) statt aller mit „Spende“ im Zweck."""
    from apps.core import listen

    nach_spender = sort.lstrip("-") == "spender"
    menge = offene() if nur is None else angehakte(nur)
    alle, sort_db = listen.sortieren(menge, "" if nach_spender else sort, SORTIERUNG, "datum")
    anzahl = alle.count()
    start = (max(seite, 1) - 1) * JE_SEITE
    ergebnis = []
    eigen, laeufe = bs.eigene(), lastschrift_eingang.offene_laeufe()
    for u in alle[start : start + JE_SEITE]:
        if (sammel.anzahl(u) is not None or bs.umbuchung(u, eigen)
                or lastschrift_eingang.passende(u, laeufe)):  # fmt: skip
            continue
        ergebnis.append(_zeile(u))
    if nach_spender:

        def spender(z):
            return z.vorschlaege[0].name.lower() if z.vorschlaege else "~" + z.neu_name.lower()

        ergebnis.sort(key=spender, reverse=sort.startswith("-"))
        return ergebnis, anzahl, sort
    return ergebnis, anzahl, sort_db


def _neu_name(u: Umsatz) -> str:
    teile = bs.namensteile(u.name)
    return teile.get("organisation") or " ".join(
        w for w in (teile.get("vorname"), teile.get("nachname")) if w
    )


def _zeile(u: Umsatz) -> Zeile:
    """Die Zeile eines Umsatzes; jeder Vorschlag mit seiner ganzen Anschrift aus dem Adressbuch
    (``anschrift``), damit sich entscheiden lässt, ob er gemeint ist."""
    z = _zeile_ohne_anschrift(u)
    for a in z.vorschlaege:
        bs.anzeigen(a)
    im_zweck = bs.anschrift_im_zweck(u.zweck) or {}
    ort = " ".join(t for t in (im_zweck.get("plz", ""), im_zweck.get("ort", "")) if t)
    z.neu_anschrift = ", ".join(t for t in (im_zweck.get("strasse", ""), ort) if t)
    return z


def _zeile_ohne_anschrift(u: Umsatz) -> Zeile:
    z = Zeile(umsatz=u, vorschlaege=bs.vorschlaege(u), neu_name=_neu_name(u))
    pruefung = bs.pruefen_eindeutig(u)
    if pruefung.adresse is not None:
        if pruefung.adresse.pk not in {a.pk for a in z.vorschlaege}:
            z.vorschlaege.insert(0, pruefung.adresse)
        z.vorwahl, z.angehakt, z.sicher = str(pruefung.adresse.pk), True, True
        if pruefung.vorhanden is not None:
            z.hinweis = (f"Die Spende vom {pruefung.vorhanden.datum:%d.%m.%Y} steht schon in der "
                         "Spendenliste – der Umsatz wird ihr zugeordnet.")  # fmt: skip
        return z
    if not z.vorschlaege:
        z.vorwahl, z.angehakt = NEU, True
        z.hinweis = "Kein passender Spender im Adressbuch – wird neu angelegt."
        return z
    erster = z.vorschlaege[0]
    z.vorwahl = str(erster.pk)
    bedenken = len(bs.aehnliche(u, erster)) > 1 or bs.anschrift_weicht_ab(
        erster, bs.anschrift_im_zweck(u.zweck)
    )
    z.angehakt = len(z.vorschlaege) == 1 and not bedenken
    if not z.angehakt:
        z.hinweis = pruefung.grund
    return z


def _neue_adresse(u: Umsatz, wer: str) -> Adresse:
    teile = bs.namensteile(u.name)
    anschrift = bs.anschrift_im_zweck(u.zweck) or {}
    a = Adresse(**teile, strasse=anschrift.get("strasse", "")[:200],
                plz=anschrift.get("plz", "")[:10], ort=anschrift.get("ort", "")[:100],
                geaendert_am=timezone.now(), geaendert_von=wer[:150])  # fmt: skip
    a.save()
    return a


def uebernehmen(wahl: dict[int, str], wer: str, darf_anlegen: bool) -> tuple[int, int]:
    """Übernimmt die gewählten Umsätze (pk → Adresse-pk oder NEU). Liefert (übernommen,
    ausgelassen). Ausgelassen wird, was inzwischen nicht mehr offen ist, ohne Recht neu anlegen
    müsste oder wofür es mehrere gleiche Spenden gibt."""
    fertig = ausgelassen = 0
    adressen = {str(a.pk): a for a in Adresse.objects.filter(
        pk__in=[int(w) for w in wahl.values() if w.isdigit()])}  # fmt: skip
    eigen = bs.eigene()
    for umsatz in Umsatz.objects.filter(pk__in=wahl, stand=Umsatz.Stand.OFFEN, betrag__gt=0):
        ziel = wahl[umsatz.pk]
        if bs.umbuchung(umsatz, eigen):
            ausgelassen += 1
            continue
        try:
            with transaction.atomic():
                if ziel == NEU:
                    if not darf_anlegen:
                        ausgelassen += 1
                        continue
                    adresse = _neue_adresse(umsatz, wer)
                elif ziel in adressen:
                    adresse = adressen[ziel]
                else:
                    ausgelassen += 1
                    continue
                gleiche = bs.aehnliche(umsatz, adresse)
                if len(gleiche) > 1:
                    raise BankFehler("mehrere gleiche Spenden")
                if gleiche:
                    bs.zuordnen(umsatz, gleiche[0], wer)
                else:
                    bs.uebernehmen(umsatz, adresse, wer)
        except BankFehler:
            ausgelassen += 1
            continue
        fertig += 1
    return fertig, ausgelassen
