"""„Anschrift erfragen“ (ADR 0278): Liste der Spender ohne vollständige Anschrift, Vorschau der
Mail, Senden. Die Regeln stehen in ``apps/spenden/anschrift.py``."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.adressen.models import Adresse
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.spenden import anschrift, versand
from apps.spenden.views import _jahre


def _jahr(wert) -> int:
    return int(wert) if str(wert or "").isdigit() else timezone.localdate().year


def _zur_liste(jahr: int):
    return redirect(f"{reverse('spenden:anschrift')}?jahr={jahr}")


@rollen.recht_erforderlich("spenden.bestaetigen")
def liste(request):
    jahr = _jahr(request.GET.get("jahr"))
    return render(request, "spenden/anschrift.html", {
        "jahr": jahr, "jahre": _jahre(), "zeilen": anschrift.betroffene(jahr),
        "vorlage": anschrift.vorlage(),
    })  # fmt: skip


@rollen.recht_erforderlich("spenden.bestaetigen")
@require_POST
def email(request, pk):
    """E-Mail-Adresse aus dem Zweck beim Spender eintragen (nur mit dem Recht aufs Adressbuch)."""
    jahr = _jahr(request.POST.get("jahr"))
    if not rollen.hat_recht(request.user, "adressen.bearbeiten"):
        messages.error(request, "Dafür fehlt Ihnen das Recht, Adressen zu bearbeiten.")
        return _zur_liste(jahr)
    a = get_object_or_404(Adresse, pk=pk)
    wer = request.user.get_full_name() or request.user.get_username()
    neu = anschrift.email_uebernehmen(a, jahr, wer)
    if neu:
        messages.success(request, f"E-Mail-Adresse {neu} bei {a.name} eingetragen.")
    else:
        messages.error(request, "Es gibt keine E-Mail-Adresse zum Übernehmen.")
    return _zur_liste(jahr)


@rollen.recht_erforderlich("spenden.bestaetigen")
@require_POST
def vorschau(request):
    """Zeigt die Mail, wie sie die erste angehakte Person bekommt, und alle Empfänger."""
    jahr = _jahr(request.POST.get("jahr"))
    zeilen = anschrift.gewaehlte(jahr, request.POST.getlist("wahl"))
    if anschrift.vorlage() is None:
        messages.error(request, "Es gibt noch keine Vorlage mit der Verwendung "
                                "„Bitte um die Anschrift“.")  # fmt: skip
        return _zur_liste(jahr)
    if not zeilen:
        messages.error(request, "Bitte mindestens einen Spender mit E-Mail-Adresse anhaken.")
        return _zur_liste(jahr)
    betreff, _, html, bilder = anschrift.entwurf(zeilen[0]["adresse"], jahr)
    return render(request, "spenden/anschrift_vorschau.html", {
        "jahr": jahr, "zeilen": zeilen, "betreff": betreff,
        "html": versand._mit_bildern(html, bilder), "vorlage": anschrift.vorlage(),
    })  # fmt: skip


@nicht_in_demo
@rollen.recht_erforderlich("spenden.bestaetigen")
@require_POST
def senden(request):
    jahr = _jahr(request.POST.get("jahr"))
    zeilen = anschrift.gewaehlte(jahr, request.POST.getlist("wahl"))
    gefragt, fehler = anschrift.senden(zeilen, jahr, request.user)
    if gefragt:
        wer = f"{len(gefragt)} Spender" if len(gefragt) > 1 else gefragt[0].name
        messages.success(request, f"{wer} per E-Mail um die Anschrift gebeten.")
    for a, text in fehler:
        messages.error(request, f"{a.name}: {text}")
    if not gefragt and not fehler:
        messages.error(request, "Es wurde nichts gesendet.")
    return _zur_liste(jahr)
