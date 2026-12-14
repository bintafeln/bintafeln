"""Seite „Nutzung von Handy und Kiosk“ (ADR 0274): nur Zahlen, nur mit dem Recht aufruf.nutzung."""

import datetime as dt

from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.aufruf import nutzung as regeln
from apps.core import datumstext, listenexport
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle


def _zeitraum(request) -> tuple[dt.date, dt.date]:
    heute = timezone.localdate()
    von = datumstext.lesen(request.GET.get("von", "")) or heute - dt.timedelta(
        days=regeln.TAGE_VORGABE
    )
    bis = datumstext.lesen(request.GET.get("bis", "")) or heute
    return (von, bis) if von <= bis else (bis, von)


@never_cache
@rollen.recht_erforderlich("aufruf.nutzung")
def nutzung(request):
    von, bis = _zeitraum(request)
    stellen = list(Ausgabestelle.objects.order_by("name"))
    wahl = request.GET.get("stelle", "")
    stelle = next((s for s in stellen if str(s.pk) == wahl), None)
    tage = regeln.je_tag(von, bis, stelle)
    je_stelle = [] if stelle else regeln.je_stelle(von, bis)
    teile = {"tage": ["Tag", tage], "stellen": ["Ausgabestelle", je_stelle]}
    if request.GET.get("csv") in teile:
        erste, zeilen = teile[request.GET["csv"]]
        antwort = HttpResponse(content_type="text/csv; charset=utf-8")
        name = f"nutzung-{request.GET['csv']}-{von:%Y-%m-%d}-{bis:%Y-%m-%d}.csv"
        antwort["Content-Disposition"] = f'attachment; filename="{name}"'
        antwort.write("﻿")
        schreiber = listenexport.schreiber(antwort)
        schreiber.writerow([erste, *regeln.KOPF[1:]])
        schreiber.writerows(z.werte() for z in zeilen)
        return antwort
    return render(request, "aufruf/nutzung.html", {
        "von": von, "bis": bis, "stellen": stellen, "stelle": stelle,
        "gesamt": regeln.gesamt(von, bis, stelle), "tage": tage, "je_stelle": je_stelle,
        "kopf": regeln.KOPF[1:], "svg": regeln.verlauf(tage),
        "abfrage": request.GET.urlencode(),
    })  # fmt: skip
