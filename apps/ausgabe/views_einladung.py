"""Kunden per E-Mail zu einer zusätzlichen Ausgabe einladen (ADR 0280): Liste, neue Einladung,
Vorschau mit Empfängern, Versand und Stand. Regeln in ``apps/ausgabe/einladung.py``."""

from collections import Counter

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.antraege import sprachen
from apps.ausgabe import einladung
from apps.ausgabe.forms_einladung import EinladungForm
from apps.ausgabe.models import Einladung, EinladungEmpfaenger, EinladungFassung
from apps.core import mail
from apps.konten import rollen
from apps.konten.views import nicht_in_demo

einladen = rollen.recht_erforderlich(einladung.RECHT)


@einladen
def liste(request):
    eintraege = list(Einladung.objects.exclude(stand=Einladung.Stand.VERWORFEN)[:100])
    for e in eintraege:
        e.zahlen = (
            {"gesendet": e.anzahl_gesendet, "fehler": e.anzahl_fehler, "gesamt": None}
            if e.anzahl_gesendet is not None
            else einladung.zahlen(e)
        )
    return render(request, "ausgabe/einladungen.html", {"einladungen": eintraege})


@einladen
def neu(request):
    form = EinladungForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        e = einladung.entwurf(
            form.save(commit=False), request.user, form.cleaned_data["gruppen"],
            list(form.cleaned_data["stellen"]),
        )  # fmt: skip
        return redirect("ausgabe:einladung", e.pk)
    return render(request, "ausgabe/einladung_neu.html", {"form": form})


def _sprachname(code: str) -> str:
    return sprachen.sprache(code).deutsch if code else "nur Deutsch"


@einladen
def ansehen(request, pk):
    e = get_object_or_404(Einladung, pk=pk)
    empfaenger = list(e.empfaenger.all())
    entwurf = e.stand == Einladung.Stand.ENTWURF
    namen = dict(einladung.gruppen(e.erstellt_am.date()))
    je_gruppe = Counter(x.gruppe for x in empfaenger if x.an)
    je_sprache = Counter(x.sprache for x in empfaenger if x.an)
    vorhandene = sorted({x.sprache for x in empfaenger if x.sprache}, key=_sprachname)
    sprache = request.GET.get("sprache", "")
    sprache = sprache if sprache in vorhandene else ""
    _, inhalt = einladung.mail_texte(e, sprache)
    titel = einladung.betreff(e)
    for x in empfaenger:
        x.gruppe_text = namen.get(x.gruppe, x.gruppe).split(" (")[0].replace("Frühere Kunden: ", "")
        x.sprache_text = _sprachname(x.sprache) if x.sprache else ""
    z = einladung.zahlen(e)
    S = EinladungEmpfaenger.Stand
    return render(request, "ausgabe/einladung.html", {
        "e": e, "entwurf": entwurf, "zahlen": z,
        "text": einladung.aktueller_text(e), "platzhalter": einladung.PLATZHALTER,
        "fassungen": einladung.fassungen() if entwurf else [],
        "uebersetzt": [(_sprachname(c), c in e.uebersetzungen) for c in vorhandene]
        if e.eigener_text else [],
        "ki": _ki().verfuegbar(),
        "empfaenger": empfaenger if entwurf else [x for x in empfaenger if x.an],
        "fehlgeschlagen": [x for x in empfaenger if x.an and x.stand == S.FEHLER],
        "je_gruppe": [(namen.get(k, k).split(" (")[0], n) for k, n in je_gruppe.items()],
        "je_sprache": sorted(((_sprachname(k), n) for k, n in je_sprache.items()),
                             key=lambda p: -p[1]),
        "sprachen": [(c, _sprachname(c)) for c in vorhandene], "sprache": sprache,
        "betreff": titel, "vorschau": mail.gestaltet(inhalt, titel)[0],
        "mail_fehlt": not mail.eingerichtet(),
        "empfaenger_tage": einladung.EMPFAENGER_TAGE,
        "stunden": einladung.dauer_stunden(e, z["offen"]),
        "laeuft": e.stand == Einladung.Stand.LAEUFT,
        "prozent": round(100 * z["gesendet"] / z["gesamt"]) if z["gesamt"] else 0,
    })  # fmt: skip


def _ki():
    from apps.antraege import uebersetzen

    return uebersetzen


@require_POST
@einladen
def text(request, pk):
    """Text des Entwurfs ändern, auf die festen Sätze zurücksetzen, als Fassung speichern, eine
    Fassung laden oder löschen."""
    e = get_object_or_404(Einladung, pk=pk)
    aktion = request.POST.get("aktion", "speichern")
    try:
        if aktion == "standard":
            einladung.text_zuruecksetzen(e)
            messages.success(request, "Es gelten wieder die festen Sätze in allen Sprachen.")
        elif aktion in ("fassung_laden", "fassung_loeschen"):
            f = get_object_or_404(EinladungFassung, pk=request.POST.get("fassung") or 0)
            if aktion == "fassung_laden":
                einladung.fassung_laden(e, f)
                messages.success(request, f"Die Fassung „{f.name}“ ist übernommen.")
            else:
                einladung.fassung_loeschen(f, request.user)
                messages.success(request, f"Die Fassung „{f.name}“ liegt im Papierkorb.")
        else:
            eigen = einladung.text_setzen(e, request.POST.get("text", ""))
            if aktion == "fassung_speichern":
                f = einladung.fassung_speichern(e, request.POST.get("name", ""), request.user)
                messages.success(request, f"Der Text ist als Fassung „{f.name}“ gespeichert.")
            elif eigen:
                messages.success(
                    request,
                    "Der Text ist gespeichert. Kunden mit zweiter Sprache bekommen darunter die "
                    "festen Sätze ihrer Sprache, bis Sie den Text übersetzen lassen.",
                )
            else:
                messages.success(request, "Der Text entspricht den festen Sätzen.")
    except ValueError as fehler:
        messages.error(request, str(fehler))
    return redirect(f"{reverse('ausgabe:einladung', args=[e.pk])}#text")


@require_POST
@nicht_in_demo
@einladen
def uebersetzen(request, pk):
    """Startet die KI-Übersetzung des eigenen Texts; die Seite holt die Sprachen der Empfänger
    nacheinander (htmx)."""
    e = get_object_or_404(Einladung, pk=pk)
    codes = einladung.sprachen_der_empfaenger(e)
    if e.stand != Einladung.Stand.ENTWURF or not e.eigener_text or not codes:
        messages.info(request, "Hier gibt es nichts zu übersetzen.")
        return redirect("ausgabe:einladung", e.pk)
    if not _ki().verfuegbar():
        messages.error(
            request,
            "Für die Übersetzung fehlt der API-Schlüssel („Anträge und Warteliste → "
            "Einstellungen → Anträge“).",
        )
        return redirect("ausgabe:einladung", e.pk)
    return render(request, "ausgabe/einladung_uebersetzen.html", {
        "e": e, "s": sprachen.sprache(codes[0]),
    })  # fmt: skip


@require_POST
@nicht_in_demo
@einladen
def uebersetzen_sprache(request, pk, sprache):
    e = get_object_or_404(Einladung, pk=pk)
    codes = einladung.sprachen_der_empfaenger(e)
    if sprache not in codes:
        return redirect("ausgabe:einladung", e.pk)
    try:
        fertig, fehler = einladung.uebersetzen(e, sprache), ""
    except (_ki().UebersetzungsFehler, ValueError) as fehler_:
        fertig, fehler = False, str(fehler_)
    i = codes.index(sprache)
    return render(request, "ausgabe/_einladung_uebersetzen_schritt.html", {
        "e": e, "s": sprachen.sprache(sprache), "fertig": fertig, "fehler": fehler,
        "naechste": sprachen.sprache(codes[i + 1]) if i + 1 < len(codes) else None,
    })  # fmt: skip


@require_POST
@nicht_in_demo
@einladen
def senden(request, pk):
    e = get_object_or_404(Einladung, pk=pk)
    angehakt = [int(p) for p in request.POST.getlist("an") if p.isdigit()]
    try:
        jetzt = einladung.starten(e, angehakt)
    except ValueError as fehler:
        messages.error(request, str(fehler))
        return redirect("ausgabe:einladung", e.pk)
    z = einladung.zahlen(e)
    if e.stand == Einladung.Stand.ANGEHALTEN:
        messages.error(request, f"Der Versand wurde angehalten. {e.hinweis}")
    elif z["offen"]:
        messages.success(
            request,
            f"Der Versand läuft: {jetzt} Mail(s) sind schon hinaus, die übrigen {z['offen']} "
            "folgen von selbst in Portionen.",
        )
    else:
        messages.success(request, f"{jetzt} Mail(s) gesendet.")
    return redirect("ausgabe:einladung", e.pk)


@require_POST
@einladen
def aendern(request, pk):
    """Verwerfen (Entwurf), anhalten, fortsetzen, Fehlgeschlagene noch einmal versuchen."""
    e = get_object_or_404(Einladung, pk=pk)
    aktion = request.POST.get("aktion")
    if aktion == "verwerfen":
        einladung.verwerfen(e)
        messages.success(request, "Der Entwurf ist verworfen. Es wurde nichts gesendet.")
        return redirect("ausgabe:einladungen")
    if aktion == "anhalten":
        einladung.anhalten(e)
    elif aktion in ("fortsetzen", "erneut"):
        einladung.fortsetzen(e, fehler_erneut=aktion == "erneut")
    return redirect("ausgabe:einladung", e.pk)


@einladen
def stand(request, pk):
    """Der Kasten mit dem Fortschritt, frisch (htmx, solange der Versand läuft)."""
    e = get_object_or_404(Einladung, pk=pk)
    z = einladung.zahlen(e)
    return render(request, "ausgabe/_einladung_stand.html", {
        "e": e, "zahlen": z, "laeuft": e.stand == Einladung.Stand.LAEUFT,
        "stunden": einladung.dauer_stunden(e, z["offen"]),
        "prozent": round(100 * z["gesendet"] / z["gesamt"]) if z["gesamt"] else 0,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("kunden.kontakt")
def abmelden(request, kundennummer):
    """Auf der Kundenseite: Der Kunde möchte keine Einladungen per E-Mail (oder doch wieder)."""
    from apps.kunden import zugang

    h = zugang.haushalt(request.user, kundennummer)
    weg = request.POST.get("einladungen") == "nein"
    einladung.abmelden(h.kundennummer, request.user, weg=weg)
    messages.success(
        request,
        "Vermerkt: Dieser Kunde bekommt keine Einladungen per E-Mail mehr."
        if weg
        else "Dieser Kunde bekommt wieder Einladungen per E-Mail.",
    )
    return redirect("kunden:haushalt", h.kundennummer)
