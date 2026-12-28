"""Kalender (ADR 0250): Monat, Woche, Tag, Liste; Termine eintragen; Kalender einrichten; Abo und
Export als .ics."""

import calendar
import contextlib
import datetime as dt

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import listen, papierkorb
from apps.kalender import abgleich, caldav, ical, termine
from apps.kalender import erinnerungen as erinnerungen_regeln
from apps.kalender.caldav import CalDavFehler
from apps.kalender.forms import KalenderForm, TerminForm, ZugangForm
from apps.kalender.models import Kalender, Termin, Zugang
from apps.konten import rollen

sehen = rollen.recht_erforderlich(*termine.ALLE_RECHTE)
verwalten = rollen.recht_erforderlich("kalender.verwalten")
ANSICHTEN = [("monat", "Monat"), ("wochen", "5 Wochen"), ("woche", "Woche"), ("tag", "Tag"),
             ("liste", "Liste")]  # fmt: skip
WOCHEN = 5  # Ansicht „5 Wochen“: ab der Woche des Tages, blättern wochenweise
LISTE_TAGE = 92
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
WOCHENTAGE_LANG = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag",
                   "Sonntag"]  # fmt: skip
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]  # fmt: skip


def _datum(text, vorgabe):
    try:
        return dt.date.fromisoformat(text)
    except (TypeError, ValueError):
        return vorgabe


def _zeitraum(ansicht: str, tag: dt.date):
    """(von, bis, zurück, vor, Überschrift) der Ansicht um ``tag``."""
    if ansicht == "tag":
        morgen = tag + dt.timedelta(days=1)
        return (tag, morgen, tag - dt.timedelta(days=1), morgen,
                f"{WOCHENTAGE_LANG[tag.weekday()]}, {tag:%d.%m.%Y}")  # fmt: skip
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
    if ansicht == "wochen":
        von = tag - dt.timedelta(days=tag.weekday())
        bis = von + dt.timedelta(weeks=WOCHEN)
        return (von, bis, von - dt.timedelta(days=7), von + dt.timedelta(days=7),
                f"{von:%d.%m.} – {bis - dt.timedelta(days=1):%d.%m.%Y}")  # fmt: skip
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


def _wochenende(eintraege, von: dt.date, bis: dt.date) -> set[int]:
    """Welche der Spalten Samstag (5) und Sonntag (6) zu zeigen sind: nur, wenn im Zeitraum ein
    Termin eigens auf diesem Tag liegt – also ganz am Wochenende. Was nur darüber hinwegläuft
    (eine Schließzeit über zwei Wochen, ein Urlaub), holt die Spalte nicht hervor."""
    zeigen = set()
    for e in eintraege:
        if all(t.weekday() >= 5 for t in e.tage):
            zeigen.update(t.weekday() for t in e.tage if von <= t < bis)
    return zeigen


def _aus(request, quellen) -> set[str]:
    """Ausgeblendete Kalender: im Filter nicht angehakt (nichts angehakt = alle zeigen)."""
    gewaehlt = set(request.GET.getlist("zeigen"))
    return {q[0] for q in quellen if q[0] not in gewaehlt} if gewaehlt else set()


@never_cache
@sehen
def start(request):
    gemerkt = listen.filter_merken(request, "kalender", ("ansicht", "zeigen", "we"))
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
    spalten = list(range(7))
    mit_wochenende = request.GET.get("we") == "1"  # Häkchen „Sa/So immer zeigen“
    raster = ansicht in ("monat", "wochen", "woche")
    if raster and not mit_wochenende:  # Samstag und Sonntag nur mit eigenem Termin
        wochenende = _wochenende(eintraege, von, bis)
        spalten = [n for n in spalten if n < 5 or n in wochenende]
        wochen = [[z for z in woche if z[0].weekday() in spalten] for woche in wochen]
    kalender_ = {k.pk: k for k in termine.sichtbare(request.user)}
    fehler = [k for k in kalender_.values() if k.abruf_fehler]
    zeigen = [q for q in quellen if q[0] not in aus]
    filter_teil = "&zeigen=-" + "".join(f"&zeigen={q[0]}" for q in zeigen) if aus else ""
    if mit_wochenende:
        filter_teil += "&we=1"
    return render(request, "kalender/start.html", {
        "ansicht": ansicht, "ansichten": ANSICHTEN, "ueberschrift": ueberschrift,
        "tag": tag, "heute": heute, "von": von, "bis": bis, "zurueck": zurueck, "vor": vor,
        "wochen": wochen, "je_tag": je_tag, "wochentage": [WOCHENTAGE[n] for n in spalten],
        "spalten": len(spalten), "raster": raster, "mit_wochenende": mit_wochenende,
        "monat": tag.month if ansicht == "monat" else None,  # „5 Wochen“ graut keinen Monat aus
        "liste": [(t, liste) for t, liste in tage if liste],
        "quellen": quellen, "aus": aus, "filter_teil": filter_teil, "fehler": fehler,
        "eintragen": bool(termine.eintragbare(request.user)),
    })  # fmt: skip


@require_POST
@sehen
def einsaetze(request):
    """„Mein Konto“: Meine Einsätze in einem vorhandenen Kalender zeigen (ADR 0258)."""
    if termine.einsaetze_zuordnen(request.user, request.POST.get("quelle", ""),
                                  request.POST.get("ziel", "")):  # fmt: skip
        messages.success(request, "Gespeichert: Wo Ihre Einsätze im Kalender stehen.")
    else:
        messages.error(request, "Diesen Kalender können Sie dafür nicht wählen.")
    return redirect(reverse("konten:mein_konto") + "#kalender-abo")


@require_POST
@sehen
def farbe(request):
    """Selbst gewählte Farbe einer Quelle merken (ADR 0256); „alle“ vergisst alle eigenen."""
    if request.POST.get("alle"):  # von „Mein Konto“
        for kennung in termine.eigene_farben(request.user):
            termine.farbe_setzen(request.user, kennung, None)
        messages.success(request, "Im Kalender gelten wieder die üblichen Farben.")
        return redirect(reverse("konten:mein_konto") + "#kalender-abo")
    elif not termine.farbe_setzen(request.user, request.POST.get("quelle", ""),
                                  request.POST.get("farbe", "")):  # fmt: skip
        messages.error(request, "Diese Farbe ließ sich nicht merken.")
    return redirect("kalender:start")


def _termin(request, pk) -> Termin:
    termin = get_object_or_404(Termin.objects.select_related("kalender"), pk=pk)
    if not termine.sichtbare(request.user).filter(pk=termin.kalender_id).exists():
        raise Http404
    return termin


def _zurueck(termin_oder_tag) -> str:
    tag = (timezone.localtime(termin_oder_tag.beginn).date()
           if isinstance(termin_oder_tag, Termin) else termin_oder_tag)  # fmt: skip
    return f"{reverse('kalender:start')}?datum={tag:%Y-%m-%d}"


def _speichern(request, form, alt: Kalender | None = None) -> Termin | None:
    """Speichert den Termin; steht er jetzt in einem anderen Kalender als ``alt``, zieht er um."""
    t = form.save(commit=False)
    if not t.angelegt_von:
        t.angelegt_von = request.user.get_username()
    try:
        if alt and alt.pk != t.kalender_id:
            warnung = abgleich.umziehen(t, alt)
            if warnung:
                messages.warning(request, warnung)
        else:
            abgleich.speichern(t)
    except CalDavFehler as fehler:
        form.add_error(None, f"Nicht gespeichert: {fehler}")
        return None
    return t


def _am(request, t: Termin) -> dt.datetime | None:
    """Der eine Termin einer Serie, von dem aus die Seite geöffnet wurde (``?am=…``)."""
    if t.abweichung_von:
        return t.abweichung_von
    if not t.wiederholung:
        return None
    text = request.POST.get("am") or request.GET.get("am") or ""
    try:
        am = timezone.make_aware(dt.datetime.strptime(text, "%Y-%m-%dT%H:%M"))
    except ValueError:
        return None
    return am if am >= t.beginn else None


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
    form = None
    if darf:
        alt = t.kalender
        eintragbar = termine.eintragbare(request.user)
        form = TerminForm(request.POST or None, instance=t, kalender=eintragbar)
        if request.method == "POST" and form.is_valid():
            if form.cleaned_data["kalender"] not in eintragbar:
                raise Http404
            if _speichern(request, form, alt):
                messages.success(request, "Gespeichert.")
                return redirect(_zurueck(t))
    elif request.method == "POST":
        raise Http404
    am = _am(request, t)
    return render(request, "kalender/termin.html", {
        "form": form, "t": t, "darf": darf, "zurueck": _zurueck(t), "am": am,
        "am_text": abgleich.ortszeit(am) if am else "",
        "verwalten": termine.verwaltet(request.user),
    })  # fmt: skip


@require_POST
@sehen
def termin_verschieben(request, pk):
    """Ein Termin per Ziehen auf einen anderen Tag: Uhrzeit und Dauer bleiben. Nur einzelne
    Termine (keine Serie) in Kalendern, in die man einträgt; bei CalDAV zuerst auf dem Server.
    Antwort für das Skript: 204 oder 400 mit der Meldung als Text."""
    t = _termin(request, pk)
    if not termine.darf_eintragen(request.user, t.kalender):
        raise Http404
    if t.wiederholung or t.abweichung_von:
        return HttpResponse("Termine einer Serie lassen sich nur über „Ändern“ verschieben.",
                            status=400, content_type="text/plain; charset=utf-8")  # fmt: skip
    try:
        ziel = dt.date.fromisoformat(request.POST.get("tag", ""))
    except ValueError:
        return HttpResponse("Kein gültiger Tag.", status=400,
                            content_type="text/plain; charset=utf-8")  # fmt: skip
    tage = (ziel - timezone.localtime(t.beginn).date()).days
    if tage:
        # in Ortszeit verschieben, damit die Uhrzeit auch über eine Zeitumstellung gleich bleibt
        for feld in ("beginn", "ende"):
            alt = timezone.localtime(getattr(t, feld))
            neu = dt.datetime.combine(alt.date() + dt.timedelta(days=tage), alt.time())
            setattr(t, feld, timezone.make_aware(neu))
        try:
            abgleich.speichern(t)
        except CalDavFehler as fehler:
            return HttpResponse(f"Nicht verschoben: {fehler}", status=400,
                                content_type="text/plain; charset=utf-8")  # fmt: skip
        messages.success(request, f"„{t.titel}“ auf {ziel:%d.%m.%Y} verschoben.")
    return HttpResponse(status=204)


@require_POST
@sehen
def termin_loeschen(request, pk):
    t = _termin(request, pk)
    if not termine.darf_eintragen(request.user, t.kalender):
        raise Http404
    zurueck = _zurueck(t)
    am = _am(request, t)
    if am and request.POST.get("nur") == "einen":
        try:
            abgleich.einen_loeschen(t, am)
        except CalDavFehler as fehler:
            messages.error(request, f"Nicht gelöscht: {fehler}")
            return redirect("kalender:termin", t.pk)
        messages.success(request, f"„{t.titel}“ am {timezone.localtime(am):%d.%m.%Y} gelöscht.")
        return redirect(_zurueck(timezone.localtime(am).date()))
    if t.abweichung_von:
        # der einzeln geänderte Termin gehört zur Serie – ganz löschen geht nur dort
        t = t.kalender.termine.filter(uid=t.uid, abweichung_von__isnull=True).first() or t
    if t.kalender.besitzer_id:
        # Private Termine sieht nur die Person selbst – im Papierkorb sähe sie der Admin (ADR 0253)
        t.delete()
        messages.success(request, f"„{t.titel}“ gelöscht.")
    elif t.kalender.ist_caldav:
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
    if not termine.hat_kalender(benutzer):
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
    """Eine Seite für alles: oben die Zugänge (Konten bei GMX, Nextcloud …), darunter alle
    Kalender – die der Zugänge mit „in bintafeln zeigen“ und die nur in bintafeln."""
    kalender = (Kalender.objects.filter(besitzer__isnull=True).select_related("zugang")
                .prefetch_related("sehen", "eintragen", "personen"))  # fmt: skip
    zugaenge = list(Zugang.objects.all())
    for z in zugaenge:
        z.liste = [k for k in kalender if k.zugang_id == z.pk]
        z.alle_gezeigt = all(k.zeigen for k in z.liste)
    return render(request, "kalender/einrichten.html", {
        "zugaenge": zugaenge, "eigene": [k for k in kalender if not k.zugang_id],
    })  # fmt: skip


def _gefunden(request, zugang, neu):
    if neu:
        namen = ", ".join(f"„{k.name}“" for k in neu)
        messages.success(request, f"{len(neu)} Kalender gefunden und eingeschaltet: {namen}. "
                         "Was bintafeln nicht zeigen soll, unten abhaken.")  # fmt: skip
    else:
        messages.success(request, f"Verbunden mit {zugang}. Keine neuen Kalender.")
    for k in neu:
        with contextlib.suppress(CalDavFehler):  # der Fehler steht am Kalender
            abgleich.abrufen(k)


@never_cache
@verwalten
def zugang(request, pk=None):
    """Zugang anlegen oder ändern. „Verbinden“ prüft ihn sofort beim Server; gespeichert wird
    nur, was der Server angenommen hat."""
    z = get_object_or_404(Zugang, pk=pk) if pk else None
    form = ZugangForm(request.POST or None, instance=z)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            caldav.kalender_suchen(d["server"], d["benutzer"], form.passwort_klar())
        except CalDavFehler as fehler:
            form.add_error(None, f"Keine Verbindung: {fehler}")
        else:
            z = form.save()
            neu = abgleich.kalender_finden(z)
            _gefunden(request, z, neu)
            return redirect(reverse("kalender:einrichten") + f"#zugang-{z.pk}")
    return render(request, "kalender/zugang.html", {"form": form, "z": z})


@require_POST
@verwalten
def zugang_suchen(request, pk):
    z = get_object_or_404(Zugang, pk=pk)
    try:
        _gefunden(request, z, abgleich.kalender_finden(z))
    except CalDavFehler as fehler:
        messages.error(request, f"{z}: {fehler}")
    return redirect(reverse("kalender:einrichten") + f"#zugang-{z.pk}")


@require_POST
@verwalten
def zugang_alle(request, pk):
    """Alle Kalender des Zugangs in bintafeln zeigen."""
    z = get_object_or_404(Zugang, pk=pk)
    for k in z.kalender.filter(zeigen=False):
        _zeigen(request, k, True)
    return redirect(reverse("kalender:einrichten") + f"#zugang-{z.pk}")


@require_POST
@verwalten
def zugang_loeschen(request, pk):
    z = get_object_or_404(Zugang, pk=pk)
    papierkorb.loeschen(request.user, "Kalender-Zugang", str(z), z, recht="kalender.verwalten")
    messages.success(request, f"Zugang {z} mit seinen Kalendern liegt im Papierkorb. Beim "
                     "Anbieter bleibt alles, wie es ist.")  # fmt: skip
    return redirect("kalender:einrichten")


def _zeigen(request, k: Kalender, an: bool) -> None:
    """Kalender eines Zugangs ein- oder ausschalten: an = gleich holen, aus = die Termine hier
    vergessen (Abbild des Servers; dort bleibt alles)."""
    Kalender.objects.filter(pk=k.pk).update(zeigen=an)
    k.zeigen = an
    if not an:
        k.termine.all().delete()
        Kalender.objects.filter(pk=k.pk).update(abgerufen_am=None)
        return
    try:
        abgleich.abrufen(k)
    except CalDavFehler as fehler:
        messages.error(request, f"„{k}“: {fehler}")


@require_POST
@verwalten
def kalender_zeigen(request, pk):
    """Häkchen „In bintafeln zeigen“ in der Liste."""
    k = get_object_or_404(Kalender, pk=pk, zugang__isnull=False)
    _zeigen(request, k, request.POST.get("zeigen") == "1")
    return redirect(reverse("kalender:einrichten") + f"#zugang-{k.zugang_id}")


@never_cache
@verwalten
def kalender_bearbeiten(request, pk=None):
    kalender = get_object_or_404(Kalender, pk=pk, besitzer__isnull=True) if pk else None
    vorher = kalender.zeigen if kalender else True
    form = KalenderForm(request.POST or None, instance=kalender)
    if request.method == "POST" and form.is_valid():
        neu = kalender is None
        kalender = form.save()
        if kalender.ist_caldav and kalender.zeigen != vorher:
            _zeigen(request, kalender, kalender.zeigen)
        if neu:
            messages.success(request, f"Kalender „{kalender}“ angelegt.")
        return redirect("kalender:kalender", kalender.pk)
    return render(request, "kalender/kalender.html", {"form": form, "k": kalender})


@require_POST
@verwalten
def abrufen(request, pk):
    kalender = get_object_or_404(Kalender, pk=pk)
    if not kalender.ist_caldav or not kalender.zeigen:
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
    """Kalender, die es nur in bintafeln gibt, und Kalender eines Zugangs, die es beim Anbieter
    nicht (mehr) gibt. Einen vorhandenen schaltet man ab („In bintafeln zeigen“) – beim nächsten
    Suchen käme er sonst wieder."""
    kalender = get_object_or_404(Kalender, pk=pk, besitzer__isnull=True)
    if kalender.zugang_id and not kalender.verschwunden:
        raise Http404
    papierkorb.loeschen(request.user, "Kalender", str(kalender), kalender,
                        recht="kalender.verwalten")  # fmt: skip
    messages.success(request, f"Kalender „{kalender}“ liegt im Papierkorb.")
    return redirect("kalender:einrichten")


# --- Erinnerungen (ADR 0253) -----------------------------------------------------------------


@never_cache
@sehen
def erinnerungen(request):
    """Die Eule der Termin-Erinnerungen in der Kopfzeile; fragt jede Minute nach."""
    jetzt = timezone.now()
    liste = erinnerungen_regeln.offene(request.user, jetzt)
    for e in liste:
        e.wann = erinnerungen_regeln.wann(e.beginn, e.termin.ganztags, jetzt)
    return render(request, "kalender/_erinnerung_eule.html", {"erinnerungen": liste})


@require_POST
@sehen
def erinnerungen_gelesen(request):
    erinnerungen_regeln.gelesen(request.user, request.POST.getlist("erinnerung"))
    if request.headers.get("HX-Request"):
        return erinnerungen(request)
    return redirect("kalender:start")


@require_POST
@sehen
def erinnerungen_wunsch(request):
    """„Mein Konto“: Erinnerungen in bintafeln und aufs Handy an oder aus."""
    an = request.POST.get("erinnern") == "1"
    erinnerungen_regeln.wunsch_setzen(request.user, an)
    messages.success(request, "Erinnerungen an Termine " + ("eingeschaltet." if an else
                                                             "ausgeschaltet."))  # fmt: skip
    return redirect(reverse("konten:mein_konto") + "#kalender-abo")
