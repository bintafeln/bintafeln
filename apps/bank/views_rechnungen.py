"""Rechnungen und Belege hochladen und Buchungen zuordnen (ADR 0273)."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.bank import rechnung_lesen, rechnungen
from apps.bank.dienst import BankFehler
from apps.bank.models import Beleg, Umsatz
from apps.konten import rollen

mit_umsaetzen = rollen.recht_erforderlich(rechnungen.RECHT)
TREFFER = 50  # so viele Buchungen zeigt die Suche beim Zuordnen


def _wer(request) -> str:
    return request.user.get_full_name() or request.user.get_username()


def _zurueck(request) -> str:
    """Wohin es danach geht: zur Seite, von der der Aufruf kam (nur eine Adresse dieser
    Installation), sonst zur Liste der Rechnungen."""
    ziel = request.POST.get("zurueck", "") or request.GET.get("zurueck", "")
    if ziel.startswith("/") and url_has_allowed_host_and_scheme(ziel, allowed_hosts=None):
        return ziel
    return reverse("bank:rechnungen")


def _melden(request, e: rechnungen.Ergebnis) -> None:
    if e.belege:
        gespart = sum(b.groesse_vorher - b.groesse for b in e.belege)
        text = "Eine Datei abgelegt" if len(e.belege) == 1 else f"{len(e.belege)} Dateien abgelegt"
        if gespart > 100 * 1024:
            text += f", dabei {gespart / 1024 / 1024:.1f} MB eingespart".replace(".", ",")
        messages.success(request, text + ".")
    for zeile in e.fehler[:20]:
        messages.error(request, f"Nicht abgelegt – {zeile}.")
    if len(e.fehler) > 20:
        messages.error(request, f"… und {len(e.fehler) - 20} weitere Dateien nicht abgelegt.")


@never_cache
@mit_umsaetzen
def liste(request):
    """Rechnungen hochladen; darunter die, die noch keiner Buchung zugeordnet sind."""
    if request.method == "POST" and request.POST.get("aktion") == "lesen":
        # liest in Portionen (Texterkennung); die Seite schickt das Formular selbst wieder ab
        rest = rechnung_lesen.naechste_lesen(alle=True)
        if not rest:
            messages.success(request, "Alle Rechnungen sind gelesen und umbenannt.")
        return redirect(reverse("bank:rechnungen") + ("?lesen=1" if rest else ""))
    if request.method == "POST":
        dateien = request.FILES.getlist("dateien")
        umsatz = None
        if request.POST.get("umsatz", "").isdigit():
            umsatz = get_object_or_404(Umsatz, pk=request.POST["umsatz"])
        if not dateien:
            messages.error(request, "Bitte mindestens eine Datei wählen.")
        else:
            _melden(request, rechnungen.hochladen(dateien, _wer(request), umsatz))
        return redirect(_zurueck(request))
    offen = list(rechnungen.offene())
    return render(request, "bank/rechnungen.html", {
        "offen": offen, "zugeordnet": Beleg.objects.filter(umsatz__isnull=False).count(),
        "mb": rechnungen.MB, "ungelesen": rechnung_lesen.ungelesene(alle=True).count(),
        "liest": request.GET.get("lesen") == "1",
        "texterkennung": rechnung_lesen.texterkennung_vorhanden(),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
def zuordnen(request, pk):
    """Eine Rechnung einer Buchung zuordnen: Buchung suchen (Name, Verwendungszweck, IBAN,
    Betrag) und wählen."""
    from apps.bank.views import _gefiltert

    beleg = get_object_or_404(Beleg, pk=pk)
    if request.method == "POST":
        umsatz = get_object_or_404(Umsatz, pk=request.POST.get("umsatz") or 0)
        try:
            rechnungen.zuordnen(beleg, umsatz)
            betrag = f"{umsatz.betrag:.2f}".replace(".", ",")
            messages.success(request, f"Zugeordnet: Buchung vom {umsatz.datum:%d.%m.%Y}, "
                             f"{betrag} €.")  # fmt: skip
            return redirect("bank:rechnungen")
        except BankFehler as fehler:
            messages.error(request, str(fehler))
    q = request.GET.get("q", "").strip()
    treffer = []
    if q:
        treffer, _ = _gefiltert({"q": q})
        treffer = list(treffer.select_related("konto")[:TREFFER])
    return render(request, "bank/rechnung_zuordnen.html", {
        "b": beleg, "q": q, "treffer": treffer, "grenze": TREFFER,
    })  # fmt: skip


@require_POST
@mit_umsaetzen
def loesen(request, pk):
    beleg = get_object_or_404(Beleg, pk=pk)
    rechnungen.loesen(beleg)
    messages.success(request, "Die Zuordnung ist gelöst; die Rechnung steht wieder unter "
                     "„Rechnungen und Belege“.")  # fmt: skip
    return redirect(_zurueck(request))


@require_POST
@mit_umsaetzen
def entfernen(request, pk):
    beleg = get_object_or_404(Beleg.objects.select_related("umsatz"), pk=pk)
    rechnungen.entfernen(beleg, request.user)
    messages.success(request, "Die Datei liegt im Papierkorb.")
    return redirect(_zurueck(request))


@never_cache
@mit_umsaetzen
def vorschlaege(request):
    """Rechnungen lesen und zu jeder die passende Buchung vorschlagen: erst ansehen, dann die
    angehakten zuordnen. „Lesen“ nimmt je Aufruf nur einige Rechnungen – die Texterkennung
    braucht Sekunden je Seite; die Seite schickt das Formular deshalb selbst wieder ab."""
    if request.method == "POST" and request.POST.get("aktion") == "lesen":
        rechnung_lesen.naechste_lesen()  # die Seite liest von selbst weiter (rechnungen_lesen.js)
        return redirect("bank:rechnungen_vorschlaege")
    if request.method == "POST":
        zugeordnet, fehler = 0, []
        for pk in request.POST.getlist("beleg"):
            ziel = request.POST.get(f"umsatz_{pk}", "")
            if not (pk.isdigit() and ziel.isdigit()):
                continue
            beleg = Beleg.objects.filter(pk=pk, umsatz__isnull=True).first()
            umsatz = Umsatz.objects.filter(pk=ziel).first()
            if beleg is None or umsatz is None:
                continue
            try:
                rechnungen.zuordnen(beleg, umsatz)
                zugeordnet += 1
            except BankFehler as grund:
                fehler.append(f"{beleg.dateiname or 'Datei'}: {grund}")
        if zugeordnet:
            messages.success(request, "Eine Rechnung zugeordnet." if zugeordnet == 1
                             else f"{zugeordnet} Rechnungen zugeordnet.")  # fmt: skip
        elif not fehler:
            messages.error(request, "Bitte zuerst anhaken, was zugeordnet werden soll.")
        for zeile in fehler[:10]:
            messages.error(request, zeile)
        return redirect("bank:rechnungen_vorschlaege")
    liste = rechnung_lesen.vorschlaege()
    return render(request, "bank/rechnungen_vorschlaege.html", {
        "vorschlaege": liste, "ungelesen": rechnung_lesen.ungelesene().count(),
        "texterkennung": rechnung_lesen.texterkennung_vorhanden(),
        "angehakt": sum(1 for v in liste if v.haken),
        "ohne": sum(1 for v in liste if not v.kandidaten and not v.doppelt and not v.belegt),
        "doppelt": sum(1 for v in liste if v.doppelt),
        "belegt": sum(1 for v in liste if v.belegt),
    })  # fmt: skip
