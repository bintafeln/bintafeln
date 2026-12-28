"""Warteliste (Modul, ADR 0051): Liste, Einladen, Termine, Abgleich, Dubletten, Streichungen."""

import csv
import io

from django.contrib import messages
from django.db.models import Count, Max, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.antraege import aufnahme, sprachen
from apps.antraege import uebersetzen as uebersetzen_ki
from apps.antraege.models import Antrag
from apps.core import listen, listenexport, papierkorb
from apps.core.pdf import Kaestchen, Pdf, pdf_antwort
from apps.konten import rollen
from apps.kunden import gruppen
from apps.warteliste import ablauf, vorberechnung
from apps.warteliste.forms import (
    EinladenForm,
    EinstellungenForm,
    StatusForm,
    TerminForm,
    TextForm,
)
from apps.warteliste.models import (
    AbgleichEntscheidung,
    Einladung,
    Streichung,
    Termin,
    WartelisteEinstellungen,
    WartelisteText,
    Wartestand,
)

# Spalten der Warteliste, die man ausblenden kann (je Konto gemerkt, apps/core/listen.py); Name
# und Vorname bleiben immer sichtbar.
SPALTEN = [("eingang", "Eingang"), ("nummer", "#"), ("geburtsdatum", "Geburtsdatum"),
           ("kontakt", "Kontakt"), ("wohnort", "Wohnort"), ("personen", "Personen"),
           ("art", "Art"), ("staat", "Staatsangehörigkeit"), ("status", "Status"),
           ("termin", "Termin"), ("anmerkung", "Anmerkung")]  # fmt: skip
# Vorgabe: diese Spalten sind zu Beginn ausgeblendet (beim ersten Öffnen einmal gesetzt, danach
# entscheidet die Person selbst – auch „alle zeigen" bleibt dann erhalten).
VORGABE_AUS = {"geburtsdatum", "wohnort", "personen"}

sehen = rollen.recht_erforderlich("warteliste.sehen")
bearbeiten = rollen.recht_erforderlich("warteliste.bearbeiten")
S = Wartestand.Status
# Jede Spalte ist sortierbar. „kontakt“, „personen“ und „anmerkung“ brauchen eine Annotation
# (ANNOTATIONEN), die _gefiltert nur bei Bedarf setzt, damit die Liste sonst schlank bleibt.
SORTIERUNG = {"eingang": "antrag__eingegangen_am", "nummer": "antrag__laufnummer",
              "name": "antrag__nachname", "vorname": "antrag__vorname",
              "geburtsdatum": "antrag__geburtsdatum", "wohnort": "antrag__ort",
              "status": "status", "termin": "termin__datum",
              "staat": "antrag__staatsangehoerigkeit", "art": "antrag__art",
              "kontakt": "antrag__email", "personen": "anzahl_personen",
              "anmerkung": "letzte_anmerkung"}  # fmt: skip
ANNOTATIONEN = {
    "anzahl_personen": Count("antrag__personen", distinct=True),
    "letzte_anmerkung": Max("antrag__anmerkungen__zeitpunkt"),
}


def _von(request) -> str:
    return (request.user.get_full_name() or request.user.get_username())[:150]


def _gefiltert(request, standard_sort="eingang"):
    f = {
        "status": request.GET.get("status", ""),
        "art": request.GET.get("art", ""),
        "staat_modus": request.GET.get("staat_modus", "alle"),
        "staaten": request.GET.getlist("staat"),
        "ohne_farben": [
            x for x in request.GET.getlist("ohne_farbe") if x in dict(Wartestand.FARBEN)
        ],  # fmt: skip
        "termin": request.GET.get("termin", ""),
        "suche": request.GET.get("suche", "").strip(),
        "sort": request.GET.get("sort", standard_sort),
    }
    ws = Wartestand.objects.select_related("antrag", "termin")
    if f["status"] in S.values:
        ws = ws.filter(status=f["status"])
    else:
        f["status"] = ""
        ws = ws.exclude(status__in=Wartestand.ABGESCHLOSSEN)
    if f["art"] in Antrag.Art.values:
        ws = ws.filter(antrag__art=f["art"])
    if f["staaten"] and f["staat_modus"] == "nur":
        ws = ws.filter(antrag__staatsangehoerigkeit__in=f["staaten"])
    elif f["staaten"] and f["staat_modus"] == "nicht":
        ws = ws.exclude(antrag__staatsangehoerigkeit__in=f["staaten"])
    for farbe in f["ohne_farben"]:  # „alle roten sollen weg“
        ws = ws.exclude(Wartestand.farbe_q(farbe))
    if f["termin"] == "mit":
        ws = ws.filter(termin__isnull=False)
    elif f["termin"] == "ohne":
        ws = ws.filter(termin__isnull=True)
    elif f["termin"].isdigit():
        ws = ws.filter(termin_id=int(f["termin"]))
    for wort in f["suche"].split():
        teile = Q(antrag__vorname__icontains=wort) | Q(antrag__nachname__icontains=wort)
        teile |= Q(antrag__email__icontains=wort) | Q(antrag__telefon__icontains=wort)
        teile |= Q(antrag__staatsangehoerigkeit__icontains=wort)
        teile |= Q(antrag__anmerkungen__text__icontains=wort)  # auch in den Anmerkungen suchen
        if wort.isdigit():
            teile |= Q(antrag__laufnummer=int(wort))
        ws = ws.filter(teile)
    if f["suche"]:
        ws = ws.distinct()  # der Join auf die Anmerkungen kann Zeilen doppeln
    feld = SORTIERUNG.get(f["sort"].lstrip("-"))
    if not feld:
        f["sort"], feld = "eingang", SORTIERUNG["eingang"]
    if feld in ANNOTATIONEN:
        ws = ws.annotate(**{feld: ANNOTATIONEN[feld]})
    ws = ws.order_by(("-" if f["sort"].startswith("-") else "") + feld, "antrag__pk")
    return f, ws


FILTER_PARAMETER = ("status", "art", "staat_modus", "staat", "ohne_farbe", "termin", "suche",
                    "sort")  # fmt: skip


@never_cache
@sehen
def liste(request):
    ablauf.automatik()
    # „Doppelte Anträge" und „Abgleich mit dem Kundenstamm" schon beim Betreten des Bereichs im
    # Hintergrund vorrechnen, damit diese Seiten beim Öffnen meist ohne Warten da sind (ADR 0109).
    vorberechnung.vorwaermen()
    # Filter merken: Eine geänderte Auswahl wird dank data-sofort gleich angezeigt (ohne „Filtern“)
    # und beim nächsten Aufruf der Seite ohne Parameter (z. B. über das Menü) wieder angezeigt.
    # Der Filter wird am Konto gemerkt (nicht nur in der Sitzung): Er gilt auch nach dem Abmelden
    # weiter, bis man ihn ändert oder mit „Zurücksetzen“ entfernt.
    ansicht = request.user.warteliste_ansicht or {}
    if request.GET.get("filter") == "zuruecksetzen":
        _ansicht_merken(request.user, filter="")
        return redirect(request.path)
    if any(p in request.GET for p in FILTER_PARAMETER):
        gemerkt = request.GET.copy()
        gemerkt.pop("seite", None)
        if ansicht.get("filter") != gemerkt.urlencode():
            _ansicht_merken(request.user, filter=gemerkt.urlencode())
            ansicht = request.user.warteliste_ansicht
    elif ansicht.get("filter"):
        return redirect(f"{request.path}?{ansicht['filter']}")
    if "warteliste" not in (request.user.listen_spalten_aus or {}):
        gezeigt = [k for k, _ in SPALTEN if k not in VORGABE_AUS]
        listen.spalten_speichern(request.user, "warteliste", gezeigt, SPALTEN)
    # Sortierung je Konto merken: eine über die Spaltenköpfe gewählte Sortierung gilt beim
    # nächsten Aufruf wieder; ohne Wahl die zuletzt gemerkte (sonst „Eingang").
    standard_sort = ansicht.get("sort") if ansicht.get("sort") in _ALLE_SORT else "eingang"
    f, ws = _gefiltert(request, standard_sort)
    if "sort" in request.GET and f["sort"] != ansicht.get("sort"):
        _ansicht_merken(request.user, sort=f["sort"])
    zahlen = dict(Wartestand.objects.values_list("status").annotate(n=Count("pk")))
    staaten = sorted(set(Antrag.objects.exclude(staatsangehoerigkeit="")
                         .values_list("staatsangehoerigkeit", flat=True)))  # fmt: skip
    termine = Termin.objects.annotate(n=Count("wartende")).filter(n__gt=0)
    abfrage = request.GET.copy()
    abfrage.pop("seite", None)
    ohne_status = abfrage.copy()  # Status-Reiter behalten die übrigen Filter
    ohne_status.pop("status", None)
    filter_aktiv = bool(f["status"] or f["art"] or f["termin"] or f["suche"] or f["ohne_farben"]
                        or (f["staaten"] and f["staat_modus"] != "alle"))  # fmt: skip
    return render(request, "warteliste/liste.html", {
        "eintraege": ws.prefetch_related("antrag__personen", "antrag__anmerkungen"), "f": f,
        "kapazitaet": gruppen.kapazitaet(), "stand": timezone.localtime(),
        "kapazitaet_zu": bool(ansicht.get("kapazitaet_zu")),
        "staaten": staaten, "termine": termine, "farben": Wartestand.FARBEN,
        "sichtbar": listen.sichtbare_spalten(request.user, "warteliste",
                                             [k for k, _ in SPALTEN]),
        "spalten_wahl": listen.spalten_wahl(request.user, "warteliste", SPALTEN),
        "spalten_aktion": reverse("warteliste:spalten"), "abfrage": abfrage.urlencode(),
        "ohne_status": ohne_status.urlencode(), "filter_aktiv": filter_aktiv,
        "status_zahlen": [(s, name, zahlen.get(s, 0)) for s, name in S.choices],
        "arten": Antrag.Art.choices,
        "einladen": EinladenForm(termine=ablauf.kommende_termine()),
        "status_form": StatusForm(),
    })  # fmt: skip


_ALLE_SORT = set(SORTIERUNG) | {f"-{k}" for k in SORTIERUNG}


def _ansicht_merken(benutzer, **werte) -> None:
    """Persönliche Warteliste-Ansicht (Sortierung, eingeklappte Kapazitäten) am Konto merken."""
    ansicht = dict(benutzer.warteliste_ansicht or {})
    ansicht.update(werte)
    benutzer.warteliste_ansicht = ansicht
    benutzer.save(update_fields=["warteliste_ansicht"])


@require_POST
@sehen
def spalten(request):
    """Merkt, welche Spalten diese Person in der Warteliste sieht, und kehrt zur Liste zurück."""
    listen.spalten_speichern(request.user, "warteliste", request.POST.getlist("spalte"), SPALTEN)
    from django.http import QueryDict

    zurueck = QueryDict(request.POST.get("zurueck", "")).urlencode()
    ziel = reverse("warteliste:liste")
    return redirect(f"{ziel}?{zurueck}" if zurueck else ziel)


@require_POST
@sehen
def ansicht_merken(request):
    """Autosave der Kapazitätsübersicht (auf-/zugeklappt); vom Browser still aufgerufen."""
    _ansicht_merken(request.user, kapazitaet_zu=request.POST.get("kapazitaet_zu") == "1")
    return HttpResponse(status=204)


@never_cache
@sehen
def sperren(request):
    """Nur die Sperrzeit-Hinweise der Warteliste, per htmx nach dem Seitenaufbau nachgeladen.
    Der Vergleich mit dem ganzen Kundenstamm kann dauern; so erscheint die Liste trotzdem sofort
    und blockiert nie (die Hinweise setzt _sperren.html dann an Ort und Stelle ein)."""
    _, ws = _gefiltert(request)
    pruefen = [w.antrag for w in ws if w.status in (S.NEU, S.WARTEND, S.WARTEZEIT_UM)]
    return render(request, "warteliste/_sperren.html", {"sperren": ablauf.offene_sperren(pruefen)})


def _ausgewaehlt(request):
    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
    return list(Antrag.objects.filter(pk__in=ids).order_by("eingegangen_am"))


@require_POST
@bearbeiten
def einladen(request):
    antraege = _ausgewaehlt(request)
    form = EinladenForm(request.POST, termine=ablauf.kommende_termine())
    if not antraege:
        messages.error(request, "Bitte mindestens einen Antrag auswählen.")
        return redirect("warteliste:liste")
    if not form.is_valid():
        for fehler in form.errors.values():
            messages.error(request, " ".join(fehler))
        return redirect("warteliste:liste")
    if request.POST.get("bestaetigt") != "1":
        # Erst die Vorschau: wer eingeladen wird, wer nicht (und warum) und ein Beispiel der Mail.
        # Gesendet und eingetragen wird erst mit „Jetzt senden“ (ein neuer Termin wird auch erst
        # dann angelegt).
        termin = form.termin_vorschau()
        zeilen = [{"antrag": a, "hindernis": ablauf.einlade_hindernis(a)} for a in antraege]
        gehen = [z["antrag"] for z in zeilen if not z["hindernis"]]
        mit_mail = [a for a in gehen if a.email] if form.cleaned_data["mail"] else []
        beispiel = mit_mail[0] if mit_mail else None
        betreff, html = "", ""
        if beispiel is not None:
            betreff, _, html = ablauf.mail_inhalt(beispiel, termin)
        return render(request, "warteliste/einladen_vorschau.html", {
            "termin": termin, "zeilen": zeilen, "anzahl": len(gehen), "mit_mail": len(mit_mail),
            "ohne_mail": len(gehen) - len(mit_mail), "mail_senden": form.cleaned_data["mail"],
            "beispiel": beispiel, "vorschau_betreff": betreff, "vorschau_html": html,
            "felder": [(k, v) for k in ("termin", "datum", "von", "bis", "mail", "zurueck")
                       for v in request.POST.getlist(k)],
            "ids": [a.pk for a in antraege],
        })  # fmt: skip
    termin = form.termin_holen()
    ergebnisse = ablauf.einladen(antraege, termin, _von(request),
                                 mail_senden=form.cleaned_data["mail"])  # fmt: skip
    return render(request, "warteliste/ergebnis.html", {
        "titel": f"Einladungen zum Termin {termin}", "ergebnisse": ergebnisse, "termin": termin,
    })  # fmt: skip


@require_POST
@bearbeiten
def status_mehrere(request):
    antraege = _ausgewaehlt(request)
    form = StatusForm(request.POST)
    zurueck = request.POST.get("zurueck", "")
    if not url_has_allowed_host_and_scheme(zurueck, allowed_hosts={request.get_host()}):
        zurueck = ""
    if not antraege or not form.is_valid():
        messages.error(request, "Bitte Anträge und einen Status wählen (bei Wartezeit mit Datum).")
        return redirect(zurueck or "warteliste:liste")
    for a in antraege:
        ws, _ = Wartestand.objects.get_or_create(antrag=a)
        ablauf.status_setzen(ws, form.cleaned_data["status"], _von(request),
                             form.cleaned_data.get("wartezeit_bis"))  # fmt: skip
    messages.success(request, f"Status bei {len(antraege)} Antr"
                     f"{'ag' if len(antraege) == 1 else 'ägen'} gesetzt.")  # fmt: skip
    return redirect(zurueck or "warteliste:liste")


@never_cache
@sehen
def eintrag(request, pk):
    """Früher eine eigene Warteliste-Detailseite; jetzt zeigt die ganze Antragsseite den
    Warteliste-Abschnitt (Modul-Haken, ADR 0115). Alte Links führen daher dorthin."""
    get_object_or_404(Antrag, pk=pk)
    return redirect("antraege:antrag", pk=pk)


@never_cache
@bearbeiten
def antrag_treffer(request, pk):
    """Ähnliche Haushalte im Kundenstamm zu einem Antrag – per htmx in den Warteliste-Abschnitt der
    Antragsseite nachgeladen, damit die Antragsseite nicht auf den Abgleich warten muss."""
    a = get_object_or_404(Antrag, pk=pk)
    treffer = next(iter(ablauf.kundenabgleich(Antrag.objects.filter(pk=a.pk))), {}).get(
        "treffer", []
    )
    return render(request, "warteliste/_treffer.html", {
        "treffer": treffer, "antrag": a, "entscheiden": True, "zuordnen": True,
        "weiter": reverse("antraege:antrag", args=[a.pk]),
    })  # fmt: skip


# ── Termine ──────────────────────────────────────────────────────────────────


@never_cache
@sehen
def termine(request):
    ablauf.automatik()  # gerade Aufgenommene sofort mitzählen
    # Zahlen je Termin: Eingeladen zählt jede Einladung zu diesem Termin (auch wer später abgesagt
    # oder einen anderen Termin bekam); erschienen schließt aufgenommen ein – wer ohne gültigen
    # Bescheid kam, ist erschienen, aber (noch) nicht aufgenommen.
    alle = Termin.objects.annotate(
        abgesagt=Count("einladungen__antrag", filter=Q(einladungen__art=Einladung.Art.ABSAGE),
                       distinct=True),
        entschuldigt=Count("wartende", filter=Q(wartende__status=S.ENTSCHULDIGT), distinct=True),
        # wer für diesen Termin eingetragen war und gestrichen wurde (z. B. Mail nicht zustellbar)
        gestrichen=Count("wartende", filter=Q(wartende__status=S.GESTRICHEN), distinct=True),
        erschienen=Count("wartende", filter=Q(wartende__status__in=[S.ERSCHIENEN, S.AUFGENOMMEN,
                                                                   S.BESCHEID_FEHLT]),
                         distinct=True),
        aufgenommen=Count("wartende", filter=Q(wartende__status=S.AUFGENOMMEN), distinct=True),
    )  # fmt: skip
    # Ein Termin von heute, der schon zu Ende ist, steht bei den vergangenen
    vorbei = ablauf.vorbei()
    kommend = list(alle.exclude(vorbei))
    vergangen = list(alle.filter(vorbei).order_by("-datum", "-von")[:30])
    _eingeladene_zaehlen(kommend + vergangen)
    return render(request, "warteliste/termine.html", {"kommend": kommend, "vergangen": vergangen})


def _eingeladene_zaehlen(termine) -> None:
    """Eingeladen = jede Person, die zu diesem Termin eine Einladung bekam oder (noch) für ihn
    eingetragen ist – auch wer danach abgesagt oder einen anderen Termin bekommen hat."""
    personen = {t.pk: set() for t in termine}
    for termin_id, antrag_id in (
        Einladung.objects.filter(termin__in=personen, art=Einladung.Art.EINLADUNG)
        .values_list("termin_id", "antrag_id")
        .union(Wartestand.objects.filter(termin__in=personen).values_list("termin_id", "antrag_id"))
    ):
        personen[termin_id].add(antrag_id)
    for t in termine:
        t.eingeladen = len(personen[t.pk])


@never_cache
@bearbeiten
def termin_bearbeiten(request, pk=None):
    t = get_object_or_404(Termin, pk=pk) if pk else Termin()
    form = TerminForm(request.POST or None, instance=t)
    if request.method == "POST" and form.is_valid():
        t = form.save()
        messages.success(request, f"Termin {t} gespeichert.")
        return redirect("warteliste:termin", t.pk)
    return render(
        request, "warteliste/termin_bearbeiten.html", {"form": form, "t": t if pk else None}
    )


@never_cache
@sehen
def termin(request, pk):
    t = get_object_or_404(Termin, pk=pk)
    # Wer gerade aufgenommen wurde, steht hier sofort als „aufgenommen“ (nicht erst nach Stunden)
    ablauf.abschluesse_uebernehmen(t.wartende.all())
    wartende = t.wartende.select_related("antrag").order_by("antrag__nachname", "antrag__vorname")
    return render(request, "warteliste/termin.html", {
        "t": t, "wartende": wartende, "status_form": StatusForm(),
        "ort": ablauf.ort(t),
    })  # fmt: skip


@never_cache
@sehen
def termin_kalender(request, pk):
    """Der Termin als Kalendereintrag (.ics) für den eigenen Kalender: Tag, Uhrzeit, Ort und
    die Zahl der Eingeladenen – keine Namen."""
    from apps.warteliste import kalender

    t = get_object_or_404(Termin, pk=pk)
    adresse = request.build_absolute_uri(reverse("warteliste:termin", args=[t.pk]))
    text = kalender.ics(t, ablauf.ort(t), request.get_host().split(":")[0], adresse)
    antwort = HttpResponse(text, content_type="text/calendar; charset=utf-8")
    antwort["Content-Disposition"] = f'attachment; filename="neuanmeldung-{t.datum:%Y-%m-%d}.ics"'
    return antwort


@require_POST
@bearbeiten
def termin_absagen(request, pk):
    t = get_object_or_404(Termin, pk=pk)
    antraege = _ausgewaehlt(request)
    if not antraege:
        messages.error(request, "Bitte mindestens eine Person auswählen.")
        return redirect("warteliste:termin", t.pk)
    ergebnisse = ablauf.absagen(t, antraege, _von(request))
    return render(request, "warteliste/ergebnis.html", {
        "titel": f"Absagen zum Termin {t}", "ergebnisse": ergebnisse, "termin": t,
    })  # fmt: skip


@require_POST
@bearbeiten
def termin_loeschen(request, pk):
    t = get_object_or_404(Termin, pk=pk)
    if t.wartende.filter(status=S.EINGELADEN).exists():
        messages.error(request, "Zu diesem Termin sind noch Personen eingeladen. Bitte erst "
                       "absagen.")  # fmt: skip
        return redirect("warteliste:termin", t.pk)
    papierkorb.loeschen(request.user, "Termin der Warteliste", str(t), t,
                        recht="warteliste.bearbeiten")  # fmt: skip
    messages.success(request, "Termin in den Papierkorb gelegt.")
    return redirect("warteliste:termine")


@sehen
def druckliste(request, pk):
    t = get_object_or_404(Termin, pk=pk)
    wartende = (
        t.wartende.select_related("antrag")
        .exclude(status=S.GESTRICHEN)
        .order_by("antrag__nachname", "antrag__vorname")
    )
    doc = Pdf(f"Termin {t}", "Liste der Eingeladenen")
    doc.absatz(ablauf.ort(t).replace("\n", ", "), klein=True)
    leer = " "  # leere Zelle (sonst „–"): zum Reinschreiben von Hand (Bemerkung)
    doc.tabelle(
        ["Erschienen", "Antrag", "Name", "Staatsangehörigkeit", "Bemerkung"],
        [[Kaestchen(), ws.antrag.nummer, f"{ws.antrag.nachname}, {ws.antrag.vorname}",
          ws.antrag.staatsangehoerigkeit, leer]
         for ws in wartende],
        breiten=[0.12, 0.09, 0.33, 0.22, 0.24],
    )  # fmt: skip
    return pdf_antwort(doc.erzeugen(), f"druckliste_{t.datum:%Y-%m-%d}.pdf")


EXPORT_KOPF = ["Eingang", "#", "Name", "Geburtsdatum", "Kontakt", "Wohnort", "Personen",
               "Art", "Staatsangehörigkeit", "Status", "Termin", "Anmerkung"]  # fmt: skip


def _export_zeile(ws) -> list[str]:
    a = ws.antrag
    kontakt = " ".join(t for t in (a.email, a.telefon) if t)
    wohnort = f"{a.plz} {a.ort}".strip()
    anmerkungen = " | ".join(f"{m.zeitpunkt:%d.%m.%Y}: {m.text}" for m in a.anmerkungen.all())
    return [
        f"{a.eingegangen_am:%d.%m.%Y}" if a.eingegangen_am else "",
        a.nummer,
        f"{a.nachname}, {a.vorname}",
        f"{a.geburtsdatum:%d.%m.%Y}" if a.geburtsdatum else "",
        kontakt,
        wohnort,
        len(a.personen.all()) + 1,
        a.get_art_display(),
        a.staatsangehoerigkeit,
        ws.get_status_display(),
        str(ws.termin) if ws.termin else "",
        anmerkungen,
    ]


@never_cache
@sehen
def export(request):
    """Die gefilterte Warteliste als CSV, PDF oder per E-Mail (ADR 0096)."""
    ablauf.automatik()
    _, ws = _gefiltert(request)
    ws = ws.prefetch_related("antrag__personen", "antrag__anmerkungen")
    puffer = io.StringIO()
    puffer.write("﻿")  # BOM, damit Excel/LibreOffice Umlaute richtig lesen
    schreiber = csv.writer(puffer, delimiter=";")
    schreiber.writerow(EXPORT_KOPF)
    for eintrag in ws:
        schreiber.writerow(_export_zeile(eintrag))
    basis = f"warteliste-{timezone.localdate():%Y-%m-%d}"
    return listenexport.ausliefern(
        request, "Warteliste", basis, puffer.getvalue(), weiter=reverse("warteliste:liste"),
        ohne_spalten=listen.pdf_ohne(request.user, "warteliste", dict(SPALTEN)),
    )  # fmt: skip


# ── Abgleich, Dubletten, Streichungen ────────────────────────────────────────


def _abzugleichende(request):
    """Die zu prüfenden Anträge und ob „alle offenen“ gewählt sind (für Seite und Nachladen)."""
    alle = request.GET.get("alle") == "1"
    antraege = ablauf.offene_antraege()
    if not alle:
        antraege = antraege.filter(wartestand__status__in=[S.NEU, S.WARTEND])
    return alle, antraege


@never_cache
@bearbeiten
def abgleich(request):
    alle, antraege = _abzugleichende(request)
    return render(request, "warteliste/abgleich.html", {
        "alle": alle, "geprueft": antraege.count(),
        "entschieden": AbgleichEntscheidung.objects.select_related("antrag")[:30],
    })  # fmt: skip


@never_cache
@bearbeiten
def abgleich_ergebnis(request):
    """Nur die Treffer des Abgleichs, per htmx nachgeladen. Das Ergebnis kommt vorberechnet aus dem
    Cache (ADR 0109), ist also sofort da; hat sich etwas geändert, wird im Hintergrund aufgefrischt.
    Die Seite fragt währenddessen mit ``?warten=1`` nach und tauscht den Block erst aus, wenn das
    neue Ergebnis da ist."""
    alle, antraege = _abzugleichende(request)
    ergebnis, frisch, _ = vorberechnung.abgleich_daten()  # alle offenen Anträge
    bereit = ergebnis is not None
    if request.GET.get("warten") and not frisch:
        # Die Seite fragt nur nach, ob die Rechnung im Hintergrund fertig ist. Solange nicht,
        # bleibt stehen, was da steht (204 tauscht nichts aus) – sonst blitzt die Liste alle paar
        # Sekunden auf, und Regler und Position gehen verloren.
        return HttpResponse(status=204)
    pks = set(antraege.values_list("pk", flat=True))
    gefiltert = [e for e in (ergebnis or []) if e["antrag_pk"] in pks]
    # „Zurück zu“ muss die echte Seite sein, nicht dieser Fragment-Endpunkt (sonst landet man nach
    # dem Bestätigen auf der Trefferliste ohne Layout, weil sie ohne base.html gerendert wird).
    weiter = reverse("warteliste:abgleich") + ("?alle=1" if alle else "")
    nachladen = reverse("warteliste:abgleich_ergebnis") + (
        "?warten=1&alle=1" if alle else "?warten=1"
    )
    return render(request, "warteliste/_abgleich_ergebnis.html",
                  {"ergebnis": gefiltert, "bereit": bereit, "weiter": weiter,
                   "aktualisiert": not frisch, "nachladen": nachladen,
                   "ziel": "abgleich-ergebnis", "schwelle": aufnahme.AB_PRUEFEN})  # fmt: skip


@require_POST
@bearbeiten
def abgleich_entscheiden(request):
    """Treffer des Abgleichs bestätigen („derselbe Haushalt“) oder verwerfen; oder zurücknehmen."""
    if pk := request.POST.get("zuruecknehmen"):
        stand = vorberechnung.abgleich_signatur()
        antraege = list(AbgleichEntscheidung.objects.filter(pk=pk).values_list("antrag", flat=True))
        AbgleichEntscheidung.objects.filter(pk=pk).delete()
        for antrag_pk in antraege:  # Treffer steht wieder zur Prüfung an
            vorberechnung.abgleich_antrag_erneuern(antrag_pk, stand)
        messages.success(
            request,
            "Prüfung zurückgenommen; der Treffer steht wieder in der Liste. "
            "Eine schon gesetzte Wartezeit bleibt (Status von Hand ändern).",
        )
        return redirect("warteliste:abgleich")
    a = get_object_or_404(Antrag, pk=request.POST.get("antrag"))
    kundennummer = request.POST.get("kundennummer", "").strip()
    weiter = request.POST.get("weiter", "")
    htmx = request.headers.get("HX-Request") == "true"
    ziel = weiter if weiter.startswith(("/warteliste/", "/antraege/")) else "warteliste:abgleich"
    try:
        meldung = ablauf.entscheiden(
            a, kundennummer, request.POST.get("gleich") == "1", _von(request),
            von_hand="zuordnen" in request.POST,
        )  # fmt: skip
    except ValueError as fehler:
        messages.error(request, str(fehler))
        if htmx:  # selten; volle Seite laden, dort erscheint die Meldung
            antwort = HttpResponse(status=204)
            antwort["HX-Redirect"] = reverse("warteliste:abgleich")
            return antwort
        return redirect(ziel)
    if htmx:
        # Nur diesen einen Antrag neu berechnen und den Block austauschen – nicht die ganze Liste
        # (die kann bei großem Kundenstamm und vielen Treffern 10–20 s dauern).
        rest = ablauf.kundenabgleich([a])
        if not rest:
            return HttpResponse("")  # Antrag erledigt: der Block verschwindet
        return render(request, "warteliste/_abgleich_antrag.html",
                      {"e": rest[0], "weiter": weiter})  # fmt: skip
    messages.success(request, meldung)
    return redirect(ziel)


@never_cache
@bearbeiten
def dubletten(request):
    return render(request, "warteliste/dubletten.html", {})


@never_cache
@bearbeiten
def dubletten_ergebnis(request):
    """Nur die gefundenen Paare, per htmx nachgeladen. Das Ergebnis kommt vorberechnet aus dem Cache
    (ADR 0109), ist also sofort da; hat sich etwas geändert, wird im Hintergrund aufgefrischt und
    die Seite fragt mit ``?warten=1`` nach und tauscht den Block erst aus, wenn das neue Ergebnis
    da ist."""
    paare, frisch, _ = vorberechnung.dubletten_daten()
    if request.GET.get("warten") and not frisch:
        # Nur die Frage, ob die Rechnung fertig ist: Solange nicht, bleibt stehen, was da steht
        # (204 tauscht nichts aus) – sonst flackert die Liste alle paar Sekunden.
        return HttpResponse(status=204)
    return render(request, "warteliste/_dubletten_ergebnis.html",
                  {"paare": paare or [], "bereit": paare is not None,
                   "aktualisiert": not frisch,
                   "nachladen": reverse("warteliste:dubletten_ergebnis") + "?warten=1",
                   "ziel": "dubletten-ergebnis"})  # fmt: skip


@require_POST
@bearbeiten
def dublette(request):
    a = get_object_or_404(Antrag, pk=request.POST.get("a"))
    b = get_object_or_404(Antrag, pk=request.POST.get("b"))
    aktion = request.POST.get("aktion")
    if aktion == "ignorieren":
        ablauf.ignorieren(a, b, request.user)
        messages.success(request, f"Anträge {a.nummer} und {b.nummer}: keine Dublette.")
    elif aktion == "a_streichen":
        ablauf.zusammenfuehren(b, a, _von(request))
        messages.success(request, f"Antrag {a.nummer} gestrichen, bei {b.nummer} vermerkt.")
    elif aktion == "b_streichen":
        ablauf.zusammenfuehren(a, b, _von(request))
        messages.success(request, f"Antrag {b.nummer} gestrichen, bei {a.nummer} vermerkt.")
    if request.headers.get("HX-Request") == "true":
        # Nur dieses eine Paar entfernen – nicht die ganze Liste neu vergleichen (der Namens-
        # vergleich aller offenen Anträge dauert bei vielen Anträgen lange).
        return HttpResponse("")
    return redirect("warteliste:dubletten")


@never_cache
@sehen
def streichungsliste(request):
    eintraege = Streichung.objects.all()
    q = request.GET.get("q", "").strip()
    for wort in q.split():
        eintraege = eintraege.filter(
            Q(name__icontains=wort)
            | Q(antragsnummer__icontains=wort)
            | Q(termin_text__icontains=wort)
            | Q(von__icontains=wort)
        )
    if request.GET.get("pdf"):
        doc = Pdf("Streichungsliste", f"Stand {timezone.localtime():%d.%m.%Y %H:%M}")
        doc.tabelle(["Gestrichen am", "Antrag", "Name", "Letzter Termin", "Wie"],
                    [[f"{timezone.localtime(s.gestrichen_am):%d.%m.%Y}", s.antragsnummer, s.name,
                      s.termin_text, s.get_weg_display()] for s in eintraege],
                    breiten=[0.15, 0.1, 0.35, 0.25, 0.15])  # fmt: skip
        return pdf_antwort(doc.erzeugen(), "streichungsliste.pdf")
    return render(request, "warteliste/streichungsliste.html", {
        "eintraege": eintraege, "tage": WartelisteEinstellungen.laden().streichungsliste_tage,
        "q": q,
    })  # fmt: skip


# ── Einstellungen ────────────────────────────────────────────────────────────


@never_cache
@rollen.recht_erforderlich("einstellungen.warteliste")
def einstellungen(request):
    e = WartelisteEinstellungen.laden()
    if request.method == "POST" and "anhang" in request.POST:
        # Wegbeschreibung hoch-/runterladen – eigenes Formular (Datei), getrennt vom Autosave.
        if request.POST.get("entfernen") and e.wegbeschreibung:
            e.wegbeschreibung.delete(save=True)
            messages.success(request, "Wegbeschreibung entfernt.")
        elif request.FILES.get("wegbeschreibung"):
            e.wegbeschreibung = request.FILES["wegbeschreibung"]
            e.save()
            messages.success(request, "Wegbeschreibung gespeichert.")
        return redirect("warteliste:einstellungen")
    form = EinstellungenForm(request.POST or None, instance=e)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Einstellungen gespeichert.")
        return redirect("warteliste:einstellungen")
    beispiel_antrag = Antrag(vorname="Erika", nachname="Musterfrau")
    beispiel_termin = Termin(datum=timezone.localdate(), von=timezone.localtime().time()
                             .replace(hour=10, minute=0, second=0, microsecond=0))  # fmt: skip
    betreff, _, html = ablauf.mail_inhalt(beispiel_antrag, beispiel_termin)
    fehlen = sum(1 for s in _fremde_sprachen() if ablauf.fehlende(s.code))
    return render(request, "warteliste/einstellungen.html", {
        "form": form, "vorschau_betreff": betreff, "vorschau_html": html, "fehlen": fehlen,
        "e": e,
    })  # fmt: skip


# --- Einladungstexte in anderen Sprachen -----------------------------------------------------


def _fremde_sprachen():
    return [s for s in sprachen.SPRACHEN if s.code != "de"]


def _beispiel(code: str):
    antrag = Antrag(vorname="Erika", nachname="Musterfrau", sprache=code)
    termin = Termin(datum=timezone.localdate(), von=timezone.localtime().time()
                    .replace(hour=10, minute=0, second=0, microsecond=0))  # fmt: skip
    return antrag, termin


@rollen.recht_erforderlich("einstellungen.warteliste")
def texte(request):
    e = WartelisteEinstellungen.laden()
    eigene = set(WartelisteText.objects.values_list("sprache", flat=True))
    namen = {f: WartelisteEinstellungen._meta.get_field(f).verbose_name
             for f in WartelisteEinstellungen.TEXTFELDER}  # fmt: skip
    zeilen = [{"s": s, "eigene": s.code in eigene,
               "fehlt": [namen[f] for f in ablauf.fehlende(s.code, e)]}
              for s in _fremde_sprachen()]  # fmt: skip
    return render(request, "warteliste/texte.html", {
        "zeilen": zeilen, "ki": uebersetzen_ki.verfuegbar(),
        "eigene_deutsch": ablauf.eigene_deutsche_texte(e),
    })  # fmt: skip


@rollen.recht_erforderlich("einstellungen.warteliste")
def texte_sprache(request, sprache):
    if sprache not in sprachen.NACH_CODE or sprache == "de":
        return redirect("warteliste:texte")
    s = sprachen.sprache(sprache)
    e = WartelisteEinstellungen.laden()
    instanz = WartelisteText.objects.filter(sprache=sprache).first() or WartelisteText(
        sprache=sprache)  # fmt: skip
    mitgeliefert = {f: ablauf.mitgeliefert(sprache).get(f, "")
                    for f in WartelisteEinstellungen.TEXTFELDER
                    if getattr(e, f).strip() == ablauf.vorgabe(f).strip()}  # fmt: skip
    form = TextForm(request.POST or None, instance=instanz, deutsch=e, mitgeliefert=mitgeliefert)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Texte {s.deutsch} gespeichert.")
        return redirect("warteliste:texte_sprache", sprache)
    antrag, termin = _beispiel(sprache)
    betreff, _, html = ablauf.mail_inhalt(antrag, termin)
    return render(request, "warteliste/texte_sprache.html", {
        "s": s, "form": form, "fehlt": ablauf.fehlende(sprache, e),
        "vorschau_betreff": betreff, "vorschau_html": html,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("einstellungen.warteliste")
def uebersetzen(request):
    """Startet die KI-Übersetzung; die Seite holt die Sprachen nacheinander (htmx)."""
    if not uebersetzen_ki.verfuegbar():
        messages.error(
            request,
            "Für die Übersetzung fehlt der API-Schlüssel (Einstellungen → Systemsteuerung → "
            "Übersetzungen).",
        )
        return redirect("warteliste:texte")
    if not ablauf.eigene_deutsche_texte():
        messages.info(request, "Alle deutschen Texte entsprechen der Vorgabe; dafür gibt es "
                      "schon Übersetzungen.")  # fmt: skip
        return redirect("warteliste:texte")
    liste = _fremde_sprachen()
    return render(request, "warteliste/uebersetzen.html", {"erste": liste[0]})


@require_POST
@rollen.recht_erforderlich("einstellungen.warteliste")
def uebersetzen_sprache(request, sprache):
    liste = _fremde_sprachen()
    codes = [s.code for s in liste]
    if sprache not in codes:
        return redirect("warteliste:texte")
    try:
        anzahl, fehler = ablauf.ki_uebersetzen(sprache), ""
    except uebersetzen_ki.UebersetzungsFehler as fehler_:
        anzahl, fehler = 0, str(fehler_)
    i = codes.index(sprache)
    return render(request, "warteliste/_uebersetzen_schritt.html", {
        "s": liste[i], "anzahl": anzahl, "fehler": fehler,
        "naechste": liste[i + 1] if i + 1 < len(liste) else None,
    })  # fmt: skip
