import datetime as dt

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.adressen.models import Adresse
from apps.bank import ablauf, dienst
from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.forms import (
    EinstellungenForm,
    NeueAdresseForm,
    PinForm,
    SpeichernForm,
    ZugangForm,
)
from apps.bank.models import Abruf, BankEinstellungen, Bankzugang, Umsatz
from apps.core import update
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.spenden.models import Spende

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


LANGE_SEKUNDEN = 120  # ab dann der Hinweis, dass der Abruf ungewöhnlich lange dauert


def _zugang_seite(request, zugang, s, **mehr):
    aktiv = s["stand"] in dienst.AKTIV
    letzter = zugang.abrufe.first()
    sekunden = 0
    if aktiv and letzter and letzter.stand == Abruf.Stand.LAEUFT:
        sekunden = int((timezone.now() - letzter.gestartet_am).total_seconds())
    return {
        "ab_vorgabe": ablauf.ab_wann(zugang) if zugang.eingerichtet else None,
        "ab_fruehestens": timezone.localdate() - dt.timedelta(days=ablauf.MAX_ZURUECK_TAGE),
        "heute": timezone.localdate(),
        "letzter": letzter, "lange": sekunden > LANGE_SEKUNDEN,
        "seit": f"{sekunden // 60}:{sekunden % 60:02d} min" if sekunden else "",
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
        try:
            ab = dt.date.fromisoformat(request.POST.get("ab", ""))
        except ValueError:
            ab = None  # leer oder unlesbar: wie bisher kurz vor dem letzten Abruf
        ablauf.abrufen(zugang, _wer(request), pin, ab=ab)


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
    return render(request, "bank/_stand.html",
                  _zugang_seite(request, eigener, s, nachladen=True))  # fmt: skip


# --- Die Umsätze der gewählten Konten ---------------------------------------------------------


@never_cache
@mit_umsaetzen
def umsaetze(request):
    stand = request.GET.get("stand", Umsatz.Stand.OFFEN)
    liste = Umsatz.objects.select_related("spende__adresse")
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
        "darf_spende": rollen.hat_recht(request.user, "spenden.erfassen"),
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
@rollen.recht_erforderlich("spenden.erfassen")
def spende(request, pk):
    """Einen Eingang als Spende übernehmen: Spender wählen (Vorschläge, Suche, neu anlegen);
    gibt es die Spende vermutlich schon, den Umsatz ihr zuordnen statt eine zweite anzulegen."""
    eintrag = get_object_or_404(Umsatz, pk=pk)
    if not bankspenden.moeglich(eintrag):
        messages.error(request, "Dieser Umsatz lässt sich nicht als Spende übernehmen.")
        return redirect("bank:umsaetze")
    darf_anlegen = rollen.hat_recht(request.user, "adressen.bearbeiten")
    neu = NeueAdresseForm(
        request.POST if request.POST.get("aktion") == "neu" else None,
        initial=bankspenden.namensteile(eintrag.name),
    )
    doppelt, gewaehlt = [], None
    if request.method == "POST":
        try:
            aktion = request.POST.get("aktion")
            if aktion == "zuordnen":
                vorhandene = get_object_or_404(Spende, pk=request.POST.get("spende") or 0)
                bankspenden.zuordnen(eintrag, vorhandene, _wer(request))
                messages.success(request, "Der Umsatz ist der vorhandenen Spende zugeordnet.")
                return redirect("bank:umsaetze")
            if aktion == "neu":
                if not darf_anlegen:
                    raise PermissionDenied
                if neu.is_valid():
                    gewaehlt = neu.save()
            else:
                gewaehlt = Adresse.objects.filter(pk=request.POST.get("adresse") or 0).first()
                if not gewaehlt:
                    messages.error(request, "Bitte einen Spender wählen.")
            if gewaehlt:
                doppelt = (
                    [] if "trotzdem" in request.POST else bankspenden.aehnliche(eintrag, gewaehlt)
                )
                if not doppelt:
                    bankspenden.uebernehmen(eintrag, gewaehlt, _wer(request))
                    messages.success(request, f"Als Spende von {gewaehlt.name} übernommen.")
                    return redirect("bank:umsaetze")
        except BankFehler as fehler:
            messages.error(request, str(fehler))
            return redirect("bank:umsaetze")
    q = request.GET.get("q", "").strip()
    return render(request, "bank/spende.html", {
        "u": eintrag, "vorschlaege": bankspenden.vorschlaege(eintrag), "q": q,
        "treffer": bankspenden.nach_namen(q, 20) if q else [], "neu": neu,
        "darf_anlegen": darf_anlegen, "doppelt": doppelt, "gewaehlt": gewaehlt,
    })  # fmt: skip


@never_cache
@mit_umsaetzen
def einstellungen(request):
    darf_schalten = rollen.hat_recht(request.user, "system.update")
    if request.method == "POST" and request.POST.get("dienst") == "an":
        if not darf_schalten:
            raise PermissionDenied
        return _dienst_schalten(request)
    form = EinstellungenForm(request.POST or None, instance=BankEinstellungen.laden())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert.")
        return redirect("bank:einstellungen")
    return render(request, "bank/einstellungen.html", {
        "form": form, "verfuegbar": dienst.verfuegbar(), "darf_schalten": darf_schalten,
        "schalten": update.dienst_stand("bank"), "updater": update.stand().erreichbar,
    })  # fmt: skip


@nicht_in_demo
def _dienst_schalten(request):
    """Den Bank-Dienst auf dem Server einrichten – über den Dienst updater, der dafür nur den
    festen Befehl ./betrieb bank ausführt."""
    try:
        update.dienst_schalten("bank", True, _wer(request))
        messages.success(request, "Der Auftrag ist erteilt. Das dauert einige Minuten.")
    except update.UpdateFehler as fehler:
        messages.error(request, str(fehler))
    return redirect("bank:einstellungen")
