import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.gebaeude import ablauf
from apps.gebaeude.forms import GeraetFormSet
from apps.gebaeude.models import GebaeudeEinstellungen, Geraet
from apps.konten import rollen
from apps.konten.views import nicht_in_demo

SCHLUESSEL_KOPF = "X-Gebaeude-Schluessel"
SITZUNG = "gebaeude_schluessel"  # der neue Schlüssel, einmal zum Abschreiben


@csrf_exempt
@never_cache
@rollen.recht_erforderlich("gebaeude.sehen")
def batterien(request):
    """Ladestand der Batterien, je Raum als Kacheln mit Balken."""
    kontext = {
        "gruppen": ablauf.batterien(),
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf": _rechte(request.user),
    }
    vorlage = "gebaeude/_batterien.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/batterien.html", kontext)


@require_POST
def melden(request):
    """Home Assistant meldet Zustände und holt Schaltaufträge ab – ohne Anmeldung, nur mit dem
    Schlüssel aus den Einstellungen."""
    if not ablauf.schluessel_gilt(request.headers.get(SCHLUESSEL_KOPF, "")):
        return JsonResponse({"fehler": "Schlüssel fehlt oder ist falsch."}, status=403)
    try:
        daten = json.loads(request.body or b"{}") if len(request.body) <= 512_000 else None
    except ValueError:
        daten = None
    zeilen = daten.get("geraete") if isinstance(daten, dict) else None
    if not isinstance(zeilen, list):
        return JsonResponse({"fehler": 'Erwartet wird {"geraete": [...]}.'}, status=400)
    return JsonResponse({"auftraege": ablauf.melden(zeilen)})


def _rechte(benutzer) -> dict:
    return {r: rollen.hat_recht(benutzer, f"gebaeude.{r}")
            for r in ("fenster", "sehen", "schalten", "einrichten")}  # fmt: skip


@never_cache
@login_required
def uebersicht(request):
    """Die eine Seite: offene Fenster und Türen, Heizungen, Licht, Stromverbrauch. Wer nur das
    Recht auf die Fenster hat, sieht nur diese."""
    darf = _rechte(request.user)
    if not (darf["fenster"] or darf["sehen"]):
        raise PermissionDenied
    geraete = list(ablauf.sichtbare(nur_fenster=not darf["sehen"]))
    wartend = ablauf.wartende()
    for g in geraete:
        g.wartet = wartend.get(g.pk)
        g.darf_schalten = darf["schalten"] and g.schaltbar
    gruppen = [(titel, [g for g in geraete if g.art == art]) for art, titel in (
        (Geraet.Art.FENSTER, "Fenster und Türen"), (Geraet.Art.HEIZUNG, "Heizung"),
        (Geraet.Art.LICHT, "Licht und Schalter"), (Geraet.Art.STROM, "Stromverbrauch"),
        (Geraet.Art.SONSTIGES, "Weitere Werte"),
    )]  # fmt: skip
    kontext = {
        "gruppen": [(t, liste) for t, liste in gruppen if liste],
        "offen": [g for g in geraete if g.offen],
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf": darf,
        "auftraege": ablauf.letzte_auftraege() if darf["schalten"] else [],
    }
    vorlage = "gebaeude/_stand.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/uebersicht.html", kontext)


@require_POST
@rollen.recht_erforderlich("gebaeude.schalten")
def schalten(request, pk):
    geraet = get_object_or_404(Geraet, pk=pk)
    wer = request.user.get_full_name() or request.user.get_username()
    try:
        auftrag = ablauf.schalten(geraet, request.POST.get("aktion", ""), wer)
    except ablauf.GebaeudeFehler as fehler:
        messages.error(request, str(fehler))
    else:
        messages.success(request, f"{auftrag.text} – wird geschaltet, sobald Home Assistant "
                         "sich meldet (meist in unter einer Minute).")  # fmt: skip
    return redirect("gebaeude:uebersicht")


@never_cache
@rollen.recht_erforderlich("gebaeude.einrichten")
def einrichten(request):
    """Verbindung zu Home Assistant und die Geräte: was auf der Seite steht, wie es heißt und
    was sich schalten lässt."""
    if request.method == "POST" and "schluessel" in request.POST:
        return _schluessel(request)
    formset = GeraetFormSet(request.POST or None, queryset=Geraet.objects.all())
    if request.method == "POST" and formset.is_valid():
        formset.save()
        messages.success(request, "Gespeichert.")
        return redirect("gebaeude:einrichten")
    e = GebaeudeEinstellungen.laden()
    return render(request, "gebaeude/einrichten.html", {
        "formset": formset, "e": e, "verbunden": ablauf.verbunden(),
        "neuer_schluessel": request.session.pop(SITZUNG, ""),
        "adresse": request.build_absolute_uri(reverse("gebaeude:melden")),
        "kopf": SCHLUESSEL_KOPF,
        "erlaubt": mark_safe(ablauf.dienste_text()),  # noqa: S308 – feste Werte aus dem Code
        "kennungen": list(Geraet.objects.values_list("kennung", flat=True)[:50]),
    })  # fmt: skip


@nicht_in_demo
def _schluessel(request):
    if request.POST["schluessel"] == "sperren":
        ablauf.schluessel_sperren()
        messages.success(request, "Der Schlüssel ist gesperrt. Home Assistant kann nichts mehr "
                         "melden oder schalten, bis ein neuer eingetragen ist.")  # fmt: skip
    else:
        request.session[SITZUNG] = ablauf.schluessel_neu()
    return redirect(reverse("gebaeude:einrichten") + "#verbindung")


@rollen.recht_erforderlich("gebaeude.einrichten")
def vorlage(request):
    """Die Konfiguration für Home Assistant als Textdatei – ohne Schlüssel."""
    from django.template.loader import render_to_string

    text = render_to_string("gebaeude/home_assistant.yaml", {
        "adresse": request.build_absolute_uri(reverse("gebaeude:melden")),
        "kopf": SCHLUESSEL_KOPF,
        "erlaubt": mark_safe(ablauf.dienste_text()),  # noqa: S308 – feste Werte aus dem Code
    })  # fmt: skip
    antwort = HttpResponse(text, content_type="text/plain; charset=utf-8")
    antwort["Content-Disposition"] = 'attachment; filename="bintafeln-home-assistant.yaml"'
    return antwort
