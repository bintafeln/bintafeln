"""Lange Zahlen an der Achse (z. B. „200.000“) werden nicht links abgeschnitten."""

import re

from apps.statistik import diagramme
from apps.statistik.auswertung import Serie


def _links(svg: str) -> float:
    return float(re.search(r'viewBox="(-?[\d.]+) ', svg).group(1))


def test_kleine_zahlen_brauchen_keinen_zusaetzlichen_rand():
    svg = diagramme.linien(["Jan", "Feb"], [Serie("2026", [3, 40])], "Spenden")
    assert _links(svg) == 0


def test_lange_zahlen_ruecken_das_bild_nach_links():
    for svg in (
        diagramme.linien(["Jan", "Feb"], [Serie("2026", [50_000, 380_000])], "Spenden"),
        diagramme.saeulen([("Jan", 12_000), ("Feb", 250_000)], "Spenden"),
    ):
        links = _links(svg)
        assert links < 0
        zahl = max(re.findall(r'class="skala"[^>]*>([^<]*)<', svg), key=len)
        # die längste Zahl passt zwischen den linken Bildrand und die Achse
        assert len(zahl) * diagramme.ZIFFER <= diagramme.LINKS - 6 - links
