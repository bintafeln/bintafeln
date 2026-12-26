"""Zuwendungsbestätigung zu einer Spende erstellen und verschicken – ein Vorgang in drei Schritten
(ADR 0236): ① zusammenstellen, ② Vorschau mit allem, was der Spender bekommt, ③ Ergebnis.
Die Regeln stehen in ``apps/spenden/versand.py``."""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from apps.core import mail
from apps.core.pdf import pdf_antwort
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.serienbriefe.models import Vorlage
from apps.spenden import versand
from apps.spenden.models import Spende, Zuwendungsbestaetigung

OHNE = "0"  # „ohne Dankesbrief“


def _spende(pk) -> Spende:
    return get_object_or_404(Spende.objects.select_related("adresse"), pk=pk)


def _ort(spende: Spende | None) -> str:
    """Wo die zuletzt gewählte Vorlage gemerkt wird: Geld- und Sachspenden getrennt."""
    sach = spende is not None and spende.art == Spende.Art.SACH
    return "spende-sach" if sach else "spende-geld"


def _vorlage(wert: str | None, spende: Spende | None = None, benutzer=None):
    """Gewählte Vorlage für den Dankesbrief: ``0`` = keiner; leer = die Wahl vom letzten Mal
    (je Konto), sonst die Vorlage „Dank für eine Geldspende“ bzw. „… Sachspende“
    (``versand.standard_vorlage()``). Eine ausdrückliche Wahl wird gemerkt."""
    from apps.serienbriefe import merken

    if wert == OHNE or (wert and wert.isdigit()):
        vorlage = None if wert == OHNE else Vorlage.objects.filter(pk=wert).first()
        if benutzer is not None and (wert == OHNE or vorlage):
            merken.merken(benutzer, _ort(spende), vorlage)
        return vorlage
    return merken.vorlage(benutzer, _ort(spende), versand.standard_vorlage(spende))


def _weg(wert: str | None, plan) -> str:
    if wert == versand.BRIEF or not versand.mail_moeglich(plan):
        return versand.BRIEF
    return versand.EMAIL


def _vorlage_wert(vorlage) -> str:
    return str(vorlage.pk) if vorlage else OHNE


def _plan(request, s: Spende):
    """Der Plan zur Spende – mit der Auswahl von der Adressseite (``nur``), wenn eine mitkommt."""
    daten = request.POST if request.method == "POST" else request.GET
    return versand.planen(s, versand.nur_lesen(daten.get("nur")))


def _zurueck_zur_spende(s: Spende):
    return redirect(reverse("spenden:bearbeiten", args=[s.pk]) + "#versand")


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def versenden(request, pk):
    """① Zusammenstellen: welche Spenden, auf welchem Weg, mit welchem Dankesbrief."""
    s = _spende(pk)
    plan = _plan(request, s)
    vorlage = _vorlage(request.GET.get("vorlage"), s, request.user)
    return render(request, "spenden/versand_zusammenstellen.html", {
        "s": s, "plan": plan, "schritt": 1,
        "mail_moeglich": versand.mail_moeglich(plan),
        "mail_eingerichtet": mail.eingerichtet(),
        "weg": _weg(request.GET.get("weg"), plan),
        "vorlagen": versand.vorlagen(),
        "vorlage_wert": _vorlage_wert(vorlage),
        "standard": versand.standard_vorlage(s), "ort": _ort(s),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def vorschau(request, pk):
    """② Vorschau genau dessen, was verschickt würde (GET) – und dann senden, zum Drucken
    ausstellen oder abbrechen (POST)."""
    s = _spende(pk)
    plan = _plan(request, s)
    daten = request.POST if request.method == "POST" else request.GET
    weg = _weg(daten.get("weg"), plan)
    vorlage = _vorlage(daten.get("vorlage"), s, request.user)
    if request.method == "POST" and request.POST.get("aktion") != "aktualisieren":
        return _ausfuehren(request, s, plan, weg, vorlage)
    if plan.hindernis and plan.bestaetigung is None:
        messages.error(request, plan.hindernis)
        return _zurueck_zur_spende(s)
    betreff, text = _geaendert(request)
    inhalt = versand.vorschau(plan, weg, vorlage, request.user, betreff, text)
    return render(request, "spenden/versand_vorschau.html", {
        "s": s, "plan": plan, "schritt": 2, "weg": weg, "vorlage": vorlage,
        "vorlage_wert": _vorlage_wert(vorlage), "inhalt": inhalt, "aendern": betreff is not None,
        "unterschrift": _hat_unterschrift(request.user),
        "vorlagen": versand.vorlagen(), "standard": versand.standard_vorlage(s),
        "ort": _ort(s),
    })  # fmt: skip


def _geaendert(request) -> tuple[str | None, str | None]:
    """In der Vorschau geänderter Betreff und Text der Mail (nur aus einem POST)."""
    if request.method != "POST":
        return None, None
    return request.POST.get("betreff"), request.POST.get("text")


def _hat_unterschrift(benutzer) -> bool:
    from apps.spenden import bestaetigung as bst

    return bst.eigene_unterschrift(benutzer) is not None


@nicht_in_demo
def _ausfuehren(request, s, plan, weg, vorlage):
    aktion = request.POST.get("aktion")
    ziel = reverse("spenden:versand_ergebnis", args=[s.pk])
    if aktion == "abbrechen":
        return redirect(f"{ziel}?stand=abgebrochen")
    try:
        if aktion == "senden" and weg == versand.EMAIL:
            b = versand.senden(plan, vorlage, request.user, *_geaendert(request))
            return redirect(f"{ziel}?stand=email&nummer={b.nummer}")
        if aktion == "drucken":
            b = versand.drucken(plan, vorlage, request.user)
            wert = _vorlage_wert(vorlage)
            return redirect(f"{ziel}?stand=brief&nummer={b.nummer}&vorlage={wert}")
    except versand.VersandFehler as grund:
        messages.error(request, str(grund))
        return _zurueck_zur_spende(s)
    except mail.MailFehler as grund:
        b = versand.planen(Spende.objects.get(pk=s.pk)).bestaetigung  # schon ausgestellt
        return render(request, "spenden/versand_ergebnis.html", {
            "s": s, "schritt": 3, "stand": "fehler", "fehler": str(grund), "b": b,
            "vorlage_wert": _vorlage_wert(vorlage),
            "betreff": request.POST.get("betreff", ""), "text": request.POST.get("text", ""),
            "wiederholen": [(versand.EMAIL, "senden", "Noch einmal senden"),
                            (versand.BRIEF, "drucken", "Stattdessen ausdrucken")],
        })  # fmt: skip
    raise Http404


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def ergebnis(request, pk):
    """③ Was geschehen ist: per E-Mail verschickt, zum Drucken ausgestellt oder abgebrochen."""
    s = _spende(pk)
    stand = request.GET.get("stand", "")
    if stand not in ("email", "brief", "abgebrochen"):
        raise Http404
    b = None
    if stand != "abgebrochen":
        nummer = request.GET.get("nummer", "")
        b = get_object_or_404(Zuwendungsbestaetigung, nummer=nummer if nummer.isdigit() else -1,
                              spenden=s)  # fmt: skip
    return render(request, "spenden/versand_ergebnis.html", {
        "s": s, "schritt": 3, "stand": stand, "b": b,
        "vorlage_wert": request.GET.get("vorlage", OHNE),
    })  # fmt: skip


@rollen.recht_erforderlich("spenden.bestaetigen")
def brief(request, nummer):
    """Dankesbrief und Bestätigung in einem PDF zum Ausdrucken."""
    b = get_object_or_404(Zuwendungsbestaetigung, nummer=nummer)
    vorlage = _vorlage(request.GET.get("vorlage", OHNE), b.spenden.first())
    return pdf_antwort(versand.brief_pdf(b, vorlage), f"brief-{b.nummer}.pdf")
