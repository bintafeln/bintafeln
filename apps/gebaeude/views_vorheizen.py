"""Seite „Gebäude → Räume heizen“ (ADR 0252): jetzt vorheizen; planen, ändern, löschen."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import papierkorb
from apps.gebaeude import ablauf, vorheizen
from apps.gebaeude.forms import VorheizenForm
from apps.gebaeude.models import GebaeudeEinstellungen, Vorheizen
from apps.konten import rollen

RECHT = "gebaeude.vorheizen"


def _kontext(request, form):
    jetzt = timezone.now()
    e = GebaeudeEinstellungen.laden()
    aussen, quelle = vorheizen.messung(jetzt, e)
    minuten = vorheizen.vorlauf(aussen, e)
    plaene = list(Vorheizen.objects.prefetch_related("heizkoerper", "schalter")
                  .select_related("angelegt_von"))  # fmt: skip
    for p in plaene:
        p.stand = vorheizen.stand(p, jetzt, minuten)
    plaene.sort(key=lambda p: (p.stand["ankunft"] is None, p.stand["ankunft"] or jetzt, p.pk))
    return {
        "form": form, "plaene": plaene, "aussen": aussen, "minuten": minuten, "e": e,
        "quelle": quelle,
        "fuehler": e.aussen_fuehler, "verbunden": ablauf.verbunden(),
        "darf_einrichten": rollen.hat_recht(request.user, "gebaeude.einrichten"),
        "eingerichtet": vorheizen.eingerichtet(),
    }  # fmt: skip


@never_cache
@rollen.recht_erforderlich(RECHT)
def jetzt(request):
    """Die einfache Seite: je Raum ein Knopf, der sofort auf die Komforttemperatur heizt."""
    if request.method == "POST" and "absenken" in request.POST:
        fehler = vorheizen.alle_absenken(request.user)
        if fehler:
            messages.error(request, "Nicht alles ließ sich schalten: " + "; ".join(fehler))
        else:
            messages.success(request, "Alle Räume werden abgesenkt.")
        return redirect("gebaeude:vorheizen_jetzt")
    if request.method == "POST":
        raum = request.POST.get("raum", "")
        try:
            fehler = vorheizen.jetzt_heizen(raum, request.user)
        except ablauf.GebaeudeFehler as f:
            messages.error(request, str(f))
        else:
            if fehler:
                messages.error(request, "Nicht alles ließ sich schalten: " + "; ".join(fehler))
            else:
                messages.success(request, f"„{raum}“ wird jetzt vorgeheizt.")
        return redirect("gebaeude:vorheizen_jetzt")
    e = GebaeudeEinstellungen.laden()
    kontext = {
        "raeume": vorheizen.raeume(e), "grad": e.komfort_grad, "absenk": e.absenk_grad,
        "verbunden": ablauf.verbunden(),
        "darf_einrichten": rollen.hat_recht(request.user, "gebaeude.einrichten"),
        "gemeldet": vorheizen.gemeldete(), "freigegeben": vorheizen.freigegebene(),
        "gewaehlt": bool(vorheizen.gewaehlte_raeume(e)),
    }  # fmt: skip
    if request.headers.get("HX-Request"):  # die Kacheln erneuern sich von selbst
        return render(request, "gebaeude/_vorheizen_raeume.html", kontext)
    return render(request, "gebaeude/vorheizen_jetzt.html", kontext)


@never_cache
@rollen.recht_erforderlich(RECHT)
def liste(request):
    """Geplante Vorheizungen und darunter ein neuer Plan."""
    form = VorheizenForm(request.POST or None, prefix="neu")
    if request.method == "POST" and form.is_valid():
        plan = form.save(commit=False)
        plan.angelegt_von = request.user
        plan.save()
        form.save_m2m()
        messages.success(request, f"Vorheizen „{plan}“ angelegt.")
        return redirect("gebaeude:vorheizen")
    return render(request, "gebaeude/vorheizen.html", _kontext(request, form))


@never_cache
@rollen.recht_erforderlich(RECHT)
def bearbeiten(request, pk):
    plan = get_object_or_404(Vorheizen, pk=pk)
    form = VorheizenForm(request.POST or None, instance=plan)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert.")
        return redirect("gebaeude:vorheizen_bearbeiten", pk=plan.pk)
    stand = vorheizen.stand(plan)
    return render(request, "gebaeude/vorheizen_bearbeiten.html",
                  {"form": form, "plan": plan, "stand": stand})  # fmt: skip


@require_POST
@rollen.recht_erforderlich(RECHT)
def loeschen(request, pk):
    plan = get_object_or_404(Vorheizen, pk=pk)
    papierkorb.loeschen(request.user, "Vorheizen", str(plan), plan, recht=RECHT)
    messages.success(request, f"„{plan}“ ist im Papierkorb.")
    return redirect("gebaeude:vorheizen")
