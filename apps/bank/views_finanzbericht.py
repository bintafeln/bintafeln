"""Finanzbericht für die Jahreshauptversammlung (ADR 0263): vorbereiten, als Präsentation im
Browser zeigen und als PDF."""

import datetime as dt

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.bank import finanzbericht, umbuchungen
from apps.bank.forms import BudgetForm, FinanzberichtForm
from apps.bank.models import FinanzberichtEinstellungen
from apps.core import module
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
    einstellungen = FinanzberichtEinstellungen.laden()
    bericht = finanzbericht.bericht(jahr, einstellungen=einstellungen)
    zeilen = bericht.budget.zeilen if bericht.budget else []
    # Zwei Formulare auf der Seite: „Vorbereiten“ und „Ausblick: Budget“ (Feld „teil“)
    budget_teil = request.method == "POST" and request.POST.get("teil") == "budget"
    daten = request.POST if request.method == "POST" else None
    form = FinanzberichtForm(None if budget_teil else daten, instance=einstellungen)
    budget_form = BudgetForm(daten if budget_teil else None, instance=einstellungen, zeilen=zeilen)
    gesendet = budget_form if budget_teil else form
    if request.method == "POST" and gesendet.is_valid():
        gesendet.save()
        messages.success(request, "Gespeichert.")
        return redirect(reverse("bank:finanzbericht") + f"?jahr={jahr}")
    return render(request, "bank/finanzbericht_vorbereiten.html", {
        "form": form, "budget_form": budget_form, "jahr": jahr, "jahre": finanzbericht.jahre(),
        "bericht": bericht, **_umbuchungen_pruefen(jahr),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("bank.finanzbericht")
def keine_umbuchung(request):
    """Ein Paar aus der Warnung „mögliche Umbuchung“ ist keine: merken, damit die Warnung nicht
    wiederkommt (ADR 0246, Nachtrag)."""
    from apps.bank.models import Umsatz

    jahr = request.POST.get("jahr", "")
    nummern = [request.POST.get(k, "") for k in ("aus", "ein")]
    paar = [Umsatz.objects.filter(pk=n).first() if n.isdigit() else None for n in nummern]
    if None in paar:
        messages.error(request, "Die Buchungen gibt es nicht mehr.")
    else:
        try:
            umbuchungen.keine(paar[0], paar[1], str(request.user))
            messages.success(request, "Gemerkt: keine Umbuchung. Die Warnung dazu entfällt.")
        except ValueError as fehler:
            messages.error(request, str(fehler))
    ziel = reverse("bank:finanzbericht")
    return redirect(ziel + (f"?jahr={jahr}" if jahr.isdigit() else ""))


def _umbuchungen_pruefen(jahr: int) -> dict:
    """Was den Bericht verfälschen kann: Umbuchungen ohne Gegenbuchung (die andere Hälfte zählt als
    Einnahme oder Ausgabe) und Paare, die nach einer Umbuchung aussehen, aber nicht gekennzeichnet
    sind (beide Hälften zählen). Nur ein Hinweis – gekennzeichnet wird nichts von selbst."""
    von, bis = dt.date(jahr, 1, 1), dt.date(jahr, 12, 31)
    return {
        "umbuchungen_ohne": umbuchungen.ohne_gegenbuchung().filter(datum__range=(von, bis)).count(),
        "umbuchungen_moeglich": umbuchungen.moegliche(von, bis),
        "umbuchung_von": von, "umbuchung_bis": bis,
    }  # fmt: skip


@never_cache
@rollen.recht_erforderlich("bank.finanzbericht")
def praesentation(request):
    jahr = _jahr(request)
    return render(request, "bank/finanzbericht.html", {
        "bericht": finanzbericht.bericht(jahr),
        "jahre": finanzbericht.jahre(),
        # „Auf Monitor zeigen“ bzw. der laufende Stand, wenn ein Modul Monitore anbietet (ADR 0269)
        "auf_monitor": module.auf_monitor(request, "bank.finanzbericht", {"jahr": str(jahr)}),
        "zurueck": _zurueck(request),
    })  # fmt: skip


def _zurueck(request) -> str:
    """Wohin das ✕ der Präsentation führt, wenn sie von einer anderen Seite aus geöffnet wurde
    (z. B. aus der Tagesordnung der Versammlung) – nur Adressen dieses Programms."""
    from django.utils.http import url_has_allowed_host_and_scheme

    wohin = request.GET.get("zurueck", "")
    erlaubt = url_has_allowed_host_and_scheme(wohin, {request.get_host()},
                                              require_https=request.is_secure())  # fmt: skip
    return wohin if wohin.startswith("/") and erlaubt else ""


def auf_monitor(request, daten, folgen):
    """Die Präsentation auf einem Kundenmonitor (ADR 0269): ohne Anmeldung und ohne Leiste; sie
    holt Folie und Schritt von ``folgen``. Aufgerufen nur vom Aufruf, solange die Übernahme läuft
    – dieselben Summen wie die Präsentation, nie Namen."""
    try:
        jahr = int(daten.get("jahr", ""))
    except ValueError:
        jahr = finanzbericht.vorgabe_jahr()
    return render(request, "bank/finanzbericht.html", {
        "bericht": finanzbericht.bericht(jahr), "monitor": True, "folgen": folgen,
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("bank.finanzbericht")
def pdf(request):
    jahr = _jahr(request)
    inhalt = finanzbericht.pdf(finanzbericht.bericht(jahr))
    return pdf_antwort(inhalt, f"finanzbericht-{jahr}.pdf")
