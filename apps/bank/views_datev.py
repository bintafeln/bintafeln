"""DATEV-Export für das Steuerbüro (ADR 0242): Einstellungen und Export mit Vorschau."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.bank import datev, datev_belege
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
        "form": form, "zuordnung": zuordnung, "vorschlaege": datev.vorschlaege(e),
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
    if ergebnis and request.GET.get("belege"):
        # die Belege zu den Buchungen des Zeitraums als ZIP – auch wenn noch ein Konto fehlt
        inhalt, anzahl, _ = datev_belege.archiv(ergebnis)
        if not anzahl:
            messages.error(request, "Zu den Buchungen dieses Zeitraums gibt es keine Belege.")
        else:
            antwort = HttpResponse(inhalt, content_type="application/zip")
            name = datev_belege.dateiname(ergebnis)
            antwort["Content-Disposition"] = f'attachment; filename="{name}"'
            return antwort
    return render(request, "bank/datev.html", {
        "form": form, "ergebnis": ergebnis, "fehler": fehler, "fehlt": datev.bereit(e),
        "belege": datev_belege.uebersicht(ergebnis) if ergebnis else None,
        "zeilen": ergebnis.zeilen[:VORSCHAU_HOECHSTENS] if ergebnis else [],
        "hoechstens": VORSCHAU_HOECHSTENS,
    })  # fmt: skip


# --- Kontenliste und Zuordnung (ADR 0243) ---

SITZUNG_STAPEL = "bank_datev_stapel"


def _vorschlaege_anwenden(request, liste) -> int:
    """Die abgehakten Vorschläge übernehmen; das Konto lässt sich vorher in der Zeile ändern."""
    from apps.bank import datev_lernen

    anzahl = 0
    for i, v in enumerate(liste):
        if str(i) in request.POST.getlist("wahl") and request.POST.get(f"kennung_{i}") == v.kennung:
            konto = request.POST.get(f"konto_{i}") or v.konto
            if datev_lernen.anwenden(v.kennung, konto, request.user.get_username()):
                anzahl += 1
    return anzahl


def _stapel(request) -> dict | None:
    from apps.bank import datev_konten

    daten = request.session.get(SITZUNG_STAPEL)
    if not daten:
        return None
    return {**daten, "vorschlaege": [datev_konten.Vorschlag(**v) for v in daten["vorschlaege"]]}


@never_cache
@mit_datev
def konten(request):
    """Kontenliste einlesen, von Hand ergänzen, entfernen; Zuordnung vorschlagen und aus dem
    Buchungsstapel des Steuerbüros lernen."""
    from dataclasses import asdict

    from apps.bank import datev_konten, datev_lernen
    from apps.bank.models import DatevKonto
    from apps.core import papierkorb

    teil = request.POST.get("teil") if request.method == "POST" else ""
    if teil == "hochladen":
        datei = request.FILES.get("datei")
        if not datei:
            messages.error(request, "Bitte eine Datei wählen.")
        else:
            try:
                eintraege = datev_konten.lesen(datei.name, datei.read())
            except datev_konten.KontenFehler as f:
                messages.error(request, str(f))
            else:
                e = datev_konten.uebernehmen(eintraege)
                text = f"{e.neu} Konten neu, {e.geaendert} Bezeichnungen geändert."
                if e.laenge:
                    text += f" Die Länge der Sachkonten ist jetzt {e.laenge}."
                messages.success(request, text)
        return redirect("bank:datev_konten")
    if teil == "neu":
        nr = datev_konten.nummer(request.POST.get("nummer", ""))
        if not nr:
            messages.error(request, "Bitte eine Kontonummer aus Ziffern eingeben.")
        else:
            e = datev_konten.uebernehmen([(nr, request.POST.get("bezeichnung", "").strip()[:120])])
            messages.success(
                request,
                f"Konto {nr} eingetragen."
                + (f" Die Länge der Sachkonten ist jetzt {e.laenge}." if e.laenge else ""),
            )
        return redirect("bank:datev_konten")
    if teil == "entfernen":
        weg = DatevKonto.objects.filter(pk__in=[p for p in request.POST.getlist("konto")
                                                if p.isdigit()])  # fmt: skip
        anzahl = weg.count()
        if anzahl:
            papierkorb.loeschen(request.user, "DATEV-Konten",
                                f"{anzahl} DATEV-Konten" if anzahl > 1 else str(weg.first()),
                                weg, recht="bank.datev")  # fmt: skip
            messages.success(request, f"{anzahl} Konten in den Papierkorb gelegt.")
        return redirect("bank:datev_konten")
    if teil == "anwenden":
        anzahl = _vorschlaege_anwenden(request, datev_konten.vorschlaege())
        messages.success(request, f"{anzahl} Zuordnungen übernommen." if anzahl
                         else "Nichts angehakt.")  # fmt: skip
        return redirect("bank:datev_konten")
    if teil == "stapel":
        datei = request.FILES.get("datei")
        try:
            if not datei:
                raise datev_lernen.LernFehler("Bitte eine Datei wählen.")
            a = datev_lernen.auswerten(datev_lernen.lesen(datei.name, datei.read()))
        except datev_lernen.LernFehler as f:
            messages.error(request, str(f))
        else:
            request.session[SITZUNG_STAPEL] = {
                "gefunden": a.gefunden, "gleich": a.gleich, "unbekannt": a.unbekannt,
                "vorschlaege": [asdict(v) for v in a.vorschlaege]}  # fmt: skip
        return redirect(f"{request.path}#steuerbuero")
    if teil == "stapel_anwenden":
        stapel = _stapel(request)
        if stapel:
            anzahl = _vorschlaege_anwenden(request, stapel["vorschlaege"])
            messages.success(request, f"{anzahl} Zuordnungen übernommen." if anzahl
                             else "Nichts angehakt.")  # fmt: skip
        request.session.pop(SITZUNG_STAPEL, None)
        return redirect(f"{request.path}#steuerbuero")
    if teil == "stapel_verwerfen":
        request.session.pop(SITZUNG_STAPEL, None)
        return redirect(f"{request.path}#steuerbuero")
    liste = list(DatevKonto.objects.all())
    vorschlaege = datev_konten.vorschlaege()
    stapel = _stapel(request)
    return render(request, "bank/datev_konten.html", {
        "konten": liste, "vorschlaege": vorschlaege, "stapel": stapel,
        "wahl": datev_konten.auswahl(*[v.konto for v in vorschlaege],
                                     *[v.konto for v in (stapel or {}).get("vorschlaege", [])]),
        "laenge": DatevEinstellungen.laden().sachkontenlaenge,
    })  # fmt: skip


@require_POST
@mit_datev
def konto_setzen(request, pk):
    """Das DATEV-Konto an einer Buchung wählen – bintafeln merkt es sich über die Kategorie."""
    from django.shortcuts import get_object_or_404
    from django.utils.http import url_has_allowed_host_and_scheme

    from apps.bank import datev_lernen
    from apps.bank.models import Umsatz

    if not rollen.hat_recht(request.user, "bank.umsaetze"):
        raise PermissionDenied
    u = get_object_or_404(Umsatz.objects.select_related("kategorie__ober"), pk=pk)
    if u.von_hand and not rollen.hat_recht(request.user, "bank.kasse"):
        raise PermissionDenied
    try:
        g = datev_lernen.konto_setzen(u, request.POST.get("konto", ""),
                                      request.user.get_username())  # fmt: skip
    except datev_lernen.LernFehler as f:
        messages.error(request, str(f))
    else:
        if g.kategorie_geaendert:
            text = (f"Die Kategorie „{g.kategorie.voll}“ hat jetzt dieses DATEV-Konto – es gilt "
                    "für alle ihre Umsätze.")  # fmt: skip
        else:
            text = (f"Kategorie „{g.kategorie.voll}“" + (" angelegt und" if g.neu_angelegt else "")
                    + " gesetzt.")  # fmt: skip
            if g.gleiche:
                text += f" {g.gleiche} gleiche Umsätze haben sie ebenfalls bekommen."
            text += " Künftige Umsätze vom selben Empfänger bekommen sie von selbst."
        messages.success(request, text)
    zurueck = request.POST.get("zurueck", "")
    if not url_has_allowed_host_and_scheme(zurueck, {request.get_host()}):
        zurueck = "/"
    return redirect(f"{zurueck}#datev")
