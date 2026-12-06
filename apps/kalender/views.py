"""Kalender (ADR 0250): Monat, Woche, Liste; Termine eintragen; Kalender einrichten; Abo und
Export als .ics."""

import calendar
import datetime as dt

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import geheimnis, listen, papierkorb
from apps.kalender import abgleich, caldav, ical, termine
from apps.kalender.caldav import CalDavFehler
from apps.kalender.forms import KalenderForm, SuchenForm, TerminForm
from apps.kalender.models import Kalender, Termin
from apps.konten import rollen

sehen = rollen.recht_erforderlich("kalender.sehen", "kalender.verwalten")
verwalten = rollen.recht_erforderlich("kalender.verwalten")
ANSICHTEN = [("monat", "Monat"), ("woche", "Woche"), ("liste", "Liste")]
LISTE_TAGE = 92
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]  # fmt: skip
SUCHE = "kalender_suche"


def _datum(text, vorgabe):
    try:
        return dt.date.fromisoformat(text)
    except (TypeError, ValueError):
        return vorgabe


def _zeitraum(ansicht: str, tag: dt.date):
    """(von, bis, zurück, vor, Überschrift) der Ansicht um ``tag``."""
    if ansicht == "woche":
        von = tag - dt.timedelta(days=tag.weekday())
        bis = von + dt.timedelta(days=7)
        kw = von.isocalendar()[1]
        return (
            von,
            bis,
            von - dt.timedelta(days=7),
            bis,
            (f"KW {kw}: {von:%d.%m.} – {bis - dt.timedelta(days=1):%d.%m.%Y}"),
        )
    if ansicht == "liste":
        bis = tag + dt.timedelta(days=LISTE_TAGE)
        return (
            tag,
            bis,
            tag - dt.timedelta(days=LISTE_TAGE),
            bis,
            (f"{tag:%d.%m.%Y} – {bis - dt.timedelta(days=1):%d.%m.%Y}"),
        )
    erster = tag.replace(day=1)
    tage = calendar.monthrange(erster.year, erster.month)[1]
    naechster = erster + dt.timedelta(days=tage)
    vorher = (erster - dt.timedelta(days=1)).replace(day=1)
    von = erster - dt.timedelta(days=erster.weekday())
    bis = naechster + dt.timedelta(days=(7 - naechster.weekday()) % 7)
    return von, bis, vorher, naechster, f"{MONATE[erster.month - 1]} {erster.year}"


def _aus(request, quellen) -> set[str]:
    """Ausgeblendete Kalender: im Filter nicht angehakt (nichts angehakt = alle zeigen)."""
    gewaehlt = set(request.GET.getlist("zeigen"))
    return {q[0] for q in quellen if q[0] not in gewaehlt} if gewaehlt else set()


@never_cache
@sehen
def start(request):
    gemerkt = listen.filter_merken(request, "kalender", ("ansicht", "zeigen"))
    if gemerkt:
        return gemerkt
    ansicht = request.GET.get("ansicht")
    ansicht = ansicht if ansicht in dict(ANSICHTEN) else "monat"
    heute = timezone.localdate()
    tag = _datum(request.GET.get("datum"), heute)
    von, bis, zurueck, vor, ueberschrift = _zeitraum(ansicht, tag)
    quellen = termine.quellen(request.user)
    aus = _aus(request, quellen)
    eintraege = termine.eintraege(request.user, von, bis, aus)
    je_tag = {}
    for e in eintraege:
        for t in e.tage:
            if von <= t < bis:
                je_tag.setdefault(t, []).append(e)
    tage = [von + dt.timedelta(days=i) for i in range((bis - von).days)]
    tage = [(t, je_tag.get(t, [])) for t in tage]
    wochen = [tage[i : i + 7] for i in range(0, len(tage), 7)]
    kalender_ = {k.pk: k for k in termine.sichtbare(request.user)}
    fehler = [k for k in kalender_.values() if k.abruf_fehler]
    zeigen = [q for q in quellen if q[0] not in aus]
    filter_teil = "&zeigen=-" + "".join(f"&zeigen={q[0]}" for q in zeigen) if aus else ""
    return render(request, "kalender/start.html", {
        "ansicht": ansicht, "ansichten": ANSICHTEN, "ueberschrift": ueberschrift,
        "tag": tag, "heute": heute, "von": von, "bis": bis, "zurueck": zurueck, "vor": vor,
        "wochen": wochen, "je_tag": je_tag, "wochentage": WOCHENTAGE, "monat": tag.month,
        "liste": [(t, liste) for t, liste in tage if liste],
        "quellen": quellen, "aus": aus, "filter_teil": filter_teil, "fehler": fehler,
        "eintragen": bool(termine.eintragbare(request.user)),
    })  # fmt: skip


def _termin(request, pk) -> Termin:
    termin = get_object_or_404(Termin.objects.select_related("kalender"), pk=pk)
    if not termine.sichtbare(request.user).filter(pk=termin.kalender_id).exists():
        raise Http404
    return termin


def _zurueck(termin_oder_tag) -> str:
    tag = (timezone.localtime(termin_oder_tag.beginn).date()
           if isinstance(termin_oder_tag, Termin) else termin_oder_tag)  # fmt: skip
    return f"{reverse('kalender:start')}?datum={tag:%Y-%m-%d}"


def _speichern(request, form) -> Termin | None:
    t = form.save(commit=False)
    if not t.angelegt_von:
        t.angelegt_von = request.user.get_username()
    try:
        abgleich.speichern(t)
    except CalDavFehler as fehler:
        form.add_error(None, f"Nicht gespeichert: {fehler}")
        return None
    return t


@never_cache
@sehen
def termin_neu(request):
    eintragbar = termine.eintragbare(request.user)
    if not eintragbar:
        raise Http404
    tag = _datum(request.GET.get("tag"), timezone.localdate())
    form = TerminForm(request.POST or None, kalender=eintragbar,
                      initial={"tag": tag, "von": dt.time(10)})  # fmt: skip
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["kalender"] not in eintragbar:
            raise Http404
        t = _speichern(request, form)
        if t:
            messages.success(request, f"„{t.titel}“ eingetragen.")
            return redirect(_zurueck(t))
    return render(request, "kalender/termin.html", {"form": form, "neu": True,
                                                    "zurueck": _zurueck(tag)})  # fmt: skip


@never_cache
@sehen
def termin(request, pk):
    t = _termin(request, pk)
    darf = termine.darf_eintragen(request.user, t.kalender)
    aenderbar = darf and termine.aenderbar(t)
    form = None
    if aenderbar:
        form = TerminForm(request.POST or None, instance=t, kalender=[t.kalender])
        if request.method == "POST" and form.is_valid() and _speichern(request, form):
            messages.success(request, "Gespeichert.")
            return redirect(_zurueck(t))
    elif request.method == "POST":
        raise Http404
    return render(request, "kalender/termin.html", {
        "form": form, "t": t, "darf": darf, "aenderbar": aenderbar, "zurueck": _zurueck(t),
    })  # fmt: skip


@require_POST
@sehen
def termin_loeschen(request, pk):
    t = _termin(request, pk)
    if not termine.darf_eintragen(request.user, t.kalender):
        raise Http404
    zurueck = _zurueck(t)
    if t.kalender.ist_caldav:
        try:
            abgleich.loeschen_vom_server(t)
        except CalDavFehler as fehler:
            messages.error(request, f"Nicht gelöscht: {fehler}")
            return redirect("kalender:termin", t.pk)
        messages.success(request, f"„{t.titel}“ gelöscht – auch auf dem Server.")
    else:
        papierkorb.loeschen(request.user, "Termin", str(t), t, recht="kalender.verwalten")
        messages.success(request, f"„{t.titel}“ liegt im Papierkorb.")
    return redirect(zurueck)


@never_cache
@sehen
def export(request):
    """Der gezeigte Zeitraum als .ics zum Herunterladen."""
    heute = timezone.localdate()
    von = _datum(request.GET.get("von"), heute.replace(day=1))
    bis = _datum(request.GET.get("bis"), von + dt.timedelta(days=31))
    bis = min(max(bis, von + dt.timedelta(days=1)), von + dt.timedelta(days=800))
    aus = _aus(request, termine.quellen(request.user))
    text = ical.datei(termine.eintraege(request.user, von, bis, aus), "bintafeln",
                      request.build_absolute_uri("/").rstrip("/"))  # fmt: skip
    antwort = HttpResponse(text, content_type="text/calendar; charset=utf-8")
    antwort["Content-Disposition"] = f'attachment; filename="kalender-{von:%Y-%m-%d}.ics"'
    return antwort


@never_cache
def abo(request, schluessel):
    """Abo-Link für Handy oder Outlook, ohne Anmeldung – der Schlüssel im Link ist der Zugang.
    Es gelten die Rechte der Person bei jedem Abruf; ein gesperrtes Konto bekommt nichts."""
    eintrag = ical.abo_finden(schluessel)
    if not eintrag or not eintrag.benutzer.is_active:
        raise Http404
    benutzer = eintrag.benutzer
    if not rollen.hat_recht(benutzer, "kalender.sehen", "kalender.verwalten"):
        raise Http404
    jetzt = timezone.now()
    if not eintrag.abgerufen_am or jetzt - eintrag.abgerufen_am > dt.timedelta(hours=1):
        type(eintrag).objects.filter(pk=eintrag.pk).update(abgerufen_am=jetzt)
    heute = timezone.localdate()
    liste = termine.eintraege(benutzer, heute - ical.ZURUECK, heute + ical.VORAUS)
    from apps.core.models import TafelEinstellungen

    name = TafelEinstellungen.laden().name or "bintafeln"
    text = ical.datei(liste, name, request.build_absolute_uri("/").rstrip("/"))
    return HttpResponse(text, content_type="text/calendar; charset=utf-8")


@require_POST
@sehen
def abo_neu(request):
    schluessel = ical.abo_erzeugen(request.user)
    request.session["kalender_abo_link"] = request.build_absolute_uri(
        reverse("kalender:abo", args=[schluessel])
    )
    messages.success(request, "Neuer Abo-Link erzeugt – ein früherer gilt nicht mehr.")
    return redirect(reverse("konten:mein_konto") + "#kalender-abo")


@require_POST
@sehen
def abo_ende(request):
    from apps.kalender.models import KalenderAbo

    KalenderAbo.objects.filter(benutzer=request.user).delete()  # nur ein Prüfwert, kein Inhalt
    messages.success(request, "Abo beendet – der Link gilt nicht mehr.")
    return redirect(reverse("konten:mein_konto") + "#kalender-abo")


# --- Kalender einrichten ---------------------------------------------------------------------


@never_cache
@verwalten
def einrichten(request):
    return render(request, "kalender/einrichten.html", {
        "kalender": Kalender.objects.prefetch_related("sehen", "eintragen"),
    })  # fmt: skip


@never_cache
@verwalten
def kalender_bearbeiten(request, pk=None):
    kalender = get_object_or_404(Kalender, pk=pk) if pk else None
    form = KalenderForm(request.POST or None, instance=kalender)
    if request.method == "POST" and form.is_valid():
        neu = kalender is None
        kalender = form.save()
        if neu:
            messages.success(request, f"Kalender „{kalender}“ angelegt.")
        return redirect("kalender:kalender", kalender.pk)
    suche = request.session.get(SUCHE) if kalender else None
    if suche and suche.get("kalender") != kalender.pk:
        suche = None
    return render(request, "kalender/kalender.html", {
        "form": form, "k": kalender, "suchen": SuchenForm(initial={
            "benutzer": kalender.caldav_benutzer if kalender else ""}),
        "gefunden": suche["gefunden"] if suche else None,
    })  # fmt: skip


@require_POST
@verwalten
def suchen(request, pk):
    """Kalender des Kontos auf dem Server suchen; die Auswahl übernimmt ``uebernehmen``. Das
    Passwort liegt solange nur verschlüsselt in der Sitzung."""
    kalender = get_object_or_404(Kalender, pk=pk)
    form = SuchenForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Bitte Server, Benutzername und Passwort angeben.")
        return redirect("kalender:kalender", pk)
    d = form.cleaned_data
    try:
        gefunden = caldav.kalender_suchen(d["server"], d["benutzer"], d["passwort"])
    except CalDavFehler as fehler:
        messages.error(request, str(fehler))
        return redirect("kalender:kalender", pk)
    request.session[SUCHE] = {
        "kalender": kalender.pk, "benutzer": d["benutzer"],
        "passwort": geheimnis.verschluesseln(d["passwort"]),
        "gefunden": [{"adresse": g.adresse, "name": g.name} for g in gefunden],
    }  # fmt: skip
    return redirect(reverse("kalender:kalender", args=[pk]) + "#gefunden")


@require_POST
@verwalten
def uebernehmen(request, pk):
    kalender = get_object_or_404(Kalender, pk=pk)
    suche = request.session.pop(SUCHE, None)
    try:
        nr = int(request.POST.get("nr", ""))
        gewaehlt = suche["gefunden"][nr] if suche and suche["kalender"] == pk else None
    except (ValueError, IndexError):
        gewaehlt = None
    if not gewaehlt:
        messages.error(request, "Bitte noch einmal suchen.")
        return redirect("kalender:kalender", pk)
    kalender.caldav_adresse = gewaehlt["adresse"]
    kalender.caldav_benutzer = suche["benutzer"]
    kalender.caldav_passwort = suche["passwort"]
    kalender.save()
    try:
        anzahl = abgleich.abrufen(kalender)
        messages.success(request, f"Verbunden mit „{gewaehlt['name']}“: {anzahl} Termine geholt.")
    except CalDavFehler as fehler:
        messages.error(request, f"Verbunden, aber der Abruf ging nicht: {fehler}")
    return redirect("kalender:kalender", pk)


@require_POST
@verwalten
def abrufen(request, pk):
    kalender = get_object_or_404(Kalender, pk=pk)
    if not kalender.ist_caldav:
        raise Http404
    try:
        anzahl = abgleich.abrufen(kalender)
        messages.success(request, f"„{kalender}“: {anzahl} Termine abgeglichen.")
    except CalDavFehler as fehler:
        messages.error(request, f"„{kalender}“: {fehler}")
    if request.POST.get("weiter") == "liste":
        return redirect("kalender:einrichten")
    return redirect("kalender:kalender", pk)


@require_POST
@verwalten
def kalender_loeschen(request, pk):
    kalender = get_object_or_404(Kalender, pk=pk)
    papierkorb.loeschen(request.user, "Kalender", str(kalender), kalender,
                        recht="kalender.verwalten")  # fmt: skip
    hinweis = " Auf dem Server bleibt alles, wie es ist." if kalender.ist_caldav else ""
    messages.success(request, f"Kalender „{kalender}“ liegt im Papierkorb.{hinweis}")
    return redirect("kalender:einrichten")
