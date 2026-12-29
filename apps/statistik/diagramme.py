"""Diagramme als SVG, auf dem Server gezeichnet (ADR 0036): kein JavaScript, kein CDN.

Gestaltung: eine Achse, dezente Hilfslinien, schmale Säulen mit gerundetem Ende an der Spitze,
2px Abstand, 2px Linien, Punkte ≥ 8px; Werte beim Überfahren als Tooltip (<title>) und immer
zusätzlich als Tabelle unter dem Diagramm. Farben sind CSS-Klassen ``reihe-0`` … ``reihe-7``
(feste, auf Farbsehschwäche geprüfte Reihenfolge in bintafeln.css).
"""

import math
import re
from html import escape

from django.utils.safestring import mark_safe

BREITE, HOEHE = 640, 260
LINKS, RECHTS, OBEN, UNTEN = 48, 12, 16, 34


def _zahl(wert: float, nachkomma: int = 0) -> str:
    text = f"{wert:,.{nachkomma}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def _skala(maximum: float) -> tuple[float, list[float]]:
    """Runde Obergrenze (1/2/2,5/5 × 10^n) und 4 Hilfslinien."""
    if maximum <= 0:
        return 4, [0, 1, 2, 3, 4]
    roh = maximum / 4
    zehner = 10 ** math.floor(math.log10(roh))
    schritt = next(f * zehner for f in (1, 2, 2.5, 5, 10) if f * zehner >= roh)
    if maximum < 4 and schritt < 1:
        schritt = 1
    return schritt * 4, [schritt * i for i in range(5)]


# Breite einer Ziffer der Achsenbeschriftung (13px) in Einheiten des Diagramms, etwas großzügig
ZIFFER = 7.6
_SKALA = re.compile(r'<text class="skala" x="([\d.]+)"[^>]*text-anchor="end">([^<]*)</text>')


def _links_frei(inhalt: list[str]) -> float:
    """Wie weit das Bild nach links reichen muss, damit lange Zahlen der Achse („200.000“) ganz
    zu sehen sind; 0, wenn der feste Rand genügt."""
    noetig = 0.0
    for x, text in _SKALA.findall("".join(inhalt)):
        noetig = max(noetig, len(text) * ZIFFER - float(x) + 2)
    return math.ceil(noetig) if noetig > 0 else 0


def _rahmen(titel: str, inhalt: list[str], hoehe: int = HOEHE) -> str:
    # Alle Texte aus Daten (Namen, Beschriftungen) laufen vorher durch escape().
    frei = _links_frei(inhalt)
    return mark_safe(  # noqa: S308
        f'<svg class="diagramm" viewBox="{-frei} 0 {BREITE + frei} {hoehe}" role="img" '
        f'aria-label="{escape(titel)}" preserveAspectRatio="xMidYMid meet">'
        + "".join(inhalt)
        + "</svg>"
    )


def _saeule(x, y, b, h, klasse, tooltip) -> str:
    """Säule mit 4px-Rundung oben, flach auf der Grundlinie."""
    if h <= 0:
        return ""
    r = min(4, b / 2, h)
    pfad = (
        f"M{x:.1f},{y + h:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
        f"H{x + b - r:.1f} Q{x + b:.1f},{y:.1f} {x + b:.1f},{y + r:.1f} V{y + h:.1f} Z"
    )
    return f'<path class="{klasse}" d="{pfad}"><title>{escape(tooltip)}</title></path>'


def _achse_y(obergrenze, linien, nachkomma, ab: float = 0) -> list[str]:
    """Hilfslinien; ``ab`` verschiebt die Beschriftung (Achse beginnt nicht bei 0)."""
    teile = []
    innen = HOEHE - OBEN - UNTEN
    for wert in linien:
        y = OBEN + innen - innen * wert / obergrenze
        klasse = "achse" if wert == 0 else "gitter"
        teile.append(
            f'<line class="{klasse}" x1="{LINKS}" x2="{BREITE - RECHTS}" '
            f'y1="{y:.1f}" y2="{y:.1f}"/>'
        )
        zahl = wert + ab
        teile.append(
            f'<text class="skala" x="{LINKS - 6}" y="{y + 4:.1f}" text-anchor="end">'
            f"{_zahl(zahl, nachkomma if zahl % 1 else 0)}</text>"
        )
    return teile


def saeulen(
    daten: list[tuple[str, float]],
    titel: str,
    einheit: str = "",
    nachkomma: int = 0,
    farbe: int = 0,
) -> str:
    """Senkrechte Säulen für eine Reihe (z. B. Abholungen je Monat)."""
    if not daten:
        return ""
    obergrenze, linien = _skala(max(w for _, w in daten))
    innen_b, innen_h = BREITE - LINKS - RECHTS, HOEHE - OBEN - UNTEN
    feld = innen_b / len(daten)
    b = max(2.0, min(28.0, feld - 2))
    teile = _achse_y(obergrenze, linien, nachkomma)
    jede = max(1, math.ceil(len(daten) / 14))  # Beschriftung ausdünnen
    groesster = max(range(len(daten)), key=lambda i: daten[i][1])
    for i, (name, wert) in enumerate(daten):
        x = LINKS + feld * i + (feld - b) / 2
        h = innen_h * wert / obergrenze
        y = OBEN + innen_h - h
        tip = f"{name}: {_zahl(wert, nachkomma)}{einheit}"
        teile.append(_saeule(x, y, b, h, f"reihe-{farbe}", tip))
        if i % jede == 0:
            teile.append(
                f'<text class="beschriftung" x="{x + b / 2:.1f}" y="{HOEHE - UNTEN + 16}" '
                f'text-anchor="middle">{escape(name)}</text>'
            )
        if i == groesster and wert > 0:  # sparsam: nur der höchste Wert direkt beschriftet
            teile.append(
                f'<text class="wert" x="{x + b / 2:.1f}" y="{y - 5:.1f}" '
                f'text-anchor="middle">{_zahl(wert, nachkomma)}</text>'
            )
    return _rahmen(titel, teile)


def _platz_rechts(texte) -> int:
    """Platz für den Wert hinter dem längsten Balken – so viel, wie der längste Text braucht
    (sonst läuft z. B. „1.693 kWh“ aus dem Bild)."""
    return max(70, 14 + 9 * max((len(t) for t in texte), default=0))


def balken(
    daten: list[tuple[str, float]],
    titel: str,
    einheit: str = "",
    nachkomma: int = 0,
    farbe: int = 0,
    maximum: float | None = None,
) -> str:
    """Waagerechte Balken mit Beschriftung links und Wert am Ende (Kategorien, Rangfolgen)."""
    if not daten:
        return ""
    zeile = 26
    hoehe = OBEN + zeile * len(daten) + 8
    links = 150
    breite = BREITE - links - _platz_rechts(f"{_zahl(w, nachkomma)}{einheit}" for _, w in daten)
    groesste = maximum or max(w for _, w in daten) or 1
    teile = [f'<line class="achse" x1="{links}" x2="{links}" y1="{OBEN - 4}" y2="{hoehe - 8}"/>']
    for i, (name, wert) in enumerate(daten):
        y = OBEN + i * zeile
        w = breite * min(wert, groesste) / groesste
        kurz = name if len(name) <= 22 else name[:21] + "…"
        teile.append(
            f'<text class="beschriftung" x="{links - 8}" y="{y + 15}" '
            f'text-anchor="end">{escape(kurz)}<title>{escape(name)}</title></text>'
        )
        if w > 0:
            r = min(4, w, 9)
            pfad = (
                f"M{links},{y + 3} H{links + w - r:.1f} Q{links + w:.1f},{y + 3} "
                f"{links + w:.1f},{y + 3 + r} V{y + 21 - r} Q{links + w:.1f},{y + 21} "
                f"{links + w - r:.1f},{y + 21} H{links} Z"
            )
            teile.append(
                f'<path class="reihe-{farbe}" d="{pfad}"><title>{escape(name)}: '
                f"{_zahl(wert, nachkomma)}{escape(einheit)}</title></path>"
            )
        teile.append(
            f'<text class="wert" x="{links + w + 6:.1f}" y="{y + 16}">'
            f"{_zahl(wert, nachkomma)}{escape(einheit)}</text>"
        )
    return _rahmen(titel, teile, hoehe)


def balken_gruppen(kategorien: list[str], serien, titel: str, einheit: str = "") -> str:
    """Waagerechte Balken im Vergleich: je Kategorie ein schmaler Balken je Reihe (z. B. je Jahr)
    untereinander, Wert am Ende, Legende oben. Die Farbe folgt der Reihe. Eine einzige Reihe
    sieht aus wie ``balken()`` und braucht keine Legende."""
    if not kategorien or not serien:
        return ""
    mehrere = len(serien) > 1
    dick = 18 if not mehrere else max(12, 18 - len(serien))
    abstand_gruppe = 8
    gruppe = len(serien) * (dick + 2) + abstand_gruppe
    oben = OBEN + (22 if mehrere else 0)
    hoehe = oben + gruppe * len(kategorien) + 4
    links = 176
    breite = (
        BREITE
        - links
        - _platz_rechts(f"{_zahl(w)}{einheit}" for reihe in serien for w in reihe.werte)
    )
    groesste = max((max(s.werte) for s in serien), default=0) or 1
    teile = []
    if mehrere:  # Legende: Kästchen und Name der Reihe
        x = links
        for s in serien:
            teile.append(f'<rect class="reihe-{s.farbe}" x="{x}" y="{OBEN - 8}" width="12" '
                         f'height="12" rx="2"/>')  # fmt: skip
            teile.append(f'<text class="beschriftung" x="{x + 17}" y="{OBEN + 3}">'
                         f"{escape(s.name)}</text>")  # fmt: skip
            x += 30 + 8 * len(s.name)
    teile.append(
        f'<line class="achse" x1="{links}" x2="{links}" y1="{oben - 4}" y2="{hoehe - 6}"/>'
    )
    for i, name in enumerate(kategorien):
        y0 = oben + i * gruppe
        kurz = name if len(name) <= 24 else name[:23] + "…"
        mitte = y0 + (gruppe - abstand_gruppe) / 2
        teile.append(
            f'<text class="beschriftung" x="{links - 8}" y="{mitte + 4:.1f}" '
            f'text-anchor="end">{escape(kurz)}<title>{escape(name)}</title></text>'
        )
        for k, s in enumerate(serien):
            wert = s.werte[i]
            y = y0 + k * (dick + 2)
            w = breite * wert / groesste
            if w > 0:
                r = min(4, w, dick / 2)
                pfad = (
                    f"M{links},{y} H{links + w - r:.1f} Q{links + w:.1f},{y} "
                    f"{links + w:.1f},{y + r} V{y + dick - r} Q{links + w:.1f},{y + dick} "
                    f"{links + w - r:.1f},{y + dick} H{links} Z"
                )
                teile.append(
                    f'<path class="reihe-{s.farbe}" d="{pfad}"><title>{escape(name)}, '
                    f"{escape(s.name)}: {_zahl(wert)}{escape(einheit)}</title></path>"
                )
            teile.append(
                f'<text class="wert" x="{links + w + 6:.1f}" y="{y + dick / 2 + 4.5:.1f}">'
                f"{_zahl(wert)}{escape(einheit)}</text>"
            )
    return _rahmen(titel, teile, hoehe)


def linien(beschriftungen: list[str], serien, titel: str, einheit: str = "") -> str:
    """Verlauf mehrerer Reihen (je Ausgabestelle); Farbe folgt der Reihe, nicht dem Rang."""
    if not beschriftungen or not serien:
        return ""
    obergrenze, gitter = _skala(max((max(s.werte) for s in serien), default=0))
    innen_b, innen_h = BREITE - LINKS - RECHTS - 90, HOEHE - OBEN - UNTEN
    schritt = innen_b / max(1, len(beschriftungen) - 1)
    teile = _achse_y(obergrenze, gitter, 0)
    jede = max(1, math.ceil(len(beschriftungen) / 12))
    for i, name in enumerate(beschriftungen):
        if i % jede == 0:
            teile.append(
                f'<text class="beschriftung" x="{LINKS + schritt * i:.1f}" '
                f'y="{HOEHE - UNTEN + 16}" text-anchor="middle">{escape(name)}</text>'
            )
    endpunkte = []
    for s in serien:
        punkte = [
            (LINKS + schritt * i, OBEN + innen_h - innen_h * w / obergrenze)
            for i, w in enumerate(s.werte)
        ]
        pfad = " ".join(
            f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(punkte)
        )
        strich = " linie-gestrichelt" if getattr(s, "gestrichelt", False) else ""
        teile.append(f'<path class="linie linie-{s.farbe}{strich}" d="{pfad}"/>')
        for (x, y), w, b in zip(punkte, s.werte, beschriftungen, strict=True):
            teile.append(
                f'<circle class="punkt reihe-{s.farbe}" cx="{x:.1f}" cy="{y:.1f}" r="4">'
                f"<title>{escape(s.name)}, {escape(b)}: {_zahl(w)}{escape(einheit)}"
                "</title></circle>"
            )
        endpunkte.append((punkte[-1][1], s))
    # Gemeinsamen ersten Namensteil (z. B. „Ausgabestelle“) am Linienende weglassen
    ersten = {s.name.split(" ", 1)[0] for s in serien}
    gemeinsam = len(serien) > 1 and len(ersten) == 1 and all(" " in s.name for s in serien)
    # Direkte Beschriftung am Ende, ohne Überlappung (mind. 13px Abstand)
    letzte_y = -100.0
    for y, s in sorted(endpunkte, key=lambda e: e[0]):
        y = max(y, letzte_y + 13)
        letzte_y = y
        x = LINKS + schritt * (len(beschriftungen) - 1) + 8
        name = s.name.split(" ", 1)[1] if gemeinsam else s.name
        kurz = name if len(name) <= 12 else name[:11] + "…"
        teile.append(
            f'<text class="beschriftung" x="{x:.1f}" y="{y + 4:.1f}">{escape(kurz)}</text>'
        )
    return _rahmen(titel, teile)


def verlauf(zeiten: list[str], serien, titel: str, einheit: str = "", nachkomma: int = 1,
            jede: int = 1, ab: float = 0, einheit_achse: bool = False) -> str:  # fmt: skip
    """Dichter Verlauf über einen Tag (z. B. Leistung alle 5 Minuten). Eine Reihe mit der Farbe
    ``"gesamt"`` steht als ruhige graue Fläche dahinter, die übrigen als Linien in ihrer Farbe.
    Werte ``None`` sind Lücken – die Linie setzt dort aus. Beim Überfahren zeigt je Zeitpunkt
    ein unsichtbarer Streifen alle Werte dieses Zeitpunkts; beschriftet wird nur jede ``jede``-te
    Zeit. ``ab`` ist der Wert am Fuß der Achse (z. B. Temperaturen ab 12 °C statt ab 0).
    ``einheit_achse`` schreibt die Einheit über die Achse."""
    werte = [w for s in serien for w in s.werte if w is not None]
    if not zeiten or not werte:
        return ""
    obergrenze, gitter = _skala(max(werte) - ab)
    innen_b, innen_h = BREITE - LINKS - RECHTS, HOEHE - OBEN - UNTEN
    schritt = innen_b / max(1, len(zeiten) - 1)
    teile = _achse_y(obergrenze, gitter, nachkomma, ab)
    if einheit_achse and einheit.strip():
        teile.append(f'<text class="skala" x="{LINKS - 6}" y="{OBEN - 6}" text-anchor="end">'
                     f"{escape(einheit.strip())}</text>")  # fmt: skip

    def punkt(i, w):
        return LINKS + schritt * i, OBEN + innen_h - innen_h * max(w - ab, 0) / obergrenze

    def stuecke(s):  # zusammenhängende Abschnitte ohne Lücke
        stueck = []
        for i, w in enumerate(s.werte):
            if w is None:
                if stueck:
                    yield stueck
                stueck = []
            else:
                stueck.append(punkt(i, w))
        if stueck:
            yield stueck

    for s in sorted(serien, key=lambda r: r.farbe != "gesamt"):  # Fläche zuerst, Linien darüber
        for stueck in stuecke(s):
            linie = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f},{y:.1f}"
                             for k, (x, y) in enumerate(stueck))  # fmt: skip
            if s.farbe == "gesamt":
                grund = OBEN + innen_h
                teile.append(f'<path class="flaeche-gesamt" d="{linie} L{stueck[-1][0]:.1f},'
                             f'{grund} L{stueck[0][0]:.1f},{grund} Z"/>')  # fmt: skip
            teile.append(f'<path class="linie linie-{s.farbe}" d="{linie}"/>')
    for i, name in enumerate(zeiten):
        if i % jede == 0:
            teile.append(
                f'<text class="beschriftung" x="{LINKS + schritt * i:.1f}" '
                f'y="{HOEHE - UNTEN + 16}" text-anchor="middle">{escape(name)}</text>'
            )
        inhalt = [f"{s.name}: {_zahl(s.werte[i], nachkomma)}{einheit}"
                  for s in serien if s.werte[i] is not None]  # fmt: skip
        if inhalt:
            x = LINKS + schritt * (i - 0.5)
            teile.append(
                f'<rect class="zeige" x="{max(LINKS, x):.1f}" y="{OBEN}" width="{schritt:.2f}" '
                f'height="{innen_h}"><title>{escape(name)} Uhr – {escape(", ".join(inhalt))}'
                "</title></rect>"
            )
    return _rahmen(titel, teile)


def saeulen_gestapelt(beschriftungen: list[str], serien, titel: str, einheit: str = "",
                      nachkomma: int = 1, jede: int = 1) -> str:  # fmt: skip
    """Säulen aus übereinander gestapelten Teilen (z. B. Verbrauch je Tag nach Phasen): 2px Abstand
    zwischen den Teilen, nur die oberste Kante gerundet; Tooltip je Teil mit der Summe."""
    if not beschriftungen or not serien:
        return ""
    summen = [sum(s.werte[i] or 0 for s in serien) for i in range(len(beschriftungen))]
    obergrenze, gitter = _skala(max(summen))
    innen_b, innen_h = BREITE - LINKS - RECHTS, HOEHE - OBEN - UNTEN
    feld = innen_b / len(beschriftungen)
    b = max(2.0, min(28.0, feld - 2))
    teile = _achse_y(obergrenze, gitter, nachkomma)
    for i, name in enumerate(beschriftungen):
        x = LINKS + feld * i + (feld - b) / 2
        unten = OBEN + innen_h
        sichtbar = [s for s in serien if (s.werte[i] or 0) > 0]
        for k, s in enumerate(sichtbar):
            h = innen_h * s.werte[i] / obergrenze
            oberste = k == len(sichtbar) - 1
            luecke = 0 if oberste else min(2, h / 2)
            tip = (f"{name}, {s.name}: {_zahl(s.werte[i], nachkomma)}{einheit} "
                   f"(zusammen {_zahl(summen[i], nachkomma)}{einheit})")  # fmt: skip
            if oberste:
                teile.append(_saeule(x, unten - h, b, h, f"reihe-{s.farbe}", tip))
            elif h - luecke > 0:
                teile.append(
                    f'<rect class="reihe-{s.farbe}" x="{x:.1f}" y="{unten - h + luecke:.1f}" '
                    f'width="{b:.1f}" height="{h - luecke:.1f}"><title>{escape(tip)}</title></rect>'
                )
            unten -= h
        if i % jede == 0:
            teile.append(f'<text class="beschriftung" x="{x + b / 2:.1f}" y="{HOEHE - UNTEN + 16}" '
                         f'text-anchor="middle">{escape(name)}</text>')  # fmt: skip
    return _rahmen(titel, teile)
