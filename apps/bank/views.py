from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.bank import ablauf, dienst
from apps.bank.dienst import BankFehler
from apps.bank.forms import EinstellungenForm, PinForm, SpeichernForm, ZugangForm
from apps.bank.models import Abruf, BankEinstellungen, Bankzugang, Umsatz
from apps.konten import rollen
from apps.konten.views import nicht_in_demo

mit_zugang = rollen.recht_erforderlich("bank.zugang")
mit_umsaetzen = rollen.recht_erforderlich("bank.umsaetze")
JE_SEITE = 100


def _wer(request) -> str:
    return request.user.get_full_name() or request.user.get_username()


# --- Der eigene Bankzugang (nur das Konto, dem er gehört) ------------------------------------


@never_cache
@mit_zugang
@nicht_in_demo
def zugang_neu(request):
    form = ZugangForm(request.POST or None, instance=Bankzugang(benutzer=request.user))
    if request.method == "POST" and form.is_valid():
        neu = form.save()
        try:
            ablauf.verbinden(neu, form.cleaned_data["pin"])
        except BankFehler as fehler:
            messages.error(request, str(fehler))
        return redirect("bank:zugang", pk=neu.pk)
    return render(request, "bank/zugang.html", {
        "form": form, "zugang": None, "verfuegbar": dienst.verfuegbar(),
    })  # fmt: skip


def _zugang_seite(request, zugang, s, **mehr):
    aktiv = s["stand"] in dienst.AKTIV
    return {
        "zugang": zugang, "s": s, "aktiv": aktiv, "verfuegbar": dienst.verfuegbar(),
        "pin_form": PinForm(zugang=zugang),
        "abrufe": zugang.abrufe.all()[:10],
        "form": ZugangForm(instance=zugang),
        "speichern_form": SpeichernForm(zugang=zugang, initial={
            "pin_speichern": zugang.pin_gespeichert, "naechtlich": zugang.naechtlich}),
        **mehr,
    }  # fmt: skip


def _aktion(request, zugang) -> None:  # noqa: C901 – eine Aktion je Knopf der Seite
    """Führt den Knopf der Zugangs-Seite aus. Alles hier gilt nur für den eigenen Zugang."""
    aktion, pin = request.POST.get("aktion", ""), request.POST.get("pin", "")
    if aktion == "verbinden":
        form = ZugangForm(request.POST, instance=zugang)
        if not form.is_valid():
            for fehler in form.errors.values():
                messages.error(request, " ".join(fehler))
            return
        form.save()
        ablauf.verbinden(zugang, pin)
    elif aktion == "verfahren":
        ablauf.verfahren_waehlen(zugang, request.POST.get("verfahren", ""), pin)
    elif aktion == "konten_neu":
        ablauf.konten_neu_holen(zugang, pin)
    elif aktion == "konten":
        gewaehlt = {k: request.POST.get(f"name_{k}", "") for k in request.POST.getlist("konto")}
        ablauf.konten_waehlen(zugang, gewaehlt)
        messages.success(request, "Die Konten sind gespeichert. Sie können jetzt abrufen.")
    elif aktion == "speichern":
        form = SpeichernForm(request.POST, zugang=zugang)
        if not form.is_valid():
            for fehler in form.errors.values():
                messages.error(request, " ".join(fehler))
            return
        d = form.cleaned_data
        if not d["pin_speichern"]:
            ablauf.pin_speichern(zugang, "")
        elif d["pin"]:
            ablauf.pin_speichern(zugang, d["pin"])
        zugang.naechtlich = bool(d["naechtlich"] and zugang.pin_gespeichert)
        zugang.save(update_fields=["naechtlich", "geaendert_am"])
        messages.success(request, "Gespeichert.")
    elif aktion == "abrufen":
        ablauf.abrufen(zugang, _wer(request), pin)


@never_cache
@mit_zugang
def zugang(request, pk):
    """Einrichten, abrufen, PIN und automatischen Abruf einstellen, löschen – der eigene Zugang."""
    eigener = ablauf.eigener(request.user, pk)
    if request.method == "POST":
        return _zugang_post(request, eigener)
    s = ablauf.fortschreiben(eigener)
    return render(request, "bank/zugang.html", _zugang_seite(request, eigener, s))


@nicht_in_demo
def _zugang_post(request, eigener):
    try:
        if request.POST.get("aktion") == "loeschen":
            ablauf.loeschen(eigener)
            messages.success(request, "Der Bankzugang ist gelöscht.")
            return redirect(reverse("konten:mein_konto") + "#bankzugang")
        _aktion(request, eigener)
    except BankFehler as fehler:
        messages.error(request, str(fehler))
    return redirect("bank:zugang", pk=eigener.pk)


@never_cache
@mit_zugang
def zugang_stand(request, pk):
    """Der Stand zum Nachladen; POST meldet die Freigabe, bricht ab oder schließt eine Meldung."""
    eigener = ablauf.eigener(request.user, pk)
    if request.method == "POST":
        aktion = request.POST.get("aktion")
        try:
            if aktion == "freigegeben":
                ablauf.freigegeben(eigener)
            elif aktion == "abbrechen":
                ablauf.abbrechen(eigener)
            elif aktion == "verwerfen":
                ablauf.verwerfen(eigener)
        except BankFehler as fehler:
            messages.error(request, str(fehler))
    s = ablauf.fortschreiben(eigener)
    return render(request, "bank/_stand.html", _zugang_seite(request, eigener, s))


# --- Die Umsätze der gewählten Konten ---------------------------------------------------------


@never_cache
@mit_umsaetzen
def umsaetze(request):
    stand = request.GET.get("stand", Umsatz.Stand.OFFEN)
    liste = Umsatz.objects.all()
    if stand in Umsatz.Stand.values:
        liste = liste.filter(stand=stand)
    q = request.GET.get("q", "").strip()
    if q:
        liste = liste.filter(Q(name__icontains=q) | Q(zweck__icontains=q) | Q(iban__icontains=q))
    seite = Paginator(liste, JE_SEITE).get_page(request.GET.get("seite"))
    return render(request, "bank/umsaetze.html", {
        "seite": seite, "filter": {"stand": stand, "q": q}, "staende": Umsatz.Stand.choices,
        "summe": liste.aggregate(s=Sum("betrag"))["s"] or 0,
        "offen": Umsatz.objects.filter(stand=Umsatz.Stand.OFFEN).count(),
        "abrufe": Abruf.objects.all()[:5],
        "meine": Bankzugang.objects.filter(benutzer=request.user)
        if rollen.hat_recht(request.user, "bank.zugang") else [],
        "verfuegbar": dienst.verfuegbar(),
    })  # fmt: skip


@require_POST
@mit_umsaetzen
def umsatz(request, pk):
    eintrag = get_object_or_404(Umsatz, pk=pk)
    try:
        ablauf.bearbeiten(eintrag, request.POST.get("stand", ""), _wer(request))
    except BankFehler as fehler:
        messages.error(request, str(fehler))
    zurueck = request.POST.get("zurueck", "")
    if not zurueck.startswith(reverse("bank:umsaetze")):
        zurueck = reverse("bank:umsaetze")
    return redirect(zurueck)


@never_cache
@mit_umsaetzen
def einstellungen(request):
    form = EinstellungenForm(request.POST or None, instance=BankEinstellungen.laden())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert.")
        return redirect("bank:einstellungen")
    return render(request, "bank/einstellungen.html", {
        "form": form, "verfuegbar": dienst.verfuegbar(),
    })  # fmt: skip
