"""Formulare zum Ausdrucken (ADR 0267): Übersicht und PDF je Formular."""

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render

from apps.core import formulare
from apps.core.pdf import pdf_antwort
from apps.konten import rollen


@rollen.recht_erforderlich(formulare.RECHT)
def liste(request):
    return render(request, "core/formulare.html",
                  {"formulare": formulare.sichtbare(request.user)})  # fmt: skip


@rollen.recht_erforderlich(formulare.RECHT)
def pdf(request, kennung):
    formular = formulare.finden(kennung)
    if formular is None:
        raise Http404
    if not formulare.darf(request.user, formular):
        raise PermissionDenied
    return pdf_antwort(formular.erzeugen(), f"{formular.kennung}.pdf")
