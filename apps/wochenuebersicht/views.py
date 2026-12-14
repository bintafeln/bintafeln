import datetime as dt

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import papierkorb
from apps.core.pdf import pdf_antwort
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle
from apps.wochenuebersicht import auswertung, pdf
from apps.wochenuebersicht.forms import (
    EigeneListeForm,
    KontakteFormset,
    NotizForm,
    PauseForm,
    SelbstabholerForm,
)
from apps.wochenuebersicht.models import (
    EigeneListe,
    Selbstabholer,
    SelbstabholerNotiz,
    SelbstabholerPause,
    StellenReihenfolge,
)

sehen = rollen.recht_erforderlich("wochenuebersicht.sehen")
bearbeiten = rollen.recht_erforderlich("wochenuebersicht.bearbeiten")


VORSCHAU_WOCHEN = 4  # so viele kommende Wochen stehen zur Wahl


def _gewaehlt(request) -> dt.date:
    """Montag der gewählten Kalenderwoche (Feld ``kw`` im Format JJJJ-Www), sonst der dieser
    Woche."""
    try:
        return dt.datetime.strptime(request.GET.get("kw", "") + "-1", "%G-W%V-%u").date()
    except ValueError:
        return auswertung.montag(timezone.localdate())


def _woche(request) -> tuple[dt.date | None, dt.date | None]:
    """(Woche für „mit Abholungen“, Woche für die Vorschau) – höchstens eines davon. Eine
    kommende Woche ist immer Vorschau; eine vergangene oder die laufende zeigt mit dem Haken
    die Abholungen dazu."""
    gewaehlt, diese = _gewaehlt(request), auswertung.montag(timezone.localdate())
    if diese < gewaehlt <= diese + dt.timedelta(weeks=52):
        return None, gewaehlt
    return (min(gewaehlt, diese) if request.GET.get("abholungen") else None), None


def _wochen_auswahl(heute: dt.date) -> list[tuple[str, str]]:
    """Die nächsten Wochen (Vorschau), die laufende und die letzten 7 Kalenderwochen als (Wert
    ``JJJJ-Www``, Beschriftung mit Zeitraum) für das Auswahlmenü, die späteste zuerst."""
    mo = auswertung.montag(heute)
    auswahl = []
    for i in range(VORSCHAU_WOCHEN, -8, -1):
        anfang = mo + dt.timedelta(weeks=i)
        ende = anfang + dt.timedelta(days=6)
        zusatz = " – Vorschau" if i > 0 else (" – diese Woche" if i == 0 else "")
        auswahl.append((anfang.strftime("%G-W%V"),
                        f"KW {anfang:%V} ({anfang:%d.%m.}–{ende:%d.%m.%Y}){zusatz}"))  # fmt: skip
    return auswahl


@never_cache
@sehen
def uebersicht(request):
    heute = timezone.localdate()
    woche, vorschau = _woche(request)
    daten = auswertung.uebersicht(heute, woche, vorschau)
    kw = (vorschau or woche or auswertung.montag(heute)).strftime("%G-W%V")
    return render(request, "wochenuebersicht/uebersicht.html", {**daten, "kw": kw,
                  "wochen": _wochen_auswahl(heute), "eigene": EigeneListe.objects.all(),
                  "abfrage": request.GET.urlencode()})  # fmt: skip


@never_cache
@sehen
def als_pdf(request, art):
    woche, vorschau = _woche(request)
    daten = auswertung.uebersicht(timezone.localdate(), woche, vorschau)
    inhalt = pdf.querformat(daten) if art == "quer" else pdf.hochformat(daten)
    wann = f"vorschau-kw{vorschau:%V}" if vorschau else f"{timezone.localdate():%Y-%m-%d}"
    return pdf_antwort(inhalt, f"wochenuebersicht-{art}-{wann}.pdf")


@never_cache
@sehen
def eigene_pdf(request, kurz):
    """Eigene Liste unter ihrer kurzen Adresse: das Querformat mit eigenem Namen und eigener
    Reihenfolge der Tage (ohne Angabe die laufende Woche)."""
    liste = get_object_or_404(EigeneListe, kurz=kurz)
    woche, vorschau = _woche(request)
    daten = auswertung.uebersicht(timezone.localdate(), woche, vorschau)
    daten["tage"] = auswertung.ordnen(daten["tage"], liste.tage_liste)
    wann = f"vorschau-kw{vorschau:%V}" if vorschau else f"{timezone.localdate():%Y-%m-%d}"
    return pdf_antwort(pdf.querformat(daten, liste.name), f"{liste.kurz}-{wann}.pdf")


@never_cache
@bearbeiten
def eigene(request):
    return render(request, "wochenuebersicht/eigene.html", {
        "liste": [(e, request.build_absolute_uri(reverse("wochenliste:liste", args=[e.kurz])))
                  for e in EigeneListe.objects.all()],
    })  # fmt: skip


@never_cache
@bearbeiten
def eigene_bearbeiten(request, pk=None):
    e = get_object_or_404(EigeneListe, pk=pk) if pk else EigeneListe()
    form = EigeneListeForm(request.POST if request.method == "POST" else None, instance=e)
    if request.method == "POST" and form.is_valid():
        e = form.save()
        messages.success(request, f"„{e.name}“ gespeichert.")
        return redirect("wochenuebersicht:eigene_bearbeiten", pk=e.pk)
    adresse = request.build_absolute_uri(reverse("wochenliste:liste", args=[e.kurz])) if pk else ""
    return render(request, "wochenuebersicht/eigene_bearbeiten.html",
                  {"form": form, "e": e if pk else None, "adresse": adresse})  # fmt: skip


@require_POST
@bearbeiten
def eigene_loeschen(request, pk):
    e = get_object_or_404(EigeneListe, pk=pk)
    papierkorb.loeschen(request.user, "Eigene Liste der Wochenübersicht", e.name, e,
                        recht="wochenuebersicht.bearbeiten")  # fmt: skip
    messages.success(request, f"„{e.name}“ in den Papierkorb gelegt.")
    return redirect("wochenuebersicht:eigene")


def pausen_liste() -> list[SelbstabholerPause]:
    """Laufende und kommende Pausen der Selbstabholer, nach Namen geordnet."""
    offen = SelbstabholerPause.objects.filter(bis__gte=timezone.localdate())
    return list(offen.select_related("selbstabholer").order_by("selbstabholer__name", "von"))


@never_cache
@bearbeiten
def selbstabholer(request):
    return render(request, "wochenuebersicht/selbstabholer.html",
                  {"liste": Selbstabholer.objects.prefetch_related("kontakte"),
                   "pausen": pausen_liste()})  # fmt: skip


@never_cache
@bearbeiten
def selbstabholer_bearbeiten(request, pk=None):
    s = get_object_or_404(Selbstabholer, pk=pk) if pk else Selbstabholer()
    daten = request.POST if request.method == "POST" else None
    form = SelbstabholerForm(daten, instance=s)
    kontakte = KontakteFormset(daten, instance=s, prefix="k")
    if request.method == "POST" and form.is_valid() and kontakte.is_valid():
        with transaction.atomic():
            s = form.save()
            kontakte.instance = s
            kontakte.save()
        messages.success(request, f"„{s.name}“ gespeichert.")
        return redirect("wochenuebersicht:selbstabholer_bearbeiten", pk=s.pk)
    return render(request, "wochenuebersicht/selbstabholer_bearbeiten.html", {
        "form": form, "kontakte": kontakte, "s": s if pk else None,
        "notizen": s.notizen.all() if pk else [], "notiz_form": NotizForm(),
        "pausen": s.pausen.filter(bis__gte=timezone.localdate()) if pk else [],
        "pause_form": PauseForm(prefix="pause"),
    })  # fmt: skip


@require_POST
@bearbeiten
def selbstabholer_pause(request, pk):
    """Eintragen, wann der Selbstabholer nicht abholt (ADR 0054, Nachtrag)."""
    s = get_object_or_404(Selbstabholer, pk=pk)
    form = PauseForm(request.POST, prefix="pause")
    if form.is_valid():
        pause = form.save(commit=False)
        pause.selbstabholer = s
        pause.eingetragen_von = (request.user.get_full_name() or request.user.get_username())[:150]
        pause.save()
        messages.success(request, f"Eingetragen: „{s.name}“ holt vom {pause.von:%d.%m.%Y} bis "
                         f"{pause.bis:%d.%m.%Y} nicht ab.")  # fmt: skip
    else:
        fehler = " ".join(t for liste in form.errors.values() for t in liste)
        messages.error(request, f"Nicht eingetragen: {fehler}")
    return redirect(f"{reverse('wochenuebersicht:selbstabholer_bearbeiten', args=[pk])}#pausen")


@require_POST
@bearbeiten
def selbstabholer_pause_loeschen(request, pk):
    pause = get_object_or_404(SelbstabholerPause.objects.select_related("selbstabholer"), pk=pk)
    ziel = pause.selbstabholer_id
    papierkorb.loeschen(request.user, "Pause eines Selbstabholers", str(pause), pause,
                        recht="wochenuebersicht.bearbeiten")  # fmt: skip
    messages.success(request, "In den Papierkorb gelegt – der Selbstabholer steht wieder in der "
                     "Übersicht.")  # fmt: skip
    return redirect(f"{reverse('wochenuebersicht:selbstabholer_bearbeiten', args=[ziel])}#pausen")


@require_POST
@bearbeiten
def selbstabholer_notiz(request, pk):
    """Gesprächsnotiz anlegen (mit Datum und Verfasser)."""
    s = get_object_or_404(Selbstabholer, pk=pk)
    form = NotizForm(request.POST)
    if form.is_valid() and form.cleaned_data["text"].strip():
        notiz = form.save(commit=False)
        notiz.selbstabholer = s
        notiz.verfasst_von = (request.user.get_full_name() or request.user.get_username())[:150]
        notiz.save()
        messages.success(request, "Notiz gespeichert.")
    return redirect(f"{reverse('wochenuebersicht:selbstabholer_bearbeiten', args=[pk])}#notizen")


@require_POST
@bearbeiten
def selbstabholer_notiz_loeschen(request, pk):
    notiz = get_object_or_404(SelbstabholerNotiz, pk=pk)
    ziel = notiz.selbstabholer_id
    papierkorb.loeschen(request.user, "Notiz zu Selbstabholer",
                        f"{notiz.text[:60]} ({notiz.selbstabholer})", notiz,
                        recht="wochenuebersicht.bearbeiten")  # fmt: skip
    messages.success(request, "Notiz in den Papierkorb gelegt.")
    return redirect(f"{reverse('wochenuebersicht:selbstabholer_bearbeiten', args=[ziel])}#notizen")


@require_POST
@bearbeiten
def selbstabholer_loeschen(request, pk):
    s = get_object_or_404(Selbstabholer, pk=pk)
    papierkorb.loeschen(request.user, "Selbstabholer", s.name, s,
                        recht="wochenuebersicht.bearbeiten")  # fmt: skip
    messages.success(request, f"„{s.name}“ in den Papierkorb gelegt.")
    return redirect("wochenuebersicht:selbstabholer")


@never_cache
@bearbeiten
def reihenfolge(request):
    stellen = list(Ausgabestelle.objects.order_by("name"))
    werte = dict(StellenReihenfolge.objects.values_list("ausgabestelle_id", "reihenfolge"))
    if request.method == "POST":
        for stelle in stellen:
            # Feldname endet auf „reihenfolge“: static/js/reihenfolge.js setzt Griff und ↑/↓ ein
            text = request.POST.get(f"r_{stelle.pk}_reihenfolge", "").strip()
            if text.isdigit():
                StellenReihenfolge.objects.update_or_create(
                    ausgabestelle=stelle, defaults={"reihenfolge": min(int(text), 9999)}
                )
        messages.success(request, "Reihenfolge gespeichert.")
        return redirect("wochenuebersicht:reihenfolge")
    zeilen = sorted(((werte.get(s.pk, 100), s) for s in stellen), key=lambda x: (x[0], x[1].name))
    return render(request, "wochenuebersicht/reihenfolge.html", {"zeilen": zeilen})
