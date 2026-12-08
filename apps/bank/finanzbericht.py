"""Finanzbericht eines Jahres für die Jahreshauptversammlung (ADR 0263).

Zählt die Kontoumsätze eines Jahres zusammen – nur Summen je Kategorie, nie einzelne Buchungen,
Namen oder Personen. Unterkategorien zählen bei ihrer übergeordneten Kategorie mit und stehen auf
einer eigenen Folie einzeln. Umbuchungen zwischen eigenen Konten zählen nicht. Eingänge, die als
Spende übernommen wurden und keine Kategorie haben, stehen als „Spenden“.
"""

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from apps.bank import kategorien, konten
from apps.bank.models import Kategorie, Umsatz

NULL = Decimal("0.00")
SPENDEN = "Spenden"
OHNE_EIN = "Nicht zugeordnete Einnahmen"
OHNE_AUS = "Nicht zugeordnete Ausgaben"
SONSTIGES = "Sonstiges"
HOECHSTENS = 8  # so viele Balken je Folie, der Rest wird „Sonstiges“


@dataclass
class Posten:
    name: str
    betrag: Decimal  # immer positiv: Einnahme oder Ausgabe
    teile: list["Posten"] = field(default_factory=list)  # Unterkategorien
    anteil: int = 0  # Breite des Balkens in Prozent des größten Postens

    @property
    def mit_teilen(self) -> bool:
        return len(self.teile) > 1


@dataclass
class Kontostand:
    name: str
    anfang: Decimal | None
    ende: Decimal | None


@dataclass
class Jahr:
    einnahmen: list[Posten]
    ausgaben: list[Posten]

    @property
    def summe_ein(self) -> Decimal:
        return sum((p.betrag for p in self.einnahmen), NULL)

    @property
    def summe_aus(self) -> Decimal:
        return sum((p.betrag for p in self.ausgaben), NULL)

    @property
    def ergebnis(self) -> Decimal:
        return self.summe_ein - self.summe_aus


@dataclass
class Bericht:
    jahr: int
    bis: dt.date  # letzter gezählter Tag (31.12. oder heute im laufenden Jahr)
    werte: Jahr
    vorjahr: Jahr
    konten: list[Kontostand]

    @property
    def laufend(self) -> bool:
        return self.bis.year == self.jahr and self.bis < dt.date(self.jahr, 12, 31)

    @property
    def einnahmen(self) -> list[Posten]:
        return _kuerzen(self.werte.einnahmen)

    @property
    def ausgaben(self) -> list[Posten]:
        return _kuerzen(self.werte.ausgaben)

    @property
    def seiten(self) -> list[tuple[str, list[Posten], str]]:
        """Die Folien mit allen Einnahmen und allen Ausgaben: (Titel, Posten, Art)."""
        return [("Einnahmen", self.einnahmen, "ein"), ("Ausgaben", self.ausgaben, "aus")]

    @property
    def einzeln(self) -> list[tuple[str, Posten]]:
        """Posten mit Unterkategorien für je eine eigene Folie: („Einnahmen“/„Ausgaben“, Posten)."""
        ein = [("Einnahmen", p) for p in self.werte.einnahmen if p.mit_teilen]
        aus = [("Ausgaben", p) for p in self.werte.ausgaben if p.mit_teilen]
        for _, p in ein + aus:
            _breiten(p.teile)
        return ein + aus

    @property
    def ueberblick(self) -> list[Posten]:
        return _breiten([Posten("Einnahmen", self.werte.summe_ein),
                         Posten("Ausgaben", self.werte.summe_aus)])  # fmt: skip

    @property
    def vergleich(self) -> list[tuple[str, Decimal, Decimal]]:
        """(Bezeichnung, Vorjahr, Jahr) für Einnahmen, Ausgaben und Ergebnis."""
        v, w = self.vorjahr, self.werte
        return [("Einnahmen", v.summe_ein, w.summe_ein), ("Ausgaben", v.summe_aus, w.summe_aus),
                ("Ergebnis", v.ergebnis, w.ergebnis)]  # fmt: skip

    @property
    def vergleich_balken(self) -> list[tuple[str, list[Posten]]]:
        """Einnahmen und Ausgaben beider Jahre als Balken mit gemeinsamem Maßstab."""
        p = _breiten([Posten(str(self.jahr - 1), self.vorjahr.summe_ein),
                      Posten(str(self.jahr), self.werte.summe_ein),
                      Posten(str(self.jahr - 1), self.vorjahr.summe_aus),
                      Posten(str(self.jahr), self.werte.summe_aus)])  # fmt: skip
        return [("Einnahmen", p[:2]), ("Ausgaben", p[2:])]

    @property
    def summe_anfang(self) -> Decimal | None:
        werte = [k.anfang for k in self.konten if k.anfang is not None]
        return sum(werte, NULL) if werte else None

    @property
    def summe_ende(self) -> Decimal | None:
        werte = [k.ende for k in self.konten if k.ende is not None]
        return sum(werte, NULL) if werte else None

    @property
    def leer(self) -> bool:
        return not self.werte.einnahmen and not self.werte.ausgaben

    @property
    def mit_vorjahr(self) -> bool:
        return bool(self.vorjahr.einnahmen or self.vorjahr.ausgaben)


def _breiten(posten: list[Posten]) -> list[Posten]:
    groesster = max((p.betrag for p in posten), default=NULL)
    for p in posten:
        p.anteil = int(p.betrag * 100 / groesster) if groesster else 0
        p.anteil = max(p.anteil, 1) if p.betrag else 0
        if p.teile:
            _breiten(p.teile)
    return posten


def _kuerzen(posten: list[Posten]) -> list[Posten]:
    """Höchstens ``HOECHSTENS`` Balken: die kleinsten zusammen als „Sonstiges“."""
    if len(posten) <= HOECHSTENS:
        return _breiten(list(posten))
    oben, rest = posten[: HOECHSTENS - 1], posten[HOECHSTENS - 1 :]
    sonst = Posten(SONSTIGES, sum((p.betrag for p in rest), NULL),
                   [Posten(p.name, p.betrag) for p in rest])  # fmt: skip
    return _breiten([Posten(p.name, p.betrag, p.teile) for p in oben] + [sonst])


def _spenden_q() -> Q:
    return Q(kategorie__isnull=True, kategorieteile__isnull=True) & (
        Q(stand=Umsatz.Stand.SPENDE) | Q(spende__isnull=False) | Q(teile__isnull=False)
    )


def jahr_rechnen(von: dt.date, bis: dt.date) -> Jahr:
    umsaetze = Umsatz.objects.filter(datum__gte=von, datum__lte=bis, umbuchung=False)
    spenden = umsaetze.filter(_spenden_q()).distinct()
    spenden_summe = Umsatz.objects.filter(pk__in=spenden.values("pk")).aggregate(s=Sum("betrag"))[
        "s"
    ]
    gruppen: dict[str, dict[str, Decimal]] = {}  # Gruppe → {Name des Teils: Saldo}
    folge: dict[str, tuple] = {}
    ohne_ein = ohne_aus = NULL
    alle = {k.pk: k for k in Kategorie.objects.select_related("ober")}
    for z in kategorien.summen(umsaetze.exclude(pk__in=spenden.values("pk"))):
        k = alle.get(z["pk"])
        if k is None:
            ohne_ein += z["ein"]
            ohne_aus -= z["aus"]
            continue
        oben = k.ober or k
        teile = gruppen.setdefault(oben.name, {})
        teile[k.name] = teile.get(k.name, NULL) + z["summe"]
        folge[oben.name] = (oben.reihenfolge, oben.name)
    ein, aus = [], []
    for name, teile in gruppen.items():
        saldo = sum(teile.values(), NULL)
        if not saldo:
            continue
        richtung = 1 if saldo > 0 else -1
        unter = [Posten(n, b * richtung) for n, b in teile.items() if b * richtung > 0]
        posten = Posten(name, abs(saldo), sorted(unter, key=lambda p: -p.betrag))
        (ein if saldo > 0 else aus).append(posten)
    if spenden_summe and spenden_summe > 0:
        bisher = next((p for p in ein if p.name == SPENDEN), None)
        if bisher:
            bisher.betrag += spenden_summe
            bisher.teile.append(Posten("ohne Kategorie", spenden_summe))
        else:
            ein.append(Posten(SPENDEN, spenden_summe))
    if ohne_ein:
        ein.append(Posten(OHNE_EIN, ohne_ein))
    if ohne_aus:
        aus.append(Posten(OHNE_AUS, ohne_aus))
    ordnen = lambda p: (p.name in (OHNE_EIN, OHNE_AUS), -p.betrag)  # noqa: E731
    return Jahr(sorted(ein, key=ordnen), sorted(aus, key=ordnen))


def bericht(jahr: int, heute: dt.date | None = None) -> Bericht:
    heute = heute or timezone.localdate()
    bis = min(dt.date(jahr, 12, 31), heute)
    anfang = dt.date(jahr - 1, 12, 31)
    staende = [Kontostand(str(k), konten.stand_am(k, anfang), konten.stand_am(k, bis))
               for k in konten.geordnet()]  # fmt: skip
    return Bericht(
        jahr=jahr,
        bis=bis,
        werte=jahr_rechnen(dt.date(jahr, 1, 1), bis),
        vorjahr=jahr_rechnen(dt.date(jahr - 1, 1, 1), dt.date(jahr - 1, 12, 31)),
        konten=[s for s in staende if s.anfang is not None or s.ende is not None],
    )


def jahre(heute: dt.date | None = None) -> list[int]:
    """Jahre mit Kontoumsätzen, das jüngste zuerst; mindestens das laufende."""
    heute = heute or timezone.localdate()
    mit = {d.year for d in Umsatz.objects.dates("datum", "year")}
    return sorted(mit | {heute.year}, reverse=True)


def vorgabe_jahr(heute: dt.date | None = None) -> int:
    """Für die Versammlung zählt meist das abgeschlossene Vorjahr."""
    heute = heute or timezone.localdate()
    return heute.year - 1
