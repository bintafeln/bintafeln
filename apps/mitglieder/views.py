"""Mitglieder (ADR 0046): Liste, Anlegen, Bearbeiten, Beiträge je Jahr, offene Beiträge."""

import csv
import io
import uuid
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.db.models import Q
from django.db.models.functions import Length
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.adressen.models import AdressKategorie, nach_kategorie
from apps.core import listen, listenauswahl, listenexport, papierkorb
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.mitglieder.forms import (
    AdressnummerForm,
    MitgliederEinstellungenForm,
    MitgliedForm,
    PunktLinkForm,
    TagesordnungspunktForm,
)
from apps.mitglieder.models import (
    Mitglied,
    MitgliederEinstellungen,
    PunktInhalt,
    Tagesordnungspunkt,
    nummer_verbraucht,
)


def _jahr(request) -> int:
    wert = request.GET.get("jahr", "")
    return int(wert) if wert.isdigit() and 1990 < int(wert) < 2200 else timezone.localdate().year


def _jahre():
    erstes = Mitglied.objects.order_by("eintritt").values_list("eintritt__year", flat=True).first()
    heute = timezone.localdate().year
    return list(range(heute, min(erstes or heute, heute) - 1, -1))


def _zeilen(mitglieder, jahr: int):
    anteilig = MitgliederEinstellungen.laden().anteilig
    zeilen = []
    for m in mitglieder:
        soll, gezahlt = m.soll(jahr, anteilig), m.gezahlt(jahr)
        zeilen.append(
            {"m": m, "soll": soll, "gezahlt": gezahlt, "offen": max(soll - gezahlt, Decimal("0"))}
        )
    return zeilen


# Spalten zum Zu-/Abwählen je Person (Nr. öffnet das Mitglied und bleibt immer sichtbar);
# die Beitragsspalten gibt es nur, wenn Beiträge eingeschaltet sind.
SPALTEN_FEST = {"nummer"}
# Die Adressfelder des Mitglieds sind wählbar, in der Vorgabe aber ausgeblendet
listen.standard_aus("mitglieder", [k for k, _ in listen.ADRESS_SPALTEN])


def _spalten(beitraege, benutzer) -> list[tuple[str, str]]:
    spalten = [("nummer", "Nr."), ("name", "Name"), *listen.adress_spalten(benutzer),
               ("art", "Art"), ("eintritt", "Eintritt")]  # fmt: skip
    if beitraege:
        spalten += [("soll", "Soll"), ("gezahlt", "gezahlt"), ("offen", "offen")]
    return spalten


@rollen.recht_erforderlich("mitglieder.sehen")
def liste(request):
    # Filter, Suche und Sortierung am Konto merken: Wer einen Eintrag öffnet und zurückkommt,
    # findet die Liste wie verlassen – bis „Zurücksetzen“.
    # Das Jahr bleibt außen vor – sonst stünde im neuen Jahr noch das alte.
    gemerkt = listen.filter_merken(request, "mitglieder", ("stand", "nur_offen", "q", "sort",
                                                          "kategorie"))  # fmt: skip
    if gemerkt:
        return gemerkt
    jahr = _jahr(request)
    stand = request.GET.get("stand", "aktiv")
    # Nummern wie Zahlen sortieren: 1, 2, 3 … 10 statt 1, 10, 11 … 2
    mitglieder = Mitglied.objects.select_related("adresse").order_by(Length("nummer"), "nummer")
    heute = timezone.localdate()
    if stand == "aktiv":
        mitglieder = mitglieder.filter(Q(austritt__isnull=True) | Q(austritt__gte=heute))
    elif stand == "ausgetreten":
        mitglieder = mitglieder.filter(austritt__lt=heute)
    q = request.GET.get("q", "").strip()
    if q:
        mitglieder = mitglieder.filter(
            Q(nummer__icontains=q) | Q(adresse__organisation__icontains=q)
            | Q(adresse__nachname__icontains=q) | Q(adresse__vorname__icontains=q)
        )  # fmt: skip
    mitglieder, kategorie = nach_kategorie(mitglieder, request.GET.getlist("kategorie"))
    if request.GET.get("aktion"):
        mitglieder = listenauswahl.filtern(request, mitglieder)
    beitraege = MitgliederEinstellungen.mit_beitraegen()
    if beitraege:
        zeilen = _zeilen(mitglieder, jahr)
        if request.GET.get("nur_offen"):
            zeilen = [z for z in zeilen if z["offen"] > 0]
    else:
        zeilen = [{"m": m} for m in mitglieder]
    # Spalten wie Zahlen/Namen sortieren; Beitragsspalten nur, wenn es Beiträge gibt.
    schluessel = {
        "nummer": lambda z: (len(z["m"].nummer), z["m"].nummer),
        "name": lambda z: z["m"].adresse.name.lower(),
        "art": lambda z: z["m"].art,
        "eintritt": lambda z: z["m"].eintritt,
    }
    adress_spalten = listen.adress_spalten(request.user)
    for feld, _ in adress_spalten:
        if feld == "geburtsdatum":  # ohne Datum ans Ende
            schluessel[feld] = lambda z: z["m"].adresse.geburtsdatum or date.max
        else:
            schluessel[feld] = lambda z, f=feld: (getattr(z["m"].adresse, f) or "").lower()
    if beitraege:
        schluessel |= {f: (lambda z, f=f: z[f]) for f in ("soll", "gezahlt", "offen")}
    zeilen, sort = listen.sortieren_liste(zeilen, request.GET.get("sort", ""), schluessel, "nummer")
    if request.GET.get("aktion"):
        zuordnung = {"name": "Name", "art": "Art", "eintritt": "Eintritt",
                     "soll": f"Soll {jahr}", "gezahlt": f"Gezahlt {jahr}",
                     "offen": f"Offen {jahr}", "nummer": "Nummer",
                     **dict(listen.ADRESS_SPALTEN)}  # fmt: skip
        spalten = _spalten(beitraege, request.user)
        # Im PDF steht die Anschrift nur über die gewählten Spalten (Straße, PLZ, Ort)
        ohne = listen.pdf_ohne(request.user, "mitglieder", zuordnung, SPALTEN_FEST) | {"Anschrift"}
        return listenexport.ausliefern(
            request, f"Mitglieder {jahr}", f"mitglieder-{jahr}",
            _csv_text(zeilen, jahr, beitraege, bool(adress_spalten)),
            weiter=reverse("mitglieder:liste"), ohne_spalten=ohne,
            reihenfolge=listen.pdf_folge(request.user, "mitglieder", zuordnung, spalten),
        )  # fmt: skip
    alle = Mitglied.objects.all()
    kennzahlen = {
        "mitglieder": sum(1 for m in alle if m.ist_mitglied(heute)),
        "eintritte": alle.filter(eintritt__year=jahr).count(),
        "austritte": alle.filter(austritt__year=jahr).count(),
    }
    if beitraege:
        for feld in ("soll", "gezahlt", "offen"):
            kennzahlen[feld] = sum(z[feld] for z in zeilen)
    spalten = _spalten(beitraege, request.user)
    abfrage = request.GET.copy()
    abfrage.pop("seite", None)
    return render(request, "mitglieder/liste.html", {
        "zeilen": zeilen, "jahr": jahr, "jahre": _jahre(), "k": kennzahlen, "beitraege": beitraege,
        "sort": sort, "adress_spalten": adress_spalten,
        "sichtbar": listen.sichtbare_spalten(request.user, "mitglieder",
                                             [k for k, _ in spalten], SPALTEN_FEST),
        "spalten_wahl": listen.spalten_wahl(request.user, "mitglieder", spalten, SPALTEN_FEST),
        "spalten_folge": True, "folge": listen.eigene_folge(request.user, "mitglieder", spalten),
        "abfrage": abfrage.urlencode(),
        "filter": {"stand": stand, "q": q, "nur_offen": request.GET.get("nur_offen", "")},
        "kategorie": kategorie,
        "kategorien": list(AdressKategorie.objects.values_list("pk", "name")),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("mitglieder.sehen")
def spalten(request):
    """Speichert, welche Spalten diese Person in der Mitgliederliste sieht."""
    spalten = _spalten(MitgliederEinstellungen.mit_beitraegen(), request.user)
    listen.spalten_aus_post(request, "mitglieder", spalten, SPALTEN_FEST)
    zurueck = QueryDict(request.POST.get("zurueck", "")).urlencode()
    ziel = reverse("mitglieder:liste")
    return redirect(f"{ziel}?{zurueck}" if zurueck else ziel)


def _csv_text(zeilen, jahr, beitraege, mit_adresse=False) -> str:
    """``mit_adresse``: zusätzlich die einzelnen Adressfelder (nur mit Recht aufs Adressbuch)."""
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    # E-Mail steht schon immer in der Liste; die übrigen Adressfelder kommen dazu
    extra = [t for _, t in listen.ADRESS_SPALTEN if t != "E-Mail"] if mit_adresse else []
    kopf = ["Nummer", "Name", "Anschrift", *extra, "E-Mail", "Art", "Eintritt", "Austritt"]
    if beitraege:
        kopf += ["Jahresbeitrag", "Zahlungsart", f"Soll {jahr}", f"Gezahlt {jahr}", f"Offen {jahr}"]
    w.writerow(kopf)

    def euro(betrag):
        return f"{betrag:.2f}".replace(".", ",")

    for z in zeilen:
        m = z["m"]
        zeile = [
            m.nummer,
            m.adresse.name,
            ", ".join(m.adresse.anschrift_zeilen[1:]),
            *[listen.adress_werte(m.adresse)[t] for t in extra],
            m.adresse.email,
            m.art,
            f"{m.eintritt:%d.%m.%Y}",
            f"{m.austritt:%d.%m.%Y}" if m.austritt else "",
        ]
        if beitraege:
            zeile += [euro(m.jahresbeitrag), m.zahlungsart, euro(z["soll"]), euro(z["gezahlt"]),
                      euro(z["offen"])]  # fmt: skip
        w.writerow(zeile)
    return "﻿" + puffer.getvalue()


@rollen.recht_erforderlich("mitglieder.sehen")
def mitglied(request, pk):
    m = get_object_or_404(Mitglied.objects.select_related("adresse", "benutzer"), pk=pk)
    e = MitgliederEinstellungen.laden()
    if not e.beitraege:
        return render(request, "mitglieder/mitglied.html", {"m": m, "mit_beitraegen": False})
    anteilig = e.anteilig
    jahre = range(timezone.localdate().year, m.eintritt.year - 1, -1)
    beitraege = []
    for jahr in jahre:
        soll, gezahlt = m.soll(jahr, anteilig), m.gezahlt(jahr)
        if soll or gezahlt:
            beitraege.append({"jahr": jahr, "soll": soll, "gezahlt": gezahlt,
                              "offen": max(soll - gezahlt, Decimal("0"))})  # fmt: skip
    zahlungen = m.adresse.spenden.filter(mitgliedsbeitrag=True)[:30]
    return render(request, "mitglieder/mitglied.html", {
        "m": m, "beitraege": beitraege, "zahlungen": zahlungen, "mit_beitraegen": True,
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def bearbeiten(request, pk=None):
    if pk:
        m = get_object_or_404(Mitglied, pk=pk)
        initial = {}
    else:
        e = MitgliederEinstellungen.laden()
        m = Mitglied(eintritt=timezone.localdate(), jahresbeitrag=e.standard_beitrag)
        initial = {"nummer": e.naechste_nummer}
        if request.GET.get("adresse", "").isdigit():
            initial["adresse"] = request.GET["adresse"]
    form = MitgliedForm(request.POST or None, instance=m, initial=initial)
    if request.method == "POST" and form.is_valid():
        m = form.save()
        nummer_verbraucht(m.nummer)
        messages.success(request, f"Mitglied {m.nummer} ({m.adresse.name}) gespeichert.")
        return redirect("mitglieder:mitglied", pk=m.pk)
    return render(request, "mitglieder/bearbeiten.html", {"form": form, "m": m})


@require_POST
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def loeschen(request, pk):
    m = get_object_or_404(Mitglied, pk=pk)
    adresse = m.adresse_id
    papierkorb.loeschen(request.user, "Mitgliedschaft", str(m), m, recht="mitglieder.bearbeiten")
    messages.success(request, "Mitgliedschaft in den Papierkorb gelegt. Adresse und Zahlungen "
                              "bleiben erhalten.")  # fmt: skip
    return redirect("adressen:adresse", pk=adresse)


@never_cache
@rollen.recht_erforderlich("einstellungen.mitglieder")
def einstellungen(request):
    from apps.adressen.models import Adresse, AdressEinstellungen

    e = MitgliederEinstellungen.laden()
    form = MitgliederEinstellungenForm(request.POST or None, instance=e)
    nummern = AdressnummerForm(request.POST or None, instance=AdressEinstellungen.laden(),
                               prefix="adr")  # fmt: skip
    if request.method == "POST" and form.is_valid() and nummern.is_valid():
        form.save()
        nummern.save()
        messages.success(request, "Einstellungen gespeichert.")
        return redirect("mitglieder:einstellungen")
    # Mitgliedsnummern dürfen nicht in den Bereich der Adressnummern wachsen (ADR 0133)
    kleinste = Adresse.objects.filter(nummer__isnull=False).order_by("nummer").first()
    grenze = kleinste.nummer if kleinste else nummern.instance.naechste_nummer
    return render(request, "mitglieder/einstellungen.html", {
        "form": form, "nummern": nummern, "grenze": grenze,
        "zu_nah": e.naechste_nummer >= grenze,
    })  # fmt: skip


# --- Jahreshauptversammlung (ADR 0262) ---------------------------------------------------------


def _versammlungstag(request) -> date:
    from apps.core import datumstext

    return datumstext.lesen(request.GET.get("datum", "")) or timezone.localdate()


@never_cache
@rollen.recht_erforderlich("mitglieder.sehen")
def versammlung(request):
    """Ein Ablauf zum Vorbereiten: Einladung als Serienbrief an alle Mitglieder, Teilnehmerliste
    zum Unterschreiben und die Abschnitte der Module (z. B. der Finanzbericht)."""
    from apps.core import module
    from apps.mitglieder import versammlung as jhv
    from apps.serienbriefe import merken
    from apps.serienbriefe.models import EINLADUNG_JHV, Vorlage

    tag = _versammlungstag(request)
    darf_briefe = rollen.hat_recht(request.user, "serienbriefe.erstellen")
    # Die Vorlage für die Einladung steht oben und ist vorgewählt, solange nichts gemerkt ist
    vorlagen = Vorlage.objects.all() if darf_briefe else []
    vorlagen = sorted(vorlagen, key=lambda v: (v.verwendung != EINLADUNG_JHV, v.name.lower()))
    for v in vorlagen:
        v.mit_tagesordnung = "{tagesordnung}" in v.text
    gemerkt = merken.gemerkt(request.user, "einladung")
    gewaehlt = next((v.pk for v in vorlagen if str(v.pk) == gemerkt),
                    vorlagen[0].pk if vorlagen else None)  # fmt: skip
    return render(request, "mitglieder/versammlung.html", {
        "tag": tag, "anzahl": len(jhv.mitglieder_am(tag)),
        "punkte": _punkte_mit_inhalten(tag.year),
        "darf_aendern": rollen.hat_recht(request.user, "mitglieder.bearbeiten"),
        "darf_briefe": darf_briefe,
        "vorlagen": vorlagen, "vorlage_gewaehlt": gewaehlt,
        "tagesordnung_text": jhv.tagesordnung_text(tag.year),
        "vorjahr": jhv.vorjahr(tag.year),
        "modul_abschnitte": module.versammlung(request, tag),
    })  # fmt: skip


def _punkte_mit_inhalten(jahr: int) -> list:
    """Die Punkte des Jahres, jeder mit dem, was zum Zeigen hinterlegt ist (``zum_zeigen``)."""
    from apps.mitglieder import versammlung as jhv

    punkte = list(jhv.tagesordnung(jahr))
    je_punkt = {}
    for i in PunktInhalt.objects.filter(punkt__in=punkte):
        je_punkt.setdefault(i.punkt_id, []).append(i)
    for p in punkte:
        p.zum_zeigen = je_punkt.get(p.pk, [])
    return punkte


def _versammlungsjahr(request) -> int:
    """Das Jahr der Versammlung aus ``?jahr=`` (auch aus einem Formular), sonst das heutige."""
    wert = request.POST.get("jahr") or request.GET.get("jahr", "")
    return int(wert) if wert.isdigit() and 1990 < int(wert) < 2200 else timezone.localdate().year


@never_cache
@rollen.recht_erforderlich("mitglieder.sehen")
def versammlung_zeigen(request):
    """Die Tagesordnung groß für die Versammlung: offene Punkte schwarz, der laufende orange,
    erledigte grün (ADR 0287). Steuern darf, wer Mitglieder bearbeiten darf."""
    from apps.core import module
    from apps.mitglieder import versammlung as jhv

    jahr = _versammlungsjahr(request)
    zeilen = jhv.stand(jahr)
    steuern = rollen.hat_recht(request.user, "mitglieder.bearbeiten")
    if steuern:
        _inhalte_dazu(zeilen, f"{reverse('mitglieder:versammlung_zeigen')}?jahr={jahr}")
    return render(request, "mitglieder/tagesordnung_zeigen.html", {
        "jahr": jahr, "zeilen": zeilen, "gezeigt": _gezeigt(jahr),
        "begonnen": any(z["zustand"] != jhv.OFFEN for z in zeilen),
        "fertig": bool(zeilen) and all(z["zustand"] == jhv.ERLEDIGT for z in zeilen),
        "steuern": steuern,
        "auf_monitor": module.auf_monitor(request, "mitglieder.tagesordnung", {"jahr": str(jahr)}),
    })  # fmt: skip


def tagesordnung_auf_monitor(request, daten, folgen):
    """Die Tagesordnung auf einem Kundenmonitor oder anderen Bildschirm (ADR 0269, 0271): ohne
    Anmeldung und ohne Leiste; sie lädt den Stand alle paar Sekunden neu. Nur die Punkte, nie
    Namen von Mitgliedern."""
    from apps.mitglieder import versammlung as jhv

    wert = str(daten.get("jahr", ""))
    jahr = int(wert) if wert.isdigit() else timezone.localdate().year
    zeilen = jhv.stand(jahr)
    return render(request, "mitglieder/tagesordnung_zeigen.html", {
        "jahr": jahr, "zeilen": zeilen, "monitor": True, "folgen": folgen,
        "gezeigt": _gezeigt(jahr),
        "fertig": bool(zeilen) and all(z["zustand"] == jhv.ERLEDIGT for z in zeilen),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def versammlung_schritt(request):
    from apps.mitglieder import versammlung as jhv

    jahr = _versammlungsjahr(request)
    punkt_pk = request.POST.get("punkt", "")
    jhv.schritt(jahr, request.POST.get("aktion", ""), int(punkt_pk) if punkt_pk.isdigit() else None)
    return redirect(f"{reverse('mitglieder:versammlung_zeigen')}?jahr={jahr}")


def _inhalte_dazu(zeilen, zurueck: str) -> None:
    """Hängt an jede Zeile, was sich zu ihrem Punkt zeigen lässt (Dateien, Links, Seiten)."""
    from apps.mitglieder import versammlung as jhv

    je_punkt = {}
    for i in PunktInhalt.objects.filter(punkt__in=[z["punkt"] for z in zeilen]).select_related(
        "punkt"
    ):
        i.adresse = "" if i.art == i.Art.DATEI else jhv.inhalt_adresse(i, zurueck)
        if i.art == i.Art.DATEI or i.adresse:
            je_punkt.setdefault(i.punkt_id, []).append(i)
    for z in zeilen:
        z["inhalte"] = je_punkt.get(z["punkt"].pk, [])


def _gezeigt(jahr: int):
    """Die gerade gezeigte Datei mit den Adressen, unter denen jeder Bildschirm sie holt."""
    from apps.mitglieder import versammlung as jhv

    g = jhv.gezeigt(jahr)
    if g is None:
        return None
    marke = jhv.marke(g["inhalt"])
    g["datei"] = reverse("mitglieder:gezeigt_datei", args=[marke])
    g["bild"] = reverse("mitglieder:gezeigt_seite", args=[marke, g["seite"]])
    return g


@require_POST
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def versammlung_inhalt(request):
    """Eine Datei zeigen, schließen oder in einem PDF blättern."""
    from apps.mitglieder import versammlung as jhv

    jahr = _versammlungsjahr(request)
    pk = request.POST.get("inhalt", "")
    jhv.zeigen(jahr, request.POST.get("aktion", ""), int(pk) if pk.isdigit() else None)
    return redirect(f"{reverse('mitglieder:versammlung_zeigen')}?jahr={jahr}")


def _datei_antwort(request, inhalt):
    """Liefert die Datei aus: Videos in Stücken (``Range``), alles andere entschlüsselt."""
    from django.http import FileResponse, Http404, HttpResponse

    from apps.core import privatdateien
    from apps.mitglieder import versammlung as jhv

    if inhalt.art != inhalt.Art.DATEI:
        raise Http404
    if inhalt.sorte == "video":
        if request.headers.get("Range"):
            teil = jhv.bereich(inhalt, request.headers["Range"])
            if teil is None:
                return HttpResponse(status=416)
            daten, anfang, ende, gesamt = teil
            antwort = HttpResponse(daten, content_type=inhalt.typ, status=206)
            antwort["Content-Range"] = f"bytes {anfang}-{ende}/{gesamt}"
        else:
            datei = privatdateien.pfad(inhalt.ORDNER, inhalt.datei)
            if not datei.exists():
                raise Http404
            antwort = FileResponse(datei.open("rb"), content_type=inhalt.typ)
        antwort["Accept-Ranges"] = "bytes"
    else:
        daten = privatdateien.lesen(inhalt.ORDNER, inhalt.datei)
        if daten is None:
            raise Http404
        antwort = HttpResponse(daten, content_type=inhalt.typ)
    antwort["Content-Disposition"] = "inline"
    antwort["Cache-Control"] = "private, max-age=3600"
    return antwort


@rollen.recht_erforderlich("mitglieder.bearbeiten")
def inhalt_datei(request, pk):
    return _datei_antwort(request, get_object_or_404(PunktInhalt, pk=pk))


def gezeigt_datei(request, marke):
    """Die gerade gezeigte Datei – ohne Anmeldung, damit auch der Kundenmonitor und ein anderer
    Bildschirm sie laden. Die Marke gilt nur, solange genau diese Datei gezeigt wird."""
    from django.http import Http404

    from apps.mitglieder import versammlung as jhv

    inhalt = jhv.aus_marke(marke)
    if inhalt is None:
        raise Http404
    return _datei_antwort(request, inhalt)


def gezeigt_seite(request, marke, nr):
    """Eine Seite des gerade gezeigten PDFs als Bild."""
    from django.http import Http404, HttpResponse

    from apps.mitglieder import versammlung as jhv

    inhalt = jhv.aus_marke(marke)
    bild = jhv.seite_png(inhalt, nr) if inhalt is not None and inhalt.sorte == "pdf" else None
    if bild is None:
        raise Http404
    antwort = HttpResponse(bild, content_type="image/png")
    antwort["Cache-Control"] = "private, max-age=3600"
    return antwort


def _zum_punkt(p, tag: date) -> str:
    return f"{reverse('mitglieder:punkt', args=[p.pk])}?datum={tag:%Y-%m-%d}#inhalte"


@require_POST
@nicht_in_demo
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def inhalt_hochladen(request, pk):
    """Nimmt eine Datei für den Punkt an – in Stücken (``static/js/hochladen_stuecke.js``) oder,
    ohne Skript, als ein Stück."""
    from django.http import JsonResponse

    from apps.mitglieder import versammlung as jhv

    p = get_object_or_404(Tagesordnungspunkt, pk=pk)
    tag = _tag_des_punkts(request, p.jahr)
    ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    stueck = request.FILES.get("stueck")
    ab = request.POST.get("ab", "0")
    try:
        if stueck is None or not ab.isdigit():
            raise jhv.InhaltFehler("Bitte eine Datei auswählen.")
        inhalt = jhv.stueck_annehmen(
            p, kennung=request.POST.get("kennung") or uuid.uuid4().hex, ab=int(ab), stueck=stueck,
            letztes=request.POST.get("letztes", "1") == "1",
            name=request.POST.get("name") or stueck.name,
            typ=request.POST.get("typ") or stueck.content_type or "",
            titel=request.POST.get("titel", "").strip(),
        )  # fmt: skip
    except jhv.InhaltFehler as fehler:
        if ajax:
            return JsonResponse({"fehler": str(fehler)}, status=400)
        messages.error(request, str(fehler))
        return redirect(_zum_punkt(p, tag))
    if inhalt is not None:
        messages.success(request, f"„{inhalt.titel}“ ist hochgeladen.")
    if ajax:
        return JsonResponse({"fertig": inhalt is not None, "weiter": _zum_punkt(p, tag)})
    return redirect(_zum_punkt(p, tag))


@require_POST
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def inhalt_neu(request, pk):
    """Einen Link oder eine Seite des Programms an den Punkt hängen."""
    from apps.mitglieder import versammlung as jhv

    p = get_object_or_404(Tagesordnungspunkt, pk=pk)
    tag = _tag_des_punkts(request, p.jahr)
    if request.POST.get("art") == "seite":
        seiten = dict(jhv.programmseiten())
        kennung = request.POST.get("seite", "")
        if kennung in seiten:
            PunktInhalt.objects.create(punkt=p, art=PunktInhalt.Art.SEITE, seite=kennung,
                                       titel=seiten[kennung])  # fmt: skip
            messages.success(request, f"„{seiten[kennung]}“ ist hinterlegt.")
    else:
        form = PunktLinkForm(request.POST)
        if form.is_valid():
            PunktInhalt.objects.create(punkt=p, art=PunktInhalt.Art.LINK,
                                       titel=form.cleaned_data["titel"],
                                       link=form.cleaned_data["link"])  # fmt: skip
            messages.success(request, "Link hinterlegt.")
        else:
            messages.error(request, "Bitte einen Titel und eine Adresse mit https:// eintragen.")
    return redirect(_zum_punkt(p, tag))


@require_POST
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def inhalt_loeschen(request, pk):
    inhalt = get_object_or_404(PunktInhalt.objects.select_related("punkt"), pk=pk)
    p = inhalt.punkt
    papierkorb.loeschen(request.user, "Inhalt zum Tagesordnungspunkt",
                        f"{inhalt.titel} ({p.titel}, {p.jahr})", inhalt,
                        recht="mitglieder.bearbeiten")  # fmt: skip
    messages.success(request, "In den Papierkorb gelegt.")
    return redirect(_zum_punkt(p, _tag_des_punkts(request, p.jahr)))


def _zur_tagesordnung(tag: date) -> str:
    return f"{reverse('mitglieder:versammlung')}?datum={tag:%Y-%m-%d}#tagesordnung"


def _tag_des_punkts(request, jahr: int) -> date:
    """Der Tag, mit dem die Seite der Versammlung wieder aufgeht: der mitgegebene, wenn er in
    das Jahr des Punkts fällt."""
    tag = _versammlungstag(request)
    return tag if tag.year == jahr else date(jahr, 1, 1)


@never_cache
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def punkt_neu(request):
    """Neuer Punkt der Tagesordnung; er kommt ans Ende der Tagesordnung dieses Jahres."""
    tag = _versammlungstag(request)
    form = TagesordnungspunktForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        neu = form.save(commit=False)
        neu.jahr = tag.year
        neu.save()
        messages.success(request, "Tagesordnungspunkt angelegt.")
        return redirect(_zur_tagesordnung(tag))
    return render(request, "mitglieder/punkt.html", {
        "form": form, "tag": tag, "zurueck": _zur_tagesordnung(tag),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def tagesordnung_uebernehmen(request):
    """Tagesordnung des letzten Jahres mit Tagesordnung in das gewählte Jahr kopieren. Stehen
    dort schon Punkte, nur mit ``ersetzen``: Die bisherigen gehen dann in den Papierkorb."""
    from apps.mitglieder import versammlung as jhv

    tag = _versammlungstag(request)
    von = jhv.vorjahr(tag.year)
    ersetzt = 0
    if von and request.POST.get("ersetzen"):
        for p in jhv.tagesordnung(tag.year):
            papierkorb.loeschen(request.user, "Tagesordnungspunkt", f"{p.titel} ({p.jahr})", p,
                                recht="mitglieder.bearbeiten")  # fmt: skip
            ersetzt += 1
    anzahl = jhv.uebernehmen(von, tag.year) if von else 0
    if anzahl:
        mehrzahl = "e" if anzahl != 1 else ""
        text = f"Tagesordnung aus {von} übernommen: {anzahl} Punkt{mehrzahl}. Bitte prüfen."
        if ersetzt:
            text += f" Die bisherigen Punkte ({ersetzt}) liegen im Papierkorb."
        messages.success(request, text)
    else:
        text = "Nichts übernommen: Das Jahr hat schon Punkte, oder es gibt keine frühere Liste."
        messages.error(request, text)
    return redirect(_zur_tagesordnung(tag))


@never_cache
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def punkt(request, pk):
    p = get_object_or_404(Tagesordnungspunkt, pk=pk)
    tag = _tag_des_punkts(request, p.jahr)
    form = TagesordnungspunktForm(request.POST or None, instance=p)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Tagesordnungspunkt gespeichert.")
        return redirect(_zur_tagesordnung(tag))
    from apps.mitglieder import versammlung as jhv

    return render(request, "mitglieder/punkt.html", {
        "form": form, "p": p, "tag": tag, "zurueck": _zur_tagesordnung(tag),
        "inhalte": p.inhalte.all(), "programmseiten": jhv.programmseiten(),
        "max_mb": MitgliederEinstellungen.laden().versammlung_max_mb,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("mitglieder.bearbeiten")
def punkt_loeschen(request, pk):
    p = get_object_or_404(Tagesordnungspunkt, pk=pk)
    tag = _tag_des_punkts(request, p.jahr)
    papierkorb.loeschen(request.user, "Tagesordnungspunkt", f"{p.titel} ({p.jahr})", p,
                        recht="mitglieder.bearbeiten")  # fmt: skip
    messages.success(request, "Tagesordnungspunkt in den Papierkorb gelegt.")
    return redirect(_zur_tagesordnung(tag))


@never_cache
@rollen.recht_erforderlich("mitglieder.sehen")
def versammlung_liste(request):
    """Die Teilnehmerliste als PDF (Anschrift und E-Mail zum Prüfen, Platz für die Unterschrift)."""
    from apps.core.pdf import pdf_antwort
    from apps.mitglieder import versammlung as jhv

    tag = _versammlungstag(request)
    return pdf_antwort(jhv.teilnehmerliste_pdf(tag), f"teilnehmerliste-{tag:%Y-%m-%d}.pdf")
