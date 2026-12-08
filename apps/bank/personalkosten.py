"""Personalkosten (ADR 0201): Gehälter, Krankenkassen- und Sozialversicherungsbeiträge aus den
Kontoumsätzen den Mitarbeitenden zuordnen.

Nur Umsätze einer Kategorie mit „Wird Mitarbeitenden zugeordnet“ lassen sich zuordnen, nur Personen
mit Arbeitsvertrag (oder fest beschäftigt) stehen zur Wahl, und die Posten ergeben zusammen genau
den Betrag des Umsatzes. bintafeln schlägt vor, ordnet aber nie von selbst zu. Sehen und zuordnen
darf nur, wer Kontoumsätze und Personal sehen darf (``darf()``).
"""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from apps.bank.dienst import BankFehler
from apps.bank.models import Personalposten, Umsatz
from apps.bank.spenden import schreibweise
from apps.konten import rollen

RECHTE = ("bank.umsaetze", "personal.sehen")
NULL = Decimal("0.00")


def darf(benutzer) -> bool:
    return all(rollen.hat_recht(benutzer, r) for r in RECHTE)


def personen(*dazu):
    """Wer zur Wahl steht: Personen mit Arbeitsvertrag oder fest beschäftigt – und wer schon
    zugeordnet ist (``dazu``), auch wenn der Vertrag inzwischen fehlt."""
    return (get_user_model().objects
            .filter(Q(beschaeftigung="fest") | Q(vertraege__isnull=False) | Q(pk__in=dazu))
            .distinct().order_by("-is_active", "last_name", "first_name", "username"))  # fmt: skip


def zuordenbar(umsatz: Umsatz) -> bool:
    return bool(umsatz.kategorie_id and umsatz.kategorie.personen)


def zuordnen(umsatz: Umsatz, zeilen: list[tuple[int, Decimal]], wer: str) -> None:
    """Ersetzt die Zuordnung des Umsatzes. ``zeilen``: (Person, Betrag ohne Vorzeichen); leer hebt
    die Zuordnung auf. Gespeichert wird nur, wenn die Summe auf den Cent stimmt."""
    if not zuordenbar(umsatz):
        raise BankFehler("Diesen Umsatz bitte erst einer Kategorie für Personalkosten zuordnen.")
    erlaubt = set(personen(*umsatz.personalposten.values_list("person_id", flat=True))
                  .values_list("pk", flat=True))  # fmt: skip
    summen: dict[int, Decimal] = defaultdict(Decimal)
    for person, betrag in zeilen:
        if person not in erlaubt:
            raise BankFehler("Bitte nur Personen mit Arbeitsvertrag wählen.")
        if betrag is None or betrag <= 0:
            raise BankFehler("Jeder Betrag muss größer als 0 sein.")
        summen[person] += betrag
    gesamt = sum(summen.values(), NULL)
    if summen and gesamt != abs(umsatz.betrag):
        raise BankFehler(f"Die Beträge ergeben {_euro(gesamt)}, der Umsatz hat aber "
                         f"{_euro(abs(umsatz.betrag))}.")  # fmt: skip
    vorzeichen = -1 if umsatz.betrag < 0 else 1
    with transaction.atomic():
        for alt in umsatz.personalposten.all():  # ersetzt die alte Zuordnung (Auditlog)
            alt.delete()
        for p, b in summen.items():
            Personalposten.objects.create(umsatz=umsatz, person_id=p, betrag=b * vorzeichen,
                                          zugeordnet_von=wer)  # fmt: skip


def _euro(betrag: Decimal) -> str:
    return f"{betrag:.2f} €".replace(".", ",")


def _woerter(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", schreibweise(text)))


def vorschlag(umsatz: Umsatz) -> tuple[list[tuple[object, Decimal]], str]:
    """Vorschlag für einen noch nicht zugeordneten Umsatz und woher er kommt:
    1. derselbe Empfänger (Name laut Bank) mit demselben Betrag wurde schon zugeordnet → wie damals;
    2. derselbe Empfänger mit anderem Betrag → dieselben Personen (eine allein mit dem ganzen
       Betrag, mehrere ohne Beträge);
    3. der Name laut Bank ist der Name genau einer Person → diese Person mit dem ganzen Betrag."""
    if umsatz.name.strip():
        frueher = (Umsatz.objects.filter(name__iexact=umsatz.name.strip(), betrag=umsatz.betrag,
                                         personalposten__isnull=False)
                   .exclude(pk=umsatz.pk).order_by("-datum", "-pk").first())  # fmt: skip
        if frueher:
            zeilen = [(p.person, abs(p.betrag)) for p in frueher.personalposten.select_related(
                "person")]  # fmt: skip
            return zeilen, f"wie am {frueher.datum:%d.%m.%Y} (gleicher Empfänger, gleicher Betrag)"
        # derselbe Empfänger, anderer Betrag (z. B. Krankenkasse): dieselben Personen, die Beträge
        # trägt man selbst ein – eine einzelne Person bekommt gleich den ganzen Betrag
        frueher = (Umsatz.objects.filter(name__iexact=umsatz.name.strip(),
                                         personalposten__isnull=False)
                   .exclude(pk=umsatz.pk).order_by("-datum", "-pk").first())  # fmt: skip
        if frueher:
            personen_vorher = [p.person for p in frueher.personalposten.select_related("person")
                               .order_by("pk")]  # fmt: skip
            if len(personen_vorher) == 1:
                return ([(personen_vorher[0], abs(umsatz.betrag))],
                        f"Person wie am {frueher.datum:%d.%m.%Y} (gleicher Empfänger)")  # fmt: skip
            return ([(p, None) for p in personen_vorher],
                    f"Personen wie am {frueher.datum:%d.%m.%Y} (gleicher Empfänger) – die Beträge "
                    "bitte eintragen")  # fmt: skip
    woerter = _woerter(umsatz.name)
    treffer = [p for p in personen() if p.first_name and p.last_name
               and _woerter(f"{p.first_name} {p.last_name}") <= woerter]  # fmt: skip
    if len(treffer) == 1:
        return [(treffer[0], abs(umsatz.betrag))], "Name laut Bank"
    return [], ""


def uebersicht(jahr: int, person=None) -> dict:
    """Personalkosten eines Jahres je Person und Monat (Kosten positiv, Rückzahlungen mindern),
    dazu je Person die Summen je Kategorie. Für eine einzelne Person (``person``) auch die
    einzelnen Zahlungen (``posten``, nach Datum)."""
    posten = (Personalposten.objects.filter(umsatz__datum__year=jahr)
              .select_related("person", "umsatz__kategorie"))  # fmt: skip
    if person is not None:
        posten = posten.filter(person=person)
    zeilen: dict[int, dict] = {}
    monate_gesamt = [NULL] * 12
    for p in posten:
        neu = {"person": p.person, "monate": [NULL] * 12, "kategorien": defaultdict(Decimal),
               "summe": NULL}  # fmt: skip
        z = zeilen.setdefault(p.person_id, neu)
        kosten = -p.betrag
        monat = p.umsatz.datum.month - 1
        z["monate"][monat] += kosten
        z["kategorien"][p.umsatz.kategorie.name if p.umsatz.kategorie else "–"] += kosten
        z["summe"] += kosten
        monate_gesamt[monat] += kosten
    einzeln = []
    if person is not None:
        for p in sorted(posten, key=lambda p: (p.umsatz.datum, p.umsatz_id, p.pk)):
            einzeln.append({
                "datum": p.umsatz.datum, "umsatz": p.umsatz,
                "kategorie": p.umsatz.kategorie.name if p.umsatz.kategorie else "–",
                "kosten": -p.betrag,
                # nur ein Teil des Umsatzes (z. B. Krankenkasse für mehrere): Gesamtbetrag dazu
                "gesamt": -p.umsatz.betrag if p.betrag != p.umsatz.betrag else None,
            })  # fmt: skip
    liste = sorted(zeilen.values(), key=lambda z: (z["person"].last_name.lower(),
                                                   z["person"].first_name.lower()))  # fmt: skip
    for z in liste:
        z["kategorien"] = sorted(z["kategorien"].items())
    return {
        "zeilen": liste,
        "monate": monate_gesamt,
        "summe": sum(monate_gesamt, NULL),
        "posten": einzeln,
    }


def jahre() -> list[int]:
    tage = Umsatz.objects.filter(personalposten__isnull=False).dates("datum", "year")
    return sorted({d.year for d in tage}, reverse=True)
