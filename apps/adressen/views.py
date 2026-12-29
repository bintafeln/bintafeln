"""Adressbuch (ADR 0044): Liste, Anlegen, Bearbeiten, Löschen, Auskunft, Import und Export."""

import base64

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import (
    Case,
    CharField,
    IntegerField,
    ProtectedError,
    Q,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Cast, Coalesce, Lower, LPad, NullIf
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.adressen import importieren
from apps.adressen.auskunft import adresse_pdf
from apps.adressen.forms import (
    AdresseForm,
    BankverbindungForm,
    ImportForm,
    SammelAdresseForm,
)
from apps.adressen.models import (
    OHNE_KATEGORIE,
    Adresse,
    AdressKategorie,
    Bankverbindung,
    nach_kategorie,
)
from apps.core import (
    geheimnis,
    herkunft,
    karten,
    listen,
    listenauswahl,
    listenexport,
    module,
    papierkorb,
)
from apps.core.pdf import pdf_antwort
from apps.konten import rollen

SITZUNG_IMPORT = "adressen_import"
HELFER = "Helfer"  # Kategorie aus Migration 0003, umbenannt in 0017

# Filter „Im Verein“: (Schlüssel, Bezeichnung, nötiges Recht)
VEREIN = [
    ("mitglied", "Mitglieder (aktuell)", "mitglieder.sehen"),
    ("aktiv", "aktive Mitglieder (helfen mit)", "mitglieder.sehen"),
    ("passiv", "passive Mitglieder", "mitglieder.sehen"),
    ("helfer", "ehrenamtliche Helfer (auch aktive Mitglieder)", None),
    ("spender", "Spender", None),
]


def _verein_wahl(benutzer) -> list[tuple[str, str]]:
    return [(k, t) for k, t, recht in VEREIN if recht is None or rollen.hat_recht(benutzer, recht)]


def _im_verein(adressen, wahl: str):
    heute = timezone.localdate()
    mitglied = Q(mitglied__isnull=False) & (Q(mitglied__austritt__isnull=True)
                                            | Q(mitglied__austritt__gt=heute))  # fmt: skip
    if wahl == "mitglied":
        return adressen.filter(mitglied)
    if wahl == "aktiv":
        return adressen.filter(mitglied, mitglied__art="Aktives Mitglied")
    if wahl == "passiv":
        return adressen.filter(mitglied, mitglied__art="Nicht aktives Mitglied")
    if wahl == "helfer":
        # Mitarbeitende (Person mit Konto), die Kategorie „Helfer“ oder aktive
        # Mitglieder gelten als Helfer (ADR 0097: Einteilbarkeit regelt die Rolle des Kontos).
        return adressen.filter(Q(konto__isnull=False) | Q(kategorien__name=HELFER)
                               | (mitglied & Q(mitglied__art="Aktives Mitglied")))  # fmt: skip
    if wahl == "spender":
        return adressen.filter(Q(kategorien__name="Spender") | Q(spenden__isnull=False))
    return adressen


# Schlüssel, die die Reihenfolge der Liste bestimmen (Filter + Sortierung) – ohne Blättern/Auswahl.
# Sie werden an die Adresse weitergereicht, damit man dort vor/zurück blättern kann (ADR 0097).
BLAETTER_SCHLUESSEL = ("q", "kategorie", "art", "verein", "doppelte", "sort")


def _gefiltert(user, params):
    """Adressbuch nach den Filtern aus ``params`` (QueryDict); ``user`` steuert die „Im Verein“.
    Ohne die je Person gemerkte Zeilenzahl – die setzt die Listen-Ansicht selbst."""
    adressen = Adresse.objects.select_related("mitglied").prefetch_related("kategorien")
    q = (params.get("q") or "").strip()
    if q.isdigit():  # eine Zahl: Adress- oder Mitgliedsnummer (ADR 0133) oder PLZ
        adressen = adressen.filter(Q(nummer=int(q)) | Q(mitglied__nummer=q) | Q(plz__startswith=q))
    elif q:
        adressen = adressen.filter(
            Q(organisation__icontains=q) | Q(vorname__icontains=q) | Q(nachname__icontains=q)
            | Q(vorname2__icontains=q) | Q(nachname2__icontains=q)
            | Q(ansprechperson__icontains=q) | Q(strasse__icontains=q) | Q(ort__icontains=q)
            | Q(plz__startswith=q) | Q(email__icontains=q)
        )  # fmt: skip
    adressen, kategorie = nach_kategorie(adressen, params.getlist("kategorie"), "pk")
    art = params.get("art", "")
    if art in Adresse.Art.values:
        adressen = adressen.filter(art=art)
    verein = params.get("verein", "")
    if verein not in dict(_verein_wahl(user)):
        verein = ""
    adressen = _im_verein(adressen, verein)
    filter_ = {"q": q, "kategorie": kategorie, "art": art, "verein": verein, "doppelte": False}
    if params.get("doppelte") == "1":  # nur Namen, die im Adressbuch mehrfach vorkommen
        from apps.adressen import doppelte

        filter_["doppelte"], filter_["gruppen"] = True, doppelte.gruppen()
        adressen = adressen.filter(pk__in=doppelte.zuordnung(filter_["gruppen"]))
    return adressen.distinct(), filter_


def _gleiche_zuerst(adressen, gruppen):
    """Doppelte stehen beieinander: zuerst nach ihrem gemeinsamen Namen, darin wie gewählt."""
    from apps.adressen import doppelte

    stelle = {s: i for i, s in enumerate(sorted(gruppen))}
    faelle = [When(pk=pk, then=Value(stelle[s])) for pk, s in doppelte.zuordnung(gruppen).items()]
    if not faelle:
        return adressen
    gruppe = Case(*faelle, default=Value(len(stelle)), output_field=IntegerField())
    return adressen.order_by(gruppe, *adressen.query.order_by)


def _blaetter_abfrage(params) -> str:
    """Nur die Filter-/Sortier-Schlüssel als Abfrage-String – Grundlage fürs Blättern und für den
    Rücksprung in die gefilterte Liste."""
    teile = QueryDict(mutable=True)
    for schluessel in BLAETTER_SCHLUESSEL:
        werte = [w for w in params.getlist(schluessel) if w]  # „kategorie“ kann mehrere haben
        if werte:
            teile.setlist(schluessel, werte)
    return teile.urlencode()


def _reihenfolge(user, params) -> list[int]:
    """Die Adress-pks in genau der Reihenfolge der Liste (Filter + Sortierung), ohne Blättern."""
    adressen, filter_ = _gefiltert(user, params)
    adressen, _ = listen.sortieren(_mit_nr(adressen), params.get("sort", ""), SORTIERUNG, "name")
    if filter_["doppelte"]:
        adressen = _gleiche_zuerst(adressen, filter_["gruppen"])
    return list(adressen.values_list("pk", flat=True))


def _mit_nr(adressen):
    """Sortierbare Nummer: Mitgliedsnummer, sonst Adressnummer – links mit Nullen aufgefüllt, damit
    „10“ hinter „9“ kommt (ADR 0133)."""
    return adressen.annotate(
        nr=Coalesce(
            LPad("mitglied__nummer", 12, Value("0")),
            LPad(Cast("nummer", CharField()), 12, Value("0")),
        )
    )


# Anzeigen: Adressen je Seite zur Wahl (Vorgabe 25), „alle“ ohne Blättern – wie in anderen Listen.
ANZAHL_WAHL = ("25", "50", "100", "alle")
JE_SEITE = 25
# Sortierbare Spalten des Adressbuchs (Schlüssel wie in ?sort=…, mit „-“ absteigend):
SORTIERUNG = {
    "nummer": ("nr",),
    "name": ("organisation", "nachname", "vorname"),
    "vorname": ("vorname", "nachname"),
    "anrede": ("anrede",),
    # ohne Groß-/Kleinschreibung; Adressen ohne Straße stehen am Ende statt ganz vorn
    "strasse": (NullIf(Lower("strasse"), Value("")), "ort"),
    "ort": ("ort", "plz"),
    "telefon": ("telefon", "mobil"),
    "email": ("email",),
    "email_weitere": ("email_weitere",),
    "geburtsdatum": ("geburtsdatum",),
}
# Spalten in der Reihenfolge der Vorlage; getrennte Spalten wie in der Mitarbeitendenliste,
# standardmäßig alle sichtbar. Der Nachname öffnet die Adresse und steht immer.
SPALTEN = [("nummer", "Nr."), ("name", "Nachname"), ("vorname", "Vorname"),
           ("anrede", "Anrede"), ("strasse", "Straße"),
           ("plz", "PLZ"), ("ort", "Ort"), ("telefon", "Telefon"), ("mobil", "Handy"),
           ("email", "E-Mail"), ("email_weitere", "Weitere E-Mails"),
           ("geburtsdatum", "Geburtstag"),
           ("kategorien", "Kategorien"), ("helfer", "Mitarbeit")]  # fmt: skip
SPALTEN_FEST = {"name"}  # öffnet die Adresse: nicht ausblendbar, aber verschiebbar
listen.standard_aus("adressen", ["email_weitere"])  # erst zeigen, wenn jemand sie einschaltet


@rollen.recht_erforderlich("adressen.sehen")
def liste(request):
    # Filter, Suche und Sortierung am Konto merken: Wer einen Eintrag öffnet und zurückkommt,
    # findet die Liste wie verlassen – bis „Zurücksetzen“.
    gemerkt = listen.filter_merken(request, "adressen", BLAETTER_SCHLUESSEL)
    if gemerkt:
        return gemerkt
    adressen, filter_ = _gefiltert(request.user, request.GET)
    filter_["anzahl"] = listen.zeilenzahl(request, "anzahl")  # je Person gemerkt, Vorgabe 25
    adressen, sort = listen.sortieren(
        _mit_nr(adressen), request.GET.get("sort", ""), SORTIERUNG, "name"
    )
    if filter_["doppelte"]:
        adressen = _gleiche_zuerst(adressen, filter_["gruppen"])
    if request.GET.get("aktion"):
        adressen = listenauswahl.filtern(request, adressen)
        basis = f"adressen-{timezone.localdate():%Y-%m-%d}"
        # Die CSV hat die Spaltennamen des Imports; die meisten heißen wie die Listenspalten
        zuordnung = {k: k for k, _ in SPALTEN}
        zuordnung["name"] = ("organisation", "nachname")
        return listenexport.ausliefern(
            request, "Adressbuch", basis, importieren.exportieren(adressen),
            weiter=reverse("adressen:liste"),
            ohne_spalten=listen.pdf_ohne(request.user, "adressen", zuordnung, SPALTEN_FEST),
            reihenfolge=listen.pdf_folge(request.user, "adressen", zuordnung, SPALTEN),
        )  # fmt: skip
    je_seite = listen.je_seite(filter_["anzahl"], adressen.count(), JE_SEITE)
    seite = Paginator(
        adressen.select_related("konto").prefetch_related("konto__groups"), je_seite
    ).get_page(request.GET.get("seite"))
    abfrage = request.GET.copy()
    abfrage.pop("seite", None)
    if filter_["doppelte"]:  # je Zeile die anderen Einträge mit demselben Namen
        from apps.adressen import doppelte

        zu = doppelte.zuordnung(filter_["gruppen"])
        for a in seite:
            a.gleiche = [g for g in filter_["gruppen"].get(zu.get(a.pk), []) if g["pk"] != a.pk]
    # Spalte „Abholung“: Tage und Tour der Stationen (Modul Touren)
    mit_touren = module.aktiv("touren")
    if mit_touren:
        from apps.touren import ablauf as touren
        from apps.touren.models import Station

        stationen = Station.objects.filter(adresse__in=[a.pk for a in seite]).prefetch_related(
            "halte__tour__fahrdienst_tour"
        )
        plan = {s.adresse_id: touren.anfahrplan_text(s) for s in stationen}
        for a in seite:
            a.abholung = plan.get(a.pk, "")
    return render(request, "adressen/liste.html", {
        "mit_touren": mit_touren,
        "seite": seite, "filter": filter_, "anzahl": seite.paginator.count, "sort": sort,
        "anzahl_wahl": ANZAHL_WAHL,
        "kategorien": [(OHNE_KATEGORIE, "– ohne Kategorie –"),
                       *AdressKategorie.objects.values_list("pk", "name")],
        "kategorie": filter_["kategorie"], "arten": Adresse.Art.choices,
        "sichtbar": listen.sichtbare_spalten(request.user, "adressen",
                                             [k for k, _ in SPALTEN], SPALTEN_FEST),
        "spalten_wahl": listen.spalten_wahl(request.user, "adressen", SPALTEN, SPALTEN_FEST),
        "spalten_folge": True, "folge": listen.eigene_folge(request.user, "adressen", SPALTEN),
        "abfrage": abfrage.urlencode(),
        "blaetter_abfrage": _blaetter_abfrage(request.GET),
        "verein_wahl": _verein_wahl(request.user),
    })  # fmt: skip


# Grundfelder folgen der Spaltenwahl der Liste; Kategorien, Einwilligungen und Notiz stehen immer.
# Name, Organisation, Ansprechperson und Mitgliedsnummer sind bewusst nicht dabei (ADR 0097).
SAMMEL_GRUND = [("anrede", "Anrede"), ("strasse", "Straße"), ("plz", "PLZ"), ("ort", "Ort"),
                ("telefon", "Telefon"), ("mobil", "Handy"), ("email", "E-Mail")]  # fmt: skip
SAMMEL_EXTRA = [("kategorien", "Kategorien"), ("einwilligung_post", "Einwilligung Post"),
                ("einwilligung_email", "Einwilligung E-Mail"),
                ("veroeffentlichen", "Veröffentlichen"), ("notiz", "Notiz")]  # fmt: skip


@rollen.recht_erforderlich("adressen.bearbeiten")
def sammel_bearbeiten(request):
    """Die aktuelle (gefilterte) Seite der Adressliste auf einmal bearbeiten: je Zeile die
    änderbaren Felder, in einem Rutsch gespeichert. Welche Grundfelder dabei sind, richtet sich
    nach den in der Liste eingeblendeten Spalten; Namen und Nummern bleiben gesperrt."""
    from django.forms import modelformset_factory

    sichtbar = listen.sichtbare_spalten(
        request.user, "adressen", [k for k, _ in SPALTEN], SPALTEN_FEST
    )
    spalten = {k for k, _ in SAMMEL_GRUND if k in sichtbar}
    felder = [(k, t) for k, t in SAMMEL_GRUND if k in spalten] + SAMMEL_EXTRA

    adressen, filter_ = _gefiltert(request.user, request.GET)
    filter_["anzahl"] = listen.zeilenzahl(request, "anzahl")
    adressen, _ = listen.sortieren(
        _mit_nr(adressen), request.GET.get("sort", ""), SORTIERUNG, "name"
    )
    je_seite = listen.je_seite(filter_["anzahl"], adressen.count(), JE_SEITE)
    seite = Paginator(adressen, je_seite).get_page(request.GET.get("seite"))
    basis = adressen.filter(pk__in=[a.pk for a in seite])  # genau diese Seite, in ihrer Reihenfolge
    FormSet = modelformset_factory(Adresse, form=SammelAdresseForm, extra=0, edit_only=True)
    abfrage = request.GET.urlencode()
    ziel = reverse("adressen:liste") + (f"?{abfrage}" if abfrage else "")

    if request.method == "POST":
        formset = FormSet(request.POST, queryset=basis, form_kwargs={"spalten": spalten})
        if formset.is_valid():
            geaendert = 0
            with transaction.atomic():
                for form in formset.forms:
                    if not form.has_changed():
                        continue
                    obj = form.save(commit=False)
                    obj.geaendert_am = timezone.now()
                    obj.geaendert_von = request.user.get_username()
                    obj.save()
                    form.save_m2m()  # Kategorien
                    geaendert += 1
            if geaendert:
                messages.success(request, f"{geaendert} Adresse"
                                 f"{'n' if geaendert != 1 else ''} geändert.")  # fmt: skip
            else:
                messages.info(request, "Es wurde nichts geändert.")
            return redirect(ziel)
        messages.error(request, "Bitte die rot markierten Felder prüfen.")
    else:
        formset = FormSet(queryset=basis, form_kwargs={"spalten": spalten})

    return render(request, "adressen/sammel_bearbeiten.html", {
        "formset": formset, "felder": felder, "ziel": ziel,
        "anzahl": len(seite), "gesamt": seite.paginator.count,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("adressen.sehen")
def spalten(request):
    """Speichert, welche Spalten diese Person im Adressbuch sieht, und kehrt zur Liste zurück."""
    listen.spalten_aus_post(request, "adressen", SPALTEN, SPALTEN_FEST)
    zurueck = QueryDict(request.POST.get("zurueck", "")).urlencode()
    ziel = reverse("adressen:liste")
    return redirect(f"{ziel}?{zurueck}" if zurueck else ziel)


@rollen.recht_erforderlich("adressen.sehen")
def adresse(request, pk):
    a = get_object_or_404(Adresse.objects.prefetch_related("kategorien"), pk=pk)
    # Knopf „Karte“ neben der Anschrift: nur ein Link zu Google Maps (apps/core/karten.py)
    ziel = karten.anschrift(a.strasse, a.plz, a.ort)
    kontext = {"a": a, "karte": karten.zeigen(ziel), "karte_route": karten.route(ziel)}
    if rollen.hat_recht(request.user, "spenden.sehen"):
        from apps.spenden.models import Spende

        spenden = a.spenden.select_related("bestaetigung")
        kontext["spenden"] = spenden  # alle – die Liste darf keine verschweigen
        kontext["spenden_anzahl"] = spenden.count()
        kontext["spenden_jahre"] = (
            spenden.filter(art=Spende.Art.GELD).values_list("datum__year")
            .annotate(summe=Sum("betrag")).order_by("-datum__year")
        )  # fmt: skip
        if rollen.hat_recht(request.user, "spenden.bestaetigen"):
            from apps.spenden import versand

            kontext["bescheinigungen"] = versand.fuer_adresse(a)
            # Geldspenden, die sich anhaken und zusammen bestätigen lassen
            kontext["bestaetigbar"] = {
                pk for b in kontext["bescheinigungen"] for pk in b.get("pks", ())}  # fmt: skip
    if rollen.hat_recht(request.user, "adressen.bankdaten"):
        kontext["bank"] = getattr(a, "bank", None)
        kontext["zeige_bank"] = True
        if kontext["bank"]:
            from apps.adressen import abos

            kontext["abo_verlauf"] = abos.verlauf(kontext["bank"])
        kontext["heute"] = timezone.localdate()
    if rollen.hat_recht(request.user, "mitglieder.sehen"):
        kontext["mitglied"] = getattr(a, "mitglied", None)
        kontext["zeige_mitglied"] = True
    # Verknüpftes Konto und seine Stammdaten nur für Mitarbeitenden-Verwalter
    kontext["darf_konto"] = rollen.darf_mitarbeitende_verwalten(request.user)
    kontext["konto_rollen"] = (list(a.konto.groups.values_list("name", flat=True))
                               if a.konto_id else [])  # fmt: skip
    kontext["konto_aktiv"] = bool(a.konto_id and a.konto.is_active)
    # Festangestellte: Urlaub ansehen und eintragen, nur mit dem Recht der Personalverwaltung
    if a.konto_id and rollen.hat_recht(request.user, "personal.sehen"):
        from apps.personal.views import urlaub_kachel

        kontext["urlaub"] = urlaub_kachel(a.konto)
    # Regelmäßige Einsätze dieser Person (nur bei eingeschaltetem Modul, ADR 0097)
    if a.art == Adresse.Art.PERSON:
        if module.aktiv("dienstplan"):
            from apps.dienstplan import plan as dienstplan

            kontext["dienst_einsaetze"] = dienstplan.einsatztage(a)
        if module.aktiv("fahrdienst"):
            from apps.fahrdienst import plan as fahrdienst

            kontext["fahr_einsaetze"] = fahrdienst.einsatztage(a)
    # Lastschriften, die von dieser Adresse eingezogen wurden oder werden sollten (ADR 0199)
    if module.aktiv("bank") and rollen.hat_recht(request.user, "bank.lastschriften"):
        kontext["lastschriften"] = list(
            a.lastschriftposten.select_related("lauf").order_by("-lauf__faellig_am", "-pk")
        )
    # Märkte und Lieferanten: an welchen Tagen und auf welcher Tour sie angefahren werden
    if module.aktiv("touren"):
        from apps.touren import ablauf as touren

        station = getattr(a, "station", None)
        if station is not None:
            kontext["station"] = station
            kontext["anfahrplan"] = touren.anfahrplan(station)
    # Kam man aus der Liste (Filter/Sortierung in der Abfrage), lässt sich hier vor/zurück blättern
    # und über „← Adressbuch“ in genau diese gefilterte Liste zurückspringen (ADR 0097).
    abfrage = _blaetter_abfrage(request.GET)
    kontext["zurueck"] = abfrage
    if abfrage:
        pks = _reihenfolge(request.user, request.GET)
        if a.pk in pks:
            i = pks.index(a.pk)
            kontext["blaetter_abfrage"] = abfrage
            kontext["blaetter_pos"] = (i + 1, len(pks))
            kontext["vorige"] = pks[i - 1] if i > 0 else None
            kontext["naechste"] = pks[i + 1] if i < len(pks) - 1 else None
    return render(request, "adressen/adresse.html", kontext)


def _stammdaten_formular(request, a: Adresse):
    """Stammdaten der Mitarbeit (Eintritt, Notfallkontakt, Führerschein, Belehrungen) für die
    Adress-Maske – ohne Anschrift und Kontakt, die stehen schon in der Adresse. Gespeichert wird
    über die Stammdaten-Ansicht des Kontos."""
    if not (a.pk and a.konto_id) or a.konto.stelle_id:
        return None
    from apps.konten.forms import StammdatenForm
    from apps.konten.models import Stammdaten

    return StammdatenForm(
        instance=Stammdaten.objects.get_or_create(benutzer=a.konto)[0], angemeldet=request.user,
        nummer_erlaubt=rollen.hat_recht(request.user, "mitarbeitende.nummer"), ohne_adresse=True,
    )  # fmt: skip


def _vertraege(request, a: Adresse) -> dict:
    """Verträge der Person zum Konto dieser Adresse (nur mit ``personal.sehen``): bei Angestellten
    oder wenn schon ein Vertrag eingetragen ist – mit Weg zu „Verträge & Zeiten“."""
    if not (a.pk and a.konto_id and rollen.hat_recht(request.user, "personal.sehen")):
        return {}
    konto = a.konto
    vertraege = list(konto.vertraege.order_by("-beginn"))
    if not vertraege and konto.beschaeftigung != konto.Beschaeftigung.FEST:
        return {}
    return {"vertraege": vertraege, "personal_konto": konto, "heute": timezone.localdate()}


def _zugang(a: Adresse, konto_waehlbar: bool) -> dict:
    """Stand und Aktionen zum Zugang des verknüpften Kontos (Passwort, Zwei-Faktor, Online-Zugang)
    für die Adress-Maske – derselbe Baustein wie auf der Seite des Kontos."""
    if not (konto_waehlbar and a.pk and a.konto_id) or a.konto.stelle_id:
        return {}
    from apps.konten.views_mitarbeitende import zugang_kontext

    return {"ziel": a.konto, **zugang_kontext(a.konto)}


@never_cache
@rollen.recht_erforderlich("adressen.bearbeiten")
def bearbeiten(request, pk=None):
    # Neue Adresse: „Person" vorbelegen (häufigster Fall), nicht „Organisation".
    a = get_object_or_404(Adresse, pk=pk) if pk else Adresse(art=Adresse.Art.PERSON)
    konto_waehlbar = rollen.darf_mitarbeitende_verwalten(request.user)
    form = AdresseForm(request.POST or None, instance=a, konto_waehlbar=konto_waehlbar,
                       verwalter=request.user)  # fmt: skip
    m_form, ist_mitglied = _mitglied_formular(request, a)
    gueltig = form.is_valid() and (not ist_mitglied or m_form.is_valid())
    if request.method == "POST" and gueltig:
        with transaction.atomic():
            a = form.save(commit=False)
            a.geaendert_am, a.geaendert_von = timezone.now(), request.user.get_username()
            # Neues Mitglied: Mitgliedsnummer statt Adressnummer (ADR 0133)
            a.als_mitglied = m_form is not None and ist_mitglied
            a.email_darf_ans_konto = form.email_aenderbar()
            a.save()
            form.save_m2m()
            form.rollen_anwenden()  # Rollen auf das verknüpfte Konto schreiben (ADR 0097)
            # Hängt ein Mitarbeiter-Konto dran, die gleiche Adresse in dessen Stammdaten mitziehen.
            from apps.konten import verwaltung

            verwaltung.stammdaten_aus_adresse(a)
            if m_form is not None and ist_mitglied:
                from apps.mitglieder.models import nummer_verbraucht

                m = m_form.save(commit=False)
                m.adresse = a
                m.save()
                nummer_verbraucht(m.nummer)
        text = f"Adresse „{a.name}“ gespeichert"
        messages.success(request, f"{text} (Mitglied {m.nummer})." if m_form is not None
                         and ist_mitglied else f"{text}.")  # fmt: skip
        if pk is None and request.headers.get("X-Requested-With") == "XMLHttpRequest":
            # Neu angelegt, während noch getippt wird (speichert sofort): auf der Seite bleiben
            # und diese Adresse weiterbearbeiten
            return redirect("adressen:bearbeiten", pk=a.pk)
        return redirect("adressen:adresse", pk=a.pk)
    return render(request, "adressen/bearbeiten.html", {
        "form": form, "a": a, "m_form": m_form, "ist_mitglied": ist_mitglied,
        "stamm_form": _stammdaten_formular(request, a) if konto_waehlbar else None,
        **_zugang(a, konto_waehlbar),
        "schon_mitglied": m_form is not None and m_form.instance.pk is not None,
        "konto_waehlbar": konto_waehlbar,
        "konto_aktiv": bool(a.konto_id and a.konto.is_active),
        **_vertraege(request, a),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("mitarbeitende.verwalten")
def konto_sperren(request, pk):
    """„Person hört auf“: sperrt das verknüpfte Konto (Archiv). Die Adresse und die Historie
    bleiben; die Kategorie „Ehemalige Helfer“ kommt dabei automatisch dazu (ADR 0098).
    Danach ist keine Rolle mehr nötig."""
    from apps.konten import verwaltung

    a = get_object_or_404(Adresse, pk=pk)
    if a.konto_id:
        try:
            verwaltung.sperren(request.user, a.konto)
            messages.success(request, f"Konto von „{a.name}“ gesperrt. Die Person bleibt als "
                             "Adresse erhalten.")  # fmt: skip
        except verwaltung.VerwaltungsFehler as fehler:
            messages.error(request, str(fehler))
    return redirect("adressen:adresse", pk=a.pk)


@require_POST
@rollen.recht_erforderlich("mitarbeitende.verwalten")
def konto_entsperren(request, pk):
    """Nimmt die Sperre wieder zurück (Person macht doch weiter)."""
    from apps.konten import verwaltung

    a = get_object_or_404(Adresse, pk=pk)
    if a.konto_id:
        try:
            verwaltung.entsperren(request.user, a.konto)
            messages.success(request, f"Konto von „{a.name}“ ist wieder aktiv.")
        except verwaltung.VerwaltungsFehler as fehler:
            messages.error(request, str(fehler))
    return redirect("adressen:adresse", pk=a.pk)


def _mitglied_formular(request, a: Adresse):
    """Mitgliedschaft direkt bei der Adresse (Recht „Mitglieder bearbeiten“): bei Mitgliedern
    immer, sonst über das Häkchen „Ist Vereinsmitglied“. Löschen geht nur auf der Mitgliedsseite.
    Ergebnis: (Formular oder None, ob die Mitgliedsangaben gelten)."""
    if not rollen.hat_recht(request.user, "mitglieder.bearbeiten"):
        return None, False
    from apps.mitglieder.forms import MitgliedForm
    from apps.mitglieder.models import Mitglied, MitgliederEinstellungen

    m = Mitglied.objects.filter(adresse=a).first() if a.pk else None
    initial = {}
    if m is None:
        e = MitgliederEinstellungen.laden()
        m = Mitglied(eintritt=timezone.localdate(), jahresbeitrag=e.standard_beitrag)
        initial["nummer"] = e.naechste_nummer
    if m.pk:
        ist = True
    elif request.method == "POST":
        ist = request.POST.get("ist_mitglied") == "1"
    else:
        ist = request.GET.get("mitglied") == "1"  # vom „Neues Mitglied“ gekommen
    daten = request.POST if request.method == "POST" and ist else None
    return MitgliedForm(daten, instance=m, initial=initial, prefix="m", ohne_adresse=True), ist


@require_POST
@rollen.recht_erforderlich("adressen.loeschen")
def loeschen(request, pk):
    a = get_object_or_404(Adresse, pk=pk)
    name = a.name
    geschuetzt = (f"„{name}“ hat Spenden, Zuwendungsbestätigungen oder eine Mitgliedschaft und "
                  "lässt sich deshalb nicht löschen.")  # fmt: skip
    # Hängt ein Anmelde-Konto an der Person, gehört es zur Person und wird mitgelöscht (ADR 0097) –
    # sonst bliebe ein verwaister Zugang übrig.
    if a.konto_id:
        from apps.konten import verwaltung

        try:
            verwaltung.konto_und_adresse_entfernen(request.user, a)
        except verwaltung.VerwaltungsFehler as fehler:
            messages.error(request, str(fehler))
            return redirect("adressen:adresse", pk=pk)
        except ProtectedError:
            messages.error(request, geschuetzt)
            return redirect("adressen:adresse", pk=pk)
        messages.success(request, f"„{name}“ samt Anmelde-Konto in den Papierkorb gelegt.")
        return redirect("adressen:liste")
    try:
        papierkorb.loeschen(request.user, "Adresse", name, a, recht="adressen.loeschen")
    except ProtectedError:
        messages.error(request, geschuetzt)
        return redirect("adressen:adresse", pk=pk)
    messages.success(request, f"Adresse „{name}“ in den Papierkorb gelegt.")
    return redirect("adressen:liste")


@never_cache
@rollen.recht_erforderlich("adressen.bankdaten")
def bankdaten(request, pk):
    """Bankverbindung, Lastschriftmandat und Spenden-Abo einer Adresse (ADR 0190)."""
    a = get_object_or_404(Adresse, pk=pk)
    bank = getattr(a, "bank", None) or Bankverbindung(adresse=a)
    form = BankverbindungForm(request.POST or None, instance=bank)
    if request.method == "POST" and form.is_valid():
        bank = form.save(commit=False)
        bank.geaendert_von = request.user.get_username()
        if bank.leer:  # alles geleert: kein leerer Datensatz bleibt zurück
            if bank.pk:
                papierkorb.loeschen(request.user, "Bankverbindung", f"Bankverbindung von {a.name}",
                                    bank, recht="adressen.bankdaten")  # fmt: skip
        else:
            bank.save()
        messages.success(request, "Bankverbindung und Spenden-Abo gespeichert.")
        return redirect("adressen:adresse", pk=a.pk)
    from apps.adressen import abos

    weitere = abos.weitere(bank) if bank.pk else []
    return render(request, "adressen/bankdaten.html", {"a": a, "form": form, "weitere": weitere})


@rollen.recht_erforderlich("adressen.sehen")
def auskunft(request, pk):
    a = get_object_or_404(Adresse, pk=pk)
    return pdf_antwort(adresse_pdf(a), f"auskunft-adresse-{a.pk}.pdf")


def _bericht_aus_sitzung(request):
    gespeichert = request.session.get(SITZUNG_IMPORT)
    if not gespeichert:
        return None
    roh = geheimnis.bytes_entschluesseln(base64.b64decode(gespeichert))
    return importieren.pruefen(importieren.text_lesen(roh)) if roh else None


@never_cache
@rollen.recht_erforderlich("adressen.importieren")
def importieren_ansicht(request):
    if request.method != "POST":
        # Ein Weg für alle Importe: der Import-Assistent (ADR 0078) kennt das Adressbuch
        return redirect(f"{reverse('datenimport:start')}?ziel=adressen")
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
            return redirect("adressen:importieren")
        anzahl = importieren.uebernehmen(bericht, request.user.get_username())
        messages.success(request, f"{anzahl} Adresse{'n' if anzahl != 1 else ''} übernommen.")
        return redirect("adressen:liste")
    if request.method == "POST" and form.is_valid():
        roh = form.cleaned_data["datei"].read()
        try:
            bericht = importieren.pruefen(importieren.text_lesen(roh))
        except importieren.ImportFehler as fehler:
            messages.error(request, str(fehler))
            return redirect("adressen:importieren")
        # Bis zum Übernehmen verschlüsselt in der Sitzung (Adressen sind Personendaten)
        request.session[SITZUNG_IMPORT] = base64.b64encode(
            geheimnis.bytes_verschluesseln(roh)
        ).decode()
    return render(request, "adressen/importieren.html", {
        "form": form, "bericht": bericht, "spalten": importieren.SPALTEN,
    })  # fmt: skip


def _ohne_aktion(params) -> str:
    kopie = params.copy()
    kopie.pop("aktion", None)
    return kopie.urlencode()


DRUCK_VORGABE = ["nachname", "vorname", "telefon", "mobil", "email", "rollen"]


@rollen.recht_erforderlich("adressen.sehen")
def druckliste(request):
    """Mitarbeitende und Adressbuch-Personen zu einer Liste zusammenstellen und als PDF drucken
    (A4/A3, hoch/quer). Konto-Spalten/Filter nur mit dem Recht „mitarbeitende.verwalten“."""
    from django.contrib.auth.models import Group

    from apps.adressen import druckliste as dl
    from apps.kunden.models import Ausgabestelle

    darf_mitarbeit = rollen.hat_recht(request.user, "mitarbeitende.verwalten")
    katalog = dl.spalten_katalog(darf_mitarbeit)
    gueltig = {k for k, _ in katalog}
    if "spalte" in request.GET:
        gewaehlt = [k for k in request.GET.getlist("spalte") if k in gueltig]
    else:
        gewaehlt = [k for k in DRUCK_VORGABE if k in gueltig]
    spalten = [(k, t) for k, t in katalog if k in dl.SPALTEN_FEST or k in gewaehlt]
    f, adressen = dl.filtern(request, darf_mitarbeit)
    ids = [int(i) for i in request.GET.getlist("id") if i.isdigit()]

    if request.GET.get("aktion") == "serienbrief":
        # Die Angehakten (ohne Haken: die ganze gefilterte Liste) als Empfänger eines Serienbriefs.
        # Nur für diese Sitzung gemerkt, nichts wird gespeichert.
        from django.core.exceptions import PermissionDenied

        from apps.serienbriefe import empfaenger as emp

        if not rollen.hat_recht(request.user, "serienbriefe.erstellen"):
            raise PermissionDenied
        gewaehlte = list((adressen.filter(pk__in=ids) if ids else adressen)
                         .values_list("pk", flat=True)[: emp.LISTE_HOECHSTENS + 1])  # fmt: skip
        if not gewaehlte:
            messages.error(request, "Keine Personen für diese Auswahl.")
        elif len(gewaehlte) > emp.LISTE_HOECHSTENS:
            messages.error(request, f"Die Liste ist zu lang (mehr als {emp.LISTE_HOECHSTENS} "
                           "Personen). Bitte enger filtern.")  # fmt: skip
        else:
            request.session[emp.LISTE_SITZUNG] = gewaehlte
            # von=…: Im Menü bleibt das Adressbuch offen, die Seite bietet den Weg zurück an
            hierher = f"{reverse('adressen:druckliste')}?{_ohne_aktion(request.GET)}"
            ziel = reverse("serienbriefe:erstellen") + "?liste=1"
            return redirect(herkunft.anhaengen(ziel, hierher))
        return redirect(f"{reverse('adressen:druckliste')}?{_ohne_aktion(request.GET)}")

    if request.GET.get("aktion") == "pdf":
        auswahl = list(adressen.filter(pk__in=ids) if ids else adressen)
        format_ = "a3" if request.GET.get("format") == "a3" else "a4"
        quer = request.GET.get("ausrichtung", "quer") != "hoch"
        from apps.core import listenexport

        daten = dl.pdf("Mitarbeitende und Personen", spalten, auswahl, format_, quer,
                       listenexport.leerspalten(request))  # fmt: skip
        return pdf_antwort(daten, f"liste-{timezone.localdate():%Y-%m-%d}.pdf")

    adressen = list(adressen)
    vorschau = list(
        zip([a.pk for a in adressen], dl.zeilen(adressen, [k for k, _ in spalten]), strict=True)
    )
    return render(request, "adressen/druckliste.html", {
        "f": f, "darf_mitarbeit": darf_mitarbeit,
        "spalten_wahl": [(k, t, k in dl.SPALTEN_FEST or k in gewaehlt, k in dl.SPALTEN_FEST)
                         for k, t in katalog],
        "kopf": [t for _, t in spalten], "vorschau": vorschau, "anzahl": len(adressen),
        "wer_wahl": dl.WER_WAHL,
        "rollen_wahl": ([(n, n) for n in sorted(Group.objects.values_list("name", flat=True))]
                        if darf_mitarbeit else []),
        "stellen_wahl": (list(Ausgabestelle.objects.order_by("name").values_list("pk", "name"))
                         if darf_mitarbeit else []),
        "kategorien_wahl": list(AdressKategorie.objects.values_list("pk", "name")),
        "format": "a3" if request.GET.get("format") == "a3" else "a4",
        "ausrichtung": "hoch" if request.GET.get("ausrichtung") == "hoch" else "quer",
        "leer": request.GET.get("leer", "0"), "leer_titel": request.GET.get("leer_titel", ""),
        "darf_serienbrief": rollen.hat_recht(request.user, "serienbriefe.erstellen"),
    })  # fmt: skip


@rollen.recht_erforderlich("adressen.bearbeiten")
def zusammenfuehren(request):
    """Angehakte Adressen zu einer machen (ADR 0202): erst die Vorschau mit der Wahl je Feld, dann
    zusammenführen. Die anderen Adressen gehen in den Papierkorb – deshalb auch das Recht zu
    löschen; doppelte Spenden nur mit dem Recht, Spenden zu erfassen."""
    from django.core.exceptions import PermissionDenied

    from apps.adressen import zusammenfuehren as zf

    if not rollen.hat_recht(request.user, "adressen.loeschen"):
        raise PermissionDenied
    quelle = request.POST if request.method == "POST" else request.GET
    ids = [int(i) for i in quelle.getlist("id") if i.isdigit()][: zf.HOECHSTENS + 1]
    adressen = list(Adresse.objects.filter(pk__in=ids).prefetch_related("kategorien")
                    .order_by("pk"))  # fmt: skip
    gruende = zf.hindernisse(adressen)
    darf_spenden = rollen.hat_recht(request.user, "spenden.erfassen")
    if request.method == "POST" and not gruende:
        post = request.POST
        wahl = {f: int(post[f"feld_{f}"]) for f in zf.FELDER if post.get(f"feld_{f}", "").isdigit()}
        weg = {int(i) for i in post.getlist("spende_weg") if i.isdigit()} if darf_spenden else set()
        try:
            bleibt = zf.zusammenfuehren(
                request.user, adressen, int(post.get("bleibt") or 0), wahl, weg
            )
        except zf.Fehler as fehler:
            messages.error(request, str(fehler))
        else:
            messages.success(
                request,
                f"{len(adressen)} Adressen zu „{bleibt.name}“ zusammengeführt. Die anderen "
                "liegen im Papierkorb.",
            )
            return redirect("adressen:adresse", pk=bleibt.pk)
    bleibt = zf.vorschlag_bleibt(adressen) if not gruende else None
    return render(request, "adressen/zusammenfuehren.html", {
        "adressen": adressen, "gruende": gruende, "bleibt": bleibt,
        "unterschiede": zf.unterschiede(adressen, bleibt) if bleibt else [],
        "haengt": zf.haengt_daran(adressen) if adressen else [],
        "paare": zf.doppelte_spenden(adressen) if bleibt and darf_spenden else [],
        "tage": zf.SPENDEN_TAGE,
    })  # fmt: skip


@rollen.recht_erforderlich("einstellungen.listen")
def kategorien_zusammenfuehren(request):
    """Zwei Adresskategorien zu einer machen: erst ansehen, wie viele Adressen es betrifft, dann
    zusammenführen. Die wegfallende Kategorie geht in den Papierkorb."""
    from apps.adressen import kategorien

    daten = request.POST if request.method == "POST" else request.GET
    alle = {str(k.pk): k for k in AdressKategorie.objects.all()}
    weg, bleibt = alle.get(daten.get("weg", "")), alle.get(daten.get("bleibt", ""))
    fehler, zahlen = "", None
    if weg and bleibt:
        try:
            kategorien.pruefen(weg, bleibt)
            if request.method == "POST":
                anzahl = kategorien.zusammenfuehren(request.user, weg, bleibt)
                messages.success(
                    request,
                    f"„{weg.name}“ ist mit „{bleibt.name}“ zusammengeführt ({anzahl} "
                    f"Adresse{'' if anzahl == 1 else 'n'}). "
                    "Die alte Kategorie liegt im Papierkorb.",
                )
                return redirect("kunden:liste", art="adresskategorien")
            zahlen = kategorien.betroffen(weg, bleibt)
        except kategorien.Fehler as e:
            fehler = str(e)
    elif daten.get("weg") or daten.get("bleibt"):
        fehler = "Bitte beide Kategorien wählen."
    return render(request, "adressen/kategorien_zusammenfuehren.html", {
        "kategorien": list(alle.values()), "feste": kategorien.feste(), "weg": weg,
        "bleibt": bleibt, "fehler": fehler, "zahlen": zahlen,
    })  # fmt: skip
