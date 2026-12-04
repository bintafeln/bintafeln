"""Touren bei einer Schließzeit übernehmen (ADR 0234). Der Abschnitt steht unter der Schließzeit
(``modul.eintrag_seite``); hier kommt nur das Absenden an."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.ausgabe.models import Schliesszeit
from apps.konten import rollen
from apps.touren import schliessung


@require_POST
@rollen.recht_erforderlich("touren.planen")
def uebernehmen(request, pk):
    s = get_object_or_404(Schliesszeit, pk=pk)
    wahl = {}
    for z in schliessung.betroffene(s):
        wahl[z["tour"].pk] = request.POST.get(f"tour-{z['tour'].pk}", schliessung.FAEHRT)
    anzahl = schliessung.speichern(s, wahl, request.user.get_username())
    if anzahl:
        messages.success(request, f"Übernommen: {anzahl} Tour(en) betroffen. Die Mannschaft "
                         "bekommt bis zu zwei Wochen vorher eine Nachricht.")  # fmt: skip
    else:
        messages.success(request, "Übernommen: alle Touren fahren normal.")
    return redirect(reverse("kunden:listeneintrag", args=["schliesszeiten", s.pk])
                    + "#touren-schliessung")  # fmt: skip
