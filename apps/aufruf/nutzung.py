"""Nutzung von „Wartezeit aufs Handy“ und Kiosk (ADR 0274): nur Zahlen je Tag und Ausgabestelle.

Gezählt wird beim Geschehen selbst – nie, welcher Haushalt es war. Wer die Seite am selben Tag
mehrmals öffnet oder die Karte zweimal scannt, zählt einmal: Ob heute schon gezählt wurde, sagen
``HandyZugang.zuletzt_am`` bzw. die ``KioskMeldung`` des Tages, die es ohnehin gibt.
"""

import datetime as dt
from dataclasses import dataclass

from django.db.models import Count, F, Min, Sum
from django.utils import timezone

from apps.aufruf.models import HandyZugang, Nutzungstag
from apps.kunden.models import Abholung, Ausgabestelle, Haushalt
from apps.statistik import diagramme
from apps.statistik.auswertung import Serie

FELDER = ("handy_haushalte", "handy_neu_aushang", "handy_neu_ausweis", "push_an", "kiosk")
TAGE_VORGABE = 90


def zaehlen(stelle, feld: str, datum: dt.date | None = None) -> None:
    """Zählt eins dazu. Fehler hier dürfen nie die Seite des Kunden stören – deshalb schlicht."""
    assert feld in FELDER
    tag, _ = Nutzungstag.objects.get_or_create(
        ausgabestelle=stelle, datum=datum or timezone.localdate()
    )
    Nutzungstag.objects.filter(pk=tag.pk).update(**{feld: F(feld) + 1})


def _stelle(kundennummer: str):
    from apps.aufruf import handy

    h = Haushalt.objects.filter(kundennummer=kundennummer).first()
    return handy.stelle_von(h) if h else None


def heute_schon(kundennummer: str) -> bool:
    """Hat ein Handy dieses Haushalts die Seite heute schon geöffnet? Vor dem Vermerk fragen."""
    beginn = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return HandyZugang.objects.filter(kundennummer=kundennummer, zuletzt_am__gte=beginn).exists()


def geoeffnet(kundennummer: str) -> None:
    """Die Seite „Warten“ wurde für diesen Haushalt heute zum ersten Mal geöffnet."""
    zaehlen(_stelle(kundennummer), "handy_haushalte")


def eingerichtet(kundennummer: str, ueber_ausweis: bool) -> None:
    zaehlen(_stelle(kundennummer), "handy_neu_ausweis" if ueber_ausweis else "handy_neu_aushang")


def push_eingeschaltet(kundennummer: str) -> None:
    zaehlen(_stelle(kundennummer), "push_an")


# ── Auswertung ───────────────────────────────────────────────────────────────


@dataclass
class Zeile:
    name: str
    handy: int = 0
    neu_aushang: int = 0
    neu_ausweis: int = 0
    push: int = 0
    kiosk: int = 0
    # Abholende nur dort, wo Handy bzw. Kiosk im Zeitraum genutzt wird (siehe ``Abholende``)
    abholende_handy: int = 0
    abholende_kiosk: int = 0

    @property
    def anteil_kiosk(self) -> str:
        return anteil(self.kiosk, self.abholende_kiosk)

    @property
    def anteil_handy(self) -> str:
        return anteil(self.handy, self.abholende_handy)

    def werte(self) -> list:
        return [self.name, self.handy, self.abholende_handy, self.anteil_handy, self.neu_aushang,
                self.neu_ausweis, self.push, self.kiosk, self.abholende_kiosk,
                self.anteil_kiosk]  # fmt: skip


KOPF = ["", "Handy: Haushalte", "Abholende dort", "Anteil", "Neu über Aushang",
        "Neu über Ausweis", "Push eingeschaltet", "Kiosk: Haushalte", "Abholende dort",
        "Anteil"]  # fmt: skip


def anteil(teil: int, alle: int) -> str:
    return f"{round(100 * teil / alle)} %" if alle else "–"


def _tage(von: dt.date, bis: dt.date, stelle):
    tage = Nutzungstag.objects.filter(datum__range=(von, bis))
    return tage.filter(ausgabestelle=stelle) if stelle else tage


class Abholende:
    """Womit die Nutzung verglichen wird: die Haushalte mit Abholung – aber nur an Ausgabestellen,
    an denen Handy bzw. Kiosk im Zeitraum überhaupt genutzt wurde, und dort erst ab dem ersten
    gezählten Tag. Sonst drückten Ausgabestellen ohne Kiosk und die Zeit vor dem Zählen den Anteil.
    """

    def __init__(self, von: dt.date, bis: dt.date, stelle=None):
        a = Abholung.objects.filter(datum__range=(von, bis))
        if stelle:
            a = a.filter(ausgabestelle=stelle)
        self.je = {
            (z["datum"], z["ausgabestelle"]): z["n"]
            for z in a.values("datum", "ausgabestelle").annotate(n=Count("haushalt", distinct=True))
        }
        tage = _tage(von, bis, stelle)
        self.ab = {
            "handy": dict(tage.filter(handy_haushalte__gt=0).values("ausgabestelle")
                          .annotate(m=Min("datum")).values_list("ausgabestelle", "m")),
            "kiosk": dict(tage.filter(kiosk__gt=0).values("ausgabestelle")
                          .annotate(m=Min("datum")).values_list("ausgabestelle", "m")),
        }  # fmt: skip

    def zahl(self, art: str, datum=None, stelle_pk=None) -> int:
        """Abholende für ``art`` (handy/kiosk), auf Wunsch nur ein Tag oder eine Ausgabestelle."""
        ab = self.ab[art]
        return sum(
            n
            for (tag, pk), n in self.je.items()
            if pk in ab and tag >= ab[pk] and datum in (None, tag) and stelle_pk in (None, pk)
        )


def _summen(menge) -> dict:
    return menge.aggregate(**{f: Sum(f) for f in FELDER})


def _zeile(name: str, s: dict, ab: Abholende, **wo) -> Zeile:
    handy, aushang, ausweis, push, kiosk = (s[f] or 0 for f in FELDER)
    return Zeile(name, handy, aushang, ausweis, push, kiosk,
                 ab.zahl("handy", **wo), ab.zahl("kiosk", **wo))  # fmt: skip


def gesamt(von: dt.date, bis: dt.date, stelle=None) -> Zeile:
    return _zeile("Gesamt", _summen(_tage(von, bis, stelle)), Abholende(von, bis, stelle))


def je_tag(von: dt.date, bis: dt.date, stelle=None) -> list[Zeile]:
    """Je Tag mit Zahlen eine Zeile, der jüngste zuerst."""
    ab = Abholende(von, bis, stelle)
    je = (_tage(von, bis, stelle).values("datum").annotate(**{f: Sum(f) for f in FELDER})
          .order_by("-datum"))  # fmt: skip
    return [_zeile(f"{z['datum']:%d.%m.%Y}", z, ab, datum=z["datum"]) for z in je]


def je_stelle(von: dt.date, bis: dt.date) -> list[Zeile]:
    ab = Abholende(von, bis)
    namen = dict(Ausgabestelle.objects.values_list("pk", "name"))
    summen = {f: Sum(f) for f in FELDER}
    je = _tage(von, bis, None).values("ausgabestelle").annotate(**summen)
    zeilen = [_zeile(namen.get(z["ausgabestelle"], "ohne Ausgabestelle"), z, ab,
                     stelle_pk=z["ausgabestelle"]) for z in je]  # fmt: skip
    return sorted(zeilen, key=lambda z: z.name.lower())


def verlauf(tage: list[Zeile]) -> str:
    """Handy und Kiosk je Tag als Linien (älteste links)."""
    if len(tage) < 2:
        return ""
    alt = list(reversed(tage))
    serien = [Serie("Handy", [z.handy for z in alt], farbe=0),
              Serie("Kiosk", [z.kiosk for z in alt], farbe=1)]  # fmt: skip
    return diagramme.linien([z.name[:6] for z in alt], serien, "Nutzung je Tag")
