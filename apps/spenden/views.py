"""Spenden und Zuwendungsbestätigungen (ADR 0045)."""

import base64
import csv
import io
import re
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum, Value
from django.db.models.functions import Coalesce, Lower, NullIf
from django.http import Http404, HttpResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.adressen.forms import ImportForm
from apps.adressen.models import Adresse, AdressKategorie, nach_kategorie, vollstaendig_q
from apps.core import (
    anordnung,
    geheimnis,
    listen,
    listenauswahl,
    listenexport,
    mail,
    papierkorb,
    privatdateien,
)
from apps.core.pdf import im_fenster, pdf_antwort
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.spenden import anschrift, importieren
from apps.spenden import bestaetigung as bst
from apps.spenden import dank as danken
from apps.spenden import unterschrift as unterschriften
from apps.spenden.forms import (
    DankForm,
    SpendeForm,
    SpendenEinstellungenForm,
    UnterschriftForm,
)
from apps.spenden.models import (
    Spende,
    SpendenBeleg,
    SpendenEinstellungen,
    Unterschrift,
    Zuwendungsbestaetigung,
)


def _jahr(request) -> int:
    wert = request.GET.get("jahr", "")
    return int(wert) if wert.isdigit() and 1990 < int(wert) < 2200 else timezone.localdate().year


def _jahre():
    jahre = {d.year for d in Spende.objects.dates("datum", "year")}
    jahre.add(timezone.localdate().year)
    return sorted(jahre, reverse=True)


# Sortierbare Spalten der Spendenliste (Schlüssel wie in ?sort=…, mit „-“ absteigend):
SORTIERUNG = {
    "datum": ("datum", "pk"),
    # „Nachname / Organisation“ und „Vorname“ getrennt; Organisationen stehen mit ihrem Namen
    # zwischen den Nachnamen
    "spender": ("sortname", "adresse__vorname", "datum"),
    "vorname": ("adresse__vorname", "sortname", "datum"),
    "art": ("art",),
    "betrag": ("betrag",),
    "zweck": (Lower("beschreibung"), Lower("zweck"), "datum"),
    "bescheinigung": ("bestaetigung__nummer", "fremdbeleg", "datum"),
} | {
    # die wählbaren Adressfelder des Spenders
    feld: (f"adresse__{feld}", "sortname", "datum")
    for feld, _ in listen.ADRESS_SPALTEN
}
# Spalten zum Zu-/Abwählen je Person (Datum bleibt immer sichtbar):
SPALTEN = [("datum", "Datum"), ("spender", "Spender"), ("art", "Art"), ("betrag", "Betrag/Wert"),
           ("bezeichnung", "Bezeichnung / Zweck"), ("bestaetigung", "Bescheinigung")]  # fmt: skip
SPALTEN_FEST = {"datum"}
# Die Adressfelder des Spenders sind wählbar, in der Vorgabe aber ausgeblendet
listen.standard_aus("spenden", [k for k, _ in listen.ADRESS_SPALTEN])


def _spalten(benutzer) -> list[tuple[str, str]]:
    """Spalten der Liste; die Adressfelder stehen hinter dem Spender."""
    return SPALTEN[:2] + listen.adress_spalten(benutzer) + SPALTEN[2:]


# Filter „Bescheinigung“: verschickt heißt aus bintafeln bestätigt (nicht storniert) oder im
# anderen Programm versendet (ADR 0128)
_VERSCHICKT = (
    Q(bestaetigung__isnull=False, bestaetigung__storniert_am__isnull=True) | Spende.verschickt_q()
)
_OFFEN = ~_VERSCHICKT & Q(art=Spende.Art.GELD) & Q(ohne_bescheinigung=False)
BESCHEINIGT = {
    "verschickt": _VERSCHICKT,
    "offen": _OFFEN,
    # Der Spender möchte keine Bescheinigung (von Hand vermerkt) …
    "unerwuenscht": Q(ohne_bescheinigung=True),
    # … oder schreibt das womöglich im Zweck (nur Hinweis; noch nicht vermerkt, nicht bestätigt)
    "im_zweck": Spende.keine_bescheinigung_im_text_q() & Q(ohne_bescheinigung=False) & ~_VERSCHICKT,
    # Bescheinigung nur mit vollständiger Anschrift: wer sie nachgereicht hat, steht unter „bereit“
    "bereit": _OFFEN & vollstaendig_q("adresse__"),
    "anschrift": _OFFEN & ~vollstaendig_q("adresse__"),
}

OHNE_BETRAG = {"art": Spende.Art.GELD, "betrag": 0}

# Der Name, nach dem sortiert wird: Nachname, bei Organisationen deren Name
_SORTNAME = Coalesce(NullIf("adresse__nachname", Value("")), "adresse__organisation")


@rollen.recht_erforderlich("spenden.sehen")
def liste(request):
    # Filter, Suche und Sortierung am Konto merken: Wer einen Eintrag öffnet und zurückkommt,
    # findet die Liste wie verlassen – bis „Zurücksetzen“.
    # Das Jahr bleibt außen vor – sonst stünde im neuen Jahr noch das alte.
    gemerkt = listen.filter_merken(request, "spenden", ("art", "bescheinigung", "q", "sort",
                                                       "kategorie", "je"))  # fmt: skip
    if gemerkt:
        return gemerkt
    jahr = _jahr(request)
    spenden = Spende.objects.filter(datum__year=jahr).select_related("adresse", "bestaetigung")
    art = request.GET.get("art", "")
    if art in Spende.Art.values:
        spenden = spenden.filter(art=art)
    bescheinigung = request.GET.get("bescheinigung", "")
    if bescheinigung in BESCHEINIGT:
        spenden = spenden.filter(BESCHEINIGT[bescheinigung])
    # Geldspenden über 0 € sind ein Versehen (früher aus Belegen ohne lesbaren Betrag eingelesen)
    ohne_betrag = Spende.objects.filter(datum__year=jahr, **OHNE_BETRAG).count()
    nur_ohne_betrag = request.GET.get("pruefen") == "betrag"
    if nur_ohne_betrag:
        spenden = spenden.filter(**OHNE_BETRAG)
    spenden, kategorie = nach_kategorie(spenden, request.GET.getlist("kategorie"))
    q = request.GET.get("q", "").strip()
    if q:
        spenden = spenden.filter(
            Q(adresse__organisation__icontains=q) | Q(adresse__nachname__icontains=q)
            | Q(adresse__vorname__icontains=q) | Q(beschreibung__icontains=q)
            | Q(zweck__icontains=q)
        )  # fmt: skip
    spenden = spenden.annotate(sortname=_SORTNAME)
    spenden, sort = listen.sortieren(spenden, request.GET.get("sort", ""), SORTIERUNG, "-datum")
    adress_spalten = listen.adress_spalten(request.user)
    spalten = _spalten(request.user)
    if request.GET.get("aktion"):
        zuordnung = {"spender": "Spender", "art": "Art", "betrag": "Betrag/Wert",
                     "bezeichnung": ("Bezeichnung", "Menge", "Einheit", "Zweck"),
                     "bestaetigung": "Bestätigung", "datum": "Datum",
                     **dict(listen.ADRESS_SPALTEN)}  # fmt: skip
        return listenexport.ausliefern(
            request, f"Spenden {jahr}", f"spenden-{jahr}",
            _csv_text(listenauswahl.filtern(request, spenden), jahr, bool(adress_spalten)),
            weiter=reverse("spenden:liste"),
            ohne_spalten=listen.pdf_ohne(request.user, "spenden", zuordnung, SPALTEN_FEST),
            reihenfolge=listen.pdf_folge(request.user, "spenden", zuordnung, spalten),
        )  # fmt: skip
    summen = spenden.aggregate(
        geld=Sum("betrag", filter=Q(art=Spende.Art.GELD)),
        sach=Sum("betrag", filter=Q(art=Spende.Art.SACH)),
        anzahl=Count("pk"), spender=Count("adresse", distinct=True),
    )  # fmt: skip
    je_monat = (spenden.filter(art=Spende.Art.GELD).values_list("datum__month")
                .annotate(s=Sum("betrag")).order_by("datum__month"))  # fmt: skip
    abfrage = request.GET.copy()
    abfrage.pop("seite", None)
    je = request.GET.get("je", "")
    je = je if je in JE_SEITE_WAHL else "50"
    anzahl = summen["anzahl"] or 0
    # „alle“: die ganze Liste, bei sehr langen Listen aber höchstens LISTE_ALLE_HOECHSTENS je Seite
    je_zahl = min(max(anzahl, 1), LISTE_ALLE_HOECHSTENS) if je == "alle" else int(je)
    seite = Paginator(spenden, je_zahl).get_page(request.GET.get("seite"))
    _belege_und_sammel(seite)
    return render(request, "spenden/liste.html", {
        "seite": seite, "je": je, "je_wahl": JE_SEITE_WAHL,
        "begrenzt": LISTE_ALLE_HOECHSTENS if je == "alle" and anzahl > je_zahl else 0,
        "jahr": jahr, "jahre": _jahre(), "summen": summen,
        "filter": {"art": art, "q": q, "bescheinigung": bescheinigung},
        "je_monat": list(je_monat), "arten": Spende.Art.choices, "sort": sort,
        "adress_spalten": adress_spalten,
        "kategorie": kategorie,
        "kategorien": list(AdressKategorie.objects.values_list("pk", "name")),
        "sichtbar": listen.sichtbare_spalten(request.user, "spenden",
                                             [k for k, _ in spalten], SPALTEN_FEST),
        "spalten_wahl": listen.spalten_wahl(request.user, "spenden", spalten, SPALTEN_FEST),
        "spalten_folge": True, "folge": listen.eigene_folge(request.user, "spenden", spalten),
        "abfrage": abfrage.urlencode(),
        "ohne_betrag": ohne_betrag, "nur_ohne_betrag": nur_ohne_betrag,
    })  # fmt: skip


# Kennzahl-Kacheln der Spendenentwicklung zum Anordnen (ADR 0225), Reihenfolge wie üblich
KACHELN = ["summe", "anzahl", "spender", "schnitt"]


@never_cache
@rollen.recht_erforderlich("spenden.sehen")
def entwicklung(request):
    """Spendenentwicklung als Grafik; jeder Abschnitt auch als Tabelle und CSV."""
    from apps.spenden import entwicklung as ew

    jahr, heute = _jahr(request), timezone.localdate()
    teile = anordnung.ordnen(request.user, "spenden.entwicklung", ew.abschnitte(jahr, heute))
    teil = next((t for t in teile if t["id"] == request.GET.get("csv")), None)
    if teil is not None:
        antwort = HttpResponse(content_type="text/csv; charset=utf-8")
        antwort["Content-Disposition"] = (
            f'attachment; filename="spendenentwicklung-{teil["id"]}-{jahr}.csv"'
        )
        antwort.write("\ufeff")
        schreiber = listenexport.schreiber(antwort)
        schreiber.writerow(teil["kopf"])
        schreiber.writerows(teil["zeilen"])
        return antwort
    return render(request, "spenden/entwicklung.html", {
        "jahr": jahr, "jahre": _jahre(), "abschnitte": teile, "abfrage": f"jahr={jahr}",
        "k": ew.kennzahlen(jahr, heute), "seite": "spenden.entwicklung",
        "kachel_folge": anordnung.ordnen(request.user, "spenden.kacheln", KACHELN, id_von=str),
        "eigene_anordnung": anordnung.eigene(request.user, "spenden.entwicklung")
        or anordnung.eigene(request.user, "spenden.kacheln"),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("spenden.sehen")
def spalten(request):
    """Speichert, welche Spalten diese Person in der Spendenliste sieht."""
    listen.spalten_aus_post(request, "spenden", _spalten(request.user), SPALTEN_FEST)
    zurueck = QueryDict(request.POST.get("zurueck", "")).urlencode()
    ziel = reverse("spenden:liste")
    return redirect(f"{ziel}?{zurueck}" if zurueck else ziel)


def _csv_text(spenden, jahr, mit_adresse=False) -> str:
    """``mit_adresse``: zusätzlich die übrigen Adressfelder (nur mit Recht aufs Adressbuch)."""
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    # PLZ und Ort stehen schon immer in der Liste; die übrigen Adressfelder kommen dazu
    extra = [t for _, t in listen.ADRESS_SPALTEN if t not in ("PLZ", "Ort")] if mit_adresse else []
    w.writerow(
        [
            "Datum",
            "Art",
            "Spender",
            "PLZ",
            "Ort",
            *extra,
            "Betrag/Wert",
            "Mitgliedsbeitrag",
            "Zahlungsweg",
            "Bezeichnung",
            "Menge",
            "Einheit",
            "Zweck",
            "Bestätigung",
        ]
    )
    for s in spenden:
        w.writerow([f"{s.datum:%d.%m.%Y}", s.get_art_display(), s.adresse.name, s.adresse.plz,
                    s.adresse.ort, *[listen.adress_werte(s.adresse)[t] for t in extra],
                    f"{s.betrag:.2f}".replace(".", ",") if s.betrag else "",
                    "ja" if s.mitgliedsbeitrag else "", s.zahlungsweg, s.beschreibung,
                    s.menge or "", s.einheit, s.zweck,
                    s.bestaetigung.nummer if s.bestaetigt else s.get_fremdbeleg_display()
                    if s.fremdbeleg else "von Hand als verschickt vermerkt"
                    if s.verschickt_von_hand else ""])  # fmt: skip
    return "﻿" + puffer.getvalue()


@never_cache
@rollen.recht_erforderlich("spenden.erfassen")
def bearbeiten(request, pk=None):
    s = get_object_or_404(Spende, pk=pk) if pk else Spende()
    if s.bestaetigt:
        return _bestaetigte_zeigen(request, s)
    if pk and request.GET.get("versand") == "abgebrochen":
        messages.info(request, "Die Spende ist gespeichert, eine Zuwendungsbestätigung wurde "
                               "nicht ausgestellt.")  # fmt: skip
    initial = {}
    if not pk and request.GET.get("adresse", "").isdigit():
        initial["adresse"] = request.GET["adresse"]
    if not pk and request.GET.get("mitgliedsbeitrag"):  # von der Seite eines Mitglieds
        initial["mitgliedsbeitrag"] = True
        initial["zweck"] = "Mitgliedsbeitrag"
    if not pk and re.fullmatch(r"\d{1,6}(\.\d{1,2})?", request.GET.get("betrag", "")):
        initial["betrag"] = Decimal(request.GET["betrag"])
    form = SpendeForm(request.POST or None, instance=s, initial=initial,
                      namen_adresse=reverse("spenden:spender_namen"))  # fmt: skip
    if request.method == "POST" and form.is_valid():
        s = form.save(commit=False)
        if form.neuer_spender:  # nicht im Adressbuch: mit dem eingegebenen Namen anlegen
            neu = form.neuer_spender
            neu.geaendert_am, neu.geaendert_von = timezone.now(), request.user.get_username()
            neu.save()
            s.adresse = neu
            messages.info(request, f"{neu.name} ist neu im Adressbuch.")
        if not s.eingetragen_von:
            s.eingetragen_von = request.user.get_username()
        s.save()
        messages.success(request, f"{s} von {s.adresse.name} gespeichert.")
        if request.POST.get("weiter"):
            return redirect(reverse("spenden:neu"))
        if request.POST.get("bestaetigung") and rollen.hat_recht(
            request.user, "spenden.bestaetigen"
        ):
            return _bestaetigung_anbieten(request, s)
        return redirect("adressen:adresse", pk=s.adresse_id)
    return render(
        request, "spenden/bearbeiten.html", {"form": form, "s": s, **_spender(request, s)}
    )


def _bestaetigung_anbieten(request, s: Spende):
    """Nach dem Erfassen gleich weiter zur Zuwendungsbestätigung: drucken oder per E-Mail
    verschicken (Vorgang aus ADR 0236). Geht das nicht, die Seite der Spende mit dem Grund."""
    from apps.spenden import versand

    hindernis = versand.planen(s).hindernis
    if hindernis:
        messages.warning(request, f"Keine Zuwendungsbestätigung: {hindernis}")
        return redirect("spenden:bearbeiten", pk=s.pk)
    return redirect("spenden:versenden", pk=s.pk)


@never_cache
@rollen.recht_erforderlich("spenden.erfassen")
def spender_namen(request):
    """Vorschläge für das Feld „Spender“ (ab drei Zeichen) als Liste zum Anklicken."""
    from django.utils.html import format_html, format_html_join

    from apps.spenden import spender

    treffer = spender.suchen(request.GET.get("spender", ""), grenze=15)
    if not treffer:
        return HttpResponse("")
    zeilen = format_html_join(
        "", '<li><button type="button" class="vorschlag" data-wert="{}" data-pk="{}" '
        'data-zusatz="{}">{} <small>{}</small></button></li>',
        ((a.name, a.pk, spender.zusatz(a), a.name, spender.zusatz(a)) for a in treffer),
    )  # fmt: skip
    return HttpResponse(format_html("<ul>{}</ul>", zeilen))


def _bestaetigte_zeigen(request, s: Spende):
    """Eine bestätigte Spende: ansehen ja, ändern nein – was auf der Zuwendungsbestätigung steht,
    bleibt, bis die Bestätigung storniert ist. Die Anmerkung lässt sich weiter ändern."""
    if request.method == "POST":
        messages.error(request, f"Diese Spende ist mit Zuwendungsbestätigung Nr. "
                                f"{s.bestaetigung.nummer} bestätigt. Zum Ändern die Bestätigung "
                                "zuerst stornieren.")  # fmt: skip
        return redirect("spenden:bearbeiten", pk=s.pk)
    form = SpendeForm(instance=s)
    form.fields.pop("anmerkung")  # hat unten ihr eigenes Formular
    for feld in form.fields.values():
        feld.disabled = True
    return render(request, "spenden/bearbeiten.html", {
        "form": form, "s": s, "gesperrt": True, **_spender(request, s),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("spenden.erfassen")
def anmerkung(request, pk):
    """Die interne Anmerkung zu einer Spende – auch bei einer bestätigten."""
    s = get_object_or_404(Spende, pk=pk)
    s.anmerkung = request.POST.get("anmerkung", "").strip()[:2000]
    s.save(update_fields=["anmerkung"])
    messages.success(request, "Anmerkung gespeichert.")
    return redirect(reverse("spenden:bearbeiten", args=[s.pk]) + "#anmerkung")


VERMERK_OHNE, VERMERK_MIT = "ohne_bescheinigung", "mit_bescheinigung"


def _bescheinigung(s: Spende) -> dict:
    """Der Stand der Zuwendungsbestätigung für die Kopfzeile der Spende: kurzer Text, Farbe,
    Erklärung (als Tooltip) und die Knöpfe zum Vermerk „schon verschickt“ (``versand_vermerk``)."""
    if s.bestaetigt:
        return {"text": f"bestätigt, Nr. {s.bestaetigung.nummer}", "marke": "marke-ok",
                "erklaerung": "bintafeln hat die Zuwendungsbestätigung ausgestellt.",
                "link": reverse("spenden:bestaetigungen")}  # fmt: skip
    if s.ohne_bescheinigung:
        return {"text": "keine Bescheinigung gewünscht", "marke": "marke-neutral",
                "erklaerung": "Der Spender möchte für diese Spende keine Bescheinigung; bintafeln "
                "stellt keine aus. Ein Dankesbrief bleibt möglich.",
                "knoepfe": [(VERMERK_MIT, "Doch eine Bescheinigung ausstellen",
                             "Dann gilt die Spende wieder als offen.")]}  # fmt: skip
    ohne = (VERMERK_OHNE, "Keine Bescheinigung gewünscht",
            "Der Spender möchte für diese Spende keine Bescheinigung (z. B. im Verwendungszweck "
            "geschrieben). Gilt nur für diese Spende.")  # fmt: skip
    if s.fremdbeleg:
        von_hand = " (von Hand gesetzt)" if s.fremdbeleg_von_hand else ""
        knoepfe = (
            [
                (
                    "auto",
                    "Wieder nach dem Einlesen richten",
                    "Der Vermerk folgt dann wieder dem nächsten Finanzexport.",
                )
            ]
            if von_hand
            else []
        )
        if s.fremdbeleg == Spende.Fremdbeleg.VERSENDET:
            return {
                "text": f"in WISO MeinVerein verschickt{von_hand}",
                "marke": "marke-ok",
                "erklaerung": "bintafeln stellt dafür keine eigene Bestätigung aus.",
                "knoepfe": [
                    (
                        "offen",
                        "Stimmt nicht: noch nicht verschickt",
                        "Dann stellt bintafeln die Bestätigung aus.",
                    ),
                    *knoepfe,
                ],
            }
        return {
            "text": f"in WISO MeinVerein noch nicht verschickt{von_hand}",
            "marke": "marke-warnung",
            "erklaerung": "bintafeln stellt die Bestätigung aus.",
            "knoepfe": [
                (
                    "versendet",
                    "Doch schon verschickt",
                    "Dann stellt bintafeln keine Bestätigung aus.",
                ),
                ohne,
                *knoepfe,
            ],
        }
    if s.art != Spende.Art.GELD:
        if s.betrag is None:
            return {"text": "ohne Wert keine Bestätigung", "marke": "marke-neutral",
                    "erklaerung": "Für eine Zuwendungsbestätigung braucht die Sachspende einen "
                    "Wert."}  # fmt: skip
        return {"text": "noch nicht bestätigt", "marke": "marke-warnung",
                "erklaerung": "Bestätigt wird unter Finanzen → Spenden → "
                "Zuwendungsbestätigungen.", "knoepfe": [ohne]}  # fmt: skip
    if s.verschickt_von_hand:
        return {"text": "schon verschickt (von Hand vermerkt)", "marke": "marke-ok",
                "erklaerung": "bintafeln stellt keine Bestätigung aus und schreibt keinen "
                "Dankesbrief.",
                "knoepfe": [("offen", "Doch noch nicht verschickt",
                             "Dann stellt bintafeln die Bestätigung aus.")]}  # fmt: skip
    return {
        "text": "noch nicht verschickt",
        "marke": "marke-warnung",
        "erklaerung": "bintafeln stellt die Bestätigung aus. Hat der Spender sie schon auf "
        "anderem Weg bekommen (z. B. von Hand ausgestellt), das hier vermerken.",
        "knoepfe": [
            (
                "versendet",
                "Schon verschickt",
                "Die Bescheinigung ist auf anderem Weg ausgestellt und verschickt.",
            ),
            ohne,
        ],
    }


def _spender(request, s: Spende) -> dict:
    """Der Spender auf der Seite der Spende: seine Angaben für die Zuwendungsbestätigung (ändern
    mit dem Recht aufs Adressbuch) und Abschnitte der Module (z. B. der Kontoumsatz dazu)."""
    from apps.core import module
    from apps.spenden.forms import SpenderAdresseForm

    if not s.pk:
        return {}
    darf = rollen.hat_recht(request.user, "adressen.bearbeiten")
    return {
        "bescheinigung": _bescheinigung(s),
        "spender": s.adresse if rollen.hat_recht(request.user, "adressen.sehen") else None,
        "spender_form": SpenderAdresseForm(instance=s.adresse) if darf else None,
        "modul_abschnitte": module.spende_seite(request, s),
        "verschicken": _verschicken(request, s),
    }


def _verschicken(request, s: Spende) -> dict | None:
    """Der Knopf in den Vorgang „Zuwendungsbestätigung verschicken“ (ADR 0236) und wann sie
    zuletzt verschickt wurde – nur mit dem Recht und wenn eine Bestätigung möglich ist."""
    from apps.spenden import versand

    if not rollen.hat_recht(request.user, "spenden.bestaetigen"):
        return None
    plan = versand.planen(s)
    if plan.anschrift_fehlt:
        # schon per E-Mail nach der Anschrift gefragt? Dann steht das deutlich da (jüngste zuerst)
        return {"anschrift_fehlt": plan.hindernis,
                "anfragen": list(s.adresse.anschrift_anfragen.all()[:5])}  # fmt: skip
    if plan.hindernis and plan.bestaetigung is None:
        return None
    b = plan.bestaetigung
    return {
        "text": "Erneut drucken oder senden" if b else "Zuwendungsbestätigung erstellen",
        "b": b,
    }


@require_POST
@rollen.recht_erforderlich("spenden.erfassen")
@rollen.recht_erforderlich("adressen.bearbeiten")
def spender_adresse(request, pk):
    """Name, Anschrift und E-Mail des Spenders von der Seite der Spende aus ändern."""
    from apps.konten import verwaltung
    from apps.spenden.forms import SpenderAdresseForm

    s = get_object_or_404(Spende.objects.select_related("adresse"), pk=pk)
    form = SpenderAdresseForm(request.POST, instance=s.adresse)
    if form.is_valid():
        a = form.save(commit=False)
        a.geaendert_am, a.geaendert_von = timezone.now(), request.user.get_username()
        a.save()
        verwaltung.stammdaten_aus_adresse(a)  # ein Mitarbeiter-Konto zieht die Anschrift mit
        return redirect(reverse("spenden:bearbeiten", args=[s.pk]) + "#spender")
    kontext = _spender(request, s) | {"spender_form": form}
    return render(request, "spenden/bearbeiten.html",
                  {"form": SpendeForm(instance=s), "s": s, **kontext})  # fmt: skip


SITZUNG_IMPORT = "spenden_import"


def _bericht_aus_sitzung(request):
    gespeichert = request.session.get(SITZUNG_IMPORT)
    if not gespeichert:
        return None
    roh = geheimnis.bytes_entschluesseln(base64.b64decode(gespeichert))
    return importieren.pruefen(importieren.text_lesen(roh)) if roh else None


@never_cache
@rollen.recht_erforderlich("spenden.erfassen")
def importieren_ansicht(request):
    """CSV prüfen (Bericht), dann übernehmen; dazwischen verschlüsselt in der Sitzung."""
    form = ImportForm(request.POST or None, request.FILES or None)
    bericht = None
    if request.method == "POST" and request.POST.get("schritt") == "uebernehmen":
        try:
            bericht = _bericht_aus_sitzung(request)
        except importieren.ImportFehler:
            bericht = None
        request.session.pop(SITZUNG_IMPORT, None)
        if bericht is None:
            messages.error(request, "Keine geprüfte Datei vorhanden. Bitte erneut hochladen.")
            return redirect("spenden:importieren")
        anzahl = importieren.uebernehmen(bericht, request.user.get_username())
        messages.success(request, f"{anzahl} Spende{'n' if anzahl != 1 else ''} übernommen.")
        return redirect("spenden:liste")
    if request.method == "POST" and form.is_valid():
        roh = form.cleaned_data["datei"].read()
        try:
            bericht = importieren.pruefen(importieren.text_lesen(roh))
        except importieren.ImportFehler as fehler:
            messages.error(request, str(fehler))
            return redirect("spenden:importieren")
        request.session[SITZUNG_IMPORT] = base64.b64encode(
            geheimnis.bytes_verschluesseln(roh)
        ).decode()
    return render(request, "spenden/importieren.html", {
        "form": form, "bericht": bericht, "spalten": importieren.SPALTEN,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("spenden.erfassen")
def versand_vermerk(request, pk):
    """Den Vermerk „in WISO MeinVerein schon verschickt“ einer Spende von Hand setzen oder
    zurücknehmen (ADR 0128, Nachtrag). Was von Hand gesetzt ist, ändert das Einlesen nicht mehr;
    „auto“ gibt die Spende wieder frei."""
    s = get_object_or_404(Spende, pk=pk)
    wahl = request.POST.get("vermerk", "")
    ziel = redirect(reverse("spenden:bearbeiten", args=[s.pk]) + "#versand")
    if s.bestaetigt:
        messages.error(request, "Diese Spende ist schon von bintafeln bestätigt.")
        return ziel
    if wahl in (VERMERK_OHNE, VERMERK_MIT):
        # Keine Bescheinigung gewünscht – nur für diese eine Spende, nie automatisch
        s.ohne_bescheinigung = wahl == VERMERK_OHNE
        s.save(update_fields=["ohne_bescheinigung"])
        messages.success(request, "Vermerkt: Der Spender möchte für diese Spende keine "
                         "Bescheinigung. bintafeln stellt keine aus." if s.ohne_bescheinigung
                         else "Vermerk zurückgenommen: Für diese Spende stellt bintafeln wieder "
                         "eine Bescheinigung aus.")  # fmt: skip
        return ziel
    if not s.fremdbeleg:
        # kein Beleg aus einem anderen Programm: der Vermerk von Hand (nur Geldspenden)
        if s.art != Spende.Art.GELD or wahl not in ("versendet", "offen"):
            return ziel
        s.verschickt_von_hand = wahl == "versendet"
        s.save(update_fields=["verschickt_von_hand"])
        messages.success(request, "Als „schon verschickt“ vermerkt: bintafeln stellt keine "
                         "Bestätigung aus und schreibt keinen Dankesbrief." if s.verschickt_von_hand
                         else "Vermerk zurückgenommen: Die Spende gilt als noch nicht "
                         "verschickt.")  # fmt: skip
        return ziel
    if wahl == "auto":
        s.fremdbeleg_von_hand = False
        text = "Der Vermerk richtet sich wieder nach dem nächsten Einlesen."
    elif wahl in (Spende.Fremdbeleg.OFFEN, Spende.Fremdbeleg.VERSENDET):
        s.fremdbeleg, s.fremdbeleg_von_hand = wahl, True
        if wahl == Spende.Fremdbeleg.VERSENDET:
            text = "Als „schon verschickt“ vermerkt: bintafeln stellt keine Bestätigung aus."
        else:
            text = "Vermerk zurückgenommen: Die Spende gilt als noch nicht verschickt."
    else:
        return ziel
    s.save(update_fields=["fremdbeleg", "fremdbeleg_von_hand"])
    messages.success(request, text)
    return ziel


@require_POST
@rollen.recht_erforderlich("spenden.erfassen")
def loeschen(request, pk):
    s = get_object_or_404(Spende, pk=pk)
    if s.bestaetigt:
        messages.error(request, "Bestätigte Spenden lassen sich nicht löschen.")
    else:
        papierkorb.loeschen(request.user, "Spende", f"{s} ({s.adresse})", s,
                            recht="spenden.erfassen")  # fmt: skip
        messages.success(request, "Spende in den Papierkorb gelegt.")
    return redirect("spenden:liste")


@require_POST
@rollen.recht_erforderlich("spenden.erfassen")
def mehrere_loeschen(request, pk):
    """Angehakte Spenden einer Adresse auf einmal in den Papierkorb (ein Eintrag, zusammen
    wiederherstellbar). Bestätigte Spenden bleiben."""
    from apps.adressen.models import Adresse

    adresse = get_object_or_404(Adresse, pk=pk)
    gewaehlt = [int(w) for w in request.POST.getlist("spende") if w.isdigit()]
    spenden = list(adresse.spenden.filter(pk__in=gewaehlt, bestaetigung__isnull=True))
    if spenden:
        summe = sum((s.betrag or 0 for s in spenden), 0)
        papierkorb.loeschen(
            request.user, "Spende",
            f"{len(spenden)} Spende{'n' if len(spenden) != 1 else ''} von {adresse} "
            f"({summe:.2f} €)".replace(".", ","),
            *spenden, recht="spenden.erfassen",
        )  # fmt: skip
        messages.success(request, f"{len(spenden)} Spende{'n' if len(spenden) != 1 else ''} in "
                                  "den Papierkorb gelegt.")  # fmt: skip
    else:
        messages.error(request, "Keine Spende angehakt (bestätigte Spenden lassen sich nicht "
                                "löschen).")  # fmt: skip
    return redirect("adressen:adresse", pk=adresse.pk)


def _belege_und_sammel(spenden) -> None:
    """Für die Zeilen einer Seite der Spendenliste: der angehängte Beleg aus einem anderen
    Programm (zum Öffnen) und – bei noch nicht bestätigten Geldspenden – wie viele Spenden des
    Spenders im selben Jahr eine Sammelbestätigung aus bintafeln ergeben (ADR 0128)."""
    spenden = list(spenden)
    belege = {}
    for b in SpendenBeleg.objects.filter(spende__in=spenden).order_by("-pk"):
        belege[b.spende_id] = b
    offen = {}
    for s in spenden:
        s.beleg = belege.get(s.pk)
        s.sammel = s.einzeln = 0
        if s.bestaetigt or s.art != Spende.Art.GELD or s.anderswo_verschickt:
            continue
        if s.ohne_bescheinigung:
            continue
        schluessel = (s.adresse_id, s.datum.year)
        if schluessel not in offen:
            offen[schluessel] = bst.offene_geldspenden(s.adresse, s.datum.year).count()
        # mehrere offene: Sammelbestätigung; genau eine: Einzelbestätigung
        s.sammel = offen[schluessel] if offen[schluessel] > 1 else 0
        s.einzeln = offen[schluessel] == 1


# Spenderliste auf der Seite der Zuwendungsbestätigungen: Filter „Bescheinigung“ und Sortierung
SPENDER_STAND = (
    ("offen", "offen"),
    ("portal", "in WISO MeinVerein verschickt"),
    ("bintafeln", "von bintafeln bestätigt"),
    ("anschrift", "offen, Anschrift fehlt"),
)
SPENDER_FILTER = ("stand", "q", "sort", "je")
# Die Seite hat drei Ansichten statt einer langen Seite; lange Listen werden geblättert.
ANSICHTEN = ("spender", "sach", "ausgestellt")
JE_SEITE = 100
# Wie viele Zeilen auf einer Seite stehen, wählt man selbst; „alle“ zeigt die ganze Liste.
JE_SEITE_WAHL = ("25", "50", "100", "250", "500", "alle")
# Die Spendenliste eines Jahres kann mehrere tausend Zeilen haben: „alle“ zeigt dort höchstens so
# viele auf einer Seite, damit sie noch zügig lädt; darüber wird geblättert.
LISTE_ALLE_HOECHSTENS = 1000


def _nachname(a) -> str:
    return (a.nachname or a.organisation or a.name or "").casefold()


SPENDER_SORTIERUNG = {
    "name": lambda z: (_nachname(z["adresse"]), (z["adresse"].vorname or "").casefold()),
    "vorname": lambda z: ((z["adresse"].vorname or "").casefold(), _nachname(z["adresse"])),
    "anzahl": lambda z: (z["anzahl"], _nachname(z["adresse"])),
    "summe": lambda z: (z["summe"], _nachname(z["adresse"])),
    # offene zuerst (aufsteigend), dann von bintafeln, dann in WISO MeinVerein verschickte
    "bescheinigung": lambda z: (
        -z["offen"],
        -z["von_hier"],
        -z["im_portal"],
        _nachname(z["adresse"]),
    ),
}


def _spender_filtern(spender: list, stand: str, q: str, sort: str) -> list:
    """Die Zeilen der Spenderliste nach Bescheinigung und Suchtext (Name, Vorname, Ort) und in
    der gewählten Reihenfolge (``sort`` wie ``?sort=…``, mit „-“ absteigend)."""
    pruefen = {
        "offen": lambda z: z["offen"],
        "portal": lambda z: z["im_portal"],
        "bintafeln": lambda z: z["von_hier"],
        "anschrift": lambda z: z["offen"] and not z["adresse"].anschrift_vollstaendig,
    }.get(stand)
    zeilen = [z for z in spender if pruefen is None or pruefen(z)]
    for wort in q.casefold().split():
        zeilen = [z for z in zeilen if wort in " ".join(
            filter(None, (z["adresse"].nachname, z["adresse"].vorname, z["adresse"].organisation,
                          z["adresse"].name, z["adresse"].ort))).casefold()]  # fmt: skip
    schluessel = sort.lstrip("-")
    return sorted(zeilen, key=SPENDER_SORTIERUNG.get(schluessel, SPENDER_SORTIERUNG["name"]),
                  reverse=sort.startswith("-") and schluessel in SPENDER_SORTIERUNG)  # fmt: skip


def _je_seite(je: str, anzahl: int) -> int:
    """Zeilen je Seite aus der Wahl ``je`` – „alle“ ist die ganze Liste auf einer Seite."""
    return max(anzahl, 1) if je == "alle" else int(je)


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def bestaetigungen(request):
    gemerkt = listen.filter_merken(request, "spender_bestaetigungen", SPENDER_FILTER)
    if gemerkt is not None:
        return gemerkt
    jahr = _jahr(request)
    stand = request.GET.get("stand", "")
    stand = stand if stand in dict(SPENDER_STAND) else ""
    q = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "")
    sort = sort if sort.lstrip("-") in SPENDER_SORTIERUNG else "name"
    # Nach dem Ausstellen zurück zu genau dieser Ansicht
    zurueck = QueryDict(mutable=True)
    zurueck["jahr"] = jahr
    je = request.GET.get("je", "")
    je = je if je in JE_SEITE_WAHL else str(JE_SEITE)
    for name, wert in (("stand", stand), ("q", q), ("sort", sort),
                       ("je", je if je != str(JE_SEITE) else "")):  # fmt: skip
        if wert:
            zurueck[name] = wert
    ansicht = request.GET.get("ansicht", "")
    ansicht = ansicht if ansicht in ANSICHTEN else ANSICHTEN[0]
    if ansicht != ANSICHTEN[0]:
        zurueck["ansicht"] = ansicht
    e = SpendenEinstellungen.laden()
    ausgestellt = Zuwendungsbestaetigung.objects.filter(
        ausgestellt_am__year=jahr).select_related("adresse")  # fmt: skip
    ausgestellt = ausgestellt.prefetch_related("ausfertigungen")
    ausgestellt_seite = Paginator(ausgestellt, _je_seite(je, ausgestellt.count())).get_page(
        request.GET.get("seite") if ansicht == "ausgestellt" else 1)  # fmt: skip
    for b in ausgestellt_seite:
        b.ausfertigung = next(iter(b.ausfertigungen.all()), None)
    spender = bst.spenderuebersicht(jahr)
    gefiltert = _spender_filtern(spender, stand, q, sort)
    spender_seite = Paginator(gefiltert, _je_seite(je, len(gefiltert))).get_page(
        request.GET.get("seite") if ansicht == "spender" else 1)  # fmt: skip
    seite = ausgestellt_seite if ansicht == "ausgestellt" else spender_seite

    def blaettern(nummer):
        werte = zurueck.copy()
        werte["seite"] = nummer
        return f"?{werte.urlencode()}"

    hier = zurueck.copy()
    if seite.number > 1 and ansicht != "sach":
        hier["seite"] = seite.number
    return render(request, "spenden/bestaetigungen.html", {
        "unterschrift": bst.eigene_unterschrift(request.user),
        "neu_pdf": request.session.pop("spenden_neu", ""),
        "jahr": jahr, "jahre": _jahre(), "alle_spender": spender,
        "spender": spender_seite, "ansicht": ansicht,
        "seite_zurueck": blaettern(seite.previous_page_number()) if seite.has_previous() else "",
        "seite_weiter": blaettern(seite.next_page_number()) if seite.has_next() else "",
        "seite_erste": blaettern(1) if seite.has_previous() else "",
        "seite_letzte": blaettern(seite.paginator.num_pages) if seite.has_next() else "",
        "je": je, "je_wahl": JE_SEITE_WAHL,
        "stand": stand, "staende": SPENDER_STAND, "q": q, "sort": sort,
        "zurueck": hier.urlencode(),
        "offen_anzahl": sum(1 for z in spender
                            if z["offen"] and z["adresse"].anschrift_vollstaendig),
        "ohne_anschrift": sum(1 for z in spender
                              if z["offen"] and not z["adresse"].anschrift_vollstaendig),
        # am Knopf „Anschrift per E-Mail erfragen“: nur wer per E-Mail erreichbar ist
        "anschrift_fragbar": len(anschrift.erreichbare(anschrift.betroffene(jahr))),
        "ausgestellt": ausgestellt_seite, "fehlt": e.fehlende_angaben(),
        "sachspenden": Spende.objects.filter(art=Spende.Art.SACH, datum__year=jahr)
        .exclude(bestaetigung__isnull=False, bestaetigung__storniert_am__isnull=True)
        .select_related("adresse"),
    })  # fmt: skip


def _pdf_link(liste) -> str:
    return reverse("spenden:pdf") + "?nummern=" + ",".join(str(b.nummer) for b in liste)


def _zum_ausstellen(request, jahr) -> list:
    """Für wen wird ausgestellt? Ein einzelner Spender (Knopf in der Zeile), die angehakten –
    in der Reihenfolge, in der sie auf der Seite stehen – oder alle mit offenen Geldspenden."""
    einzeln = request.POST.get("einzeln", "")
    if einzeln.isdigit():
        return [get_object_or_404(Adresse, pk=einzeln)]
    gewaehlt = [int(pk) for pk in request.POST.getlist("adresse") if pk.isdigit()]
    if "alle" in request.POST or not ("auswahl" in request.POST or gewaehlt):
        return [a for a, _, _ in bst.jahresliste(jahr)]
    if not gewaehlt:
        raise bst.BestaetigungsFehler("Bitte zuerst mindestens einen Spender anhaken.")
    adressen = Adresse.objects.in_bulk(gewaehlt)
    return [adressen[pk] for pk in dict.fromkeys(gewaehlt) if pk in adressen]


@require_POST
@rollen.recht_erforderlich("spenden.bestaetigen")
def ausstellen(request):
    jahr = _jahr(request)
    von, ich = request.user.get_username(), request.user
    try:
        if request.POST.get("spende", "").isdigit():
            spende = get_object_or_404(Spende, pk=request.POST["spende"])
            liste = [bst.sach_ausstellen(spende, von, ich)]
        else:
            liste = [bst.geld_ausstellen(a, jahr, von, ich) for a in _zum_ausstellen(request, jahr)]
    except bst.BestaetigungsFehler as fehler:
        messages.error(request, str(fehler))
        return redirect(_zur_spenderliste(request, jahr))
    request.session["spenden_neu"] = _pdf_link(liste)
    endung = "en" if len(liste) != 1 else ""
    messages.success(request, f"{len(liste)} Zuwendungsbestätigung{endung} ausgestellt.")
    return redirect(_zur_spenderliste(request, jahr))


def _zur_spenderliste(request, jahr) -> str:
    """Zurück zur Seite der Zuwendungsbestätigungen – mit Jahr, Filter, Suche und Sortierung."""
    werte = QueryDict(mutable=True)
    werte["jahr"] = jahr
    for name in (*SPENDER_FILTER, "ansicht", "seite"):
        if request.GET.get(name):
            werte[name] = request.GET[name]
    return f"{reverse('spenden:bestaetigungen')}?{werte.urlencode()}"


def _zu_ausgestellt(jahr):
    """Zurück zur Ansicht „Ausgestellt“ der Zuwendungsbestätigungen."""
    return redirect(f"{reverse('spenden:bestaetigungen')}?jahr={jahr}&ansicht=ausgestellt")


@rollen.recht_erforderlich("spenden.bestaetigen")
def pdf(request):
    nummern = [int(n) for n in request.GET.get("nummern", "").split(",") if n.isdigit()]
    liste = list(Zuwendungsbestaetigung.objects.filter(nummer__in=nummern).order_by("nummer"))
    # angehakte Bestätigungen: in der Reihenfolge, in der sie auf der Seite stehen
    gewaehlt = [int(n) for n in request.GET.getlist("nr") if n.isdigit()]
    if gewaehlt:
        nach_nummer = Zuwendungsbestaetigung.objects.in_bulk(gewaehlt, field_name="nummer")
        liste = [nach_nummer[n] for n in dict.fromkeys(gewaehlt) if n in nach_nummer]
    if not liste:
        if "nummern" in request.GET:
            raise Http404
        messages.error(request, "Bitte zuerst mindestens eine Bestätigung anhaken.")
        return _zu_ausgestellt(_jahr(request))
    name = f"zuwendungsbestaetigung-{liste[0].nummer}" + (
        f"-bis-{liste[-1].nummer}" if len(liste) > 1 else "")  # fmt: skip
    return pdf_antwort(bst.pdf(liste), f"{name}.pdf")


@require_POST
@rollen.recht_erforderlich("spenden.bestaetigen")
def stornieren(request, nummer):
    b = get_object_or_404(Zuwendungsbestaetigung, nummer=nummer)
    bst.stornieren(b, request.user.get_username())
    messages.success(request, f"Zuwendungsbestätigung Nr. {nummer} storniert. Die Spenden lassen "
                              "sich neu bestätigen.")  # fmt: skip
    return _zu_ausgestellt(b.ausgestellt_am.year)


@require_POST
@rollen.recht_erforderlich("spenden.bestaetigen")
def bestaetigung_loeschen(request, nummer):
    """Eine fehlerhaft ausgestellte Bestätigung in den Papierkorb; ihre Spenden sind danach wieder
    offen. Zurück auf die Seite der Spende, von der aus gelöscht wurde, sonst zur Liste."""
    b = get_object_or_404(Zuwendungsbestaetigung, nummer=nummer)
    jahr = b.ausgestellt_am.year
    bst.loeschen(b, request.user)
    messages.success(
        request,
        f"Zuwendungsbestätigung Nr. {nummer} in den Papierkorb gelegt. "
        "Die Spenden sind wieder offen und lassen sich neu bestätigen.",
    )
    spende = request.POST.get("spende", "")
    if spende.isdigit() and Spende.objects.filter(pk=spende).exists():
        return redirect("spenden:bearbeiten", pk=int(spende))
    return _zu_ausgestellt(jahr)


@require_POST
@rollen.recht_erforderlich("spenden.bestaetigen")
def neu_unterschreiben(request, nummer):
    """Dieselbe Bestätigung mit der eigenen Unterschrift neu ausfertigen."""
    b = get_object_or_404(Zuwendungsbestaetigung, nummer=nummer)
    try:
        bst.neu_unterschreiben(b, request.user)
    except bst.BestaetigungsFehler as fehler:
        messages.error(request, str(fehler))
    else:
        messages.success(
            request,
            f"Zuwendungsbestätigung Nr. {nummer} trägt jetzt Ihre Unterschrift. Die frühere "
            "Ausfertigung bleibt gespeichert.",
        )
        request.session["spenden_neu"] = _pdf_link([b])
    return _zu_ausgestellt(b.ausgestellt_am.year)


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def unterschrift(request):
    """Die eigene Unterschrift: Jedes Konto sieht, ändert und löscht nur seine."""
    eigene = Unterschrift.objects.filter(benutzer=request.user).first()
    if request.method == "POST" and "loeschen" in request.POST:
        _unterschrift_loeschen(request)
        return redirect(reverse("konten:mein_konto") + "#meine-unterschrift")
    start = {"name_funktion": eigene.name_funktion} if eigene else None
    form = UnterschriftForm(request.POST or None, request.FILES or None, initial=start,
                            vorhanden=bool(eigene and eigene.bild))  # fmt: skip
    if request.method == "POST" and form.is_valid():
        try:
            _unterschrift_speichern(request, form.cleaned_data)
        except unterschriften.BildFehler as fehler:
            form.add_error("bild", str(fehler))
        else:
            return redirect(reverse("konten:mein_konto") + "#meine-unterschrift")
    return render(request, "spenden/unterschrift.html", {"form": form, "eigene": eigene})


@nicht_in_demo
def _unterschrift_speichern(request, d):
    unterschriften.speichern(request.user, d["name_funktion"], d.get("bild"))
    messages.success(request, "Ihre Unterschrift ist gespeichert.")


@nicht_in_demo
def _unterschrift_loeschen(request):
    unterschriften.loeschen(request.user)
    messages.success(request, "Ihre Unterschrift ist gelöscht.")


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def unterschrift_bild(request):
    """Vorschau der eigenen Unterschrift – immer die des angemeldeten Kontos, ohne Kennung in
    der Adresse, damit sich keine fremde abrufen lässt."""
    inhalt = unterschriften.bild(request.user)
    if not inhalt:
        raise Http404
    return HttpResponse(inhalt, content_type="image/png")


@never_cache
@rollen.recht_erforderlich("einstellungen.spenden")
def einstellungen(request):
    form = SpendenEinstellungenForm(request.POST or None, instance=SpendenEinstellungen.laden())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Einstellungen gespeichert.")
        return redirect("spenden:einstellungen")
    return render(request, "spenden/einstellungen.html", {
        "form": form, "stempel": bool(SpendenEinstellungen.laden().stempel)})  # fmt: skip


@require_POST
@rollen.recht_erforderlich("einstellungen.spenden")
@nicht_in_demo
def stempel(request):
    """Stempel der Tafel hochladen oder entfernen (ADR 0137)."""
    if "loeschen" in request.POST:
        unterschriften.stempel_loeschen()
        messages.success(request, "Der Stempel ist entfernt.")
    elif not request.FILES.get("stempel"):
        messages.error(request, "Bitte ein Bild des Stempels wählen.")
    else:
        try:
            unterschriften.stempel_speichern(request.FILES["stempel"])
        except unterschriften.BildFehler as fehler:
            messages.error(request, str(fehler))
        else:
            messages.success(request, "Der Stempel ist gespeichert.")
    return redirect(reverse("spenden:einstellungen") + "#stempel")


@never_cache
@rollen.recht_erforderlich("einstellungen.spenden")
def stempel_bild(request):
    inhalt = unterschriften.stempel()
    if not inhalt:
        raise Http404
    return HttpResponse(inhalt, content_type="image/png")


# --- Dankesbriefe (ADR 0056) ---------------------------------------------------------------------


def _versand_vermerken(request, form, anzahl, art, danke):
    from apps.serienbriefe.models import Versand

    d = form.cleaned_data
    Versand.objects.create(
        von=request.user.get_username(), art=art, vorlage=d["vorlage"].name,
        betreff=d["vorlage"].betreff, anzahl=anzahl,
        auswahl=f"Dankesbriefe {d['jahr']} · {dict(danken.ARTEN)[d['art']]}"[:300],
        empfaenger=[f"a:{x.adresse.pk}" for x in danke],
    )  # fmt: skip


def _allgemein(jahr):
    from apps.serienbriefe.views import _allgemein as allgemein

    return allgemein(jahr)


@im_fenster
@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def dank(request):
    from apps.serienbriefe import merken

    daten = request.POST or None
    initial = {"jahr": _jahr(request)}
    if merken.gemerkt(request.user, "dank").isdigit():  # die Vorlage vom letzten Mal
        initial["vorlage"] = merken.gemerkt(request.user, "dank")
    form = DankForm(daten, jahre=_jahre(), initial=initial)
    form.fields["vorlage"].widget.attrs.update(
        {"data-vorlage-merken": reverse("serienbriefe:vorlage_merken"), "data-ort": "dank"}
    )
    kontext = {"form": form, "mail_bereit": mail.eingerichtet(),
               "belege_hochladen": "mit_belegen" in form.fields}  # fmt: skip
    if not (request.method == "POST" and form.is_valid()):
        return render(request, "spenden/dank.html", kontext)
    d = form.cleaned_data
    merken.merken(request.user, "dank", d["vorlage"])
    danke = danken.auswahl(d["jahr"], d["art"], d["nur_offen"], d.get("name", ""))
    per_mail = [x for x in danke if d["mail"] and x.per_mail]
    per_brief = [x for x in danke if x not in per_mail]
    # der zuletzt gesendete Wert gilt: Die Vorschauseite hat ein verstecktes Feld vor den Knöpfen
    schritt = (request.POST.getlist("schritt") or ["vorschau"])[-1]
    von = request.user.get_username()
    pruefen = schritt in ("pruefen_mail", "pruefen_pdf")
    if schritt == "vorschau" and "mit_auswahl" in request.POST:  # zurück aus der Brief-Vorschau
        kontext["angehakt"] = {int(pk) for pk in request.POST.getlist("adresse") if pk.isdigit()}
    if (schritt in ("pdf", "senden") or pruefen) and "mit_auswahl" in request.POST:
        # Von der Seite: nur die angehakten Spender, in der Reihenfolge der Tabelle (so wird
        # auch gedruckt). Ohne das Feld (direkter Aufruf) gelten alle.
        gewaehlt = [int(pk) for pk in request.POST.getlist("adresse") if pk.isdigit()]
        nach_adresse = {x.adresse.pk: x for x in danke}
        auswahl = [nach_adresse[pk] for pk in dict.fromkeys(gewaehlt) if pk in nach_adresse]
        mail_ids = {id(x) for x in per_mail}
        zeigen = kontext | {"danke": danke, "per_mail": per_mail, "per_brief": per_brief, "d": d}
        per_mail = [x for x in auswahl if id(x) in mail_ids]
        per_brief = [x for x in auswahl if id(x) not in mail_ids]
        als_brief = schritt in ("pdf", "pruefen_pdf")
        zeigen["angehakt"] = {x.adresse.pk for x in auswahl}
        if not (per_brief if als_brief else per_mail):
            weg = "per Brief" if als_brief else "per E-Mail"
            messages.error(
                request,
                f"Unter den angehakten Spendern ist keiner für den Versand {weg}."
                if auswahl else "Bitte zuerst mindestens einen Spender anhaken.",
            )  # fmt: skip
            return render(request, "spenden/dank.html", zeigen)
        if pruefen:
            return _dank_pruefen(request, d, per_brief if als_brief else per_mail, not als_brief)
    if schritt in ("pdf", "senden") and d["mit_bestaetigungen"]:
        fehler = danken.fehlende_ausstellen(per_brief if schritt == "pdf" else per_mail,
                                            d["jahr"], von, request.user)  # fmt: skip
        if fehler:
            for f in fehler[:5]:
                messages.error(request, f)
            return render(request, "spenden/dank.html", kontext | {"danke": danke})
    if schritt == "pdf" and per_brief:
        inhalt, warnungen = danken.briefe(per_brief, d["vorlage"], d["jahr"],
                                          d["mit_bestaetigungen"], d.get("mit_belegen", False),
                                          _allgemein(d["jahr"]),
                                          beidseitig=d.get("beidseitig", False))  # fmt: skip
        danken.vermerken(per_brief, d.get("mit_belegen", False))
        from apps.serienbriefe.models import Versand

        _versand_vermerken(request, form, len(per_brief), Versand.Art.BRIEF, per_brief)
        for w in warnungen[:10]:
            messages.warning(request, w)
        return pdf_antwort(inhalt, f"dankesbriefe-{d['jahr']}-{timezone.localdate():%Y-%m-%d}.pdf")
    if schritt == "senden" and per_mail:
        return _dank_senden(request, form, per_mail)
    kontext |= {"danke": danke, "per_mail": per_mail, "per_brief": per_brief, "d": d}
    return render(request, "spenden/dank.html", kontext)


def _dank_pruefen(request, d, empfaenger, per_mail):
    """Die Zwischenseite vor dem Senden bzw. Erstellen: der fertige Brief eines Spenders zum
    Durchblättern und erst hier der Knopf, der wirklich sendet. Nichts wird dabei verändert."""
    zeige = request.POST.get("zeige", "")
    zeige = min(max(int(zeige), 0), len(empfaenger) - 1) if zeige.isdigit() else 0
    x = empfaenger[zeige]
    inhalt = danken.vorschau(x, d["vorlage"], d["jahr"], _allgemein(d["jahr"]), per_mail,
                             d["mit_bestaetigungen"], d.get("mit_belegen", False))  # fmt: skip
    ohne = {"csrfmiddlewaretoken", "schritt", "zeige", "adresse"}
    return render(request, "spenden/dank_pruefen.html", {
        "inhalt": inhalt, "x": x, "empfaenger": empfaenger, "per_mail": per_mail,
        "zeige": zeige, "nummer": zeige + 1, "davor": zeige - 1 if zeige else None,
        "danach": zeige + 1 if zeige + 1 < len(empfaenger) else None,
        "felder": [(n, w) for n, werte in request.POST.lists() if n not in ohne for w in werte],
        "adressen": request.POST.getlist("adresse"),
    })  # fmt: skip


@nicht_in_demo
def _dank_senden(request, form, per_mail):
    from apps.serienbriefe import gestaltung
    from apps.serienbriefe.models import Versand

    d = form.cleaned_data
    allgemein, gesendet, fehler = _allgemein(d["jahr"]), [], []
    for x in per_mail:
        e = danken.werte(x, d["jahr"])
        anhaenge = [
            (n, inhalt, "application/pdf")
            for n, inhalt in danken.anlagen(x, d["mit_bestaetigungen"], d.get("mit_belegen", False))
        ]
        try:
            betreff, text, html, bilder = gestaltung.mail(d["vorlage"], e, allgemein)
            mail.senden(betreff, text, [x.adresse.email], html=html, anhaenge=anhaenge,
                        art="spenden", bilder=bilder)  # fmt: skip
        except mail.MailFehler as grund:
            fehler.append(f"{x.adresse.name}: {grund}")
            if len(fehler) >= 3 and not gesendet:
                break
        else:
            gesendet.append(x)
    if gesendet:
        danken.vermerken(gesendet, d.get("mit_belegen", False))
        _versand_vermerken(request, form, len(gesendet), Versand.Art.EMAIL, gesendet)
        n = len(gesendet)
        messages.success(request, f"{n} Dankesbrief{'e' if n != 1 else ''} per E-Mail gesendet. "
                                  "Die übrigen jetzt als PDF erstellen.")  # fmt: skip
    for f in fehler[:10]:
        messages.error(request, f"Nicht gesendet: {f}")
    return render(request, "spenden/dank.html", {"form": form, "mail_bereit": True})


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def belege(request):
    """Belege aus anderen Programmen hochladen und Spendern zuordnen."""
    jahr = _jahr(request)
    von = request.user.get_username()
    if request.method == "POST":
        aktion = request.POST.get("aktion")
        if aktion == "hochladen":
            dateien = request.FILES.getlist("dateien")
            zugeordnet, offen = 0, 0
            for datei in dateien[:200]:
                try:
                    b = danken.hochladen(datei, jahr, von)
                except privatdateien.DateiFehler as fehler:
                    messages.error(request, f"{datei.name}: {fehler}")
                    continue
                zugeordnet, offen = (
                    (zugeordnet + 1, offen) if b.adresse_id else (zugeordnet, offen + 1)
                )
            if zugeordnet or offen:
                messages.success(request, f"{zugeordnet} Beleg(e) über die Belegnummer zugeordnet, "
                                          f"{offen} bitte von Hand zuordnen.")  # fmt: skip
        elif aktion == "zuordnen":
            b = get_object_or_404(SpendenBeleg, pk=request.POST.get("beleg"))
            adresse = Adresse.objects.filter(pk=request.POST.get("adresse") or 0).first()
            if adresse:
                b.adresse, b.spende = adresse, None
                b.save(update_fields=["adresse", "spende"])
                messages.success(request, f"„{b.dateiname}“ {adresse.name} zugeordnet.")
        elif aktion == "loeschen":
            b = get_object_or_404(SpendenBeleg, pk=request.POST.get("beleg"))
            papierkorb.loeschen(request.user, "Spendenbeleg", b.dateiname, b,
                                recht="spenden.bestaetigen")  # fmt: skip
            messages.success(request, f"„{b.dateiname}“ in den Papierkorb gelegt.")
        elif aktion == "angehakte_loeschen":
            ids = [pk for pk in request.POST.getlist("id") if pk.isdigit()]
            gewaehlt = list(SpendenBeleg.objects.filter(pk__in=ids))
            for b in gewaehlt:
                papierkorb.loeschen(request.user, "Spendenbeleg", b.dateiname, b,
                                    recht="spenden.bestaetigen")  # fmt: skip
            if gewaehlt:
                messages.success(request, f"{len(gewaehlt)} Beleg(e) in den Papierkorb gelegt.")
        return redirect(f"{reverse('spenden:belege')}?jahr={jahr}")
    spender = Adresse.objects.filter(spenden__datum__year=jahr).distinct().order_by(
        "organisation", "nachname")  # fmt: skip
    return render(request, "spenden/belege.html", {
        "jahr": jahr, "jahre": _jahre(), "spender": spender,
        "hochladen": SpendenEinstellungen.laden().belege_hochladen,
        "offen": SpendenBeleg.objects.filter(adresse__isnull=True),
        "zugeordnet": SpendenBeleg.objects.filter(adresse__isnull=False, jahr=jahr)
        .select_related("adresse", "spende"),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen", "spenden.sehen")
def beleg(request, pk):
    b = get_object_or_404(SpendenBeleg, pk=pk)
    inhalt = privatdateien.lesen(SpendenBeleg.ORDNER, b.datei)
    if inhalt is None:
        raise Http404("Datei nicht mehr lesbar.")
    return pdf_antwort(inhalt, danken._dateiname(b.dateiname))
