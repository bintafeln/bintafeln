"""Einladungen mit Zu- und Absage (ADR 0298): anlegen, Gäste wählen, senden, Antworten sehen – und
die öffentliche Seite hinter dem Link in der Mail."""

import csv
import io

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import listenexport, module, papierkorb
from apps.einladungen import gaeste, versand
from apps.einladungen.forms import AntwortForm, EinladungForm, GaesteForm, GastForm
from apps.einladungen.models import Einladung, Gast
from apps.konten import rollen

verwalten = rollen.recht_erforderlich(gaeste.RECHT)
FILTER = {"ja": "kommen", "nein": "kommen nicht", "offen": "noch keine Antwort",
          "ohne_mail": "ohne E-Mail-Adresse", "fehler": "Mail nicht gesendet"}  # fmt: skip


def _basis(request) -> str:
    return request.build_absolute_uri("/")


@never_cache
@verwalten
def liste(request):
    zeilen = list(Einladung.objects.all()[:200])
    for e in zeilen:
        e.zahlen = gaeste.zahlen(e)
    return render(request, "einladungen/liste.html", {"zeilen": zeilen})


@never_cache
@verwalten
def bearbeiten(request, pk=None):
    """Angaben und Text anlegen oder ändern. Gesendet wird hier nichts."""
    e = get_object_or_404(Einladung, pk=pk) if pk else Einladung()
    form = EinladungForm(
        request.POST or None,
        instance=e,
        grafiken=rollen.hat_recht(request.user, "serienbriefe.erstellen"),
    )
    if request.method == "POST" and form.is_valid():
        # nur die Felder des Formulars: der Versand kann gleichzeitig den Stand ändern
        if pk:
            form.instance.save(update_fields=list(form.cleaned_data))
            return redirect("einladungen:einladung", pk)
        e = form.save(commit=False)
        e.erstellt_von = str(request.user)[:150]
        e.save()
        return redirect("einladungen:gaeste", e.pk)
    return render(request, "einladungen/bearbeiten.html", {
        "form": form, "e": e if pk else None, "karten": versand.PLATZHALTER,
    })  # fmt: skip


def _gefiltert(e: Einladung, wahl: str):
    alle = e.gaeste.all()
    return {
        "ja": alle.filter(antwort="ja"), "nein": alle.filter(antwort="nein"),
        "offen": alle.filter(antwort=""), "ohne_mail": alle.filter(email=""),
        "fehler": alle.exclude(fehler=""),
    }.get(wahl, alle)  # fmt: skip


def _stand(e: Einladung) -> dict:
    z = gaeste.zahlen(e)
    return {"e": e, "zahlen": z, "laeuft": e.stand == Einladung.Stand.LAEUFT,
            "dauer": -(-z["wartet"] // max(e.je_stunde, 1))}  # fmt: skip


def _monitor(request, e: Einladung) -> dict:
    """Für den Abschnitt „Aushang-Monitor“: gibt es einen Monitor mit der Seite „Einladungen“?"""
    if not module.aktiv("aushang"):
        return {"monitor": False}
    from apps.aushang.models import AushangSeite

    namen = (AushangSeite.objects.filter(art="einladungen", aushang__aktiv=True)
             .values_list("aushang__name", flat=True).distinct())  # fmt: skip
    return {"monitor": True, "monitore": sorted(namen)}


@never_cache
@verwalten
def einladung(request, pk):
    """Die Seite einer Einladung: wer kommt und wer nicht, Vorschau der Mail, Senden."""
    from apps.core.models import MailEinstellungen

    e = get_object_or_404(Einladung, pk=pk)
    wahl = request.GET.get("antwort", "")
    wahl = wahl if wahl in FILTER else ""
    betreff, vorschau = versand.vorschau(e, _basis(request))
    return render(request, "einladungen/einladung.html", {
        "gaeste": _gefiltert(e, wahl), "wahl": wahl, "filter": FILTER,
        "ueber_link": gaeste.UEBER_LINK,
        "betreff": betreff, "vorschau": vorschau,
        "mail_fehlt": not MailEinstellungen.laden().server, **_stand(e), **_monitor(request, e),
    })  # fmt: skip


@never_cache
@verwalten
def stand(request, pk):
    """Nur der Fortschritt des Versands (lädt sich auf der Seite nach, solange er läuft)."""
    return render(request, "einladungen/_stand.html", _stand(get_object_or_404(Einladung, pk=pk)))


@never_cache
@verwalten
def gaeste_waehlen(request, pk):
    e = get_object_or_404(Einladung, pk=pk)
    if e.ergebnis is not None:
        messages.error(request, "Die Gästeliste ist nach der Löschfrist schon gelöscht.")
        return redirect("einladungen:einladung", pk)
    form = GaesteForm(request.POST or None, benutzer=request.user)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        neu = gaeste.aus_auswahl(e, d["gruppen"], d, request.user)
        neu += gaeste.von_hand(e, d["weitere"])
        if neu:
            messages.success(request, f"{neu} {'Gast' if neu == 1 else 'Gäste'} eingetragen. "
                                      "Gesendet ist damit noch nichts.")  # fmt: skip
        else:
            messages.info(request, "Niemand ist dazugekommen: Alle Gewählten stehen schon auf der "
                                   "Liste, oder die Auswahl ist leer.")  # fmt: skip
        return redirect("einladungen:einladung", pk)
    gewaehlt = form.cleaned_data.get("einzelne") or [] if form.is_bound else []
    return render(request, "einladungen/gaeste.html", {"e": e, "form": form, "einzelne": gewaehlt})


@never_cache
@verwalten
def suchen(request):
    """Treffer aus dem Adressbuch für „Einzelne dazunehmen“ (static/js/serienbrief_einzelne.js)."""
    from apps.serienbriefe import empfaenger as emp

    if not rollen.hat_recht(request.user, "adressen.sehen"):
        raise PermissionDenied
    return render(request, "serienbriefe/_einzelne_treffer.html",
                  {"treffer": emp.einzeln_finden(request.GET.get("q", ""))})  # fmt: skip


@require_POST
@verwalten
def entfernen(request, pk):
    """Angehakte Gäste in den Papierkorb (static/js/liste_loeschen.js)."""
    e = get_object_or_404(Einladung, pk=pk)
    pks = [i for i in request.POST.getlist("id") if i.isdigit()]
    weg = list(e.gaeste.filter(pk__in=pks))
    if weg:
        name = weg[0].name if len(weg) == 1 else f"{len(weg)} Gäste"
        papierkorb.loeschen(request.user, "Gäste einer Einladung", f"{name} – {e}", *weg,
                            recht=gaeste.RECHT)  # fmt: skip
        messages.success(request, f"{name} von der Gästeliste genommen (Papierkorb).")
    return redirect("einladungen:einladung", pk)


@never_cache
@verwalten
def gast(request, pk):
    g = get_object_or_404(Gast.objects.select_related("einladung"), pk=pk)
    vorher = (g.antwort, g.begleitung, g.nachricht)
    form = GastForm(request.POST or None, instance=g)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        # nur die geänderten Felder: Versand und Gast schreiben in dieselbe Zeile
        g.save(update_fields=["name", "email"])
        if (d["antwort"], d["begleitung"], d["nachricht"]) != vorher:
            gaeste.setzen(g, d["antwort"], d["begleitung"], d["nachricht"], str(request.user))
        return redirect("einladungen:gast", pk)
    return render(request, "einladungen/gast.html", {"g": g, "e": g.einladung, "form": form})


KOPF = ["Name", "E-Mail", "Antwort", "Personen", "Nachricht", "Geantwortet am", "Eingetragen"]


@never_cache
@verwalten
def herunterladen(request, pk):
    """Die Gästeliste als CSV, PDF oder per E-Mail – angehakte, sonst alle der Auswahl."""
    e = get_object_or_404(Einladung, pk=pk)
    zeilen = _gefiltert(e, request.GET.get("antwort", ""))
    if pks := [i for i in request.GET.getlist("id") if i.isdigit()]:
        zeilen = zeilen.filter(pk__in=pks)
    puffer = io.StringIO()
    puffer.write("\ufeff")
    w = csv.writer(puffer, delimiter=";")
    w.writerow(KOPF)
    for g in zeilen:
        am = f"{timezone.localtime(g.geantwortet_am):%d.%m.%Y}" if g.geantwortet_am else ""
        w.writerow([g.name, g.email, g.get_antwort_display(), g.personen or "", g.nachricht, am,
                    g.geantwortet_durch])  # fmt: skip
    z = gaeste.zahlen(e)
    titel = f"{e}: {z['ja']} Zusagen ({z['personen']} Personen), {z['nein']} Absagen"
    return listenexport.ausliefern(
        request, titel, f"gaesteliste-{e.datum:%Y-%m-%d}", puffer.getvalue(),
        weiter=reverse("einladungen:einladung", args=[e.pk]),
    )  # fmt: skip


@require_POST
@verwalten
def aktion(request, pk):
    e = get_object_or_404(Einladung, pk=pk)
    was, von = request.POST.get("aktion"), str(request.user)
    try:
        if settings.DEMO and was in ("einladen", "erinnern", "test", "fortsetzen"):
            messages.error(request, "In der Demoversion werden keine Mails verschickt.")
        elif was in ("einladen", "erinnern"):
            tun = versand.einladen if was == "einladen" else versand.erinnern
            n = tun(e, von, _basis(request))
            e.refresh_from_db()
            rest = gaeste.zahlen(e)["wartet"]
            text = f"{n} Mail{'' if n == 1 else 's'} gesendet."
            if rest:
                text += f" {rest} weitere gehen von selbst in Portionen hinaus."
            messages.success(request, text)
        elif was == "test":
            versand.testmail(e, request.user.email, _basis(request))
            messages.success(request, f"Testmail an {request.user.email} gesendet.")
        elif was == "anhalten":
            versand.anhalten(e)
        elif was == "fortsetzen":
            versand.fortsetzen(e)
        elif was == "monitor":
            e.am_monitor = request.POST.get("an") == "1"
            e.save(update_fields=["am_monitor"])
            messages.success(request, "Die Einladung steht jetzt auf dem Aushang-Monitor."
                             if e.am_monitor else "Die Einladung steht nicht mehr auf dem "
                                                  "Aushang-Monitor.")  # fmt: skip
        elif was == "loeschen":
            papierkorb.loeschen(request.user, "Einladung mit Gästeliste", str(e), e,
                                recht=gaeste.RECHT)  # fmt: skip
            messages.success(request, f"„{e}“ in den Papierkorb gelegt.")
            return redirect("einladungen:liste")
    except versand.VersandFehler as fehler:
        messages.error(request, str(fehler))
    return redirect("einladungen:einladung", pk)


@never_cache
def antwort(request, marke):
    """Öffentliche Seite hinter den Knöpfen der Mail. Der Link wählt die Antwort nur vor –
    eingetragen wird erst mit dem Knopf (POST), denn Mailprogramme öffnen Links von selbst."""
    from apps.core import spiegel
    from apps.core.models import TafelEinstellungen

    g = gaeste.aus_marke(marke)
    if g is None:
        raise Http404
    e, fehler = g.einladung, ""
    form = AntwortForm(request.POST or None, hoechstens=e.begleitung_max,
                       initial={"begleitung": g.begleitung, "nachricht": g.nachricht})  # fmt: skip
    if request.method == "POST":
        if spiegel.aktiv():
            fehler = "Antworten ist gerade nicht möglich. Bitte später noch einmal versuchen."
        elif form.is_valid():
            d = form.cleaned_data
            try:
                gaeste.antworten(g, d["antwort"], d.get("begleitung") or 0, d["nachricht"])
                return redirect("einladungen:antwort", marke)
            except gaeste.AntwortFehler as grund:
                fehler = str(grund)
        else:
            fehler = "Bitte wählen Sie „Ich komme“ oder „Ich komme nicht“."
    return render(request, "einladungen/antwort.html", {
        "g": g, "e": e, "form": form, "fehler": fehler, "tafel": TafelEinstellungen.laden(),
        "vorwahl": request.GET.get("antwort", ""),
    })  # fmt: skip
