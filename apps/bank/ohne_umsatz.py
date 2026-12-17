"""Geldspenden ohne Kontoumsatz (ADR 0196, Nachtrag): je Spende der nächstliegende Kontoumsatz
und der Grund, warum er nicht von selbst zugeordnet wurde.

Nur zum Ansehen und Zuordnen nach Bestätigung – nie von selbst. Zugeordnet wird über
``spenden.zuordnen()``, also nur bei gleichem Betrag; weicht er ab, nennt die Zeile den Umsatz und
die Spende wird von Hand berichtigt. Spenden ohne Geldfluss (Verzicht) gehören nicht hierher.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.models import Umsatz
from apps.spenden.models import Spende

TAGE = bankspenden.TAGE
WEIT = 45  # so weit wird nach demselben Betrag unter demselben Namen noch gesucht
DOPPELT_GEBUEHR = ("Steht doppelt: Der Kontoumsatz hängt an einer zweiten Spende über den Betrag "
                   "mit PayPal-Gebühr – siehe „Doppelte Spenden“.")  # fmt: skip


@dataclass
class Zeile:
    spende: Spende
    umsatz: Umsatz | None = None
    grund: str = ""
    zuordnen: bool = False  # der Umsatz lässt sich dieser Spende zuordnen
    sicher: bool = False  # Betrag, Name und Tag stimmen: Haken vorbelegt

    @property
    def wahl(self) -> str:
        return f"{self.spende.pk}-{self.umsatz.pk}" if self.umsatz and self.zuordnen else ""

    @property
    def abstand(self) -> int | None:
        return abs((self.umsatz.datum - self.spende.datum).days) if self.umsatz else None


def offene(jahr: int):
    """Die Geldspenden des Jahres, die an keinem Kontoumsatz hängen (ohne Verzichtsspenden)."""
    return (Spende.objects.filter(
        datum__year=jahr, art=Spende.Art.GELD, kontoumsaetze__isnull=True,
        sammelteile__isnull=True, umsatzteile__isnull=True,
    ).exclude(Spende.ohne_geld_q()).select_related("adresse").order_by("datum", "pk"))  # fmt: skip


def anzahl(jahr: int) -> int:
    return offene(jahr).count()


def _woerter(adresse) -> list[set[str]]:
    """Je Namen der Adresse die Wörter, die im Namen des Umsatzes stehen müssen (Nachname, bei
    Organisationen ihr Name ohne Rechtsform; die zweite Person zählt für sich)."""
    namen = [adresse.nachname, getattr(adresse, "nachname2", "")]
    if not any(namen):
        namen = [bankspenden._ohne_rechtsform(adresse.organisation)]
    return [w for w in (set(bankspenden._namen_woerter(n)) for n in namen if n) if w]


def _passt_name(umsatz: Umsatz, woerter: list[set[str]]) -> bool:
    im_umsatz = set(bankspenden._namen_woerter(umsatz.name))
    return any(w <= im_umsatz for w in woerter)


def _frei(u: Umsatz) -> bool:
    """Noch keiner Spende zugeordnet und keine Umbuchung, Gegenbuchung oder Aufteilung."""
    return (u.spende_id is None and not u.umbuchung and not u.hat_teile
            and u.stand != Umsatz.Stand.SPENDE)  # fmt: skip


def _gebuehr(u: Umsatz) -> Decimal:
    return -sum((g.betrag for g in u.gebuehren.all()), Decimal("0"))


def _nah(kandidaten, spende: Spende, tage: int):
    """Die Kandidaten höchstens ``tage`` vom Datum der Spende entfernt, der nächste zuerst."""
    nah = [u for u in kandidaten if abs((u.datum - spende.datum).days) <= tage]
    return sorted(nah, key=lambda u: (abs((u.datum - spende.datum).days), u.pk))


def _zeile(s: Spende, je_betrag, je_tag) -> Zeile:
    woerter = _woerter(s.adresse)
    gleich = je_betrag.get(s.betrag, [])
    freie = [u for u in gleich if _frei(u)]
    mit_namen = [u for u in freie if _passt_name(u, woerter)]
    for u in _nah(mit_namen, s, TAGE):
        grund = ("Der Kontoumsatz steht auf „keine Spende“." if u.stand == Umsatz.Stand.UEBERGANGEN
                 else "Betrag, Name und Tag passen – der Kontoumsatz ist noch offen.")  # fmt: skip
        return Zeile(s, u, grund, zuordnen=True, sicher=True)
    for u in _nah(mit_namen, s, WEIT):
        tage = abs((u.datum - s.datum).days)
        return Zeile(s, u, f"Das Datum weicht um {tage} Tage ab.", zuordnen=True)
    # derselbe Name am selben Tag, aber ein anderer Betrag
    um_den_tag = [u for tag in range(-TAGE, TAGE + 1)
                  for u in je_tag.get(s.datum + dt.timedelta(days=tag), [])]  # fmt: skip
    for u in _nah([u for u in um_den_tag if u.betrag != s.betrag and _passt_name(u, woerter)],
                  s, TAGE):  # fmt: skip
        if u.spende_id and u.spende.adresse_id == s.adresse_id and u.spende.betrag == u.betrag:
            gebuehr = _gebuehr(u)
            if gebuehr > 0 and u.betrag - gebuehr == s.betrag:
                return Zeile(s, u, DOPPELT_GEBUEHR)
            continue  # eine andere Spende desselben Spenders
        if not _frei(u):
            continue
        gebuehr = _gebuehr(u)
        zusatz = (" Der Unterschied ist die PayPal-Gebühr."
                  if gebuehr > 0 and u.betrag - gebuehr == s.betrag else "")  # fmt: skip
        return Zeile(s, u, f"Der Betrag weicht ab.{zusatz}")
    # derselbe Betrag am selben Tag, aber schon an der Spende eines anderen Adresseintrags
    for u in _nah([u for u in gleich if u.spende_id and u.spende.adresse_id != s.adresse_id
                   and _passt_name(u, woerter)], s, TAGE):  # fmt: skip
        return Zeile(s, u, f"Der Kontoumsatz hängt schon an einer Spende von "
                           f"{u.spende.adresse.name} – vermutlich derselbe Spender mit zwei "
                           "Einträgen im Adressbuch.")  # fmt: skip
    for u in _nah([u for u in gleich if u.spende_id and u.spende.adresse_id == s.adresse_id],
                  s, TAGE):  # fmt: skip
        return Zeile(s, u, "Steht doppelt: Der Kontoumsatz hängt an einer zweiten Spende über "
                           "denselben Betrag – siehe „Doppelte Spenden“.")  # fmt: skip
    # derselbe Betrag am selben Tag unter einem anderen Namen – nur wenn es genau einer ist
    andere = _nah(freie, s, TAGE)
    if len(andere) == 1:
        return Zeile(s, andere[0], "Gleicher Betrag um denselben Tag, aber ein anderer Name.",
                     zuordnen=True)  # fmt: skip
    if s.zahlungsweg == "Bar":
        return Zeile(s, grund="Bar gezahlt – dazu gibt es nur in einer Barkasse eine Buchung.")
    return Zeile(s, grund="Kein passender Kontoumsatz: Das Konto oder der Zeitraum ist nicht "
                          "abgerufen, oder das Geld kam auf anderem Weg.")  # fmt: skip


def zeilen(jahr: int) -> list[Zeile]:
    """Je Geldspende ohne Kontoumsatz eine Zeile mit Vorschlag und Grund."""
    liste = list(offene(jahr))
    if not liste:
        return []
    von = dt.date(jahr, 1, 1) - dt.timedelta(days=WEIT)
    bis = dt.date(jahr, 12, 31) + dt.timedelta(days=WEIT)
    je_betrag, je_tag = defaultdict(list), defaultdict(list)
    eingaenge = (Umsatz.objects.filter(datum__range=(von, bis), betrag__gt=0)
                 .select_related("spende__adresse", "konto")
                 .prefetch_related("gebuehren", "teile", "kategorieteile"))  # fmt: skip
    for u in eingaenge:
        u.hat_teile = bool(u.teile.all()) or any(t.ist_spende for t in u.kategorieteile.all())
        je_betrag[u.betrag].append(u)
        je_tag[u.datum].append(u)
    ergebnis, vergeben = [], set()
    for s in liste:
        z = _zeile(s, je_betrag, je_tag)
        if z.zuordnen and z.umsatz.pk in vergeben:  # derselbe Umsatz nicht für zwei Spenden
            z.zuordnen = z.sicher = False
            z.grund = "Der passende Kontoumsatz ist oben schon einer anderen Spende vorgeschlagen."
        elif z.zuordnen:
            vergeben.add(z.umsatz.pk)
        ergebnis.append(z)
    return ergebnis


def zuordnen(gewaehlt: list[Zeile], wer: str) -> int:
    """Ordnet je Zeile den vorgeschlagenen Kontoumsatz der Spende zu; liefert die Anzahl. Was
    inzwischen anders zugeordnet ist, bleibt aus."""
    anzahl = 0
    for z in gewaehlt:
        if not z.wahl:
            continue
        try:
            bankspenden.zuordnen(z.umsatz, z.spende, wer)
        except BankFehler:
            continue
        anzahl += 1
    return anzahl
