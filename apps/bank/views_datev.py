"""DATEV-Export für das Steuerbüro (ADR 0242): Einstellungen und Export mit Vorschau."""

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from apps.bank import datev
from apps.bank.forms_datev import DatevEinstellungenForm, DatevZuordnungForm, ZeitraumForm
from apps.bank.models import DatevEinstellungen
from apps.konten import rollen

mit_datev = rollen.recht_erforderlich("bank.datev")
VORSCHAU_HOECHSTENS = 300


@never_cache
@mit_datev
def einstellungen(request):
    e = DatevEinstellungen.laden()
    teil = request.POST.get("teil") if request.method == "POST" else ""
    if teil == "vorschlaege":
        anzahl = datev.vorschlaege_eintragen(e)
        messages.success(request, f"{anzahl} Vorschläge eingetragen." if anzahl
                         else "Es gab nichts einzutragen.")  # fmt: skip
        return redirect("bank:datev_einstellungen")
    form = DatevEinstellungenForm(request.POST if teil == "grund" else None, instance=e)
    zuordnung = DatevZuordnungForm(request.POST if teil == "zuordnung" else None)
    if teil == "grund" and form.is_valid():
        form.save()
        return redirect("bank:datev_einstellungen")
    if teil == "zuordnung" and zuordnung.is_valid():
        zuordnung.speichern()
        return redirect("bank:datev_einstellungen")
    return render(request, "bank/datev_einstellungen.html", {
        "form": form, "zuordnung": zuordnung, "vorschlaege": datev.VORSCHLAEGE.get(e.kontenrahmen),
        "kontenrahmen": e.get_kontenrahmen_display(),
    })  # fmt: skip


@never_cache
@mit_datev
def export(request):
    e = DatevEinstellungen.laden()
    form = ZeitraumForm(request.GET or None)
    ergebnis, fehler = None, ""
    if form.is_valid():
        try:
            ergebnis = datev.zusammenstellen(form.cleaned_data["von"], form.cleaned_data["bis"])
        except datev.DatevFehler as f:
            fehler = str(f)
    if ergebnis and request.GET.get("datei"):
        try:
            inhalt = datev.datei(ergebnis, request.user.get_username())
        except datev.DatevFehler as f:
            messages.error(request, str(f))
        else:
            antwort = HttpResponse(inhalt, content_type="text/csv; charset=windows-1252")
            name = datev.dateiname(ergebnis.von, ergebnis.bis)
            antwort["Content-Disposition"] = f'attachment; filename="{name}"'
            return antwort
    return render(request, "bank/datev.html", {
        "form": form, "ergebnis": ergebnis, "fehler": fehler, "fehlt": datev.bereit(e),
        "zeilen": ergebnis.zeilen[:VORSCHAU_HOECHSTENS] if ergebnis else [],
        "hoechstens": VORSCHAU_HOECHSTENS,
    })  # fmt: skip
