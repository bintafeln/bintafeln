"""Formulare zum Ausdrucken (ADR 0267): Übersicht und PDF je Formular; hochgeladene Formulare
(ADR 0268): herunterladen, hochladen, ändern, in den Papierkorb."""

from urllib.parse import quote

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import formulare, papierkorb, privatdateien
from apps.core.forms_formulare import FormularDateiForm
from apps.core.models import FormularDatei
from apps.core.pdf import pdf_antwort
from apps.konten import rollen


@rollen.recht_erforderlich(formulare.RECHT)
def liste(request):
    return render(request, "core/formulare.html", {
        "formulare": formulare.sichtbare(request.user),
        "hochgeladene": formulare.hochgeladene(request.user),
        "eingebaut": formulare.EINGEBAUT,
    })  # fmt: skip


@rollen.recht_erforderlich(formulare.RECHT)
def pdf(request, kennung):
    formular = formulare.finden(kennung)
    if formular is None:
        raise Http404
    if not formulare.darf(request.user, formular):
        raise PermissionDenied
    return pdf_antwort(formular.erzeugen(), f"{formular.kennung}.pdf")


# --- Hochgeladene Formulare (ADR 0268) ------------------------------------------------------


@never_cache
@rollen.recht_erforderlich(formulare.RECHT)
def datei(request, pk):
    eintrag = get_object_or_404(FormularDatei, pk=pk)
    if not formulare.darf_datei(request.user, eintrag):
        raise PermissionDenied
    inhalt = privatdateien.lesen(FormularDatei.ORDNER, eintrag.datei)
    if inhalt is None:
        raise Http404
    antwort = HttpResponse(inhalt, content_type=eintrag.typ)
    art = "inline" if eintrag.typ == "application/pdf" else "attachment"
    antwort["Content-Disposition"] = f"{art}; filename*=UTF-8''{quote(eintrag.dateiname)}"
    return antwort


def _speichern(request, eintrag):
    form = FormularDateiForm(request.POST or None, request.FILES or None, instance=eintrag)
    if request.method == "POST" and form.is_valid():
        neu = form.save(commit=False)
        if hochgeladen := form.cleaned_data.get("hochladen"):
            formulare.datei_ablegen(neu, hochgeladen, request.user.get_username())
        neu.save()
        form.save_m2m()
        if eintrag.pk is None or not request.headers.get("X-Requested-With"):
            messages.success(request, f"Formular „{neu.titel}“ gespeichert.")
        return redirect("core:formular_bearbeiten", neu.pk)
    return render(request, "core/formular_bearbeiten.html", {
        "form": form, "eintrag": eintrag, "ueberschriften": formulare.ueberschriften(),
    })  # fmt: skip


@rollen.recht_erforderlich(formulare.VERWALTEN)
def hochladen(request):
    return _speichern(request, FormularDatei())


@rollen.recht_erforderlich(formulare.VERWALTEN)
def bearbeiten(request, pk):
    return _speichern(request, get_object_or_404(FormularDatei, pk=pk))


@require_POST
@rollen.recht_erforderlich(formulare.VERWALTEN)
def loeschen(request, pk):
    eintrag = get_object_or_404(FormularDatei, pk=pk)
    papierkorb.loeschen(request.user, "Formular", eintrag.titel, eintrag,
                        recht=formulare.VERWALTEN)  # fmt: skip
    messages.success(request, f"Formular „{eintrag.titel}“ liegt im Papierkorb.")
    return redirect("core:formulare")
