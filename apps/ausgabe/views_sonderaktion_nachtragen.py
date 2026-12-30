"""Teilnahmen an einer Sonderaktion nachtragen (ADR 0241). Regeln in sonderaktion_nachtragen.py."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.ausgabe import sonderaktion_nachtragen as nachtragen
from apps.ausgabe import stelle as stellen_wahl
from apps.ausgabe.models import Sonderaktion
from apps.konten import rollen
from apps.kunden import zugang
from apps.kunden.models import Kundengruppe


def _auswahl(request, aktion, daten):
    """Tag, wer, Ausgabestelle und Kundengruppe aus den Angaben – nur, was das Konto wählen darf."""
    tag = nachtragen.tag_waehlen(aktion, daten.get("datum", ""))
    wer = daten.get("wer") if daten.get("wer") in dict(nachtragen.WER) else nachtragen.ABGEHOLT
    stellen = stellen_wahl.waehlbar(request.user)
    stelle = next((s for s in stellen if str(s.pk) == daten.get("stelle", "")), None)
    gruppen = list(
        Kundengruppe.objects.filter(ausgabestelle__in=stellen)
        .select_related("ausgabestelle")
        .order_by("ausgabestelle__name", "name")
    )
    gruppe = next((g for g in gruppen if str(g.pk) == daten.get("gruppe", "")), None)
    return tag, wer, stelle, gruppe, stellen, gruppen


@never_cache
@rollen.recht_erforderlich("sonderaktionen.verwalten")
def seite(request, pk):
    aktion = get_object_or_404(Sonderaktion.objects.prefetch_related("auswahl", "ausgabestellen"),
                               pk=pk)  # fmt: skip
    if request.method == "POST":
        return _speichern(request, aktion)
    tag, wer, stelle, gruppe, stellen, gruppen = _auswahl(request, aktion, request.GET)
    zeilen = (nachtragen.liste(request.user, aktion, tag, wer=wer, stelle=stelle, gruppe=gruppe)
              if tag else [])  # fmt: skip
    zeigen = (
        request.GET.get("zeigen")
        if request.GET.get("zeigen") in dict(nachtragen.ZEIGEN)
        else nachtragen.FEHLT
    )
    alle_zeilen = zeilen
    if zeigen == nachtragen.FEHLT:
        zeilen = nachtragen.nur_fehlende(zeilen)
    return render(request, "ausgabe/sonderaktion_nachtragen.html", {
        "aktion": aktion, "tag": tag, "grenzen": nachtragen.tage(aktion), "wer": wer,
        "wer_wahl": nachtragen.WER, "stelle": stelle, "gruppe": gruppe, "stellen": stellen,
        "gruppen": gruppen, "zeilen": zeilen, "optionen": list(aktion.auswahl.all()),
        "zeigen": zeigen, "zeigen_wahl": nachtragen.ZEIGEN, "gesamt": len(alle_zeilen),
        "offen": sum(1 for z in alle_zeilen if z.waehlbar),
        "schon": sum(1 for z in alle_zeilen if z.schon),
        "gesperrt": sum(1 for z in alle_zeilen if z.grund),
    })  # fmt: skip


def _speichern(request, aktion):
    tag, wer, stelle, gruppe, _, _ = _auswahl(request, aktion, request.POST)
    angaben = {"wer": wer, "stelle": stelle.pk if stelle else "",
               "gruppe": gruppe.pk if gruppe else ""}  # fmt: skip
    if request.POST.get("zeigen") in dict(nachtragen.ZEIGEN):
        angaben["zeigen"] = request.POST["zeigen"]
    if tag:
        angaben["datum"] = f"{tag:%Y-%m-%d}"
    zurueck = f"{reverse('ausgabe:sonderaktion_nachtragen', args=[aktion.pk])}?{urlencode(angaben)}"
    nummern = request.POST.getlist("nummer")
    if tag is None:
        messages.error(request, f"„{aktion}“ hat noch nicht begonnen.")
        return redirect(zurueck)
    if not nummern:
        messages.error(request, "Niemand angehakt.")
        return redirect(zurueck)
    optionen = list(aktion.auswahl.all())
    auswahl = next((o for o in optionen if str(o.pk) == request.POST.get("auswahl", "")), None)
    if optionen and auswahl is None:
        messages.error(request, "Bitte eine Auswahl treffen.")
        return redirect(zurueck)
    von = (request.user.get_full_name() or request.user.get_username())[:100]
    eingetragen, fehler = nachtragen.eintragen(request.user, aktion, nummern, tag, wer=wer,
                                               stelle=stelle, auswahl=auswahl, von=von)  # fmt: skip
    if eingetragen:
        was = f" ({auswahl})" if auswahl else ""
        n = f"{eingetragen} Haushalt{'e' if eingetragen != 1 else ''}"
        messages.success(request, f"{aktion}{was}: {n} nachgetragen.")
    for f in fehler[:20]:
        messages.error(request, f"Nicht nachgetragen – {f}")
    if len(fehler) > 20:
        messages.error(request, f"… und {len(fehler) - 20} weitere.")
    return redirect(zurueck)


@require_POST
@rollen.recht_erforderlich("sonderaktionen.verwalten")
def einzeln(request, kundennummer, pk):
    """Einen einzelnen Haushalt von der Kundenseite aus nachtragen – dieselben Regeln wie in der
    Liste (``nachtragen.eintragen()``)."""
    h = zugang.haushalt(request.user, kundennummer)
    aktion = get_object_or_404(Sonderaktion, pk=pk)
    zurueck = reverse("kunden:haushalt", args=[h.kundennummer]) + "#sonderaktionen"
    tag = nachtragen.tag_waehlen(aktion, request.POST.get("datum", ""))
    if tag is None:
        messages.error(request, f"„{aktion}“ hat noch nicht begonnen.")
        return redirect(zurueck)
    optionen = list(aktion.auswahl.all())
    auswahl = next((o for o in optionen if str(o.pk) == request.POST.get("auswahl", "")), None)
    if optionen and auswahl is None:
        messages.error(request, "Bitte eine Auswahl treffen.")
        return redirect(zurueck)
    von = (request.user.get_full_name() or request.user.get_username())[:100]
    eingetragen, fehler = nachtragen.eintragen(
        request.user, aktion, [h.kundennummer], tag, wer=nachtragen.ABGEHOLT, stelle=None,
        auswahl=auswahl, von=von,
    )  # fmt: skip
    if eingetragen:
        was = f" ({auswahl})" if auswahl else ""
        messages.success(request, f"{aktion}{was} für den {tag:%d.%m.%Y} nachgetragen.")
    elif fehler:
        messages.error(request, f"Nicht nachgetragen – {fehler[0]}")
    else:
        messages.info(request, f"„{aktion}“ ist für diesen Haushalt schon eingetragen.")
    return redirect(zurueck)
