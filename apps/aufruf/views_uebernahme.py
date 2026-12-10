"""Kundenmonitor vorübergehend für eine andere Seite (ADR 0269): starten, steuern, zurückgeben
(angemeldet, mit dem Recht des Inhalts) und die Seite für den Monitor (nur mit dem Schlüssel des
Monitors, ohne Anmeldung)."""

import json
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.aufruf import uebernahme
from apps.aufruf.models import MonitorUebernahme
from apps.aufruf.views import stellen_fuer
from apps.aufruf.views_anzeige import _einstellungen
from apps.core import module


def _darf(ansicht):
    """Nur mit dem Recht zum Umschalten und dem Recht wenigstens eines Monitorinhalts – geprüft
    vor jeder Suche."""

    @wraps(ansicht)
    def pruefen(request, *args, **kwargs):
        if not any(uebernahme.darf(request.user, i) for i in module.monitorinhalte().values()):
            raise PermissionDenied("Dafür fehlt Ihnen das Recht.")
        return ansicht(request, *args, **kwargs)

    return pruefen


def _inhalt(request, kennung):
    """Der Monitorinhalt – nur mit dessen Recht (vor allem anderen geprüft)."""
    inhalt = module.monitorinhalte().get(kennung or "")
    if inhalt is None:
        raise Http404
    if not uebernahme.darf(request.user, inhalt):
        raise PermissionDenied("Dafür fehlt Ihnen das Recht.")
    return inhalt


@never_cache
@login_required
@_darf
def neu(request):
    """Monitor wählen und Dauer – und zweimal ausdrücklich bestätigen, dass gerade keine Ausgabe
    läuft: erst das Häkchen im Formular, dann die Rückfrage auf einer eigenen Seite. Erst danach
    zeigt der Monitor die Seite, bis die Zeit um ist."""
    quelle = request.POST if request.method == "POST" else request.GET
    inhalt = _inhalt(request, quelle.get("inhalt"))
    daten = uebernahme.daten_lesen(inhalt, quelle)
    stellen = list(stellen_fuer(request.user).order_by("name"))
    fehler, stelle, minuten = "", None, uebernahme.VORGABE_DAUER
    if request.method == "POST":
        stelle = next((s for s in stellen if str(s.pk) == request.POST.get("stelle")), None)
        try:
            minuten = int(request.POST.get("dauer", ""))
        except ValueError:
            minuten = 0
        laeuft = stelle is not None and uebernahme.ausgabe_laeuft(stelle)
        if stelle is None:
            fehler = "Bitte einen Monitor wählen."
        elif minuten not in dict(uebernahme.DAUERN):
            fehler = "Bitte eine Dauer wählen."
        elif request.POST.get("geprueft") != "ja":
            fehler = (
                "Bitte bestätigen Sie, dass an dieser Ausgabestelle gerade keine Ausgabe läuft."
            )
        elif laeuft and request.POST.get("trotzdem") != "ja":
            fehler = (f"An der Ausgabestelle „{stelle.name}“ läuft gerade der Aufruf. Die Kunden "
                      "sähen statt ihrer Nummern diese Seite. Umschalten geht nur, wenn Sie das "
                      "unten ausdrücklich bestätigen.")  # fmt: skip
        elif request.POST.get("sicher") != "ja":
            return render(request, "aufruf/uebernahme_sicher.html", {
                "inhalt": inhalt, "daten": daten, "stelle": stelle, "minuten": minuten,
                "dauer": dict(uebernahme.DAUERN)[minuten], "laeuft": laeuft,
                "zurueck": inhalt.zurueck(daten),
            })  # fmt: skip
        else:
            u = uebernahme.starten(stelle, inhalt, daten, minuten, request.user)
            messages.success(request, f"Der Monitor „{stelle.name}“ zeigt gleich „{inhalt.titel}“ "
                                      f"– bis {timezone.localtime(u.bis):%H:%M} Uhr.")  # fmt: skip
            return redirect(inhalt.zurueck(daten))
    belegt = {u.ausgabestelle_id: u for u in uebernahme.laufend()}
    return render(request, "aufruf/uebernahme_neu.html", {
        "inhalt": inhalt, "daten": daten, "dauern": uebernahme.DAUERN, "vorgabe": minuten,
        "stellen": [(s, belegt.get(s.pk), uebernahme.ausgabe_laeuft(s)) for s in stellen],
        "gewaehlt": stelle, "fehler": fehler, "zurueck": inhalt.zurueck(daten),
        "laeuft_irgendwo": any(uebernahme.ausgabe_laeuft(s) for s in stellen),
    })  # fmt: skip


@never_cache
@login_required
@require_POST
@_darf
def ende(request, pk):
    """„Monitor zurückgeben“: er zeigt gleich wieder den Aufruf."""
    u = get_object_or_404(MonitorUebernahme, pk=pk)
    inhalt = _inhalt(request, u.inhalt)
    if not stellen_fuer(request.user).filter(pk=u.ausgabestelle_id).exists():
        raise PermissionDenied("Sie sind dieser Ausgabestelle nicht zugeordnet.")
    uebernahme.beenden(u)
    messages.success(request, f"Der Monitor „{u.ausgabestelle.name}“ zeigt wieder den Aufruf.")
    ziel = request.POST.get("zurueck", "")
    if not url_has_allowed_host_and_scheme(ziel, {request.get_host()}, request.is_secure()):
        ziel = inhalt.zurueck(u.daten)
    return redirect(ziel)


@never_cache
@login_required
@require_POST
@_darf
def folgen(request):
    """Die steuernde Seite meldet Folie und Schritt (JSON); die Monitore holen sie sich ab."""
    try:
        angaben = json.loads(request.body or b"{}")
    except ValueError:
        angaben = None
    if not isinstance(angaben, dict):
        return JsonResponse({"error": "Keine gültigen Daten"}, status=400)
    inhalt = _inhalt(request, angaben.get("inhalt"))
    daten = uebernahme.daten_lesen(inhalt, angaben.get("daten") or {})
    try:
        anzahl = uebernahme.folgen(
            inhalt, daten, angaben.get("folie", 0), angaben.get("schritt", 0)
        )
    except (TypeError, ValueError):
        return JsonResponse({"error": "Keine gültigen Daten"}, status=400)
    return JsonResponse({"monitore": anzahl})


# --- Am Monitor: ohne Anmeldung, nur mit dem Schlüssel des Monitors -----------------------------


@never_cache
def anzeige(request, schluessel):
    e = _einstellungen(schluessel)
    u = uebernahme.von_stelle(e.ausgabestelle)
    inhalt = module.monitorinhalte().get(u.inhalt) if u else None
    if inhalt is None:
        return redirect("aufruf:monitor", schluessel)
    return inhalt.seite(request, u.daten, reverse("aufruf:uebernahme_stand", args=[schluessel]))


@never_cache
def stand(request, schluessel):
    """Was der Monitor gerade zeigen soll; ohne laufende Übernahme zurück zum Aufruf."""
    e = _einstellungen(schluessel)
    u = uebernahme.von_stelle(e.ausgabestelle)
    if u is None:
        return JsonResponse(
            {"aktiv": False, "zurueck": reverse("aufruf:monitor", args=[schluessel])}
        )
    return JsonResponse({"aktiv": True, "folie": u.folie, "schritt": u.schritt})
