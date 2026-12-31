"""Newsletter schreiben und senden (ADR 0293)."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import papierkorb
from apps.konten import rollen
from apps.newsletter import versand
from apps.newsletter.forms import RundbriefForm
from apps.newsletter.models import Rundbrief

senden_recht = rollen.recht_erforderlich(versand.RECHT)


def _basis(request) -> str:
    return request.build_absolute_uri("/")


@never_cache
@senden_recht
def briefe(request):
    zeilen = list(Rundbrief.objects.all()[:200])
    for r in zeilen:
        r.zahlen = versand.zahlen(r)
    return render(request, "newsletter/briefe.html", {"zeilen": zeilen})


@never_cache
@senden_recht
def schreiben(request, pk=None):
    """Neuen Newsletter anlegen oder den Entwurf ändern. Gesendet wird hier nichts."""
    r = get_object_or_404(Rundbrief, pk=pk) if pk else Rundbrief()
    if pk and not r.entwurf:
        messages.error(request, "Dieser Newsletter ist schon abgeschickt und lässt sich nicht "
                                "mehr ändern.")  # fmt: skip
        return redirect("newsletter:brief", r.pk)
    mit_grafiken = rollen.hat_recht(request.user, "serienbriefe.erstellen")
    mit_liste = rollen.hat_recht(request.user, "newsletter.verwalten")
    form = RundbriefForm(request.POST or None, instance=r, grafiken=mit_grafiken, einzeln=mit_liste)
    if request.method == "POST" and form.is_valid():
        r = form.save(commit=False)
        r.erstellt_von = r.erstellt_von or str(request.user)
        r.save()
        form.save_m2m()
        if "einzelne" in form.fields:
            r.an_einzelne = r.einzelne.exists()
            r.save(update_fields=["an_einzelne"])
        return redirect("newsletter:brief", r.pk)
    return render(request, "newsletter/schreiben.html", {"form": form, "r": r if pk else None})


@never_cache
@senden_recht
def brief(request, pk):
    """Ein Newsletter: Vorschau, Empfänger, Übersetzungen – und im Entwurf der Knopf zum Senden."""
    from apps.antraege import uebersetzen as ki
    from apps.core.models import MailEinstellungen

    r = get_object_or_404(Rundbrief, pk=pk)
    sprachen = versand.sprachen(r)
    sprache = request.GET.get("sprache", "")
    if sprache not in {c for c, _, _, da in sprachen if da}:
        sprache = ""
    betreff, vorschau = versand.vorschau(r, sprache, _basis(request))
    return render(request, "newsletter/brief.html", {
        "betreff": betreff, "vorschau": vorschau, "sprachen": sprachen, "sprache": sprache,
        "ki": ki.verfuegbar(), "fehlt": [name for _, name, _, da in sprachen if not da],
        "uebersetzt": any(da for _, _, _, da in sprachen),
        "mail_fehlt": not MailEinstellungen.laden().server,
        # die Namen der einzeln Gewählten nur mit dem Recht für die Empfängerliste
        "einzelne": list(r.einzelne.all()[:50])
        if r.an_einzelne and rollen.hat_recht(request.user, "newsletter.verwalten") else [],
        "fehlgeschlagen": r.zustellungen.filter(stand=versand.S.FEHLER)[:50],
        **_stand(r),
    })  # fmt: skip


def _stand(r) -> dict:
    zahlen = versand.zahlen(r)
    return {
        "r": r, "zahlen": zahlen, "laeuft": r.stand == Rundbrief.Stand.LAEUFT,
        "dauer": versand.dauer_stunden(r, zahlen["offen"]),
        "prozent": round(100 * zahlen["gesendet"] / zahlen["gesamt"]) if zahlen["gesamt"] else 0,
    }  # fmt: skip


@never_cache
@senden_recht
def stand(request, pk):
    """Nur der Fortschritt des Versands (lädt sich auf der Seite nach, solange er läuft)."""
    return render(request, "newsletter/_stand.html", _stand(get_object_or_404(Rundbrief, pk=pk)))


@require_POST
@senden_recht
def aktion(request, pk):
    from apps.antraege import uebersetzen as ki

    r = get_object_or_404(Rundbrief, pk=pk)
    was = request.POST.get("aktion")
    try:
        if was == "senden":
            n = versand.starten(r, str(request.user), _basis(request))
            messages.success(request, f"Der Versand läuft: {n} Mails sind schon gesendet, die "
                                      "übrigen gehen von selbst in Portionen hinaus.")  # fmt: skip
        elif was == "test":
            versand.testmail(r, request.user.email, request.POST.get("sprache", ""),
                             _basis(request))  # fmt: skip
            messages.success(request, f"Testmail an {request.user.email} gesendet.")
        elif was == "uebersetzen":
            fertig, offen = versand.uebersetzen(r)
            if fertig:
                messages.success(request, "Übersetzt: " + ", ".join(fertig) + ". Bitte in der "
                                          "Vorschau ansehen.")  # fmt: skip
            if offen:
                messages.error(request, "Nicht vollständig übersetzt: " + ", ".join(offen) + ".")
        elif was == "anhalten":
            versand.anhalten(r)
        elif was in ("fortsetzen", "erneut"):
            versand.fortsetzen(r, fehler_erneut=was == "erneut")
        elif was == "loeschen" and r.entwurf:
            papierkorb.loeschen(request.user, "Newsletter (Entwurf)", str(r), r,
                                recht=versand.RECHT)  # fmt: skip
            messages.success(request, f"Entwurf „{r}“ in den Papierkorb gelegt.")
            return redirect("newsletter:briefe")
    except (versand.VersandFehler, ki.UebersetzungsFehler) as fehler:
        messages.error(request, str(fehler))
    return redirect("newsletter:brief", r.pk)
