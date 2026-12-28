"""Seite „Übersetzungen“ (ADR 0290): der API-Schlüssel und der Stand aller eigenen Texte."""

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from apps.core import uebersetzungen
from apps.konten import rollen


@never_cache
@rollen.recht_erforderlich(*uebersetzungen.RECHTE)
def seite(request):
    from apps.antraege import uebersetzen
    from apps.antraege.forms import KiSchluesselForm
    from apps.antraege.models import AntragEinstellungen

    form = KiSchluesselForm(request.POST or None, instance=AntragEinstellungen.laden())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert.")
        return redirect("core:uebersetzungen")
    return render(request, "core/uebersetzungen.html", {
        "form": form, "stand": uebersetzen.schluessel_stand(),
        "bereiche": uebersetzungen.bereiche(request.user),
    })  # fmt: skip
