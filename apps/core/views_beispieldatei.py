"""Beispieldatei zu einer Einlese-Seite herunterladen (``apps.core.beispieldatei``)."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse

from apps.core import beispieldatei


@login_required
def herunterladen(request, kennung):
    # erst das Recht, dann die Datei: Eine unbekannte Kennung verrät nichts (ADR 0065)
    if not beispieldatei.darf(request.user, kennung):
        raise PermissionDenied
    b = beispieldatei.beispiel(kennung)
    endung = b.dateiname.rsplit(".", 1)[-1]
    antwort = HttpResponse(b.erzeugen(), content_type=beispieldatei.MIME[endung])
    antwort["Content-Disposition"] = f'attachment; filename="{b.dateiname}"'
    return antwort
