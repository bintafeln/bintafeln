"""Spendenentwicklung als Grafik (Vorschläge): Geldspenden je Monat und Jahr, Verlauf der
Jahressumme, Anzahl, Spenden nach Höhe, Einmal- und Mehrfachspender. Gezeichnet mit den
Diagrammen der Statistik (ADR 0036, SVG ohne JavaScript); jeder Abschnitt auch als Tabelle und
CSV. Gezählt werden Geldspenden (mit Mitgliedsbeiträgen, wenn sie als Spende erfasst sind)."""

from collections import Counter
from decimal import Decimal

from django.db.models import Count, Sum

from apps.spenden.models import Spende
from apps.statistik import diagramme
from apps.statistik.auswertung import Serie

MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
# Spendenhöhe in Stufen (bis einschließlich)
STUFEN = [(Decimal("10"), "bis 10 €"), (Decimal("25"), "10,01 – 25 €"),
          (Decimal("50"), "25,01 – 50 €"), (Decimal("100"), "50,01 – 100 €"),
          (Decimal("500"), "100,01 – 500 €"), (None, "über 500 €")]  # fmt: skip


def _euro(wert) -> str:
    return diagramme._zahl(float(wert or 0), 2) + " €"


def _geld(jahr=None):
    qs = Spende.objects.filter(art=Spende.Art.GELD, betrag__gt=0)
    return qs.filter(datum__year=jahr) if jahr else qs


def je_monat(jahr: int) -> list[float]:
    werte = [0.0] * 12
    for monat, summe in _geld(jahr).values_list("datum__month").annotate(s=Sum("betrag")):
        werte[monat - 1] = float(summe or 0)
    return werte


def anzahl_je_monat(jahr: int) -> list[int]:
    werte = [0] * 12
    for monat, n in _geld(jahr).values_list("datum__month").annotate(n=Count("pk")):
        werte[monat - 1] = n
    return werte


def laufend(werte: list[float], bis_monat: int = 12) -> list[float]:
    """Laufende Summe bis zum Monat; danach nichts mehr (für das laufende Jahr)."""
    summe, ergebnis = 0.0, []
    for w in werte[:bis_monat]:
        summe += w
        ergebnis.append(summe)
    return ergebnis


def _monat_bis(jahr: int, heute) -> int:
    return heute.month if jahr == heute.year else 12


def abschnitt_monate(jahr: int, heute) -> dict:
    jetzt, vorher = je_monat(jahr), je_monat(jahr - 1)
    bis = _monat_bis(jahr, heute)
    # linien() braucht gleich lange Reihen: im laufenden Jahr beide nur bis zum aktuellen Monat
    serien = [Serie(str(jahr - 1), vorher[:bis], sum(vorher[:bis]), farbe=1),
              Serie(str(jahr), jetzt[:bis], sum(jetzt[:bis]), farbe=0)]  # fmt: skip
    return {
        "id": "monate", "titel": f"Geldspenden je Monat {jahr} im Vergleich zu {jahr - 1}",
        "text": "Summe der Geldspenden in jedem Monat. Die hellere Linie ist das Vorjahr.",
        "svg": diagramme.linien(MONATE[:bis], serien, "Geldspenden je Monat", " €")
        if any(jetzt) or any(vorher) else "",
        "kopf": ["Monat", str(jahr), str(jahr - 1)],
        "zeilen": [[MONATE[i], _euro(jetzt[i]), _euro(vorher[i])] for i in range(12)],
    }  # fmt: skip


def abschnitt_verlauf(jahr: int, heute) -> dict:
    """„Kontoentwicklung“: wie die Spenden im Lauf des Jahres zusammenkommen."""
    bis = _monat_bis(jahr, heute)
    jetzt, vorher = laufend(je_monat(jahr), bis), laufend(je_monat(jahr - 1), bis)
    gesamt_vorher = sum(je_monat(jahr - 1))
    serien = [Serie(str(jahr - 1), vorher, vorher[-1] if vorher else 0, farbe=1),
              Serie(str(jahr), jetzt, jetzt[-1] if jetzt else 0, farbe=0)]  # fmt: skip
    text = (
        "Die Spenden des Jahres zusammengezählt, Monat für Monat – so sieht man, ob das Jahr "
        "besser oder schlechter läuft als das Vorjahr zur selben Zeit."
    )
    if jetzt and bis < 12 and gesamt_vorher:
        text += (f" Bis Ende {MONATE[bis - 1]}: {_euro(jetzt[-1])}; im Vorjahr bis dahin "
                 f"{_euro(vorher[-1])}, im ganzen Vorjahr {_euro(gesamt_vorher)}.")  # fmt: skip
    return {
        "id": "verlauf", "titel": f"Spendensumme im Jahresverlauf {jahr}",
        "text": text,
        "svg": diagramme.linien(MONATE[:bis], serien, "Spendensumme im Jahresverlauf", " €")
        if any(jetzt) or any(vorher) else "",
        "kopf": ["bis Ende", str(jahr), str(jahr - 1)],
        "zeilen": [[MONATE[i], _euro(jetzt[i]), _euro(vorher[i])] for i in range(bis)],
    }  # fmt: skip


# Jahresvergleich: das gewählte Jahr und die Jahre davor, für die Geldspenden erfasst sind –
# zusammen höchstens so viele. Kommt ein Jahr dazu, erscheint es von selbst.
HOECHSTENS_JAHRE = 5


def vergleichsjahre(jahr: int) -> list[int]:
    """Die Jahre für den Vergleich, das gewählte zuletzt. Das erste erfasste Jahr zählt nur mit,
    wenn es schon im Januar oder Februar Spenden hat – sonst wäre es ein angebrochenes Jahr."""
    vorhanden = sorted(
        set(_geld().filter(datum__year__lt=jahr).values_list("datum__year", flat=True))
    )
    if vorhanden and not _geld(vorhanden[0]).filter(datum__month__lte=2).exists():
        vorhanden = vorhanden[1:]
    return [*vorhanden[-(HOECHSTENS_JAHRE - 1) :], jahr]


def _vergleich(jahre: list[int]) -> str:
    """Zusatz für die Überschrift: „im Vergleich zu 2025“ bzw. „… seit 2023“."""
    if len(jahre) < 2:
        return ""
    return f" im Vergleich {'zu' if len(jahre) == 2 else 'seit'} {jahre[0]}"


def _farbe(jahr: int, j: int) -> int:
    """Feste Farbe je Abstand zum gewählten Jahr (wie in den Linien oben: 0 = dieses Jahr,
    1 = Vorjahr)."""
    return jahr - j


def _zeitraum(jahr: int, heute) -> str:
    """Satz zum Vergleichszeitraum: im laufenden Jahr zählen alle Jahre nur bis zum selben Monat."""
    bis = _monat_bis(jahr, heute)
    if bis == 12:
        return ""
    return f" Verglichen wird in jedem Jahr derselbe Zeitraum: Januar bis {MONATE[bis - 1]}."


def abschnitt_anzahl(jahr: int, heute=None) -> dict:
    bis = _monat_bis(jahr, heute) if heute else 12
    jahre = vergleichsjahre(jahr)
    werte = {j: anzahl_je_monat(j) for j in jahre}
    serien = [Serie(str(j), werte[j][:bis], sum(werte[j][:bis]), farbe=_farbe(jahr, j))
              for j in jahre]  # fmt: skip
    absteigend = jahre[::-1]
    mehrere = len(jahre) > 1
    return {
        "id": "anzahl",
        "titel": f"Anzahl der Geldspenden je Monat {jahr}" + _vergleich(jahre),
        "text": "Wie viele einzelne Spenden in jedem Monat eingegangen sind – unabhängig von "
        "ihrer Höhe." + (" Je Jahr eine Linie." if mehrere else ""),
        "svg": diagramme.linien(MONATE[:bis], serien, "Anzahl der Geldspenden je Monat")
        if any(any(w) for w in werte.values()) else "",
        "kopf": ["Monat", *(str(j) for j in absteigend)] if mehrere else ["Monat", "Spenden"],
        "zeilen": [[MONATE[i], *(werte[j][i] for j in absteigend)] for i in range(bis)],
    }  # fmt: skip


def abschnitt_jahre() -> dict:
    zeilen = list(_geld().values_list("datum__year").annotate(s=Sum("betrag"), n=Count("pk"),
                  spender=Count("adresse", distinct=True)).order_by("datum__year"))  # fmt: skip
    daten = [(str(j), float(s or 0)) for j, s, _, _ in zeilen]
    return {
        "id": "jahre", "titel": "Geldspenden je Jahr",
        "text": "Die Summe der Geldspenden in jedem Jahr, das in bintafeln erfasst ist.",
        "svg": diagramme.saeulen(daten, "Geldspenden je Jahr", " €", farbe=0) if daten else "",
        "kopf": ["Jahr", "Summe", "Spenden", "Spender"],
        "zeilen": [[j, _euro(s), n, sp] for j, s, n, sp in zeilen],
    }  # fmt: skip


def stufe(betrag) -> str:
    return next(name for grenze, name in STUFEN if grenze is None or betrag <= grenze)


def _hoehe(jahr: int, bis: int) -> tuple[Counter, Counter]:
    zaehler, summen = Counter(), Counter()
    for betrag in _geld(jahr).filter(datum__month__lte=bis).values_list("betrag", flat=True):
        zaehler[stufe(betrag)] += 1
        summen[stufe(betrag)] += betrag
    return zaehler, summen


def abschnitt_hoehe(jahr: int, heute=None) -> dict:
    bis = _monat_bis(jahr, heute) if heute else 12
    jahre = vergleichsjahre(jahr)
    je_jahr = {j: _hoehe(j, bis) for j in jahre}
    namen = [name for _, name in STUFEN]
    serien = [Serie(str(j), [je_jahr[j][0][n] for n in namen], farbe=_farbe(jahr, j))
              for j in jahre[::-1]]  # fmt: skip
    absteigend = jahre[::-1]
    mehrere = len(jahre) > 1
    kopf = ["Höhe"]
    for j in absteigend:
        kopf += [f"Spenden {j}", f"Summe {j}"] if mehrere else ["Spenden", "Summe"]
    return {
        "id": "hoehe",
        "titel": f"Spenden nach Höhe {jahr}" + _vergleich(jahre),
        "text": "Wie viele Spenden in welche Größenordnung fallen. Viele kleine Spenden tragen "
        "oft genauso viel bei wie wenige große – die Tabelle zeigt auch die Summen."
        + (_zeitraum(jahr, heute) if mehrere and heute else ""),
        "svg": diagramme.balken_gruppen(namen, serien, "Spenden nach Höhe")
        if any(sum(z.values()) for z, _ in je_jahr.values()) else "",
        "kopf": kopf,
        "zeilen": [
            [n, *(w for j in absteigend for w in (je_jahr[j][0][n], _euro(je_jahr[j][1][n])))]
            for n in namen
        ],
    }  # fmt: skip


SPENDER_ZEILEN = ["einmal gespendet", "mehrfach gespendet", "neu (im Vorjahr nicht dabei)",
                  "wieder dabei (auch im Vorjahr)"]  # fmt: skip


def _spender(jahr: int, bis: int) -> tuple[int, list]:
    """Anzahl der Spender und die vier Werte: einmal, mehrfach, neu, wieder dabei. „Neu“ und
    „wieder dabei“ nur, wenn es das Vorjahr in bintafeln gibt (sonst ``None``)."""
    je_spender = dict(_geld(jahr).filter(datum__month__lte=bis).values_list("adresse")
                      .annotate(n=Count("pk")))  # fmt: skip
    einmal = sum(1 for n in je_spender.values() if n == 1)
    vorjahr = _geld(jahr - 1)
    if not vorjahr.exists():
        return len(je_spender), [einmal, len(je_spender) - einmal, None, None]
    vorher = set(vorjahr.values_list("adresse", flat=True))
    neu = sum(1 for a in je_spender if a not in vorher)
    return len(je_spender), [einmal, len(je_spender) - einmal, neu, len(je_spender) - neu]


def abschnitt_spender(jahr: int, heute=None) -> dict:
    """Einmal- und Mehrfachspender, dazu neue Spender (im Vorjahr nicht dabei)."""
    bis = _monat_bis(jahr, heute) if heute else 12
    jahre = vergleichsjahre(jahr)
    je_jahr = {j: _spender(j, bis) for j in jahre}
    absteigend = jahre[::-1]
    mehrere = len(jahre) > 1
    serien = [Serie(str(j), [w or 0 for w in je_jahr[j][1]], farbe=_farbe(jahr, j))
              for j in absteigend]  # fmt: skip
    anzahl = je_jahr[jahr][0]
    return {
        "id": "spender",
        "titel": f"Spender {jahr}" + _vergleich(jahre),
        "text": f"{anzahl} Spender im Jahr. Wer mehrfach spendet, bekommt eine "
        "Sammelbestätigung." + (_zeitraum(jahr, heute) if mehrere and heute else ""),
        "svg": diagramme.balken_gruppen(SPENDER_ZEILEN, serien, "Spender")
        if any(n for n, _ in je_jahr.values()) else "",
        "kopf": ["Spender", *(str(j) for j in absteigend)] if mehrere else ["Spender", "Anzahl"],
        "zeilen": [
            [name, *("–" if je_jahr[j][1][i] is None else je_jahr[j][1][i] for j in absteigend)]
            for i, name in enumerate(SPENDER_ZEILEN)
        ],
    }  # fmt: skip


def abschnitte(jahr: int, heute) -> list[dict]:
    return [abschnitt_verlauf(jahr, heute), abschnitt_monate(jahr, heute),
            abschnitt_anzahl(jahr, heute), abschnitt_hoehe(jahr, heute),
            abschnitt_spender(jahr, heute),
            abschnitt_jahre()]  # fmt: skip


def kennzahlen(jahr: int, heute) -> dict:
    bis = _monat_bis(jahr, heute)
    jetzt = _geld(jahr).aggregate(s=Sum("betrag"), n=Count("pk"),
                                  sp=Count("adresse", distinct=True))  # fmt: skip
    vorher_bis = sum(je_monat(jahr - 1)[:bis])
    summe = float(jetzt["s"] or 0)
    return {
        "summe": _euro(summe), "anzahl": jetzt["n"], "spender": jetzt["sp"],
        "schnitt": _euro(summe / jetzt["n"]) if jetzt["n"] else "–",
        "vergleich": round((summe - vorher_bis) / vorher_bis * 100) if vorher_bis else None,
        "bis_monat": MONATE[bis - 1],
    }  # fmt: skip
