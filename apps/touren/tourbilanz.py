"""Was eine Tour an einem Tag geschafft hat – für die Mannschaft gleich nach dem Beenden der Fahrt.

Nur Zahlen dieser einen Tour an diesem Tag (Kilometer, Fahrzeit, Stationen, Lieferscheine, Mengen
je Warengruppe, umgerechnet wie in der Statistik der Touren über ``statistik.Gewichte``); nie eine
Auswertung je Person."""

from collections import defaultdict
from decimal import Decimal

from apps.touren import anfahrten, statistik
from apps.touren.models import Fahrt, Lieferschein, Position

E = Position.Einheit


def _gruppen(positionen, gewichte) -> list[dict]:
    """Je Warengruppe: Mengen je Einheit und kg, die schwerste zuerst."""
    leer = lambda: {"kg": Decimal(0), "mengen": defaultdict(Decimal)}  # noqa: E731
    je = defaultdict(leer)
    for p in positionen:
        z = je[p.warengruppe]
        z["kg"] += gewichte.kg(p) or 0
        z["mengen"][p.einheit] += p.menge
    zeilen = []
    for name, z in je.items():
        reihe = (E.KISTEN, E.PALETTEN, E.KARTONS, E.KG)
        mengen = [f"{statistik._menge(z['mengen'][e])} {E(e).label}"
                  for e in reihe if z["mengen"].get(e)]  # fmt: skip
        zeilen.append({"name": name, "mengen": ", ".join(mengen), "kg": z["kg"]})
    return sorted(zeilen, key=lambda z: (-z["kg"], z["name"]))


def bilanz(fahrt: Fahrt) -> dict:
    """Alles für die Seite nach der Tour."""
    gewichte = statistik.Gewichte()
    scheine = Lieferschein.objects.filter(datum=fahrt.datum)
    scheine = (
        scheine.filter(tour=fahrt.tour)
        if fahrt.tour_id
        else scheine.filter(tour_name=fahrt.tour_name)
    )
    positionen = list(Position.objects.filter(lieferschein__in=scheine)
                      .select_related("lieferschein"))  # fmt: skip
    abholung = [p for p in positionen if p.lieferschein.art == Lieferschein.Art.ABHOLUNG]
    abgabe = [p for p in positionen if p.lieferschein.art == Lieferschein.Art.ABGABE]
    summe = {e: sum((p.menge for p in abholung if p.einheit == e), Decimal(0)) for e in E.values}
    ohne_gewicht = any(gewichte.kg(p) is None for p in abholung)
    fortschritt = anfahrten.fortschritt(fahrt.tour, fahrt.datum) if fahrt.tour_id else None
    dauer = fahrt.dauer
    minuten = round(dauer.total_seconds() / 60) if dauer is not None else None
    return {
        "fahrt": fahrt,
        "km": fahrt.km,
        "dauer": (f"{minuten // 60} Std. {minuten % 60:02d} Min." if minuten is not None else ""),
        "stationen": fortschritt,
        "scheine": scheine.filter(art=Lieferschein.Art.ABHOLUNG).count(),
        "abgaben": scheine.filter(art=Lieferschein.Art.ABGABE).count(),
        "kisten": statistik._menge(summe[E.KISTEN]),
        "paletten": statistik._menge(summe[E.PALETTEN]) if summe[E.PALETTEN] else "",
        "kartons": statistik._menge(summe[E.KARTONS]) if summe[E.KARTONS] else "",
        "kg": statistik._zahl(sum((gewichte.kg(p) or 0 for p in abholung), Decimal(0))),
        "ohne_gewicht": ohne_gewicht,
        "gruppen": [{**g, "kg": statistik._zahl(g["kg"])} for g in _gruppen(abholung, gewichte)],
        "abgegeben": [{**g, "kg": statistik._zahl(g["kg"])} for g in _gruppen(abgabe, gewichte)],
    }
