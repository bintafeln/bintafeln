"""Anordnung der Abschnitte einer Seite speichern oder zurücksetzen (ADR 0225).

Gilt nur für das eigene Konto; deshalb genügt die Anmeldung (wie „Spalten wählen“)."""

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from apps.core import anordnung


@login_required
def speichern(request, seite):
    if not anordnung.bekannt(seite):
        raise Http404
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if request.POST.get("zuruecksetzen"):
        anordnung.speichern(request.user, seite, None)
        auch = request.POST.get("auch", "")  # die Kacheln derselben Seite
        if anordnung.bekannt(auch):
            anordnung.speichern(request.user, auch, None)
        weiter = request.POST.get("weiter", "")
        if not url_has_allowed_host_and_scheme(weiter, {request.get_host()},
                                               request.is_secure()):  # fmt: skip
            weiter = "/"
        return redirect(weiter)
    anordnung.speichern(request.user, seite, request.POST.getlist("id"))
    return HttpResponse(status=204)
