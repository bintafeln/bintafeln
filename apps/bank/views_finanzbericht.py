"""Finanzbericht für die Jahreshauptversammlung (ADR 0263): vorbereiten, als Präsentation im
Browser zeigen und als PDF."""

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from apps.bank import finanzbericht
from apps.bank.forms import FinanzberichtForm
from apps.bank.models import FinanzberichtEinstellungen
from apps.core.pdf import pdf_antwort
from apps.konten import rollen


def _jahr(request) -> int:
    jahre = finanzbericht.jahre()
    try:
        jahr = int(request.GET.get("jahr", ""))
    except ValueError:
        jahr = finanzbericht.vorgabe_jahr()
    return jahr if 2000 <= jahr <= max(jahre) else finanzbericht.vorgabe_jahr()


@never_cache
@rollen.recht_erforderlich("bank.finanzbericht")
def vorbereiten(request):
    jahr = _jahr(request)
    form = FinanzberichtForm(request.POST or None, instance=FinanzberichtEinstellungen.laden())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert.")
        return redirect(reverse("bank:finanzbericht") + f"?jahr={jahr}")
    return render(request, "bank/finanzbericht_vorbereiten.html", {
        "form": form, "jahr": jahr, "jahre": finanzbericht.jahre(),
        "bericht": finanzbericht.bericht(jahr),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("bank.finanzbericht")
def praesentation(request):
    jahr = _jahr(request)
    return render(request, "bank/finanzbericht.html", {
        "bericht": finanzbericht.bericht(jahr),
        "jahre": finanzbericht.jahre(),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("bank.finanzbericht")
def pdf(request):
    jahr = _jahr(request)
    inhalt = finanzbericht.pdf(finanzbericht.bericht(jahr))
    return pdf_antwort(inhalt, f"finanzbericht-{jahr}.pdf")
