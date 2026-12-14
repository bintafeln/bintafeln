"""Touren an einzelnen Tagen streichen (ADR 0234).

Eine gestrichene Tour fährt an dem Tag nicht: Im Fahrerplan steht „Tour gestrichen“ statt der
Namen, niemand gilt als ausgefallen und niemand muss Ersatz suchen; die Mannschaft ist an dem Tag
frei für andere Touren. Gestrichen wird von Hand im Fahrerplan oder aus einer Schließzeit der
Ausgabestelle (Modul Touren, ``apps/touren/schliessung.py``).

Die Mannschaft bekommt eine Push-Nachricht, sobald der Tag höchstens ``VORLAUF_TAGE`` entfernt
ist, und am Vortag eine Erinnerung – gesammelt je Person, nur tagsüber. Wird eine Streichung nach
der Ankündigung wieder aufgehoben, erfahren sie auch das.
"""

import datetime as dt

from django.utils import timezone

from apps.fahrdienst.models import Streichung, Tour

VORLAUF_TAGE = 14
# Nachrichten nur tagsüber verschicken (der Befehl läuft alle fünf Minuten, auch nachts)
TAGSUEBER = (8, 20)


def streichen(tour: Tour, datum: dt.date, grund: str, von: str,
              schliesszeit=None, quelle: str = "") -> Streichung | None:  # fmt: skip
    """Die Tour fährt an ``datum`` nicht. Steht schon eine Streichung, bleibt sie (eine von Hand
    gestrichene Tour wird nicht von einer Schließzeit übernommen). Nichts, wenn die Tour an dem
    Tag ohnehin nicht fährt."""
    if not tour.faehrt_am(datum):
        return None
    s, neu = Streichung.objects.get_or_create(
        tour=tour, datum=datum,
        defaults={"grund": grund.strip()[:200], "eingetragen_von": von[:150],
                  "schliesszeit": schliesszeit, "quelle": quelle},
    )  # fmt: skip
    return s if neu else None


def aufheben(s: Streichung, basis: str = "") -> None:
    """Die Tour fährt doch. War die Streichung schon angekündigt, bekommt die Mannschaft
    Bescheid. (Von Hand im Fahrerplan über den Papierkorb, siehe ``views.streichung``.)"""
    if s.gemeldet_am:
        _senden(
            _konten(s),
            "Tour fährt doch",
            f"{s.tour} am {_tag(s.datum)} ist nicht mehr gestrichen – sie fährt wie geplant.",
            _link(s.datum),
            f"streichung-{s.tour_id}-{s.datum:%Y%m%d}",
        )


def am(tour: Tour, datum: dt.date) -> Streichung | None:
    return Streichung.objects.filter(tour=tour, datum=datum).first()


def _tag(datum: dt.date) -> str:
    from apps.ausgabe.ampel import WOCHENTAGE

    return f"{WOCHENTAGE[datum.weekday()]} {datum:%d.%m.}"


def _link(datum: dt.date) -> str:
    from django.urls import reverse

    return f"{reverse('fahrdienst:plan')}?monat={datum:%Y-%m}"


def _konten(s: Streichung) -> list:
    """Wer an dem Tag auf der Tour gesessen hätte (mit Konto): feste Besetzung oder Ersatz."""
    from apps.fahrdienst import plan

    konten = []
    for tour, plaetze in plan.tage([s.datum])[0][1]:
        if tour.pk != s.tour_id:
            continue
        for p in plaetze:
            konto = getattr(p.wer, "konto", None) if p.wer else None
            if konto is not None and konto.is_active and konto not in konten:
                konten.append(konto)
    return konten


def _senden(konten, titel: str, text: str, link: str, kennung: str) -> None:
    from apps.core import push

    if konten:
        push.an_benutzer(konten, titel, text, link, kennung)


def _text(s: Streichung) -> str:
    return f"{s.tour} am {_tag(s.datum)}" + (f": {s.grund}" if s.grund else "")


def benachrichtigen(jetzt: dt.datetime | None = None) -> int:
    """Fällige Nachrichten zu gestrichenen Touren verschicken (aus ``benachrichtigungen_senden``).
    Ergebnis: Zahl der Nachrichten (je Person eine je Art)."""
    jetzt = timezone.localtime(jetzt)
    if not TAGSUEBER[0] <= jetzt.hour < TAGSUEBER[1]:
        return 0
    heute = jetzt.date()
    morgen = heute + dt.timedelta(days=1)
    neu = list(Streichung.objects.filter(
        datum__gte=heute, datum__lte=heute + dt.timedelta(days=VORLAUF_TAGE),
        gemeldet_am__isnull=True,
    ).select_related("tour"))  # fmt: skip
    morgen_offen = list(Streichung.objects.filter(datum=morgen, erinnert_am__isnull=True,
                                                  gemeldet_am__isnull=False)
                        .select_related("tour"))  # fmt: skip
    anzahl = 0
    # Ankündigung: je Person alle neuen Streichungen in einer Nachricht
    je_konto: dict = {}
    for s in neu:
        for k in _konten(s):
            je_konto.setdefault(k, []).append(s)
    for konto, liste in je_konto.items():
        liste.sort(key=lambda s: s.datum)
        titel = "Tour gestrichen" if len(liste) == 1 else f"{len(liste)} Touren gestrichen"
        text = "Achtung, fällt aus: " + "; ".join(_text(s) for s in liste)
        _senden([konto], titel, text, _link(liste[0].datum), f"streichung-neu-{konto.pk}")
        anzahl += 1
    Streichung.objects.filter(pk__in=[s.pk for s in neu]).update(gemeldet_am=jetzt)
    # wer erst am Vortag gestrichen wird, bekommt nicht gleich zwei Nachrichten
    Streichung.objects.filter(pk__in=[s.pk for s in neu if s.datum <= morgen]).update(
        erinnert_am=jetzt
    )
    # Erinnerung am Vortag
    je_konto = {}
    for s in morgen_offen:
        for k in _konten(s):
            je_konto.setdefault(k, []).append(s)
    for konto, liste in je_konto.items():
        text = "Morgen fährt nicht: " + "; ".join(_text(s) for s in liste)
        _senden([konto], "Morgen: Tour gestrichen", text, _link(morgen),
                f"streichung-morgen-{konto.pk}")  # fmt: skip
        anzahl += 1
    Streichung.objects.filter(pk__in=[s.pk for s in morgen_offen]).update(erinnert_am=jetzt)
    return anzahl
