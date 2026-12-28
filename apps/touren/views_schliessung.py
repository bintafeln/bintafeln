"""Schließzeiten und Touren (ADR 0234, ADR 0275).

Bei einer Schließzeit der Ausgabestelle steht der Abschnitt mit den Touren unter der Schließzeit
(``modul.eintrag_seite``); hier kommt nur das Absenden an. Schließzeiten anderer Stationen – etwa
einer belieferten Einrichtung – haben hier ihre Liste und ihre Seite.

Die Liste steht unter zwei Adressen, je Menübereich eine; ihre Links tragen die Herkunft weiter
(``herkunft``), damit das Menü dort bleibt, wo man sie geöffnet hat."""

from urllib.parse import urlsplit

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.ausgabe.models import Schliesszeit
from apps.core import herkunft, papierkorb
from apps.konten import rollen
from apps.kunden.views_bearbeiten import zusatz_liste
from apps.touren import schliessung
from apps.touren.forms import SchliesszeitMeldenForm, StationsSchliesszeitForm
from apps.touren.models import Station, StationsSchliesszeit, Tour

RECHT = "touren.schliesszeiten"
# Schließzeiten der Ausgabestellen führt der Kern unter diesem Recht (ADR 0238)
RECHT_STELLEN = "einstellungen.schliesszeiten"


def _aus_tour(request) -> tuple[dict | None, str]:
    """Kommt jemand aus einer Tour hierher, führt „zurück“ wieder dorthin (an die Station). Dazu
    der Anhang für die Adressen dieser Seite, damit der Weg über Speichern und Übernehmen hält."""
    from apps.touren.views import _zur_tour

    zur_tour = _zur_tour(request)
    if zur_tour is None:
        return None, herkunft.anhaengen("", herkunft.von(request))
    anhang = zur_tour["anhang"]
    if request.GET.get("halt", "").isdigit():
        anhang += f"&halt={int(request.GET['halt'])}"
    return zur_tour, anhang


def _zur_liste(request) -> str:
    """Die Liste, von der man kam (unter „Ausgabestelle“ oder „Dienstpläne und Touren“)."""
    von = herkunft.von(request)
    listen = (reverse("touren:schliesszeiten"), reverse("touren:schliesszeiten_stellen"))
    return von if urlsplit(von).path in listen else listen[0]


def _zur_stelle(pk, von: str) -> str:
    """Die Seite der Schließzeit einer Ausgabestelle (Kern), mit Herkunft fürs Menü."""
    adresse = reverse("kunden:listeneintrag", args=["schliesszeiten", pk])
    return herkunft.anhaengen(adresse, von) + "#touren-schliessung"


def _wahl_speichern(request, zeit) -> None:
    wahl = {}
    for z in schliessung.betroffene(zeit):
        wahl[z["tour"].pk] = request.POST.get(f"tour-{z['tour'].pk}", schliessung.FAEHRT)
    anzahl = schliessung.speichern(zeit, wahl, request.user.get_username())
    if anzahl:
        messages.success(request, f"Übernommen: {anzahl} Tour(en) betroffen. Die Mannschaft "
                         "bekommt bis zu zwei Wochen vorher eine Nachricht.")  # fmt: skip
    else:
        messages.success(request, "Übernommen: alle Touren fahren normal.")


@require_POST
@rollen.recht_erforderlich("touren.planen")
def uebernehmen(request, pk):
    s = get_object_or_404(Schliesszeit, pk=pk)
    _wahl_speichern(request, s)
    return redirect(_zur_stelle(s.pk, herkunft.von(request)))


@never_cache
@rollen.recht_erforderlich(RECHT, RECHT_STELLEN)
def liste(request):
    """Die eine Seite aller Schließzeiten (ADR 0289): oben die Ausgabestellen, darunter die
    anderen Stationen – je nach Namen geordnet und mit ihren Touren. Sehen darf sie, wer eines der
    beiden Rechte hat; ändern nur, wofür das Recht da ist."""
    alle = request.GET.get("alle") == "1"
    return render(request, "touren/schliesszeiten.html", {
        **schliessung.uebersicht(alle=alle), "alle": alle,
        "anhang": herkunft.anhaengen("", request.get_full_path()),
        "darf_stellen": rollen.hat_recht(request.user, RECHT_STELLEN),
        "darf_stationen": rollen.hat_recht(request.user, RECHT),
        # was andere Module unter den Schließzeiten zeigen (z. B. wer eine Zeit lang nicht abholt)
        "zusatz": zusatz_liste(request, "schliesszeiten"),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich(RECHT, RECHT_STELLEN)
def bearbeiten(request, pk=None):
    """Neue Schließzeit (für alles, wofür das Recht da ist) oder die einer Station ändern."""
    mit_stationen = rollen.hat_recht(request.user, RECHT)
    mit_stellen = rollen.hat_recht(request.user, RECHT_STELLEN)
    if pk and not mit_stationen:  # Rechte vor der Suche nach dem Datensatz (ADR 0065)
        raise PermissionDenied
    zeit = get_object_or_404(StationsSchliesszeit, pk=pk) if pk else None
    zur_tour, anhang = _aus_tour(request)
    start = {}
    if zeit is None and request.GET.get("station", "").isdigit():
        start["station"] = Station.objects.filter(pk=int(request.GET["station"])).first()
    form = StationsSchliesszeitForm(
        request.POST or None, instance=zeit, initial=start,
        mit_stellen=mit_stellen, mit_stationen=mit_stationen,
    )  # fmt: skip
    if request.method == "POST" and form.is_valid():
        stelle = form.cleaned_data["station"].ausgabestelle if zeit is None else None
        if stelle is not None:
            # eine Ausgabestelle: ihre Schließzeit führt der Kern, mit allem, was daran hängt
            d = form.cleaned_data
            kern = Schliesszeit(ausgabestelle=stelle, von=d["von"], bis=d["bis"],
                                bezeichnung=d["bezeichnung"])  # fmt: skip
            kern.full_clean()
            kern.save()
            messages.success(request, "Schließzeit eingetragen. Legen Sie unten fest, was für "
                             "die Touren gilt.")  # fmt: skip
            # aus einer Tour heraus bleibt das Menü bei den Touren
            von = reverse("touren:schliesszeiten") if zur_tour else herkunft.von(request)
            return redirect(_zur_stelle(kern.pk, von))
        neu = form.save(commit=False)
        if zeit is None:
            neu.eingetragen_von = request.user.get_full_name() or request.user.get_username()
        neu.save()
        if zeit is None:
            messages.success(request, "Schließzeit eingetragen. Legen Sie unten fest, was für "
                             "die Touren gilt.")  # fmt: skip
        return redirect(reverse("touren:schliesszeit", args=[neu.pk]) + anhang
                        + ("" if zeit else "#touren-schliessung"))  # fmt: skip
    return render(request, "touren/schliesszeit.html", {
        "form": form, "zeit": zeit, "zur_tour": zur_tour, "anhang": anhang,
        "zur_liste": _zur_liste(request),
        "s": zeit, "zeilen": schliessung.betroffene(zeit) if zeit else [],
        "station": zeit.station if zeit else None, "darf": True,
        "aktion": (reverse("touren:schliesszeit_touren", args=[zeit.pk]) + anhang) if zeit else "",
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich(RECHT)
def touren_uebernehmen(request, pk):
    zeit = get_object_or_404(StationsSchliesszeit, pk=pk)
    _wahl_speichern(request, zeit)
    return redirect(reverse("touren:schliesszeit", args=[zeit.pk]) + _aus_tour(request)[1]
                    + "#touren-schliessung")  # fmt: skip


@require_POST
@rollen.recht_erforderlich(RECHT)
def loeschen(request, pk):
    zeit = get_object_or_404(StationsSchliesszeit, pk=pk)
    papierkorb.loeschen(request.user, "Schließzeit einer Station", str(zeit), zeit, recht=RECHT)
    messages.success(request, f"Schließzeit „{zeit}“ in den Papierkorb gelegt. Touren, die nur "
                     "deshalb ausfielen, fahren wieder.")  # fmt: skip
    zur_tour = _aus_tour(request)[0]
    return redirect(zur_tour["url"] if zur_tour else _zur_liste(request))


@never_cache
@rollen.recht_erforderlich("touren.fahren")
def melden(request, pk):
    """Die Mannschaft trägt ein, dass eine Station ihrer Tour geschlossen hat – unterwegs oder bis
    zu einer Woche danach (``?tag=``). Die Tour von heute fährt wie geplant; die Fahrdienstleitung
    bekommt Bescheid."""
    import datetime as dt

    from django.utils import timezone

    wert = request.POST.get("tour") or request.GET.get("tour") or ""
    tour = Tour.objects.filter(pk=int(wert)).first() if wert.isdigit() else None
    station = get_object_or_404(Station, pk=pk)
    heute = timezone.localdate()
    try:
        tag = dt.date.fromisoformat(request.POST.get("tag") or request.GET.get("tag") or "")
    except ValueError:
        tag = heute
    if tour is None or not schliessung.darf_melden(request.user, tour, station, tag):
        messages.error(request, "Melden kann, wer auf der Tour zu dieser Station fährt oder in "
                       "den letzten Tagen gefahren ist.")  # fmt: skip
        return redirect("touren:heute")
    ziel = reverse("touren:fahren", args=[tour.pk]) + ("" if tag == heute else f"?tag={tag}")
    form = SchliesszeitMeldenForm(request.POST or None,
                                  initial={"von": timezone.localdate()})  # fmt: skip
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            schliessung.melden(station, d["von"], d["bis"], d["bezeichnung"], request.user)
        except schliessung.SchliessFehler as grund:
            form.add_error(None, str(grund))
        else:
            messages.success(request, f"Danke – „{station.name}“ ist als geschlossen eingetragen, "
                             "die Fahrdienstleitung weiß Bescheid. Ihre Tour heute fährt wie "
                             "geplant.")  # fmt: skip
            return redirect(ziel)
    return render(request, "touren/schliesszeit_melden.html", {
        "form": form, "station": station, "tour": tour, "zurueck": ziel, "tag": tag,
        "vorhanden": station.schliesszeiten.filter(bis__gte=timezone.localdate()),
    })  # fmt: skip
