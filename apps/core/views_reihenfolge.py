"""Speichert die Reihenfolge einer Liste nach dem Verschieben im Browser (ADR 0224)."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseNotAllowed

from apps.core import reihenfolge


@login_required
def speichern(request, liste):
    # Erst das Recht, dann alles andere – eine unbekannte Liste verrät nichts
    if not reihenfolge.darf(request.user, liste):
        raise PermissionDenied
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    try:
        pks = [int(p) for p in request.POST.getlist("pk")]
    except ValueError:
        return HttpResponse("Ungültige Angaben.", status=400)
    reihenfolge.speichern(liste, pks)
    return HttpResponse(status=204)
