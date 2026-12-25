"""Sonderaktionen verwalten (Admin, Büro). Eingetragen wird am Einlass (views.py)."""

import datetime as dt

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.db.models.functions import Length, TruncDate
from django.http import HttpResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.ausgabe import sonderaktionen
from apps.ausgabe.forms import SonderaktionForm
from apps.ausgabe.models import Ausgabestelle, Sonderaktion
from apps.core import listen, listenexport, papierkorb
from apps.core.pdf import pdf_antwort
from apps.konten import rollen
from apps.kunden.models import Haushalt, Kundengruppe

buero = rollen.recht_erforderlich("sonderaktionen.verwalten")


@buero
def liste(request):
    heute = timezone.localdate()
    aktionen = Sonderaktion.objects.annotate(
        anzahl=Count("teilnahmen"), summe=Sum("teilnahmen__menge")
    )
    return render(
        request,
        "ausgabe/sonderaktionen.html",
        {
            "abschnitte": [
                ("Laufend", [a for a in aktionen if a.laeuft(heute)]),
                ("Geplant", [a for a in aktionen if a.von > heute]),
                ("Vorbei", [a for a in aktionen if a.bis < heute]),
            ]
        },
    )


@buero
def bearbeiten(request, pk=None):
    aktion = get_object_or_404(Sonderaktion, pk=pk) if pk else Sonderaktion()
    form = SonderaktionForm(request.POST or None, instance=aktion)
    if request.method == "POST" and form.is_valid():
        aktion = form.save()
        messages.success(request, f"Sonderaktion „{aktion}“ gespeichert.")
        return redirect("ausgabe:sonderaktion", pk=aktion.pk)
    return render(
        request,
        "ausgabe/sonderaktion_bearbeiten.html",
        {"form": form, "aktion": aktion if pk else None},
    )


# Sortierbare Spalten der Teilnahmen; Kundennummern wie Zahlen (erst Länge, dann Text)
SORTIERUNG = {
    "kundennummer": (Length("kundennummer"), "kundennummer"),
    "auswahl": ("auswahl__bezeichnung", "zeitpunkt"),
    "menge": ("menge", "zeitpunkt"),
    "zeitpunkt": ("zeitpunkt",),
    "stelle": ("ausgabestelle__name", "zeitpunkt"),
    "von": ("eingetragen_von", "zeitpunkt"),
}
OHNE_STELLE = "ohne"
OHNE_GRUPPE = "ohne"


def _stellen_filtern(teilnahmen, werte):
    """Nur die Teilnahmen der gewählten Ausgabestellen (mehrere möglich; ``ohne`` = ohne
    Ausgabestelle, nichts gewählt = alle). Gibt die Teilnahmen und die gültigen Werte zurück."""
    pks = {int(w) for w in werte if w.isdigit()}
    pks &= set(Ausgabestelle.objects.filter(pk__in=pks).values_list("pk", flat=True))
    ohne = OHNE_STELLE in werte
    if not pks and not ohne:
        return teilnahmen, []
    bedingung = Q(ausgabestelle__in=pks)
    if ohne:
        bedingung |= Q(ausgabestelle__isnull=True)
    return teilnahmen.filter(bedingung), [str(p) for p in sorted(pks)] + ([OHNE_STELLE] * ohne)


def _gruppen_filtern(teilnahmen, werte):
    """Nur die Teilnahmen von Haushalten der gewählten Kundengruppen (mehrere möglich; ``ohne`` =
    Haushalte ohne Kundengruppe, nichts gewählt = alle). Es zählt die Kundengruppe, in der der
    Haushalt heute ist – an der Teilnahme steht keine. Gibt die Teilnahmen und die gültigen
    Werte zurück."""
    pks = {int(w) for w in werte if w.isdigit()}
    pks &= set(Kundengruppe.objects.filter(pk__in=pks).values_list("pk", flat=True))
    ohne = OHNE_GRUPPE in werte
    if not pks and not ohne:
        return teilnahmen, []
    bedingung = Q(kundennummer__in=Haushalt.objects.filter(kundengruppe__in=pks)
                  .values("kundennummer"))  # fmt: skip
    if ohne:
        mit_gruppe = Haushalt.objects.filter(kundengruppe__isnull=False).values("kundennummer")
        bedingung |= ~Q(kundennummer__in=mit_gruppe)
    return teilnahmen.filter(bedingung), [str(p) for p in sorted(pks)] + ([OHNE_GRUPPE] * ohne)


def _gruppen_wahl(alle, gewaehlt) -> list[tuple]:
    """Kundengruppen für den Filter: aktive, dazu die der teilnehmenden Haushalte und gewählte;
    mit Ausgabestelle im Namen, nach Ausgabestelle geordnet."""
    nummern = alle.values("kundennummer")
    mit_teilnahme = Haushalt.objects.filter(kundennummer__in=nummern).values("kundengruppe")
    gruppen = Kundengruppe.objects.filter(
        Q(aktiv=True) | Q(pk__in=mit_teilnahme) | Q(pk__in=[int(w) for w in gewaehlt
                                                          if w.isdigit()])
    ).select_related("ausgabestelle")  # fmt: skip
    wahl = [
        (g.pk, f"{g.name} ({g.ausgabestelle.name})" if g.ausgabestelle else g.name)
        for g in sorted(
            gruppen,
            key=lambda g: (g.ausgabestelle.name if g.ausgabestelle else "~", g.name.casefold()),
        )  # fmt: skip
    ]
    ohne = alle.exclude(kundennummer__in=Haushalt.objects.filter(kundengruppe__isnull=False)
                        .values("kundennummer"))  # fmt: skip
    if OHNE_GRUPPE in gewaehlt or ohne.exists():
        wahl.append((OHNE_GRUPPE, "ohne Kundengruppe"))
    return wahl


WOCHENTAGE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def _tage_filtern(teilnahmen, werte):
    """Nur Teilnahmen an den gewählten Ausgabetagen (Tag des Eintrags, Ortszeit)."""
    tage = set()
    for w in werte:
        try:
            tage.add(dt.date.fromisoformat(w))
        except ValueError:
            continue
    if not tage:
        return teilnahmen, []
    return teilnahmen.filter(zeitpunkt__date__in=tage), [t.isoformat() for t in sorted(tage)]


def _tage_wahl(alle, gewaehlt) -> list[tuple]:
    """Alle Tage, an denen jemand teilgenommen hat, dazu gewählte – neueste zuerst."""
    tage = set(alle.annotate(tag=TruncDate("zeitpunkt")).values_list("tag", flat=True))
    tage |= {dt.date.fromisoformat(w) for w in gewaehlt}
    return [
        (t.isoformat(), f"{WOCHENTAGE[t.weekday()]} {t:%d.%m.%Y}")
        for t in sorted(tage, reverse=True)
    ]


@never_cache
@buero
def ansehen(request, pk):
    gemerkt = listen.filter_merken(request, "sonderaktion", ("stelle", "gruppe", "tag", "sort"))
    if gemerkt:
        return gemerkt
    aktion = get_object_or_404(Sonderaktion, pk=pk)
    alle = aktion.teilnahmen.select_related("auswahl", "ausgabestelle")
    teilnahmen, gewaehlt = _stellen_filtern(alle, request.GET.getlist("stelle"))
    teilnahmen, gruppen_gewaehlt = _gruppen_filtern(teilnahmen, request.GET.getlist("gruppe"))
    teilnahmen, tage_gewaehlt = _tage_filtern(teilnahmen, request.GET.getlist("tag"))
    teilnahmen, sort = listen.sortieren(teilnahmen, request.GET.get("sort"), SORTIERUNG,
                                        "-zeitpunkt")  # fmt: skip
    if request.GET.get("format") == "csv":
        return _csv(aktion, teilnahmen)
    # Alle Zahlen folgen der Auswahl der Ausgabestellen und Kundengruppen
    je_auswahl = [
        (a, teilnahmen.filter(auswahl=a).aggregate(anzahl=Count("pk"), summe=Sum("menge")))
        for a in aktion.auswahl.all()
    ]
    ohne = teilnahmen.filter(auswahl__isnull=True).aggregate(anzahl=Count("pk"), summe=Sum("menge"))
    # Nur aktive Ausgabestellen; inaktive nur, wenn sie Teilnahmen haben oder gewählt sind
    mit_teilnahme = alle.values("ausgabestelle")
    gewaehlte = [int(w) for w in gewaehlt if w.isdigit()]
    stellen = [
        (s.pk, s.name)
        for s in Ausgabestelle.objects.filter(
            Q(aktiv=True) | Q(pk__in=mit_teilnahme) | Q(pk__in=gewaehlte)
        ).order_by("name")
    ]
    if alle.filter(ausgabestelle__isnull=True).exists() or OHNE_STELLE in gewaehlt:
        stellen.append((OHNE_STELLE, "ohne Ausgabestelle"))
    namen = dict((str(w), n) for w, n in stellen)
    gruppen = _gruppen_wahl(alle, gruppen_gewaehlt)
    gruppen_namen = dict((str(w), n) for w, n in gruppen)
    tage = _tage_wahl(alle, tage_gewaehlt)
    tage_namen = dict(tage)
    abfrage = QueryDict(mutable=True)
    abfrage.setlist("stelle", gewaehlt)
    abfrage.setlist("gruppe", gruppen_gewaehlt)
    abfrage.setlist("tag", tage_gewaehlt)
    abfrage["sort"] = sort
    abfrage["format"] = "csv"
    stellen_zeilen, stellen_summe = sonderaktionen.nach_stellen(aktion)
    return render(
        request,
        "ausgabe/sonderaktion.html",
        {
            "aktion": aktion,
            "teilnahmen": teilnahmen,
            "je_auswahl": je_auswahl,
            "ohne": ohne,
            "gesamt": alle.aggregate(anzahl=Count("pk"), summe=Sum("menge")),
            "gefiltert": teilnahmen.aggregate(anzahl=Count("pk"), summe=Sum("menge")),
            "stellen": stellen,
            "gewaehlt": gewaehlt,
            "gruppen": gruppen,
            "gruppen_gewaehlt": gruppen_gewaehlt,
            "tage": tage,
            "tage_gewaehlt": tage_gewaehlt,
            "gefiltert_an": bool(gewaehlt or gruppen_gewaehlt or tage_gewaehlt),
            "gewaehlt_namen": [namen[w] for w in gewaehlt if w in namen]
            + [gruppen_namen[w] for w in gruppen_gewaehlt if w in gruppen_namen]
            + [tage_namen[w] for w in tage_gewaehlt if w in tage_namen],
            "csv_adresse": "?" + abfrage.urlencode(),
            "sort": sort,
            "stellen_zeilen": stellen_zeilen,
            "stellen_summe": stellen_summe,
            "ist_titel": sonderaktionen.ist_titel(aktion),
            "vorlagen": _vorlagen(),
            "vorlage_gemerkt": _vorlage_gemerkt(request.user),
        },
    )


def _vorlage_gemerkt(benutzer) -> str:
    """Die beim letzten PDF gewählte Vorlage (``"0"`` = ohne Text)."""
    from apps.serienbriefe import merken

    return merken.gemerkt(benutzer, "sonderaktion")


def _vorlagen():
    from apps.serienbriefe.models import Vorlage

    return Vorlage.objects.order_by("name").only("pk", "name")


@buero
def pdf(request, pk):
    """Die Übersicht nach Ausgabestellen als PDF zum Ausdrucken."""
    from apps.serienbriefe.models import Vorlage

    aktion = get_object_or_404(Sonderaktion, pk=pk)
    wert = request.GET.get("vorlage", "")
    vorlage = Vorlage.objects.filter(pk=wert).first() if wert.isdigit() else None
    if "vorlage" in request.GET:  # beim nächsten Mal wieder vorgewählt
        from apps.serienbriefe import merken

        merken.merken(request.user, "sonderaktion", vorlage)
    inhalt = sonderaktionen.uebersicht_pdf(aktion, vorlage=vorlage)
    return pdf_antwort(inhalt, f"sonderaktion-{aktion.pk}.pdf")


def _csv(aktion, teilnahmen):
    antwort = HttpResponse(content_type="text/csv; charset=utf-8")
    antwort["Content-Disposition"] = f'attachment; filename="sonderaktion-{aktion.pk}.csv"'
    antwort.write("﻿")  # damit Tabellenprogramme Umlaute richtig lesen
    schreiber = listenexport.schreiber(antwort)
    schreiber.writerow(["kundennummer", "auswahl", "menge", "datum", "ausgabestelle", "von"])
    for t in teilnahmen:
        schreiber.writerow([
            t.kundennummer, t.auswahl.bezeichnung if t.auswahl else "", t.menge,
            f"{timezone.localtime(t.zeitpunkt):%d.%m.%Y %H:%M}",
            t.ausgabestelle.name if t.ausgabestelle else "", t.eingetragen_von,
        ])  # fmt: skip
    return antwort


@require_POST
@buero
def loeschen(request, pk):
    aktion = get_object_or_404(Sonderaktion, pk=pk)
    anzahl = aktion.teilnahmen.count()
    papierkorb.loeschen(request.user, "Sonderaktion", str(aktion), aktion,
                        recht="sonderaktionen.verwalten")  # fmt: skip
    messages.success(request, f"Sonderaktion „{aktion}“ mit {anzahl} Teilnahme(n) in den "
                              "Papierkorb gelegt.")  # fmt: skip
    return redirect("ausgabe:sonderaktionen")
