"""Temperaturverlauf einer Heizung (Klick auf ihren Namen auf der Seite „Heizung“)."""

import math

from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.gebaeude import temperatur
from apps.gebaeude.models import Geraet
from apps.gebaeude.views_energie import _gewaehlter_tag, _legende, _tag_name, _zahl
from apps.konten import rollen
from apps.statistik import diagramme


def _verlauf(geraet, tag):
    zeiten, reihen = temperatur.tagesverlauf(geraet, tag)
    werte = [w for r in reihen for w in r.werte if w is not None]
    ab = max(0, math.floor(min(werte)) - 1) if werte else 0  # Achse nicht ab 0 °C: sonst flach
    namen = [f"{z:%H:%M}" for z in zeiten]
    jede = 180 // temperatur.RASTER_MINUTEN  # beschriftet alle drei Stunden
    svg = diagramme.verlauf(namen, reihen, f"Temperatur {geraet.name}", " °C", jede=jede, ab=ab)
    je_stunde = 60 // temperatur.RASTER_MINUTEN
    zeilen = []
    for stunde in range(24):
        spalten = []
        for r in reihen:
            stueck = [w for w in r.werte[stunde * je_stunde:(stunde + 1) * je_stunde]
                      if w is not None]  # fmt: skip
            spalten.append(_zahl(sum(stueck) / len(stueck), 1) if stueck else "–")
        if any(w != "–" for w in spalten):
            zeilen.append([f"{stunde:02d}–{stunde + 1:02d} Uhr", *spalten])
    return {"svg": svg, "legende": _legende(reihen), "kopf": ["Stunde", *(f"{r.name} (°C)"
            for r in reihen)], "zeilen": zeilen}  # fmt: skip


@never_cache
@rollen.recht_erforderlich("gebaeude.sehen")
def verlauf(request, pk):
    geraet = get_object_or_404(Geraet, pk=pk, art=Geraet.Art.HEIZUNG, anzeigen=True)
    heute = timezone.localdate()
    tag = _gewaehlter_tag(request, heute, temperatur.TAGE)
    return render(request, "gebaeude/heizung_verlauf.html", {
        "geraet": geraet,
        "tag": tag,
        "tage": [{"datum": t, "name": _tag_name(t, heute)} for t in temperatur.tage(heute)],
        "verlauf": _verlauf(geraet, tag),
        "raster": temperatur.RASTER_MINUTEN,
        "tage_zahl": temperatur.TAGE,
    })  # fmt: skip
