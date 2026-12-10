"""Seite „Einstellungen → Systemsteuerung → Notfall-Kopie“ (ADR 0270).

Nur auf einer Installation, auf der eine Notfall-Kopie eingerichtet ist: aus der Kopie die echte
Installation machen und zurück – ohne Konsole. Ausgeführt wird es vom Dienst ``updater``."""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import spiegel, update
from apps.konten import rollen
from apps.konten.views import nicht_in_demo

SATZ_ECHT = "Die Hauptinstallation ist ausgefallen oder wird nicht mehr benutzt."
SATZ_KOPIE = "Was hier inzwischen eingetragen wurde, darf verloren gehen."


def _nur_eingerichtet():
    if not spiegel.bereit():
        raise Http404


@never_cache
@rollen.recht_erforderlich("system.update")
def seite(request):
    _nur_eingerichtet()
    return render(request, "core/spiegel.html", {
        "kopie": spiegel.aktiv(),
        "s": spiegel.stand(),
        "auftrag": update.dienst_stand(spiegel.DIENST),
        "updater": update.stand().erreichbar,
        "satz": SATZ_ECHT if spiegel.aktiv() else SATZ_KOPIE,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("system.update")
@nicht_in_demo
def schalten(request):
    """Erst mit Häkchen und nach einer eigenen Rückfrage-Seite (zweimal ausdrücklich)."""
    _nur_eingerichtet()
    zur_kopie = not spiegel.aktiv()
    if request.POST.get("geprueft") != "ja":
        messages.error(request, "Bitte bestätigen Sie zuerst den Satz mit dem Häkchen.")
        return redirect("core:spiegel")
    if request.POST.get("sicher") != "ja":
        return render(request, "core/spiegel_sicher.html", {"zur_kopie": zur_kopie})
    try:
        spiegel.schalten(zur_kopie, request.user.get_full_name() or request.user.get_username())
        messages.success(
            request,
            "Der Auftrag ist erteilt. Die Dienste starten neu – das dauert ein bis zwei Minuten, "
            "danach bitte diese Seite neu laden.",
        )
    except update.UpdateFehler as fehler:
        messages.error(request, str(fehler))
    return redirect("core:spiegel")
