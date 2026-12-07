import json
import re
from pathlib import Path

from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.anrufbeantworter import ablauf
from apps.anrufbeantworter.forms import EinstellungenForm
from apps.anrufbeantworter.models import AnrufbeantworterEinstellungen, Nachricht
from apps.konten import rollen
from apps.konten.views import nicht_in_demo

SCHLUESSEL_KOPF = "X-Bintafeln-Schluessel"
SITZUNG = "anrufbeantworter_schluessel"  # der neue Schlüssel, einmal zum Abschreiben
PROGRAMM = Path(__file__).parent / "home_assistant" / "bintafeln_anrufbeantworter.py"


@never_cache
@rollen.recht_erforderlich("anrufbeantworter.hoeren")
def liste(request):
    nachrichten = Nachricht.objects.all()
    if request.GET.get("nur") == "neu":
        nachrichten = nachrichten.filter(gehoert_am__isnull=True)
    return render(request, "anrufbeantworter/liste.html", {
        "nachrichten": nachrichten,
        "nur_neue": request.GET.get("nur") == "neu",
        "e": AnrufbeantworterEinstellungen.laden(),
        "verbunden": ablauf.verbunden(),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("anrufbeantworter.hoeren")
def aufnahme(request, pk):
    """Die Aufnahme zum Anhören – mit Teilabrufen (Range), sonst spielt Safari nichts ab."""
    nachricht = get_object_or_404(Nachricht, pk=pk)
    inhalt = ablauf.aufnahme(nachricht)
    if inhalt is None:
        raise Http404("Keine lesbare Aufnahme.")
    typ = nachricht.datei_typ or "application/octet-stream"
    status, anfang, ende = 200, 0, len(inhalt) - 1
    bereich = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("Range", ""))
    if bereich and (bereich[1] or bereich[2]):
        if bereich[1]:
            anfang = int(bereich[1])
            ende = min(int(bereich[2]), ende) if bereich[2] else ende
        else:  # die letzten n Bytes
            anfang = max(0, len(inhalt) - int(bereich[2]))
        if anfang > ende:
            antwort = HttpResponse(status=416)
            antwort["Content-Range"] = f"bytes */{len(inhalt)}"
            return antwort
        status = 206
    antwort = HttpResponse(inhalt[anfang : ende + 1], content_type=typ, status=status)
    if status == 206:
        antwort["Content-Range"] = f"bytes {anfang}-{ende}/{len(inhalt)}"
    antwort["Accept-Ranges"] = "bytes"
    endung = {"audio/wav": "wav", "audio/mpeg": "mp3", "audio/ogg": "ogg"}.get(typ, "bin")
    art = "inline" if nachricht.abspielbar else "attachment"
    antwort["Content-Disposition"] = f'{art}; filename="nachricht-{nachricht.pk}.{endung}"'
    antwort["X-Content-Type-Options"] = "nosniff"
    return antwort


@require_POST
@rollen.recht_erforderlich("anrufbeantworter.hoeren")
def gehoert(request, pk):
    nachricht = get_object_or_404(Nachricht, pk=pk)
    nachricht.gehoert_am = None if nachricht.gehoert_am else timezone.now()
    nachricht.save(update_fields=["gehoert_am"])
    return redirect(reverse("anrufbeantworter:liste") + f"#nachricht-{nachricht.pk}")


@require_POST
@rollen.recht_erforderlich("anrufbeantworter.loeschen")
def loeschen(request, pk):
    nachricht = get_object_or_404(Nachricht, pk=pk)
    ablauf.loeschen(request.user, nachricht)
    messages.success(request, "Die Nachricht liegt im Papierkorb.")
    return redirect("anrufbeantworter:liste")


@never_cache
@rollen.recht_erforderlich("anrufbeantworter.einrichten")
def einrichten(request):
    e = AnrufbeantworterEinstellungen.laden()
    if request.method == "POST" and "schluessel" in request.POST:
        return _schluessel(request)
    form = EinstellungenForm(request.POST or None, instance=e)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("anrufbeantworter:einrichten")
    return render(request, "anrufbeantworter/einrichten.html", {
        "e": e,
        "form": form,
        "verbunden": ablauf.verbunden(),
        "neuer_schluessel": request.session.pop(SITZUNG, ""),
    })  # fmt: skip


@nicht_in_demo
def _schluessel(request):
    if request.POST["schluessel"] == "sperren":
        ablauf.schluessel_sperren()
        messages.success(request, "Der Schlüssel ist gesperrt. Home Assistant kann keine "
                         "Nachrichten mehr schicken, bis ein neuer eingetragen ist.")  # fmt: skip
    else:
        request.session[SITZUNG] = ablauf.schluessel_neu()
    return redirect(reverse("anrufbeantworter:einrichten") + "#verbindung")


def _datei(text: str, name: str, typ: str = "text/plain") -> HttpResponse:
    antwort = HttpResponse(text, content_type=f"{typ}; charset=utf-8")
    antwort["Content-Disposition"] = f'attachment; filename="{name}"'
    return antwort


@rollen.recht_erforderlich("anrufbeantworter.einrichten")
def vorlage_yaml(request):
    """Ergänzung der configuration.yaml von Home Assistant – ohne Schlüssel."""
    return _datei(render_to_string("anrufbeantworter/home_assistant.yaml"),
                  "bintafeln-anrufbeantworter.yaml")  # fmt: skip


@rollen.recht_erforderlich("anrufbeantworter.einrichten")
def vorlage_ini(request):
    """Vorlage der Angaben für das Hilfsprogramm – die Adresse dieser Installation steht schon
    drin, Schlüssel und Passwort trägt die Tafel nur in Home Assistant ein."""
    adresse = request.build_absolute_uri("/").rstrip("/")
    return _datei(render_to_string("anrufbeantworter/bintafeln_anrufbeantworter.ini",
                                   {"adresse": adresse}),
                  "bintafeln_anrufbeantworter.ini")  # fmt: skip


@rollen.recht_erforderlich("anrufbeantworter.einrichten")
def programm(request):
    return _datei(PROGRAMM.read_text(encoding="utf-8"), "bintafeln_anrufbeantworter.py",
                  "text/x-python")  # fmt: skip


def _schluessel_fehlt(request):
    if ablauf.schluessel_gilt(request.headers.get(SCHLUESSEL_KOPF, "")):
        return None
    return JsonResponse({"fehler": "Schlüssel fehlt oder ist falsch."}, status=403)


@csrf_exempt
@require_POST
def melden(request):
    """Home Assistant meldet die Liste der Nachrichten – ohne Anmeldung, nur mit dem Schlüssel."""
    if (fehler := _schluessel_fehlt(request)) is not None:
        return fehler
    try:
        daten = json.loads(request.body or b"{}") if len(request.body) <= 512_000 else None
    except ValueError:
        daten = None
    zeilen = daten.get("nachrichten") if isinstance(daten, dict) else None
    if not isinstance(zeilen, list):
        return JsonResponse({"fehler": 'Erwartet wird {"nachrichten": [...]}.'}, status=400)
    return JsonResponse({"fehlen": ablauf.melden(zeilen)})


@csrf_exempt
@require_POST
def aufnahme_hochladen(request):
    """Home Assistant schickt die Aufnahme einer gemeldeten Nachricht."""
    if (fehler := _schluessel_fehlt(request)) is not None:
        return fehler
    datei = request.FILES.get("aufnahme")
    if datei is None:
        return JsonResponse({"fehler": "Die Aufnahme fehlt."}, status=400)
    if datei.size > ablauf.AUFNAHME_MB * 1024 * 1024:
        return JsonResponse({"fehler": f"Größer als {ablauf.AUFNAHME_MB} MB."}, status=400)
    try:
        ablauf.aufnahme_ablegen(request.POST.get("kennung", ""), datei.read())
    except ablauf.AufnahmeFehler as f:
        return JsonResponse({"fehler": str(f)}, status=400)
    return JsonResponse({"ok": True})
