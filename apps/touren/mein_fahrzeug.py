"""„Mein Fahrzeug“ (ADR 0221): Fahrer sehen das Fahrzeug, mit dem sie gerade fahren – seine
offenen Meldungen (damit niemand dasselbe zweimal meldet) und seine letzten Fahrten. Andere
Fahrzeuge und das ganze Fahrtenbuch sieht nur die Fahrdienstleitung (Recht ``touren.fahrten``).

Welches Fahrzeug „meins“ ist, sagt allein ``fahrzeug_von()``: die Fahrt von heute auf einer Tour,
auf der die Person eingetragen ist; sonst die letzte Fahrt, die sie begonnen oder beendet hat."""

import datetime as dt

from django.db.models import Q
from django.utils import timezone

from apps.touren import ablauf
from apps.touren.models import Fahrt, Fahrzeug, Fahrzeugmeldung

LETZTE_FAHRTEN = 30


def fahrt_von(benutzer, heute: dt.date | None = None) -> Fahrt | None:
    heute = heute or timezone.localdate()
    person = ablauf.person_von(benutzer)
    heutige = Fahrt.objects.filter(datum=heute, fahrzeug__isnull=False).select_related(
        "tour__fahrdienst_tour", "fahrzeug")  # fmt: skip
    for fahrt in heutige.order_by("-begonnen_am"):
        if fahrt.begonnen_von_id == benutzer.pk or (
                fahrt.tour and ablauf.faehrt_mit(fahrt.tour, heute, person)):  # fmt: skip
            return fahrt
    return (Fahrt.objects.filter(Q(begonnen_von=benutzer) | Q(beendet_von=benutzer),
                                 fahrzeug__isnull=False, datum__lte=heute)
            .select_related("fahrzeug").order_by("-datum", "-begonnen_am").first())  # fmt: skip


def fahrzeug_von(benutzer, heute: dt.date | None = None) -> Fahrzeug | None:
    fahrt = fahrt_von(benutzer, heute)
    return fahrt.fahrzeug if fahrt else None


def offene_meldungen(fahrzeug: Fahrzeug | None):
    if fahrzeug is None:
        return Fahrzeugmeldung.objects.none()
    return Fahrzeugmeldung.objects.filter(fahrzeug=fahrzeug, erledigt_am__isnull=True)


def letzte_fahrten(fahrzeug: Fahrzeug):
    return Fahrt.objects.filter(fahrzeug=fahrzeug)[:LETZTE_FAHRTEN]
