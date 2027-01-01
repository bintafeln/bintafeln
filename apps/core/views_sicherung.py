"""Sicherungen in der Oberfläche: Sofort-Sicherung und Sicherungsaufträge (ADR 0042).

Die Oberfläche speichert nur Aufträge und Anforderungen; ausgeführt werden sie vom Dienst
"backup", der die Tabelle alle 15 Sekunden liest und den Stand zurückschreibt.
"""

import base64

from django.contrib import messages
from django.http import Http404, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import fernsicherung, sicherung, sicherungsschluessel, spiegel, update
from apps.core.forms import FernsicherungForm, SicherungsAuftragForm
from apps.core.models import Fernsicherung, SicherungsAuftrag, SicherungsDienst
from apps.konten import rollen
from apps.konten.views import nicht_in_demo


def _kontext():
    auftraege = list(SicherungsAuftrag.objects.all())
    schalten = update.dienst_stand("schluessel")
    return {
        "auftraege": auftraege,
        "dienst": sicherung.dienst_status(),
        # Solange etwas läuft oder angefordert ist, lädt sich die Liste alle 5 Sekunden neu
        "beschaeftigt": any(a.laeuft_seit or a.angefordert_am for a in auftraege)
        or schalten.beschaeftigt,
        "schalten": schalten,
        "kopie": spiegel.aktiv(),
        "staende": sicherung.staende(),
    }


@never_cache
@rollen.recht_erforderlich("system.sicherung")
def seite(request):
    if request.headers.get("HX-Request"):
        return render(request, "core/_sicherungen_liste.html", _kontext())
    fern = Fernsicherung.laden()
    return render(request, "core/sicherungen.html", {
        **_kontext(), "fern_form": FernsicherungForm(),
        "fern_eingerichtet": fern.eingerichtet, "fern_remotes": fern.remotes(),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("system.sicherung")
@nicht_in_demo
def fernablage(request):
    """rclone-Konfiguration für Sicherungen außer Haus speichern (ADR 0106)."""
    form = FernsicherungForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        form.speichern()
        fernsicherung.schreiben()  # entschlüsselt für den Dienst backup bereitstellen
        messages.success(request, "Fernablage gespeichert.")
        return redirect("core:sicherungen")
    fern = Fernsicherung.laden()
    return render(request, "core/sicherungen.html", {
        **_kontext(), "fern_form": form,
        "fern_eingerichtet": fern.eingerichtet, "fern_remotes": fern.remotes(),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("system.sicherung")
@nicht_in_demo
def auftrag(request, pk=None):
    a = get_object_or_404(SicherungsAuftrag, pk=pk) if pk else SicherungsAuftrag(uhrzeit="22:00")
    form = SicherungsAuftragForm(
        request.POST or None, instance=a, ziele=SicherungsDienst.laden().ziele_liste()
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Sicherungsauftrag „{a.name}“ gespeichert.")
        return redirect("core:sicherungen")
    return render(request, "core/sicherungsauftrag.html", {"form": form, "a": a})


@require_POST
@rollen.recht_erforderlich("system.sicherung")
@nicht_in_demo
def loeschen(request, pk):
    a = get_object_or_404(SicherungsAuftrag, pk=pk, standard=False)
    a.delete()
    messages.success(request, f"Sicherungsauftrag „{a.name}“ gelöscht. Vorhandene Sicherungen am "
                              "Ziel bleiben erhalten.")  # fmt: skip
    return redirect("core:sicherungen")


@require_POST
@rollen.recht_erforderlich("system.sicherung")
@nicht_in_demo
def jetzt(request, pk):
    a = get_object_or_404(SicherungsAuftrag, pk=pk)
    sicherung.anfordern(a, request.user.get_username())
    messages.success(request, f"Sicherung „{a.name}“ angefordert. Sie startet in wenigen Sekunden.")
    return redirect("core:sicherungen")


@never_cache
@rollen.recht_erforderlich("system.sicherung")
@nicht_in_demo
def einrichten(request):
    """Sicherungsschlüssel im Browser erzeugen (ADR 0297): erklären, einmal zeigen, prüfen, ob er
    aufbewahrt wurde, und erst dann auf dem Server eintragen lassen."""
    if (
        sicherung.dienst_status().schluessel_ok
        or spiegel.aktiv()
        or update.dienst_stand("schluessel").beschaeftigt
    ):
        return redirect("core:sicherungen")
    vorlage = "core/sicherung_einrichten.html"
    if request.method == "POST" and "erzeugen" in request.POST:
        privat, oeffentlich = sicherungsschluessel.erzeugen()
        request.session[sicherungsschluessel.SITZUNG] = {
            "oeffentlich": oeffentlich,
            "ende": privat[-sicherungsschluessel.ENDE :],
        }
        return render(request, vorlage, {
            "schritt": "zeigen", "privat": privat,
            "pdf": base64.b64encode(sicherungsschluessel.blatt(privat)).decode(),
            "text": base64.b64encode(f"{privat}\n".encode()).decode(),
        })  # fmt: skip
    offen = request.session.get(sicherungsschluessel.SITZUNG)
    fehler = ""
    if request.method == "POST" and offen:
        ende = request.POST.get("ende", "").strip().upper()
        if ende != offen["ende"]:
            fehler = "Diese Zeichen passen nicht zu dem Schlüssel, der zuletzt angezeigt wurde."
        else:
            try:
                update.dienst_schalten(
                    "schluessel", True, request.user.get_username(), offen["oeffentlich"]
                )
            except update.UpdateFehler as e:
                fehler = str(e)
            else:
                del request.session[sicherungsschluessel.SITZUNG]
                messages.success(
                    request,
                    "Der Schlüssel wird eingetragen, danach startet die erste Sicherung. "
                    "Das dauert einen Moment.",
                )
                return redirect("core:sicherungen")
    pruefen = bool(offen) and (request.method == "POST" or "pruefen" in request.GET)
    return render(request, vorlage, {
        "schritt": "pruefen" if pruefen else "start", "fehler": fehler,
        "anzahl": sicherungsschluessel.ENDE, "updater": update.stand().erreichbar,
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("system.sicherung")
@nicht_in_demo
def herunterladen(request, name):
    """Eine Sicherung des Servers als ZIP-Datei; der Inhalt bleibt verschlüsselt."""
    stuecke = sicherung.als_zip(name)
    if stuecke is None:
        raise Http404
    antwort = StreamingHttpResponse(stuecke, content_type="application/zip")
    antwort["Content-Disposition"] = f'attachment; filename="bintafeln-sicherung-{name}.zip"'
    return antwort
