"""Kleine Vorschau des Kundenmonitors für Seiten im Programm (ADR 0230).

Dieselbe Seite wie der große Monitor, aber für angemeldete Konten mit dem Recht
„aufruf.vorschau“ und ohne den Schlüssel der Ausgabestelle: Wer die Vorschau sieht, bekommt den
Schlüssel nie zu sehen (mit ihm ließe sich die Aufteilung des Monitors ändern). Die Vorschau ist
stumm, hat kein Zahnrad und lässt sich nur von Seiten dieser Installation einbetten.
"""

from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin

from apps.aufruf import views_anzeige
from apps.aufruf.models import AufrufEinstellungen
from apps.konten import rollen

RECHT = "aufruf.vorschau"


def _einstellungen(pk) -> AufrufEinstellungen:
    e = get_object_or_404(AufrufEinstellungen.objects.select_related("ausgabestelle"), pk=pk)
    if not e.ausgabestelle.aktiv:
        raise Http404
    return e


def _urls(e) -> dict:
    return {"stand": f"{reverse('aufruf:vorschau_stand', args=[e.pk])}?monitor=1",
            "abfrage": "", "layout": "", "anzeige": ""}  # fmt: skip


@rollen.recht_erforderlich(RECHT)
@xframe_options_sameorigin
@never_cache
def monitor(request, pk):
    e = _einstellungen(pk)
    return views_anzeige.monitor_antwort(request, e, urls=_urls(e), vorschau=True)


@rollen.recht_erforderlich(RECHT)
@never_cache
def stand(request, pk):
    return views_anzeige.stand_antwort(request, _einstellungen(pk))


@rollen.recht_erforderlich(RECHT)
@xframe_options_sameorigin
def datei(request, pk, info):
    return views_anzeige.datei_antwort(_einstellungen(pk), info)


def bildschirme():
    """Die Kundenmonitore aller aktiven Ausgabestellen als ``Bildschirm`` für andere Module."""
    from apps.core.module import Bildschirm

    return [Bildschirm(kennung=f"aufruf:{e.pk}", titel=f"Kundenmonitor {e.ausgabestelle.name}",
                       adresse=reverse("aufruf:vorschau", args=[e.pk]), recht=RECHT)
            for e in AufrufEinstellungen.objects.select_related("ausgabestelle")
            .filter(ausgabestelle__aktiv=True).order_by("ausgabestelle__name")]  # fmt: skip
