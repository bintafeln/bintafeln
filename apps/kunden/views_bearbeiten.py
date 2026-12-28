"""Kundenstamm bearbeiten (ADR 0025; Rechte nach ADR 0033).

Solange der Kundenstamm aus dem Altsystem kommt, ersetzt der nächste Import alle Änderungen;
jede Seite sagt das, und der Prüfbericht des Imports warnt. Jede Änderung steht im
Änderungsprotokoll, der Haushalt merkt sich, wann und von wem er geändert wurde.
"""

import datetime as dt
from functools import wraps

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.adressen.forms import AdressKategorieForm
from apps.adressen.models import AdressKategorie
from apps.ausgabe import konto
from apps.ausgabe.forms import BeitragsfreiForm, SchliesszeitForm, SonderausgabeForm
from apps.ausgabe.models import BeitragsfreierZeitraum, Schliesszeit, Sonderausgabe, Teilnahme
from apps.core import herkunft, papierkorb
from apps.core.auswahl import mit_vorhandenem
from apps.core.models import TafelEinstellungen
from apps.core.pdf import im_fenster, pdf_antwort
from apps.konten import rollen
from apps.kunden import ausweis, entfernen, gruppen, historie, zugang
from apps.kunden.forms_bearbeiten import (
    AbholerForm,
    AnmerkungForm,
    AusgabestelleForm,
    AusnahmeForm,
    AusweisVorlageForm,
    DokumentartForm,
    EinkommensartForm,
    HaushaltForm,
    KundengruppeForm,
    NotizVorlageForm,
    PersonForm,
    SperreForm,
)
from apps.kunden.forms_neu import AngehoerigeFormset, HauptpersonForm, HaushaltNeuForm
from apps.kunden.models import (
    Abholer,
    Abholung,
    Ausgabestelle,
    Ausnahme,
    AusweisVorlage,
    Bemerkung,
    Dokumentart,
    Einkommensart,
    Gruppenzeit,
    Haushalt,
    HaushaltDokument,
    HaushaltEreignis,
    Kundengruppe,
    Notiz,
    NotizVorlage,
    Person,
    Sperre,
)

# Art in der Adresse: Modell, Formular, Bezeichnung, braucht „angemeldet“
TEILE = {
    "person": (Person, PersonForm, "Person", False),
    "abholer": (Abholer, AbholerForm, "Abholberechtigte Person", False),
    "sperre": (Sperre, SperreForm, "Sperre", True),
    "anmerkung": (Bemerkung, AnmerkungForm, "Anmerkung", True),
    "ausnahme": (Ausnahme, AusnahmeForm, "Ausnahme", True),
}

BEHINDERUNG = ("gdb", "merkzeichen", "sb_ausweis")  # eigene Felder, nicht in der Liste


def geaendert(h: Haushalt, request) -> None:
    Haushalt.objects.filter(pk=h.pk).update(
        geaendert_am=timezone.now(), geaendert_von=request.user.get_username()
    )


def _festhalten(h: Haushalt, vorher, request, zusatz: str = "") -> None:
    grund = gruppen.pruefen(h)  # ohne gültigen Ausweis keine Kundengruppe (ADR 0061)
    if grund:
        messages.warning(request, f"Kundengruppe entfernt ({grund}). Ein Kunde ohne gültigen "
                                  "Ausweis zählt in keiner Kundengruppe.")  # fmt: skip
    if getattr(h, "status_meldung", ""):
        messages.info(request, f"{h.status_meldung}.")
    historie.festhalten(
        h.kundennummer, vorher, historie.schnappschuss(h),
        quelle=HaushaltEreignis.Quelle.BEARBEITUNG, von=request.user.get_username(),
        zusatz=zusatz,
    )  # fmt: skip


def _bearbeiten_url(h) -> str:
    return reverse("kunden:bearbeiten", args=[h.kundennummer])


@rollen.recht_erforderlich("kunden.bearbeiten")
def haushalt_bearbeiten(request, kundennummer):
    h = zugang.haushalt(request.user, kundennummer)
    form = HaushaltForm(request.POST or None, instance=h)
    if not rollen.hat_recht(request.user, "kunden.nummer_aendern"):
        del form.fields["kundennummer"]
    if request.method == "POST" and form.is_valid():
        vorher = historie.schnappschuss(h)
        with transaction.atomic():
            h = form.save()
            if h.kundennummer != kundennummer:  # Notizen, Dokumente, Historie ziehen mit um
                for modell in (Notiz, HaushaltDokument, HaushaltEreignis, Teilnahme, Gruppenzeit):
                    modell.objects.filter(kundennummer=kundennummer).update(
                        kundennummer=h.kundennummer
                    )
            geaendert(h, request)
            _festhalten(h, vorher, request)
        messages.success(request, "Haushalt gespeichert.")
        return redirect(_bearbeiten_url(h))
    return render(
        request,
        "kunden/bearbeiten.html",
        {
            "h": h,
            "form": form,
            "gruppen_historie": gruppen.zeiten(h.kundennummer),  # wo waren sie schon
            "teile": [
                ("person", "Personen", h.personen.all()),
                ("abholer", "Abholberechtigte", h.abholer.all()),
                ("sperre", "Sperren", h.sperren.all()),
                ("ausnahme", "Ausnahmen", h.ausnahmen.all()),
                ("anmerkung", "Interne Anmerkungen", h.bemerkungen.all()),
            ],
            "abholungen": h.abholungen.select_related("ausgabestelle")[:50],
        },
    )


@rollen.recht_erforderlich("kunden.bearbeiten")
def kundengruppe_aendern(request, kundennummer):
    """Kundengruppe eines Haushalts wählen – mit freien Plätzen je Gruppe, Wochentagsfilter und
    der bisherigen Gruppen-Historie (ähnlich dem Fenster des früheren Programms)."""
    from apps.ausgabe.ampel import WOCHENTAGE
    from apps.ausgabe.ampel import wochentage as _wochentage

    h = zugang.haushalt(request.user, kundennummer)
    # Nur Gruppen mit freiem Platz (oder ohne Maximum); die aktuelle Gruppe bleibt immer wählbar.
    alle = [x for x in gruppen.mit_plaetzen(h) if x["frei"] is None or x["frei"] > 0 or x["eigene"]]
    if request.method == "POST":
        neu = next(
            (x["gruppe"] for x in alle if str(x["gruppe"].pk) == request.POST.get("kundengruppe")),
            None,
        )
        if neu is None:
            messages.error(request, "Bitte eine Kundengruppe wählen.")
        else:
            vorher = historie.schnappschuss(h)
            with transaction.atomic():
                h.kundengruppe = neu
                h.save(update_fields=["kundengruppe"])
                geaendert(h, request)
                _festhalten(h, vorher, request)
            messages.success(request, f"Kundengruppe auf „{neu.name}“ geändert.")
            return redirect("kunden:haushalt", kundennummer=h.kundennummer)
    tag = request.GET.get("tag", "")
    zeilen = (
        [x for x in alle if tag in _wochentage(x["gruppe"].wochentage)]
        if tag in WOCHENTAGE
        else alle
    )
    return render(
        request,
        "kunden/kundengruppe_aendern.html",
        {
            "h": h,
            "hauptperson": h.personen.filter(ist_hauptperson=True).first(),
            "gruppen": zeilen,
            "tag": tag,
            "wochentage": WOCHENTAGE,
            "historie": gruppen.zeiten(h.kundennummer),
        },
    )


@rollen.recht_erforderlich("kunden.bearbeiten")
def haushalt_neu(request):
    """Ein Formular in der Reihenfolge des Büros: Hauptperson zuerst, Kundengruppe zuletzt."""
    daten = request.POST or None
    nummer_aendern = rollen.hat_recht(request.user, "kunden.nummer_aendern")
    haushalt = HaushaltNeuForm(daten, instance=Haushalt(), nummer_aendern=nummer_aendern)
    hauptperson = HauptpersonForm(daten, prefix="hp", instance=Person(ist_hauptperson=True))
    angehoerige = AngehoerigeFormset(daten, prefix="a", queryset=Person.objects.none())
    if request.method == "POST" and all(
        [haushalt.is_valid(), hauptperson.is_valid(), angehoerige.is_valid()]
    ):
        with transaction.atomic():
            h = haushalt.save()
            hp = hauptperson.save(commit=False)
            hp.haushalt, hp.ist_hauptperson = h, True
            hp.save()
            for f in angehoerige.forms:
                if f.cleaned_data.get("vorname"):
                    p = f.save(commit=False)
                    p.haushalt, p.ist_hauptperson = h, False
                    p.nachname = p.nachname or hp.nachname
                    p.save()
            geaendert(h, request)
            # von Hand angelegt zählt wie eine Aufnahme (Liste „Zuletzt aufgenommen“)
            Haushalt.objects.filter(pk=h.pk).update(aufgenommen_am=timezone.now())
            _festhalten(h, None, request, zusatz="Angelegt")
        messages.success(request, f"Haushalt {h.kundennummer} angelegt.")
        return redirect("kunden:haushalt", kundennummer=h.kundennummer)
    return render(request, "kunden/haushalt_neu.html", {
        "haushalt": haushalt, "hauptperson": hauptperson, "angehoerige": angehoerige,
        "hp_felder": [hauptperson[n] for n in hauptperson.fields
                      if not n.startswith("zusatz_") and n not in BEHINDERUNG],
        "anschrift": [haushalt[n] for n in ("strasse", "plz", "ort", "telefon", "email")
                      if n in haushalt.fields],
        "zusatz": [haushalt[n] for n in haushalt.fields if n.startswith("zusatz_")],
        "hp_zusatz": [hauptperson[n] for n in hauptperson.fields if n.startswith("zusatz_")],
    })  # fmt: skip


@rollen.recht_erforderlich("kunden.loeschen")
def haushalt_loeschen(request, kundennummer):
    """Erst eine Seite, die aufzählt, was gelöscht wird; gelöscht wird nur nach Bestätigung."""
    h = zugang.haushalt(request.user, kundennummer)
    if request.method != "POST":
        hp = h.hauptperson
        umfang = [
            ("Personen", h.personen.count()),
            ("Abholberechtigte", h.abholer.count()),
            ("Sperren", h.sperren.count()),
            ("Ausnahmen", h.ausnahmen.count()),
            ("Abholungen", h.abholungen.count()),
            ("Interne Anmerkungen", h.bemerkungen.count()),
            ("Notizen", Notiz.objects.filter(kundennummer=kundennummer).count()),
            (
                "Teilnahmen an Sonderaktionen",
                Teilnahme.objects.filter(kundennummer=kundennummer).count(),
            ),
            ("Dokumente", HaushaltDokument.objects.filter(kundennummer=kundennummer).count()),
            (
                "Einträge der Historie",
                HaushaltEreignis.objects.filter(kundennummer=kundennummer).count(),
            ),
        ]
        return render(
            request,
            "kunden/haushalt_loeschen.html",
            {"h": h, "name": f"{hp.vorname} {hp.nachname}" if hp else "", "umfang": umfang,
             "buchungen": h.buchungen.count(),
             "papierkorb_tage": TafelEinstellungen.laden().papierkorb_tage},
        )  # fmt: skip
    # In den Papierkorb (ADR 0073); Buchungen bleiben ohne Haushalt, aber mit Kundennummer (Kasse)
    entfernen.haushalt_loeschen(request.user, h)
    messages.success(
        request,
        f"Haushalt {kundennummer} in den Papierkorb gelegt. Kontobuchungen bleiben ohne Haushalt "
        "für die Kasse erhalten.",
    )
    return redirect("kunden:uebersicht")


def _teil(art):
    if art not in TEILE:
        raise Http404
    return TEILE[art]


@rollen.recht_erforderlich("kunden.bearbeiten")
def teil_bearbeiten(request, kundennummer, art, pk=None):
    h = zugang.haushalt(request.user, kundennummer)
    modell, form_klasse, bezeichnung, mit_angemeldet = _teil(art)
    instanz = get_object_or_404(modell, pk=pk, haushalt=h) if pk else modell(haushalt=h)
    extra = {"angemeldet": request.user} if mit_angemeldet else {}
    personen, nachname_von = [], None
    if art == "person":
        # Wer zum Haushalt gehört, steht auf der Seite; eine neue Person bekommt Nachnamen und
        # Staatsangehörigkeit der Hauptperson vorgeschlagen (ein Kind hat meist die der Eltern) –
        # beides änderbar.
        personen = list(h.personen.order_by("-ist_hauptperson", "geburtsdatum", "pk"))
        if not pk and personen:
            nachname_von = personen[0]
            extra["initial"] = {
                "nachname": nachname_von.nachname,
                "staatsangehoerigkeit": nachname_von.staatsangehoerigkeit,
            }
    form = form_klasse(request.POST or None, instance=instanz, **extra)
    if art == "person":
        namen = sorted({p.nachname for p in personen if p.nachname})
        form.fields["nachname"].widget.attrs["list"] = "nachnamen-im-haushalt"
        form.nachnamen = namen
        staat = form.fields.get("staatsangehoerigkeit")
        if staat and nachname_von and nachname_von.staatsangehoerigkeit:
            # ein alter Wert der Hauptperson, der nicht mehr in der Liste steht, bleibt wählbar
            staat.choices = mit_vorhandenem(staat.choices, nachname_von.staatsangehoerigkeit)
    if request.method == "POST" and form.is_valid():
        vorher = historie.schnappschuss(h)
        with transaction.atomic():
            eintrag = form.save(commit=False)
            eintrag.haushalt = h
            if art == "ausnahme" and not eintrag.erfasst_am:
                eintrag.erfasst_am = timezone.now()
            if art == "person" and eintrag.ist_hauptperson:  # nur eine Hauptperson je Haushalt
                h.personen.exclude(pk=eintrag.pk).update(ist_hauptperson=False)
            eintrag.save()
            geaendert(h, request)
            _festhalten(h, vorher, request)
        messages.success(request, f"{bezeichnung} gespeichert.")
        return redirect(_bearbeiten_url(h))
    return render(
        request,
        "kunden/eintrag.html",
        {
            "form": form,
            "h": h,
            "haushalt_personen": [p for p in personen if p.pk != (pk or 0)],
            "nachname_von": nachname_von,
            "titel": f"{bezeichnung} {'bearbeiten' if pk else 'hinzufügen'}",
            "loeschen": reverse("kunden:teil_loeschen", args=[h.kundennummer, art, pk])
            if pk
            else None,
            "loeschen_frage": f"{bezeichnung} „{instanz}“ aus Haushalt {h.kundennummer} "
            "in den Papierkorb legen?"
            if pk
            else "",
        },
    )


@require_POST
@rollen.recht_erforderlich("kunden.bearbeiten")
def teil_loeschen(request, kundennummer, art, pk):
    h = zugang.haushalt(request.user, kundennummer)
    modell, _, bezeichnung, _ = _teil(art)
    vorher = historie.schnappschuss(h)
    teil = get_object_or_404(modell, pk=pk, haushalt=h)
    papierkorb.loeschen(request.user, bezeichnung, f"{teil} (Haushalt {h.kundennummer})", teil,
                        recht="kunden.bearbeiten", kundennummer=h.kundennummer)  # fmt: skip
    geaendert(h, request)
    _festhalten(h, vorher, request)
    messages.success(request, f"{bezeichnung} in den Papierkorb gelegt.")
    return redirect(_bearbeiten_url(h))


@require_POST
@rollen.recht_erforderlich("kunden.bearbeiten")
def abholung_loeschen(request, kundennummer, pk):
    """Löscht eine Abholung; eine zugehörige Buchung wird zurückgenommen (Kontostand)."""
    h = zugang.haushalt(request.user, kundennummer)
    abholung = get_object_or_404(Abholung, pk=pk, haushalt=h)
    with transaction.atomic():
        konto.abholung_zuruecknehmen(abholung)
        letzte = h.abholungen.order_by("-datum").first()
        Haushalt.objects.filter(pk=h.pk).update(letzter_besuch=letzte.datum if letzte else None)
        geaendert(h, request)
    messages.success(request, "Abholung gelöscht.")
    return redirect(_bearbeiten_url(h))


# --- Listen ---------------------------------------------------------------------------------

LISTEN = {
    "kundengruppen": (Kundengruppe, KundengruppeForm, "Kundengruppen", "Kundengruppe"),
    "ausgabestellen": (Ausgabestelle, AusgabestelleForm, "Ausgabestellen", "Ausgabestelle"),
    "einkommensarten": (Einkommensart, EinkommensartForm, "Einkommensarten", "Einkommensart"),
    "notizvorlagen": (NotizVorlage, NotizVorlageForm, "Notiz-Vorlagen", "Notiz-Vorlage"),
    "dokumentarten": (Dokumentart, DokumentartForm, "Dokumentarten", "Dokumentart"),
    "adresskategorien": (
        AdressKategorie,
        AdressKategorieForm,
        "Adresskategorien",
        "Adresskategorie",
    ),
    "beitragsfrei": (
        BeitragsfreierZeitraum,
        BeitragsfreiForm,
        "Beitragsfreie Zeiträume",
        "Beitragsfreier Zeitraum",
    ),
    "sonderausgaben": (
        Sonderausgabe,
        SonderausgabeForm,
        "Zusätzliche Ausgaben",
        "Zusätzliche Ausgabe",
    ),
    "schliesszeiten": (Schliesszeit, SchliesszeitForm, "Schließzeiten", "Schließzeit"),
}


# Spalten der Pflege-Listen (Überschrift, Attribut); sonst nur die Bezeichnung
SPALTEN = {
    "kundengruppen": [("Kürzel", "kuerzel"), ("Name", "name"), ("Ausgabestelle", "ausgabestelle"),
                      ("Wochentage", "wochentage"), ("Uhrzeit", "uhrzeit"),
                      ("Höchstzahl", "maximum_anzeige"), ("Belegung", "belegt"),
                      ("Farbe", "get_farbe_display")],
    "dokumentarten": [("Bezeichnung", "__str__"), ("Aufbewahren (Monate)", "aufbewahren_monate")],
    "beitragsfrei": [("Bezeichnung", "bezeichnung"), ("von", "von"), ("bis", "bis"),
                     ("Ausgabestellen", "wo")],
    "schliesszeiten": [("Ausgabestelle", "ausgabestelle"), ("von", "von"), ("bis", "bis"),
                       ("Bezeichnung", "bezeichnung")],
    "sonderausgaben": [("Datum", "datum"), ("Ausgabestelle", "ausgabestelle"),
                       ("Wer ist dran", "wer"), ("Anmerkung", "anmerkung")],
    "notizvorlagen": [("Text", "text"), ("Meldet der Verwaltung", "get_melden_display")],
}  # fmt: skip

# Listen, deren Reihenfolge man per Ziehen festlegt (ADR 0224, apps/core/reihenfolge.py)
REIHENFOLGE = {"notizvorlagen": "kunden.notizvorlagen", "adresskategorien": "adressen.kategorien"}


def _zelle(eintrag, attribut) -> str:
    wert = getattr(eintrag, attribut, "")
    wert = wert() if callable(wert) else wert
    if wert is None or wert == "":
        return "–"
    if isinstance(wert, dt.time):
        return f"{wert:%H:%M}"
    if isinstance(wert, dt.date):
        return f"{wert:%d.%m.%Y}"
    return str(wert)


def _sortwert(eintrag, attribut) -> str:
    """Wonach die Spalte im Browser sortiert: Datum als JJJJ-MM-TT, sonst wie angezeigt."""
    wert = getattr(eintrag, attribut, "")
    wert = wert() if callable(wert) else wert
    if isinstance(wert, dt.date):
        return wert.isoformat()
    return "" if wert is None else str(wert)


def _liste(art):
    if art not in LISTEN:
        raise Http404
    return LISTEN[art]


# Listen mit eigenem Recht statt „einstellungen.listen“ (ADR 0238)
RECHTE = {"schliesszeiten": "einstellungen.schliesszeiten"}


def recht_der_liste(art) -> str:
    return RECHTE.get(art, "einstellungen.listen")


def adresse_der_liste(art, an=None) -> str:
    """Wo die Pflege-Liste steht: auf der Seite des Kerns oder – führt ein eingeschaltetes Modul
    sie auf einer eigenen Seite (``Modul.liste_ersatz``) – dort. ``an``: die eingeschalteten
    Module, wenn der Aufrufer sie schon kennt (das Menü)."""
    from apps.core import module

    an = module.eingeschaltet() if an is None else an
    for m in module.alle():
        if m.liste_ersatz and m.kennung in an:
            adresse = m.liste_ersatz(art)
            if adresse:
                return adresse
    return reverse("kunden:liste", args=[art])


def _recht_der_liste(ansicht):
    """Prüft das Recht der Liste ``art`` vor allem anderen (auch vor der Suche nach dem Eintrag)."""

    @wraps(ansicht)
    def pruefen(request, art, *args, **kwargs):
        return rollen.recht_erforderlich(recht_der_liste(art))(ansicht)(
            request, art, *args, **kwargs
        )

    return pruefen


@_recht_der_liste
def liste(request, art):
    if art == "ausgabestellen":
        return redirect("kunden:ausgabestellen")
    modell, _, titel, _ = _liste(art)
    woanders = adresse_der_liste(art)
    if woanders != request.path:
        return redirect(woanders)
    spalten = SPALTEN.get(art, [("Bezeichnung", "__str__")])
    eintraege = modell.objects.all()
    if art == "kundengruppen":  # aktuelle Belegung (ohne beendete Haushalte) nur zur Anzeige
        eintraege = eintraege.annotate(
            belegt=Count("haushalte", filter=~Q(haushalte__status__in=Haushalt.NICHT_MEHR))
        )
    zeilen = [
        (
            e.pk,
            [(t, _zelle(e, a), _sortwert(e, a)) for t, a in spalten],
            getattr(e, "aktiv", True),
        )
        for e in eintraege
    ]
    return render(request, "kunden/liste_pflegen.html", {
        "art": art, "titel": titel, "kopf": [t for t, _ in spalten], "zeilen": zeilen,
        "listen": LISTEN, "reihenfolge_liste": REIHENFOLGE.get(art),
        "zusatz": zusatz_liste(request, art),
    })  # fmt: skip


@_recht_der_liste
def listeneintrag(request, art, pk=None):
    if art == "ausgabestellen":  # eigene Seiten mit Zeiten und Ansprechpartnern (ADR 0048)
        if pk:
            return redirect("kunden:ausgabestelle_bearbeiten", pk=pk)
        return redirect("kunden:ausgabestelle_neu")
    # aus einem anderen Bereich des Menüs geöffnet: dorthin zurück, und das Menü bleibt dort
    von = herkunft.von(request)
    modell, form_klasse, titel, einzeln = _liste(art)
    instanz = get_object_or_404(modell, pk=pk) if pk else modell()
    form = form_klasse(request.POST or None, instance=instanz)
    if request.method == "POST" and form.is_valid():
        eintrag = form.save()
        messages.success(request, f"{einzeln} gespeichert.")
        if not pk and _zusatz(request, art, eintrag):
            # Module zeigen unter dem Eintrag weitere Angaben (z. B. welche Touren ausfallen):
            # nach dem Anlegen gleich dorthin
            seite = reverse("kunden:listeneintrag", args=[art, eintrag.pk])
            return redirect(herkunft.anhaengen(seite, von))
        return redirect(von or reverse("kunden:liste", args=[art]))
    return render(
        request,
        "kunden/eintrag.html",
        {
            "form": form,
            "zusatz": _zusatz(request, art, instanz) if pk else [],
            "titel": f"{einzeln} {'bearbeiten' if pk else 'hinzufügen'}",
            "zurueck": von or adresse_der_liste(art),
            "loeschen": (
                herkunft.anhaengen(reverse("kunden:listeneintrag_loeschen", args=[art, pk]), von)
                if pk and not getattr(instanz, "fest", False)
                else None
            ),  # fmt: skip
            "loeschen_frage": f"{einzeln} „{instanz}“ in den Papierkorb legen?" if pk else "",
        },
    )


def zusatz_liste(request, art) -> list:
    """Abschnitte der eingeschalteten Module unter einer Pflege-Liste (``Modul.liste_seite``)."""
    from apps.core import module

    an = module.eingeschaltet()
    teile = [m.liste_seite(request, art) for m in module.alle()
             if m.liste_seite and m.kennung in an]  # fmt: skip
    return [t for t in teile if t]


def _zusatz(request, art, eintrag) -> list:
    """Abschnitte der eingeschalteten Module unter einem Listeneintrag (``Modul.eintrag_seite``)."""
    from apps.core import module

    an = module.eingeschaltet()
    teile = [m.eintrag_seite(request, art, eintrag) for m in module.alle()
             if m.eintrag_seite and m.kennung in an]  # fmt: skip
    return [t for t in teile if t]


@require_POST
@_recht_der_liste
def listeneintrag_loeschen(request, art, pk):
    modell, _, _, einzeln = _liste(art)
    eintrag = get_object_or_404(modell, pk=pk)
    if getattr(eintrag, "fest", False):  # z. B. Notiz-Vorlage, auf die das Programm reagiert
        messages.error(request, f"{einzeln} „{eintrag}“ ist fest und kann nicht gelöscht werden.")
        return redirect("kunden:liste", art=art)
    zurueck = herkunft.von(request) or reverse("kunden:liste", args=[art])
    try:
        papierkorb.loeschen(request.user, einzeln, str(eintrag), eintrag,
                            recht=recht_der_liste(art))  # fmt: skip
    except ProtectedError:
        messages.error(
            request,
            f"{einzeln} wird noch verwendet und kann nicht gelöscht werden. "
            "Stattdessen „Aktiv“ ausschalten.",
        )
    else:
        messages.success(request, f"{einzeln} in den Papierkorb gelegt.")
    return redirect(zurueck)


# --- Ausweis gestalten (ADR 0027) -------------------------------------------------------------


@im_fenster
@rollen.recht_erforderlich("einstellungen.ausweis")
def ausweis_gestalten(request):
    vorlage = AusweisVorlage.laden()
    form = AusweisVorlageForm(request.POST or None, request.FILES or None, instance=vorlage)
    if request.method == "POST" and form.is_valid():
        if "vorschau" in request.POST:
            return pdf_antwort(
                ausweis.beispiel_pdf(form.instance, form.cleaned_data["vorne"],
                                     form.cleaned_data["hinten"]),
                "ausweis-vorschau.pdf",
            )  # fmt: skip
        if "standard" in request.POST:
            form.instance.vorderseite = []
            form.instance.rueckseite = []
            AusweisVorlage.save(form.instance)
            messages.success(request, "Ausweis auf die Standard-Gestaltung zurückgesetzt.")
            return redirect("kunden:ausweis_gestalten")
        form.save()
        messages.success(request, "Ausweis gespeichert.")
        return redirect("kunden:ausweis_gestalten")
    vorlage = AusweisVorlage.laden()  # Bilder wie gespeichert, auch nach einem Fehler
    tafel = TafelEinstellungen.laden()
    daten = {
        "typen": {t: {"name": n, "pflicht": p, "art": a} for t, (n, p, a) in ausweis.TYPEN.items()},
        "beispiel": {**ausweis.BEISPIEL, "ausweisname": vorlage.name},
        "platzhalter": ausweis.PLATZHALTER,
        "masse": {"b": ausweis.BREITE_MM, "h": ausweis.HOEHE_MM,
                  "barcode_b": ausweis.BARCODE_MIN_B, "barcode_h": ausweis.BARCODE_MIN_H,
                  "qr": ausweis.QR_MIN},
        "logo": tafel.logo.url if tafel.logo else "",
        "hintergrund": vorlage.hintergrund.url if vorlage.hintergrund else "",
        "hintergrund_hinten": vorlage.hintergrund_rueckseite.url
        if vorlage.hintergrund_rueckseite
        else "",
    }  # fmt: skip
    return render(request, "kunden/ausweis_gestalten.html", {"form": form, "daten": daten})
