"""Eine Seite auf einem anderen Bildschirm zeigen (ADR 0271): Link erzeugen, zeigen, steuern
und beenden (angemeldet, mit dem Recht des Inhalts) und die Seite für den Bildschirm selbst
(ohne Anmeldung, nur mit dem Code im Link)."""

import json
from functools import wraps

import segno
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import bildschirmlink, module
from apps.core.models import BildschirmLink


def _darf(ansicht):
    """Nur mit dem Recht wenigstens eines Inhalts – geprüft vor jeder Suche."""

    @wraps(ansicht)
    def pruefen(request, *args, **kwargs):
        if not any(bildschirmlink.darf(request.user, i) for i in module.monitorinhalte().values()):
            raise PermissionDenied("Dafür fehlt Ihnen das Recht.")
        return ansicht(request, *args, **kwargs)

    return pruefen


def _inhalt(request, kennung):
    """Der Inhalt – nur mit dessen Recht (vor allem anderen geprüft)."""
    inhalt = module.monitorinhalte().get(kennung or "")
    if inhalt is None:
        raise Http404
    if not bildschirmlink.darf(request.user, inhalt):
        raise PermissionDenied("Dafür fehlt Ihnen das Recht.")
    return inhalt


@never_cache
@login_required
@_darf
def neu(request):
    """Dauer wählen und den Link erzeugen; danach zeigt die nächste Seite Link und QR-Code."""
    quelle = request.POST if request.method == "POST" else request.GET
    inhalt = _inhalt(request, quelle.get("inhalt"))
    daten = bildschirmlink.daten_lesen(inhalt, quelle)
    fehler, minuten = "", bildschirmlink.VORGABE_DAUER
    if request.method == "POST":
        try:
            minuten = int(request.POST.get("dauer", ""))
        except ValueError:
            minuten = 0
        if minuten not in dict(bildschirmlink.DAUERN):
            fehler, minuten = "Bitte eine Dauer wählen.", bildschirmlink.VORGABE_DAUER
        else:
            b = bildschirmlink.starten(inhalt, daten, minuten, request.user)
            return redirect("core:bildschirm_link", b.pk)
    return render(request, "core/bildschirm_neu.html", {
        "inhalt": inhalt, "daten": daten, "dauern": bildschirmlink.DAUERN, "vorgabe": minuten,
        "fehler": fehler, "zurueck": inhalt.zurueck(daten),
        "laeuft": bool(bildschirmlink.zum_inhalt(inhalt, daten)),
    })  # fmt: skip


@never_cache
@login_required
@_darf
def link(request, pk):
    """Link und QR-Code zum Öffnen auf dem anderen Bildschirm."""
    b = get_object_or_404(BildschirmLink, pk=pk)
    inhalt = _inhalt(request, b.inhalt)
    if not b.aktiv:
        messages.info(request, "Dieser Link ist abgelaufen. Bitte einen neuen erzeugen.")
        return redirect(inhalt.zurueck(b.daten))
    adresse = bildschirmlink.adresse(request, b)
    return render(request, "core/bildschirm_link.html", {
        "b": b, "inhalt": inhalt, "adresse": adresse, "rest": bildschirmlink.rest(b),
        "zurueck": inhalt.zurueck(b.daten),
        "qr": segno.make(adresse, error="m").svg_inline(
            scale=6, omitsize=True, title="QR-Code: Link für den anderen Bildschirm"
        ),
    })  # fmt: skip


@never_cache
@login_required
@require_POST
@_darf
def ende(request, pk):
    """„Beenden“: der andere Bildschirm zeigt gleich nichts mehr, der Link ist wertlos."""
    b = get_object_or_404(BildschirmLink, pk=pk)
    inhalt = _inhalt(request, b.inhalt)
    bildschirmlink.beenden(b)
    messages.success(request, "Der andere Bildschirm zeigt die Seite nicht mehr.")
    ziel = request.POST.get("zurueck", "")
    if not url_has_allowed_host_and_scheme(ziel, {request.get_host()}, request.is_secure()):
        ziel = inhalt.zurueck(b.daten)
    return redirect(ziel)


@never_cache
@login_required
@require_POST
@_darf
def folgen(request):
    """Die steuernde Seite meldet Folie und Schritt (JSON); die Bildschirme holen sie sich ab."""
    try:
        angaben = json.loads(request.body or b"{}")
    except ValueError:
        angaben = None
    if not isinstance(angaben, dict):
        return JsonResponse({"error": "Keine gültigen Daten"}, status=400)
    inhalt = _inhalt(request, angaben.get("inhalt"))
    daten = bildschirmlink.daten_lesen(inhalt, angaben.get("daten") or {})
    try:
        anzahl = bildschirmlink.folgen(
            inhalt, daten, angaben.get("folie", 0), angaben.get("schritt", 0)
        )
    except (TypeError, ValueError):
        return JsonResponse({"error": "Keine gültigen Daten"}, status=400)
    return JsonResponse({"bildschirme": anzahl})


# --- Am anderen Bildschirm: ohne Anmeldung, nur mit dem Code im Link ----------------------------


@never_cache
def anzeige(request, code):
    """Die Seite für den Bildschirm; nach dem Ende (oder mit falschem Code) nur ein Hinweis."""
    b = bildschirmlink.zum_code(code)
    inhalt = module.monitorinhalte().get(b.inhalt) if b else None
    if inhalt is None:
        return render(request, "core/bildschirm_ende.html", status=410)
    return inhalt.seite(request, b.daten, reverse("core:bildschirm_stand", args=[b.code]))


@never_cache
def stand(request, code):
    """Was der Bildschirm gerade zeigen soll; nach dem Ende zurück zur Hinweisseite."""
    b = bildschirmlink.zum_code(code)
    if b is None:
        return JsonResponse({"aktiv": False, "zurueck": reverse("core:bildschirm", args=[code])})
    return JsonResponse({"aktiv": True, "folie": b.folie, "schritt": b.schritt})
