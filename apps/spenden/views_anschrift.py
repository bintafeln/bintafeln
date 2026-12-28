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


def _nur(wert) -> str:
    """Nummer der einen Adresse, wenn die Seite nur für sie geöffnet wurde (von der Spende aus)."""
    return str(wert) if str(wert or "").isdigit() else ""


def _zur_liste(jahr: int, nur: str = ""):
    return redirect(
        f"{reverse('spenden:anschrift')}?jahr={jahr}" + (f"&adresse={nur}" if nur else "")
    )


@rollen.recht_erforderlich("spenden.bestaetigen")
def liste(request):
    """Alle Betroffenen des Jahres – mit ``?adresse=`` nur diese eine Person, mit ``?q=`` gesucht
    (Name, Ort, E-Mail-Adresse)."""
    jahr = _jahr(request.GET.get("jahr"))
    nur, q = _nur(request.GET.get("adresse")), request.GET.get("q", "").strip()
    ohne_anschrift = anschrift.betroffene(jahr)
    # Nur wer sich per E-Mail fragen lässt; von der Seite einer Spende aus trotzdem diese Person
    alle = anschrift.erreichbare(ohne_anschrift)
    zeilen, sort = anschrift.sortieren(
        anschrift.eingrenzen(ohne_anschrift if nur else alle, nur, q), request.GET.get("sort", "")
    )
    return render(request, "spenden/anschrift.html", {
        "jahr": jahr, "jahre": _jahre(), "zeilen": zeilen, "gesamt": len(alle), "nur": nur, "q": q,
        "ohne_email": len(ohne_anschrift) - len(alle),
        "sort": sort,
        "vorlage": anschrift.vorlage(),
    })  # fmt: skip


@rollen.recht_erforderlich("spenden.bestaetigen")
@require_POST
def email(request, pk):
    """E-Mail-Adresse aus dem Zweck beim Spender eintragen (nur mit dem Recht aufs Adressbuch)."""
    jahr, nur = _jahr(request.POST.get("jahr")), _nur(request.POST.get("adresse"))
    if not rollen.hat_recht(request.user, "adressen.bearbeiten"):
        messages.error(request, "Dafür fehlt Ihnen das Recht, Adressen zu bearbeiten.")
        return _zur_liste(jahr, nur)
    a = get_object_or_404(Adresse, pk=pk)
    wer = request.user.get_full_name() or request.user.get_username()
    neu = anschrift.email_uebernehmen(a, jahr, wer)
    if neu:
        messages.success(request, f"E-Mail-Adresse {neu} bei {a.name} eingetragen.")
    else:
        messages.error(request, "Es gibt keine E-Mail-Adresse zum Übernehmen.")
    return _zur_liste(jahr, nur)


@rollen.recht_erforderlich("spenden.bestaetigen")
@require_POST
def vorschau(request):
    """Zeigt die Mail, wie sie die erste angehakte Person bekommt, und alle Empfänger."""
    jahr, nur = _jahr(request.POST.get("jahr")), _nur(request.POST.get("adresse"))
    zeilen = anschrift.gewaehlte(jahr, request.POST.getlist("wahl"))
    if anschrift.vorlage() is None:
        messages.error(request, "Es gibt noch keine Vorlage mit der Verwendung "
                                "„Bitte um die Anschrift“.")  # fmt: skip
        return _zur_liste(jahr, nur)
    if not zeilen:
        messages.error(request, "Bitte mindestens einen Spender mit E-Mail-Adresse anhaken.")
        return _zur_liste(jahr, nur)
    betreff, _, html, bilder = anschrift.entwurf(zeilen[0]["adresse"], jahr)
    return render(request, "spenden/anschrift_vorschau.html", {
        "jahr": jahr, "nur": nur, "zeilen": zeilen, "betreff": betreff,
        "html": versand._mit_bildern(html, bilder), "vorlage": anschrift.vorlage(),
    })  # fmt: skip


@nicht_in_demo
@rollen.recht_erforderlich("spenden.bestaetigen")
@require_POST
def senden(request):
    jahr, nur = _jahr(request.POST.get("jahr")), _nur(request.POST.get("adresse"))
    zeilen = anschrift.gewaehlte(jahr, request.POST.getlist("wahl"))
    gefragt, fehler = anschrift.senden(zeilen, jahr, request.user)
    if gefragt:
        wer = f"{len(gefragt)} Spender" if len(gefragt) > 1 else gefragt[0].name
        messages.success(request, f"{wer} per E-Mail um die Anschrift gebeten.")
    for a, text in fehler:
        messages.error(request, f"{a.name}: {text}")
    if not gefragt and not fehler:
        messages.error(request, "Es wurde nichts gesendet.")
    return _zur_liste(jahr, nur)
