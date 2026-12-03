"""Kommende Schließzeiten der Ausgabestellen als Liste zum Ausdrucken (ADR 0144, Nachtrag).

Was ein Konto sieht, folgt der Wahl der Ausgabestelle: ein Konto einer Ausgabestelle nur die
eigene, alle anderen die Stellen, die sie wählen dürfen.
"""

import datetime as dt

from django.utils import timezone

from apps.ausgabe import stelle as stelle_wahl
from apps.ausgabe.models import Schliesszeit
from apps.core.models import TafelEinstellungen
from apps.core.pdf import Pdf

TAGE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def kommende(benutzer, heute: dt.date | None = None) -> list[Schliesszeit]:
    """Laufende und künftige Schließzeiten, die nächste zuerst."""
    heute = heute or timezone.localdate()
    stellen = stelle_wahl.waehlbar(benutzer, heute)
    return list(
        Schliesszeit.objects.filter(ausgabestelle__in=stellen, bis__gte=heute)
        .select_related("ausgabestelle")
        .order_by("von", "ausgabestelle__name", "pk")
    )


def _tag(datum: dt.date) -> str:
    return f"{TAGE[datum.weekday()]} {datum:%d.%m.%Y}"


def pdf(zeiten, heute: dt.date | None = None) -> bytes:
    heute = heute or timezone.localdate()
    tafel = TafelEinstellungen.laden().name
    doc = Pdf("Schließzeiten der Ausgabestellen",
              " · ".join(filter(None, [tafel, f"Stand {heute:%d.%m.%Y}"])))  # fmt: skip
    if not zeiten:
        doc.absatz("Es sind keine kommenden Schließzeiten eingetragen.")
        return doc.erzeugen()
    doc.tabelle(
        ["Ausgabestelle", "Geschlossen von", "bis einschließlich", "Tage", "Anlass"],
        [[z.ausgabestelle.name, _tag(z.von), _tag(z.bis), (z.bis - z.von).days + 1,
          z.bezeichnung] for z in zeiten],
        breiten=[0.27, 0.2, 0.2, 0.08, 0.25], rechts=(3,), gitter=True,
    )  # fmt: skip
    return doc.erzeugen()
