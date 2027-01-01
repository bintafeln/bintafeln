import datetime as dt
import io
from collections import Counter
from urllib.parse import urlencode

from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.db.models.functions import Lower
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.adressen.models import Adresse
from apps.bank import (
    ablauf,
    aufteilen,
    ausgleich,
    auswahl,
    dienst,
    doppelte,
    einnahmen,
    kasse,
    kategorien,
    konten,
    lastschrift_eingang,
    personalkosten,
    sammel,
    spender_teilen,
    umbuchungen,
)
from apps.bank import hinweise as hinweise_stand
from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.forms import (
    BuchungForm,
    EinstellungenForm,
    KasseForm,
    KasseImportForm,
    KategorieForm,
    KontostandForm,
    NeueAdresseForm,
    PaypalForm,
    PinForm,
    SpeichernForm,
    ZugangForm,
)
from apps.bank.models import (
    Abruf,
    BankEinstellungen,
    Bankkonto,
    Bankzugang,
    Beleg,
    Kategorie,
    Kategorieteil,
    Sammelteil,
    Umsatz,
)
from apps.core import listen, listenexport, update
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.spenden.models import Spende

mit_zugang = rollen.recht_erforderlich("bank.zugang")
mit_umsaetzen = rollen.recht_erforderlich("bank.umsaetze")
mit_kasse = rollen.recht_erforderlich("bank.kasse")
OHNE = "ohne"  # Filter „Bank“: die Konten ohne Bank
JE_SEITE = 100
ZEILEN_WAHL = ("25", "50", "100", "500", "alle")
ALLE_HOECHSTENS = 1000  # „alle“ auf einer Seite; darüber wird doch geblättert (mehr Zeilen
# machen die Seite bei großen Konten sehr langsam)
# Den Grund „eindeutig / nicht eindeutig“ gibt es nur bei bis zu so vielen Zeilen je Seite – je
# Zeile sind es mehrere Abfragen
GRUND_HOECHSTENS = 100
# Filter der Liste, die am Konto gemerkt werden (auch der Zeitraum: er ist frei gewählt, kein Jahr)
FILTER = ("bank", "konto", "kategorie", "stand", "richtung", "vermutlich", "beleg", "von", "bis",
          "zeilen", "q", "sort")  # fmt: skip
# Sortierbare Spalten der Umsätze (?sort=…, „-“ = absteigend); Vorgabe: neueste oben
SORTIERUNG = {
    "datum": ("datum", "pk"),
    "konto": ("konto_name", "datum", "pk"),
    "name": (Lower("name"), "datum", "pk"),
    "zweck": (Lower("zweck"), "datum", "pk"),
    "betrag": ("betrag", "datum", "pk"),
    "kategorie": ("kategorie__name", "datum", "pk"),
    "stand": ("stand", "datum", "pk"),
}
VERLAUF_TAGE = 90  # so weit reicht die Grafik zurück, wenn kein Zeitraum gewählt ist


def _wer(request) -> str:
    return request.user.get_full_name() or request.user.get_username()


# --- Der eigene Bankzugang (nur das Konto, dem er gehört) ------------------------------------


@never_cache
@mit_zugang
@nicht_in_demo
def zugang_neu(request):
    """Neuer Zugang; ``?art=paypal`` für PayPal (ADR 0200), sonst Online-Banking."""
    paypal = request.GET.get("art") == Bankzugang.Art.PAYPAL
    art = Bankzugang.Art.PAYPAL if paypal else Bankzugang.Art.FINTS
    leer = Bankzugang(benutzer=request.user, art=art, name="PayPal" if paypal else "")
    form = (PaypalForm if paypal else ZugangForm)(request.POST or None, instance=leer)
    if request.method == "POST" and form.is_valid():
        neu = form.save()
        try:
            if paypal:
                ablauf.paypal_verbinden(neu, form.cleaned_data["secret"])
            else:
                ablauf.verbinden(neu, form.cleaned_data["pin"])
        except BankFehler as fehler:
            messages.error(request, str(fehler))
        return redirect("bank:zugang", pk=neu.pk)
    return render(request, "bank/zugang.html", {
        "form": form, "zugang": None, "paypal": paypal, "verfuegbar": dienst.verfuegbar(),
    })  # fmt: skip


LANGE_SEKUNDEN = 120  # ab dann der Hinweis, dass der Abruf ungewöhnlich lange dauert


def _stand_kennung(s, lange: bool, seit: str) -> str:
    """Prüfwert dessen, was der laufende Abruf anzeigt. Fragt die Seite alle zwei Sekunden nach
    und hat sich nichts geändert, kommt nichts zurück – sonst tauschte sie jedes Mal den ganzen
    Bereich aus, der Balken finge neu an und die Seite flackerte."""
    import hashlib

    teile = (s.get("stand"), s.get("schritt"), list(s.get("verlauf") or []), lange, seit)
    return hashlib.sha256(repr(teile).encode()).hexdigest()[:16]


def _zugang_seite(request, zugang, s, **mehr):
    aktiv = s["stand"] in dienst.AKTIV
    letzter = zugang.abrufe.first()
    sekunden = 0
    if aktiv and letzter and letzter.stand == Abruf.Stand.LAEUFT:
        sekunden = int((timezone.now() - letzter.gestartet_am).total_seconds())
    lange = sekunden > LANGE_SEKUNDEN
    # in ganzen Minuten: die Anzeige ändert sich nicht bei jedem Nachfragen (kein Flackern)
    seit = (f"{sekunden // 60} min" if sekunden >= 60 else "unter 1 min") if sekunden else ""
    return {
        "stand_k": _stand_kennung(s, lange, seit),
        "ab_vorgabe": ablauf.ab_wann(zugang) if zugang.eingerichtet else None,
        "ab_fruehestens": timezone.localdate() - dt.timedelta(days=ablauf.MAX_ZURUECK_TAGE),
        "heute": timezone.localdate(),
        "letzter": letzter, "lange": lange, "seit": seit,
        "zugang": zugang, "s": s, "aktiv": aktiv, "verfuegbar": dienst.verfuegbar(),
        "pin_form": PinForm(zugang=zugang),
        "abrufe": zugang.abrufe.all()[:10],
        "form": (PaypalForm if zugang.paypal else ZugangForm)(instance=zugang),
        "paypal": zugang.paypal,
        "speichern_form": SpeichernForm(zugang=zugang, initial={
            "pin_speichern": zugang.pin_gespeichert, "naechtlich": zugang.naechtlich}),
        **mehr,
    }  # fmt: skip


def _aktion(request, zugang) -> None:  # noqa: C901 – eine Aktion je Knopf der Seite
    """Führt den Knopf der Zugangs-Seite aus. Alles hier gilt nur für den eigenen Zugang."""
    aktion, pin = request.POST.get("aktion", ""), request.POST.get("pin", "")
    if aktion == "verbinden":
        form = (PaypalForm if zugang.paypal else ZugangForm)(request.POST, instance=zugang)
        if not form.is_valid():
            for fehler in form.errors.values():
                messages.error(request, " ".join(fehler))
            return
        form.save()
        if zugang.paypal:
            ablauf.paypal_verbinden(zugang, form.cleaned_data["secret"])
        else:
            ablauf.verbinden(zugang, pin)
    elif aktion == "testen" and zugang.paypal:
        ablauf.paypal_verbinden(zugang)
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
        if zugang.paypal:
            pass
        elif not d["pin_speichern"]:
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
            if rollen.hat_recht(request.user, "bank.umsaetze"):
                return redirect("bank:umsaetze")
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
    kontext = _zugang_seite(request, eigener, s, nachladen=True)
    meldungen = messages.get_messages(request)
    offen = bool(list(meldungen))
    meldungen.used = False  # nur nachgesehen: die Meldungen bleiben für die Anzeige
    if (request.method == "GET" and s["stand"] in dienst.AKTIV and not offen
            and request.GET.get("k") == kontext["stand_k"]):  # fmt: skip
        return HttpResponse(status=204)  # nichts Neues: htmx lässt die Anzeige stehen
    return render(request, "bank/_stand.html", kontext)


# --- Abrufen direkt von den Kontoumsätzen (ADR 0259) -----------------------------------------


def _weiter(request, ziel: str) -> HttpResponse:
    """Zur Abruf-Seite – bei htmx über ``HX-Redirect``, sonst als gewöhnliche Weiterleitung."""
    if request.headers.get("HX-Request"):
        antwort = HttpResponse(status=204)
        antwort["HX-Redirect"] = ziel
        return antwort
    return redirect(ziel)


def _schnell(request, zugang) -> HttpResponse:
    return render(request, "bank/_schnell.html", {"z": zugang, "laeuft": True})


@require_POST
@mit_zugang
@nicht_in_demo
def schnell_abrufen(request, pk):
    """„Abrufen“ auf den Kontoumsätzen: startet den Abruf gleich, ohne die Abruf-Seite. Geht nur
    mit gespeicherter PIN (oder PayPal); sonst und bei jedem Fehler weiter zur Abruf-Seite."""
    eigener = ablauf.eigener(request.user, pk)
    seite = reverse("bank:zugang", args=[eigener.pk])
    if not (eigener.eingerichtet and (eigener.paypal or eigener.pin_gespeichert)
            and dienst.verfuegbar()):  # fmt: skip
        return _weiter(request, seite)
    s = ablauf.fortschreiben(eigener)
    if s["stand"] not in dienst.AKTIV:
        if s["stand"] != "frei":  # liegengebliebene Meldung: erst auf der Abruf-Seite ansehen
            return _weiter(request, seite)
        try:
            ablauf.abrufen(eigener, _wer(request))
        except BankFehler as fehler:
            messages.error(request, str(fehler))
            return _weiter(request, seite)
    if not request.headers.get("HX-Request"):
        return redirect("bank:umsaetze")
    return _schnell(request, eigener)


@never_cache
@mit_zugang
def schnell_stand(request, pk):
    """Stand des direkten Abrufs: läuft → weiter warten; eingelesen → Seite neu laden (Knopf
    grün, neue Zeit in den Kontokarten); alles andere (Freigabe, Fehler) → Abruf-Seite."""
    eigener = ablauf.eigener(request.user, pk)
    s = ablauf.fortschreiben(eigener)
    if s["stand"] == "laeuft":
        # nichts Neues: htmx lässt Knopf und Balken stehen (sonst finge der Balken alle zwei
        # Sekunden neu an und die Seite flackerte)
        return HttpResponse(status=204)
    letzter = eigener.abrufe.first()
    if s["stand"] == "frei" and letzter and letzter.stand == Abruf.Stand.EINGELESEN:
        antwort = HttpResponse(status=204)
        antwort["HX-Refresh"] = "true"
        return antwort
    if s["stand"] == "frei" and (letzter is None or letzter.stand == Abruf.Stand.ABGEBROCHEN):
        eigener.letzter_stand = ""  # abgebrochen ist kein Fehler: nur wieder der Knopf
        return render(request, "bank/_schnell.html", {"z": eigener, "laeuft": False})
    return _weiter(request, reverse("bank:zugang", args=[eigener.pk]))


# --- Die Umsätze der gewählten Konten ---------------------------------------------------------


def _tag(text: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(text or "")
    except ValueError:
        return None


def _gefiltert(params):
    """Die Umsätze nach den Angaben der Seite: Stand, Richtung, Zeitraum und Suche in
    Auftraggeber, Verwendungszweck, IBAN und Betrag („50“, „50,00“ – mit oder ohne Minus)."""
    from apps.kunden import werte

    f = {"stand": params.get("stand", "alle"), "q": params.get("q", "").strip(),
         "richtung": params.get("richtung", ""), "von": _tag(params.get("von")),
         "bis": _tag(params.get("bis"))}  # fmt: skip
    f["vermutlich"] = params.get("vermutlich") == "1"
    f["kategorie"] = params.get("kategorie", "")
    f["konto"] = params.get("konto", "") if params.get("konto", "").isdigit() else ""
    bank = params.get("bank", "")
    f["bank"] = bank if bank.isdigit() or bank == OHNE else ""
    liste = bankspenden.mit_vermutung(
        Umsatz.objects.select_related(
            "spende__adresse",
            "spende__bestaetigung",
            "kategorie__ober",
            "gebuehr_zu",
            "gegenbuchung",
            "ausgleich_zu",
        )
    )
    if f["kategorie"] == "ohne":
        # Spenden (auch aufgeteilte Sammellastschriften) sind eingeordnet, nur ohne Kategorie
        liste = liste.filter(kategorie__isnull=True, umbuchung=False).exclude(
            Q(stand=Umsatz.Stand.SPENDE)
            | Q(spende__isnull=False)
            | Q(pk__in=Sammelteil.objects.values("umsatz_id"))
            | Q(pk__in=Kategorieteil.objects.filter(ist_spende=True).values("umsatz_id"))
        )
    elif f["kategorie"] == umbuchungen.WAHL:
        liste = liste.filter(umbuchung=True)
    elif f["kategorie"] == umbuchungen.OHNE_WAHL:
        liste = liste.filter(umbuchungen.ohne_gegenbuchung_q())
    elif f["kategorie"] == ausgleich.FILTER:
        liste = liste.filter(ausgleich.eingaenge_q())
    elif f["kategorie"].isdigit():
        # eine übergeordnete Kategorie zeigt auch ihre Unterkategorien
        # … und aufgeteilte Umsätze, von denen ein Teil dort steht (ADR 0247)
        k = int(f["kategorie"])
        liste = liste.filter(Q(kategorie_id=k) | Q(kategorie__ober_id=k)
                             | Q(pk__in=aufteilen.mit_kategorie(k)))  # fmt: skip
    if f["konto"]:
        liste = liste.filter(konto_id=f["konto"])
    elif f["bank"] == OHNE:
        liste = liste.filter(konto__isnull=False, konto__zugang__isnull=True)
    elif f["bank"]:
        liste = liste.filter(konto__zugang_id=f["bank"])
    if f["vermutlich"]:
        liste = liste.filter(vermutlich=True)
    f["beleg"] = params.get("beleg", "") if params.get("beleg") in ("ohne", "mit") else ""
    if f["beleg"]:
        mit_beleg = Beleg.objects.filter(umsatz__isnull=False).values("umsatz_id")
        liste = (
            liste.filter(pk__in=mit_beleg)
            if f["beleg"] == "mit"
            else liste.exclude(pk__in=mit_beleg)
        )
    # Vorgabe wie auf dem Kontoauszug (neueste oben); erledigte bleiben stehen. Über die
    # Spaltenköpfe lässt sich nach jeder Spalte sortieren.
    liste, f["sort"] = listen.sortieren(liste, params.get("sort", ""), SORTIERUNG, "-datum")
    if f["stand"] == Umsatz.Stand.SPENDE:
        # … auch Eingänge, die ganz auf mehrere Spender aufgeteilt sind
        liste = liste.filter(Q(stand=Umsatz.Stand.SPENDE) | aufteilen.nur_spenden_q())
    elif f["stand"] in Umsatz.Stand.values:
        liste = liste.filter(stand=f["stand"]).exclude(aufteilen.nur_spenden_q())
    if f["richtung"] == "ein":
        liste = liste.filter(betrag__gt=0)
    elif f["richtung"] == "aus":
        liste = liste.filter(betrag__lt=0)
    if f["von"]:
        liste = liste.filter(datum__gte=f["von"])
    if f["bis"]:
        liste = liste.filter(datum__lte=f["bis"])
    for wort in f["q"].split()[:6]:  # jedes Wort muss irgendwo vorkommen
        treffer = Q(name__icontains=wort) | Q(zweck__icontains=wort) | Q(iban__icontains=wort)
        try:
            betrag = werte.betrag(wort) if any(z.isdigit() for z in wort) else None
        except werte.UngueltigerWert:
            betrag = None
        if betrag is not None:
            treffer |= Q(betrag=betrag) | Q(betrag=-betrag)
        liste = liste.filter(treffer)
    return liste, f


def _csv_kategorie(u) -> str:
    """Kategorie für den Export wie in der Liste: ohne eigene Kategorie heißen Umbuchungen
    „Umbuchung“ und als Spende übernommene Eingänge „Spende“."""
    if _nur_spenden(u):
        return "Spende"
    text = aufteilen.text(u) or (u.kategorie.voll if u.kategorie_id else "")
    if not text and u.umbuchung:
        return "Umbuchung"
    if not text and (u.spende_id or u.stand == Umsatz.Stand.SPENDE):
        return "Spende"
    return text


def _nur_spenden(u) -> bool:
    teile = list(u.kategorieteile.all())  # im Export vorab geladen
    return bool(teile) and all(t.ist_spende for t in teile)


def _als_csv(liste) -> HttpResponse:
    puffer = io.StringIO()
    w = listenexport.schreiber(puffer)
    w.writerow(["Datum", "Konto", "Auftraggeber / Empfänger", "IBAN", "Verwendungszweck",
                "Betrag", "Kategorie", "Stand", "Spender", "Bearbeitet von",
                "Bearbeitet am"])  # fmt: skip
    vorab = ("kategorieteile__kategorie__ober", "kategorieteile__spende__adresse")
    for u in liste.prefetch_related(*vorab).iterator(chunk_size=2000):
        w.writerow([
            f"{u.datum:%d.%m.%Y}", u.konto_name, u.name, u.iban, " ".join(u.zweck.split()),
            f"{u.betrag:.2f}".replace(".", ","),
            _csv_kategorie(u),
            Umsatz.Stand.SPENDE.label if _nur_spenden(u) else u.get_stand_display(),
            u.spende.adresse.name if u.spende_id else "; ".join(
                t.spende.adresse.name for t in u.kategorieteile.all() if t.spende_id),
            u.bearbeitet_von,
            f"{timezone.localtime(u.bearbeitet_am):%d.%m.%Y}" if u.bearbeitet_am else "",
        ])  # fmt: skip
    antwort = HttpResponse("\ufeff" + puffer.getvalue(), content_type="text/csv; charset=utf-8")
    antwort["Content-Disposition"] = 'attachment; filename="kontoumsaetze.csv"'
    return antwort


def _konten_kopf(f: dict) -> dict:
    """Kontokarten, Gesamtstand und Verlaufsgrafik zur Auswahl (ein Konto, eine Bank, alle)."""
    from django.utils.safestring import mark_safe

    from apps.statistik import diagramme
    from apps.statistik.auswertung import Serie

    staende = konten.uebersicht()
    gewaehlt = [
        s for s in staende
        if (str(s.konto.pk) == f["konto"] if f["konto"]
            else not f["bank"] or str(s.konto.zugang_id or OHNE) == f["bank"])
    ]  # fmt: skip
    heute = timezone.localdate()
    bis = min(f["bis"] or heute, heute)
    von = f["von"] or bis - dt.timedelta(days=VERLAUF_TAGE)
    namen, werte = konten.verlauf([s.konto for s in gewaehlt], von, bis)
    titel = (f"Kontostand {gewaehlt[0].konto}" if len(gewaehlt) == 1
             else "Kontostand der gewählten Konten zusammen")  # fmt: skip
    svg = ""
    if namen:
        svg = diagramme.linien(namen, [Serie("Kontostand", [max(w, 0) for w in werte])],
                               f"{titel}, {von:%d.%m.%Y} bis {bis:%d.%m.%Y}", " €")  # fmt: skip
    banken = {}
    for s in staende:
        banken.setdefault(s.konto.zugang_id or OHNE, s.bank)
    return {
        "staende": staende,
        "gesamt": konten.gesamt(staende),
        "banken": sorted(banken.items(), key=lambda b: b[1].lower()),
        "auswahl_stand": konten.gesamt(gewaehlt),
        "verlauf": mark_safe(svg),  # noqa: S308 – SVG aus diagramme, Texte dort maskiert
        "nur_eingaenge": BankEinstellungen.laden().nur_eingaenge,
        "titel": titel,
        "von": von,
        "bis": bis,
    }


def _zeilen(params) -> str:
    wert = params.get("zeilen", "")
    return wert if wert in ZEILEN_WAHL else str(JE_SEITE)


@never_cache
@mit_umsaetzen
def umsaetze(request):
    # Filter am Konto merken: Nach „Als Spende“, „Übergehen“ usw. kommt man zur selben Auswahl
    # zurück. Nicht bei CSV-Export und Blättern (die tragen ihre Filter selbst mit).
    if not ("export" in request.GET or "seite" in request.GET):
        vorgaben = {"stand": "alle", "zeilen": str(JE_SEITE), "sort": "-datum"}
        umleiten = listen.filter_merken(request, "bank_umsaetze", FILTER, vorgaben)
        if umleiten:
            return umleiten
    liste, f = _gefiltert(request.GET)
    if request.GET.get("export") == "csv":
        return _als_csv(liste)
    f["zeilen"] = _zeilen(request.GET)
    je = ALLE_HOECHSTENS if f["zeilen"] == "alle" else int(f["zeilen"])
    # PayPal-Gebühren stehen bei ihrer Zahlung, nicht als eigene Zeile (ADR 0209) – außer man
    # sucht gezielt nach ihnen (Kategorie, Ausgänge, Suchwort). In den Summen zählen sie immer mit.
    eigene_zeilen = bool(f["kategorie"] or f["richtung"] == "aus" or f["q"])
    zeilen = liste if eigene_zeilen else liste.filter(gebuehr_zu__isnull=True)
    # Ebenso der Eingang, mit dem PayPal eine eigene Zahlung ausgleicht: Er steht bei der Zahlung
    # – außer man sucht (Kategorie, Suchwort) oder sieht nur Eingänge, wo die Zahlung fehlt.
    ausgleich_zeilen = bool(f["kategorie"] or f["q"] or f["richtung"] == "ein")
    if not ausgleich_zeilen:
        zeilen = zeilen.filter(ausgleich_zu__isnull=True)
    seite = Paginator(zeilen, je).get_page(request.GET.get("seite"))
    # Teile von Sammellastschriften nur für die angezeigten Zeilen zählen – ein Zählen über die
    # ganze Liste (GROUP BY) machte die Seite bei vielen Umsätzen sehr langsam
    teile = dict(
        Sammelteil.objects.filter(umsatz__in=[u.pk for u in seite])
        .values("umsatz").annotate(n=Count("pk")).values_list("umsatz", "n")
    )  # fmt: skip
    darf_sammel = (rollen.hat_recht(request.user, "spenden.erfassen")
                   and rollen.hat_recht(request.user, "adressen.bankdaten"))  # fmt: skip
    darf_spende = rollen.hat_recht(request.user, "spenden.erfassen")
    darf_lauf = darf_spende and rollen.hat_recht(request.user, "bank.lastschriften")
    laeufe = lastschrift_eingang.offene_laeufe() if darf_lauf else []
    vom_lauf = set(
        Sammelteil.objects.filter(umsatz__in=[u.pk for u in seite], posten__isnull=False)
        .values_list("umsatz", flat=True)
    ) if darf_lauf else set()  # fmt: skip
    darf_personen = personalkosten.darf(request.user)
    posten: dict[int, list] = {}
    if darf_personen:  # Personennamen nur für die, die Personal sehen dürfen (ADR 0201)
        from apps.bank.models import Personalposten

        for p in Personalposten.objects.filter(umsatz__in=[u.pk for u in seite]).select_related(
                "person"):  # fmt: skip
            posten.setdefault(p.umsatz_id, []).append(p)
    from apps.bank.models import Personalposten as _Posten

    # nur ob es welche gibt – für den Knopf „aufteilen“, auch ohne das Recht auf die Namen
    mit_personen = set(
        _Posten.objects.filter(umsatz__in=[u.pk for u in seite]).values_list("umsatz_id", flat=True)
    )
    kat_teile: dict[int, list] = {}
    for t in Kategorieteil.objects.filter(umsatz__in=[u.pk for u in seite]).select_related(
            "kategorie__ober", "spende__adresse"):  # fmt: skip
        kat_teile.setdefault(t.umsatz_id, []).append(t)
    belege: dict[int, list] = {}
    for b in Beleg.objects.filter(umsatz__in=[u.pk for u in seite]):
        belege.setdefault(b.umsatz_id, []).append(b)
    gebuehren: dict[int, list] = {}
    if not eigene_zeilen:
        for g in Umsatz.objects.filter(gebuehr_zu__in=[u.pk for u in seite]).order_by("pk"):
            gebuehren.setdefault(g.gebuehr_zu_id, []).append(g)
    ausgleiche: dict[int, list] = {}
    if not ausgleich_zeilen:
        for a in Umsatz.objects.filter(ausgleich_zu__in=[u.pk for u in seite]).order_by("pk"):
            a.art_text = ausgleich.art_text(a.buchungsart)
            ausgleiche.setdefault(a.ausgleich_zu_id, []).append(a)
    # aufgeteilte Umbuchung: wie viele Buchungen im anderen Konto dazugehören (ADR 0246)
    teile_zahl: dict[int, int] = {}
    verknuepft = [u.pk for u in seite if u.gegenbuchung_id]
    if verknuepft:
        for nr in Umsatz.objects.filter(gegenbuchung__in=verknuepft).values_list(
            "gegenbuchung_id", flat=True
        ):
            teile_zahl[nr] = teile_zahl.get(nr, 0) + 1
    for u in seite:
        u.weitere_teile = max(teile_zahl.get(u.pk, 0) - 1, 0)
        u.gebuehren_liste = gebuehren.get(u.pk, [])
        u.ausgleich_liste = ausgleiche.get(u.pk, [])
        # Mit Gebühr zeigt die Liste, was auf dem Konto angekommen ist; der gezahlte Betrag steht
        # darunter (ADR 0209, Nachtrag). Gespeichert bleibt die Zahlung mit dem vollen Betrag.
        u.angekommen = u.betrag + sum(g.betrag for g in u.gebuehren_liste)
        u.beleg_liste = belege.get(u.pk, [])
        u.personen = posten.get(u.pk, [])
        u.kategorie_teile = kat_teile.get(u.pk, [])
        # ganz auf Spender aufgeteilt: in der Liste eine Spende, nicht „keine Spende“
        u.nur_spenden = bool(u.kategorie_teile) and all(t.ist_spende for t in u.kategorie_teile)
        u.spender_fehlen = sum(1 for t in u.kategorie_teile if t.ist_spende and not t.spende_id)
        u.teile_anzahl = teile.get(u.pk, 0)
        u.sammel = (darf_sammel and (u.teile_anzahl or sammel.anzahl(u))) or u.pk in vom_lauf
        # Sammelbuchung eingereichter Lastschriften (ADR 0199, Schritt 3)
        u.lauf_passt = bool(laeufe and lastschrift_eingang.passende(u, laeufe))
        u.aufteilbar = not u.kategorie_teile and aufteilen.aufteilbar(
            u, sammelteile=bool(u.teile_anzahl), personen=u.pk in mit_personen)  # fmt: skip
        # bei vermutlichen Spenden: eindeutig – oder warum nicht
        if (darf_spende and len(seite) <= GRUND_HOECHSTENS and u.vermutlich
                and u.stand == Umsatz.Stand.OFFEN and not u.sammel
                and not u.lauf_passt):  # fmt: skip
            u.pruefung = bankspenden.pruefen_eindeutig(u)
    summen = liste.aggregate(s=Sum("betrag"), ein=Sum("betrag", filter=Q(betrag__gt=0)),
                             aus=Sum("betrag", filter=Q(betrag__lt=0)))  # fmt: skip
    abfrage = request.GET.copy()
    abfrage.pop("seite", None)
    abfrage["export"] = "csv"
    return render(request, "bank/umsaetze.html", {
        "seite": seite, "filter": f, "staende": Umsatz.Stand.choices,
        "zeilen_wahl": ZEILEN_WAHL, "kopf": _konten_kopf(f),
        "kategorien": kategorien.waehlbar(),
        "alle_kategorien": Kategorie.objects.select_related("ober"),
        "kategorie_summen": kategorien.summen(liste),
        "summe": summen["s"] or 0, "eingaenge": summen["ein"] or 0, "ausgaenge": summen["aus"] or 0,
        "export": abfrage.urlencode(),
        "offen": Umsatz.objects.filter(stand=Umsatz.Stand.OFFEN).count(),
        "abrufe": Abruf.objects.all()[:5],
        "meine": _meine(request),
        "verfuegbar": dienst.verfuegbar(),
        "darf_spende": darf_spende, "darf_personen": darf_personen,
        "hinweise": hinweise_stand.gemerkt() if darf_spende else None,
        "darf_adresse": rollen.hat_recht(request.user, "adressen.sehen"),
        "darf_kasse": (darf_kasse := rollen.hat_recht(request.user, "bank.kasse")),
        "abrechnungen_offen": len(einnahmen.vorschlaege()) if darf_kasse else 0,
    })  # fmt: skip


def _meine(request) -> list:
    """Die eigenen Zugänge für die Knöpfe „Abrufen“ mit dem Ergebnis des letzten Abrufs."""
    if not rollen.hat_recht(request.user, "bank.zugang"):
        return []
    meine = list(Bankzugang.objects.filter(benutzer=request.user))
    for z in meine:
        letzter = z.abrufe.exclude(stand=Abruf.Stand.LAEUFT).first()
        z.letzter_stand = letzter.stand if letzter else ""
        z.laeuft = z.abrufe.filter(stand=Abruf.Stand.LAEUFT).exists()
    return meine


@never_cache
@mit_umsaetzen
def konto_stand(request, pk):
    """Kontostand von Hand eintragen, wenn die Bank keinen liefert. Bei einem Konto ohne Bank:
    Name, Bestand und Kassensturz (nur mit dem Recht ``bank.kasse``)."""
    ohne_bank = Bankkonto.objects.filter(pk=pk, zugang__isnull=True).exists()
    if ohne_bank and not rollen.hat_recht(request.user, "bank.kasse"):
        raise PermissionDenied
    konto = get_object_or_404(Bankkonto.objects.select_related("zugang"), pk=pk)
    formular = KasseForm if konto.ohne_bank else KontostandForm
    form = formular(request.POST or None, instance=konto)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert." if konto.ohne_bank else "Kontostand gespeichert.")
        if konto.ohne_bank:
            return redirect("bank:konto_stand", pk=konto.pk)
        return redirect(f"{reverse('bank:umsaetze')}?stand=alle&konto={konto.pk}")
    return render(request, "bank/konto_stand.html", {
        "konto": konto, "form": form, "differenz": konten.differenz(konto),
        "errechnet": konten.stand_am(konto, konto.gezaehlt_am) if konto.gezaehlt_am else None,
    })  # fmt: skip


# --- Konten ohne Bank, z. B. die Barkasse (ADR 0204) -----------------------------------------


def _kasse(pk) -> Bankkonto:
    return get_object_or_404(kasse.konten(), pk=pk)


def _zur_kasse(konto) -> str:
    return f"{reverse('bank:umsaetze')}?stand=alle&konto={konto.pk}"


@never_cache
@mit_umsaetzen
@mit_kasse
def kassen(request):
    """Konten ohne Bank: Übersicht und neues Konto anlegen."""
    form = KasseForm(request.POST or None, initial={
        "stand_von_hand": 0, "stand_von_hand_am": timezone.localdate() - dt.timedelta(days=1),
    })  # fmt: skip
    if request.method == "POST" and "loeschen" in request.POST:
        try:
            kasse.entfernen(_kasse(request.POST["loeschen"]), request.user)
        except BankFehler as fehler:
            messages.error(request, str(fehler))
        else:
            messages.success(request, "Das Konto liegt im Papierkorb.")
        return redirect("bank:kassen")
    if request.method == "POST" and form.is_valid():
        konto = form.save()
        messages.success(request, f"Konto „{konto}“ angelegt.")
        return redirect("bank:kassen")
    heute = timezone.localdate()
    liste = [{"konto": k, "stand": konten.stand_am(k, heute), "differenz": konten.differenz(k),
              "buchungen": k.umsaetze.count()} for k in kasse.konten()]  # fmt: skip
    return render(request, "bank/kassen.html", {"liste": liste, "form": form})


@never_cache
@mit_umsaetzen
@mit_kasse
def kasse_einnahmen(request, pk):
    """Bestätigte Abrechnungen der Ausgabestellen in die Kasse buchen – nur auf Knopf."""
    konto = _kasse(pk)
    if request.method == "POST":
        nummer = request.POST.get("abrechnung", "")
        try:
            if not nummer.isdigit():
                raise BankFehler("Bitte eine Abrechnung wählen.")
            if "beiseite" in request.POST:
                einnahmen.beiseite(int(nummer))
                messages.success(request, "Diese Abrechnung wird hier nicht mehr vorgeschlagen.")
            else:
                neu = einnahmen.buchen(konto, int(nummer), _wer(request))
                messages.success(request, f"{len(neu)} Buchungen eingetragen.")
        except BankFehler as fehler:
            messages.error(request, str(fehler))
        return redirect("bank:kasse_einnahmen", pk=konto.pk)
    return render(request, "bank/kasse_einnahmen.html", {
        "konto": konto, "vorschlaege": einnahmen.vorschlaege(),
        "verfuegbar": einnahmen.verfuegbar(),
    })  # fmt: skip


def _buchung_speichern(request, form, konto, umsatz=None) -> bool:
    d = form.cleaned_data
    angaben = (d["datum"], form.betrag_mit_vorzeichen, d["name"], d["zweck"], _wer(request),
               d["kategorie"], d["umbuchung"])  # fmt: skip
    try:
        if umsatz is None:
            umsatz = kasse.buchen(konto, *angaben)
        else:
            kasse.aendern(umsatz, *angaben)
    except BankFehler as fehler:
        form.add_error(None, str(fehler))
        return False
    if d.get("beleg"):
        try:
            kasse.beleg_ablegen(umsatz, d["beleg"], _wer(request))
        except BankFehler as fehler:  # die Buchung steht; nur der Beleg fehlt
            messages.warning(request, f"Der Beleg wurde nicht abgelegt: {fehler}")
    return True


def _namen_adresse(request) -> str:
    """Wer das Adressbuch sehen darf, bekommt beim Tippen Namen daraus angeboten."""
    return reverse("bank:kasse_namen") if rollen.hat_recht(request.user, "adressen.sehen") else ""


@never_cache
@mit_umsaetzen
@mit_kasse
@rollen.recht_erforderlich("adressen.sehen")
def kasse_namen(request):
    """Vorschläge für „Von / An“: Namen aus dem Adressbuch als Einträge einer Auswahlliste."""
    from django.utils.html import format_html_join

    treffer = bankspenden.nach_namen(request.GET.get("name", ""), grenze=40, anfang=True)
    return HttpResponse(format_html_join("", '<option value="{}"></option>',
                                         ((a.name,) for a in treffer)))  # fmt: skip


@never_cache
@mit_umsaetzen
@mit_kasse
def kasse_buchung(request, pk):
    """Eine Buchung von Hand in ein Konto ohne Bank eintragen."""
    konto = _kasse(pk)
    form = BuchungForm(
        request.POST or None,
        request.FILES or None,
        konto=konto,
        namen_adresse=_namen_adresse(request),
    )
    if request.method == "POST" and form.is_valid() and _buchung_speichern(request, form, konto):
        messages.success(request, "Buchung eingetragen.")
        if "weitere" in request.POST:
            return redirect("bank:kasse_buchung", pk=konto.pk)
        return redirect(_zur_kasse(konto))
    return render(request, "bank/kasse_buchung.html", {
        "konto": konto, "form": form, "stand": konten.stand_am(konto, timezone.localdate()),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
@mit_kasse
def kasse_buchung_aendern(request, pk):
    """Eine von Hand eingetragene Buchung ändern (abgerufene Bankumsätze nie)."""
    eintrag = get_object_or_404(Umsatz, pk=pk, von_hand=True, konto__zugang__isnull=True,
                                konto__isnull=False)  # fmt: skip
    form = BuchungForm(
        request.POST or None,
        request.FILES or None,
        umsatz=eintrag,
        namen_adresse=_namen_adresse(request),
    )
    if (request.method == "POST" and form.is_valid()
            and _buchung_speichern(request, form, eintrag.konto, eintrag)):  # fmt: skip
        messages.success(request, "Buchung geändert.")
        # auf der Seite bleiben: sie speichert sofort (ADR 0145)
        return redirect("bank:kasse_buchung_aendern", pk=eintrag.pk)
    return render(request, "bank/kasse_buchung.html", {
        "konto": eintrag.konto, "form": form, "umsatz": eintrag, "belege": eintrag.belege.all(),
        "doch_offen": _doch_offen(eintrag), "zurueck": _zur_kasse(eintrag.konto),
        "loeschbar": ablauf.loeschbar(eintrag), "datev": _datev(request, eintrag),
        "datev_wahl": _datev_wahl(request, eintrag), "datev_umsatz": eintrag,
        "datev_zurueck": request.path,
        "teile": (teile := aufteilen.teile(eintrag)), "aufteilbar": aufteilen.aufteilbar(eintrag),
        "a": _aufteilen_maske(request, eintrag, teile, request.path),
        "spende_wege": _spende_wege(request, eintrag, request.path),
        "nur_spenden": aufteilen.nur_spenden(eintrag),
        **_personen_kontext(request, eintrag, request.path),
        **_gegenbuchung_kontext(eintrag, request.path),
    })  # fmt: skip


def _datev_wahl(request, eintrag):
    """Konten zur Wahl an der Buchung (ADR 0243): nur, wenn das Gegenkonto aus einer Kategorie
    oder vom Sammelkonto kommt und die Person die Umsätze bearbeiten darf; leere Liste = ohne
    Kontenliste (Eingabefeld). None = keine Wahl."""
    if not (
        rollen.hat_recht(request.user, "bank.datev")
        and rollen.hat_recht(request.user, "bank.umsaetze")
        and (not eintrag.von_hand or rollen.hat_recht(request.user, "bank.kasse"))
    ):
        return None
    from apps.bank import datev, datev_konten, datev_lernen

    if eintrag.kategorieteile.exists():  # aufgeteilt: die Konten kommen aus den Kategorien
        return None
    if not any(datev_lernen.waehlbar(z) for z in datev.fuer_umsatz(eintrag)):
        return None
    return datev_konten.auswahl()


def _datev(request, eintrag):
    """Wie die Buchung im DATEV-Export erscheint (ADR 0242) – nur mit dem Recht dafür."""
    if not rollen.hat_recht(request.user, "bank.datev"):
        return None
    from apps.bank import datev

    return datev.fuer_umsatz(eintrag)


@never_cache
@mit_umsaetzen
def beleg(request, pk):
    """Einen Beleg ansehen – wer die Kontoumsätze sieht, sieht auch die Belege."""
    from django.http import Http404

    from apps.core import privatdateien

    eintrag = get_object_or_404(Beleg.objects.select_related("umsatz"), pk=pk)
    inhalt = privatdateien.lesen(Beleg.ORDNER, eintrag.datei)
    if inhalt is None:
        raise Http404("Keine lesbare Datei.")
    tag = eintrag.umsatz.datum if eintrag.umsatz_id else eintrag.hochgeladen_am
    antwort = HttpResponse(inhalt, content_type=eintrag.datei_typ or "application/octet-stream")
    antwort["Content-Disposition"] = (
        f'inline; filename="beleg-{tag:%Y-%m-%d}-{eintrag.pk}.{eintrag.endung}"'
    )
    antwort["X-Content-Type-Options"] = "nosniff"
    return antwort


@require_POST
@mit_umsaetzen
@mit_kasse
def beleg_weg(request, pk):
    eintrag = get_object_or_404(Beleg.objects.select_related("umsatz"), pk=pk)
    umsatz_pk = eintrag.umsatz_id
    kasse.beleg_entfernen(eintrag, request.user)
    messages.success(request, "Der Beleg liegt im Papierkorb.")
    return redirect("bank:kasse_buchung_aendern", pk=umsatz_pk)


@never_cache
@mit_umsaetzen
@mit_kasse
def einlesen_waehlen(request):
    """Umsätze aus Datei einlesen: erst das Konto wählen (ADR 0264)."""
    from apps.bank import konten as bankkonten

    wahl = request.GET.get("konto", "")
    alle = list(bankkonten.geordnet())
    konto = next((k for k in alle if str(k.pk) == wahl), None) or (alle[0] if alle else None)
    if konto is None:
        messages.error(request, "Es gibt noch kein Konto.")
        return redirect("bank:umsaetze")
    return redirect("bank:kasse_import", pk=konto.pk)


VORSCHAU_SEKUNDEN = 2 * 60 * 60  # so lange bleibt eine angesehene Datei zum Übernehmen liegen


@never_cache
@mit_umsaetzen
@mit_kasse
def kasse_import(request, pk):
    """Umsätze aus einer Tabelle in ein gewähltes Konto einlesen: erst ansehen (mit Abgleich gegen
    die vorhandenen Umsätze), dann übernehmen (ADR 0204, 0264)."""
    from decimal import Decimal

    from apps.bank import datei
    from apps.bank import konten as bankkonten
    from apps.kunden import werte

    konto = get_object_or_404(Bankkonto, pk=pk)
    # Die Vorschau liegt im gemeinsamen Zwischenspeicher, nicht in der Sitzung: eine Datei seit
    # Kontoeröffnung hat schnell zehntausend Zeilen
    merk = f"bank-einlesen-{request.user.pk}-{konto.pk}"
    form = KasseImportForm()
    vorschau = None
    if request.method == "POST" and "uebernehmen" in request.POST:
        daten = cache.get(merk)
        if not daten:
            messages.error(request, "Bitte die Datei noch einmal hochladen.")
            return redirect("bank:kasse_import", pk=konto.pk)
        try:
            text = request.POST.get("anfangsbestand", "").strip() if konto.ohne_bank else ""
            anfang = werte.betrag(text) if text else None
        except werte.UngueltigerWert:
            messages.error(request, "Der Bestand vor der ersten Buchung ist nicht lesbar.")
            return redirect("bank:kasse_import", pk=konto.pk)
        nehmen = {int(n) for n in request.POST.getlist("nehmen") if n.isdigit()}
        e = datei.uebernehmen(konto, daten["zeilen"], _wer(request), daten.get("datei", ""),
                              nehmen, anfang)  # fmt: skip
        cache.delete(merk)
        teile = [f"{e.neu} Umsätze eingelesen", f"{e.vorhanden} waren schon vorhanden"]
        if e.fast_ausgelassen:
            teile.append(f"{e.fast_ausgelassen} fast gleiche ausgelassen")
        text = ", ".join(teile) + "."
        if e.einlesung and e.einlesung.anfang_gesetzt:
            text += " Der alte Stand ist eingetragen."
        if vergleich := datei.stand_vergleich(konto, daten.get("stand_ende", ""),
                                              daten.get("stand_ende_am", "")):  # fmt: skip
            am = f"{vergleich['am']:%d.%m.%Y}"
            if vergleich["differenz"]:
                text += (f" Achtung: Am {am} steht in der Datei ein Kontostand von "
                         f"{datei._euro(vergleich['datei'])}, bintafeln errechnet "
                         f"{datei._euro(vergleich['errechnet'])}.")  # fmt: skip
            else:
                text += f" Der Kontostand am {am} stimmt mit der Datei überein."
        if e.einlesung:
            text += (
                " Das Einlesen lässt sich auf der Seite „Umsätze aus Datei einlesen“ zurücknehmen."
            )
        messages.success(request, text)
        return redirect(_zur_kasse(konto))
    if request.method == "POST":
        form = KasseImportForm(request.POST, request.FILES)
        if form.is_valid():
            hochgeladen = form.cleaned_data["datei"]
            v = kasse.lesen(hochgeladen.name, hochgeladen.read())
            cache.set(merk, v.als_dict() | {"datei": hochgeladen.name[:200]}, VORSCHAU_SEKUNDEN)
            return redirect("bank:kasse_import", pk=konto.pk)
        cache.delete(merk)  # Fehler am Formular zeigen, nicht die alte Vorschau
    elif "neu" in request.GET:
        cache.delete(merk)
    daten = cache.get(merk)
    if daten:
        zeilen = [{**z, "nr": i, "datum": dt.date.fromisoformat(z["datum"]),
                   "betrag": Decimal(z["betrag"])}
                  for i, z in enumerate(daten["zeilen"])]  # fmt: skip
        treffer = datei.abgleichen(konto, daten["zeilen"])
        for z, t in zip(zeilen, treffer, strict=True):
            z["art"], z["treffer"] = t.art, t.umsatz
        gruppe = {art: [z for z in zeilen if z["art"] == art]
                  for art in (datei.NEU, datei.FAST, datei.VORHANDEN)}  # fmt: skip
        jahre: dict[int, dict[str, int]] = {}
        for z in zeilen:  # zur Kontrolle: was in welchem Jahr neu ist und was schon da
            jahr = jahre.setdefault(z["datum"].year, {datei.NEU: 0, datei.FAST: 0,
                                                      datei.VORHANDEN: 0})  # fmt: skip
            jahr[z["art"]] += 1
        vorschau = {
            "jahre": sorted(jahre.items()),
            "neu": gruppe[datei.NEU][:50],
            "fast": gruppe[datei.FAST][:200],
            "vorhanden": gruppe[datei.VORHANDEN][:50],
            "anzahl": {art: len(liste) for art, liste in gruppe.items()},
            "alle": len(zeilen),
            "fehler": daten["fehler"],
            "summe": sum((z["betrag"] for z in gruppe[datei.NEU]), Decimal("0.00")),
            "unbekannte_kategorien": daten["unbekannte_kategorien"],
            "anfangsbestand": daten["anfangsbestand"].replace(".", ","),
            "erster": min((z["datum"] for z in zeilen), default=None),
            "stand_ende": Decimal(daten["stand_ende"]) if daten.get("stand_ende") else None,
            "stand_ende_am": (
                dt.date.fromisoformat(daten["stand_ende_am"])
                if daten.get("stand_ende_am")
                else None
            ),  # fmt: skip
            "datei": daten.get("datei", ""),
        }
    return render(request, "bank/kasse_import.html", {
        "konto": konto, "form": form, "vorschau": vorschau, "konten": bankkonten.geordnet(),
        "einlesungen": datei.letzte(konto), "tage": datei.TAGE,
    })  # fmt: skip


@require_POST
@mit_umsaetzen
@mit_kasse
def einlesung_zuruecknehmen(request, pk):
    """Ein Einlesen als Ganzes zurücknehmen: alle seine Umsätze in den Papierkorb (ADR 0264)."""
    from apps.bank import datei
    from apps.bank.models import Einlesung

    einlesung = get_object_or_404(Einlesung, pk=pk)
    ziel = (reverse("bank:kasse_import", args=[einlesung.konto_id]) if einlesung.konto_id
            else reverse("bank:umsaetze"))  # fmt: skip
    try:
        anzahl = datei.zuruecknehmen(einlesung, request.user)
    except BankFehler as fehler:
        messages.error(request, str(fehler))
        return redirect(ziel)
    messages.success(request, f"{anzahl} eingelesene Umsätze liegen im Papierkorb; dort lässt sich "
                              "das Einlesen wiederherstellen.")  # fmt: skip
    return redirect(ziel)


@mit_umsaetzen
@mit_kasse
def einlesung_pruefen(request, pk):
    """Ein Einlesen prüfen (ADR 0264): Doppelte und Zahlungen mit Gebühr im Verwendungszweck –
    erst mit Anzahl und Liste ansehen, dann die angehakten in den Papierkorb bzw. berichtigen."""
    from apps.bank import datei
    from apps.bank.models import Einlesung

    einlesung = get_object_or_404(Einlesung, pk=pk)
    if request.method == "POST":
        nur = {int(w) for w in request.POST.getlist("umsatz") if w.isdigit()}
        if request.POST.get("aktion") == "gebuehren":
            anzahl = datei.gebuehren_nachtragen(einlesung, request.user.get_username(), nur)
            messages.success(request, f"Bei {anzahl} Zahlungen ist die Gebühr jetzt abgetrennt; "
                                      "Zahlung und Spende tragen den vollen Betrag.")  # fmt: skip
        else:
            weg, bleiben = datei.doppelte_entfernen(einlesung, request.user, nur)
            messages.success(request, f"{weg} doppelt eingelesene Umsätze liegen im Papierkorb; "
                                      "dort lassen sie sich wiederherstellen.")  # fmt: skip
            if bleiben:
                messages.warning(request, f"{bleiben} bleiben stehen, weil an ihnen schon eine "
                                          "Spende oder Zuordnung hängt.")  # fmt: skip
        return redirect("bank:einlesung_pruefen", pk=einlesung.pk)
    from apps.bank import ablauf

    doppelte = [(u, da, ablauf.loeschbar(u)) for u, da in datei.doppelte(einlesung)]
    gebuehren = datei.gebuehren_offen(einlesung)
    return render(request, "bank/einlesung_pruefen.html", {
        "e": einlesung, "doppelte": doppelte,
        "doppelte_moeglich": sum(1 for _, _, ok in doppelte if ok),
        "gebuehren": gebuehren,
        "gebuehren_moeglich": sum(1 for f in gebuehren if not f.hindernis),
    })  # fmt: skip


def _zurueck_zur_liste(adresse: str) -> str:
    """Eine mitgegebene Rücksprungadresse – nur, wenn sie in die Liste der Kontoumsätze führt."""
    liste = reverse("bank:umsaetze")
    return adresse if adresse == liste or adresse.startswith(liste + "?") else liste


def _zurueck_zum_umsatz(adresse: str, umsatz) -> str:
    """Rücksprung nur in die Liste oder auf die Seite „ändern“ dieses Umsatzes (abgerufen oder
    Barkasse), nie anderswohin."""
    buchung = reverse("bank:kasse_buchung_aendern", args=[umsatz.pk])
    aendern = reverse("bank:umsatz_aendern", args=[umsatz.pk])
    if adresse in (buchung, aendern) or adresse.startswith(aendern + "?"):
        return adresse
    return _zurueck_zur_liste(adresse)


def _zurueck(request) -> str:
    return _zurueck_zur_liste(request.POST.get("zurueck", ""))


def _spende_wege(request, eintrag, zurueck: str) -> str:
    """Rücksprungadresse für die Knöpfe „Als Spende übernehmen“ und „Auf mehrere Spender
    aufteilen“ auf der Seite einer Buchung – leer, wenn es sie dort nicht gibt: nur Einnahmen, die
    noch keine Spende sind, und nur für die, die Spenden erfassen dürfen. Nötig, weil eine
    Einnahme mit Kategorie (jede Barkassen-Buchung) in der Liste als „keine Spende“ gilt und dort
    keinen Knopf mehr hat."""
    if not rollen.hat_recht(request.user, "spenden.erfassen"):
        return ""
    if not (aufteilen.aufteilbar(eintrag) and bankspenden.moeglich(eintrag)):
        return ""
    return "" if eintrag.kategorieteile.exists() else zurueck


PERSONEN_ZEILEN_MAX = 40  # so viele Personen kann eine Sammelüberweisung haben


def _personen_zeilen(post) -> list[tuple[int, object]]:
    from apps.kunden import werte

    zeilen = []
    for i in range(PERSONEN_ZEILEN_MAX):
        person, text = post.get(f"person_{i}", ""), post.get(f"betrag_{i}", "").strip()
        if not person and not text:
            continue
        try:
            betrag = werte.betrag(text)
        except werte.UngueltigerWert:
            raise BankFehler(f"„{text}“ ist kein Betrag.") from None
        zeilen.append((int(person) if person.isdigit() else 0, betrag))
    return zeilen


@mit_umsaetzen
def personen_zuordnen(request, pk):
    """Einen Umsatz (Gehalt, Krankenkasse …) einer oder mehreren Personen zuordnen (ADR 0201)."""
    if not personalkosten.darf(request.user):
        raise PermissionDenied
    umsatz = get_object_or_404(Umsatz.objects.select_related("kategorie"), pk=pk)
    vorhanden = list(umsatz.personalposten.select_related("person"))
    herkunft = ""
    if request.method == "POST":
        zeilen: list = []
        try:
            zeilen = [] if request.POST.get("aufheben") else _personen_zeilen(request.POST)
            personalkosten.zuordnen(umsatz, zeilen, _wer(request))
        except BankFehler as fehler:
            messages.error(request, str(fehler))
        else:
            messages.success(request, "Zuordnung gespeichert." if zeilen
                             else "Zuordnung aufgehoben.")  # fmt: skip
            return redirect(_zurueck_zum_umsatz(request.POST.get("zurueck", ""), umsatz))
        wahl = list(zeilen)
    elif vorhanden:
        wahl = [(p.person_id, abs(p.betrag)) for p in vorhanden]
    else:
        vorschlag, herkunft = personalkosten.vorschlag(umsatz)
        wahl = [(p.pk, b) for p, b in vorschlag]
        if not wahl:
            wahl = [(None, abs(umsatz.betrag))]  # die erste Zeile mit dem ganzen Betrag
    leer = max(3, len(wahl) + 2)
    zeilen = [*wahl, *[(None, None)] * (min(leer, PERSONEN_ZEILEN_MAX) - len(wahl))]
    return render(request, "bank/personen_zuordnen.html", {
        "u": umsatz, "zeilen": zeilen, "herkunft": herkunft, "vorhanden": vorhanden,
        # nur ein vorgeschlagener ganzer Betrag rechnet mit; Gespeichertes bleibt, wie es ist
        "auto": request.method != "POST" and not vorhanden and len(wahl) == 1,
        "personen": personalkosten.personen(*[p.person_id for p in vorhanden]),
        "zuordenbar": personalkosten.zuordenbar(umsatz),
        "zurueck": request.GET.get("zurueck") or request.POST.get("zurueck", ""),
    })  # fmt: skip


def _kategorie_zeilen(post) -> list[tuple[int, object]]:
    from apps.kunden import werte

    zeilen = []
    for i in range(aufteilen.ZEILEN_MAX):
        kategorie, text = post.get(f"kategorie_{i}", ""), post.get(f"betrag_{i}", "").strip()
        if not kategorie and not text:
            continue
        try:
            betrag = werte.betrag(text)
        except werte.UngueltigerWert:
            raise BankFehler(f"„{text}“ ist kein Betrag.") from None
        wahl = aufteilen.SPENDE if kategorie == aufteilen.SPENDE else (
            int(kategorie) if kategorie.isdigit() else 0)  # fmt: skip
        zeilen.append((wahl, betrag))
    return zeilen


@never_cache
@mit_umsaetzen
def kategorien_aufteilen(request, pk):
    """Einen Umsatz auf mehrere Kategorien aufteilen (ADR 0247) – ein Teil kann eine Spende sein."""
    umsatz = get_object_or_404(Umsatz.objects.select_related("kategorie__ober"), pk=pk)
    vorhanden = aufteilen.teile(umsatz)
    zurueck = _zurueck_zum_umsatz(
        request.GET.get("zurueck") or request.POST.get("zurueck", ""), umsatz
    )
    darf_spende = rollen.hat_recht(request.user, "spenden.erfassen")
    if request.method == "POST":
        zeilen: list = []
        try:
            if not request.POST.get("aufheben"):
                zeilen = _kategorie_zeilen(request.POST)
            # Spendenteile anlegen, ändern oder wegnehmen darf nur, wer Spenden erfassen darf
            mit_spende = any(t.ist_spende for t in vorhanden) or any(
                k == aufteilen.SPENDE for k, _ in zeilen)  # fmt: skip
            if mit_spende and not darf_spende:
                raise BankFehler("Ein Teil dieses Umsatzes ist eine Spende. Das ändert nur, wer "
                                 "Spenden erfassen darf.")  # fmt: skip
            if zeilen:
                aufteilen.aufteilen(umsatz, zeilen, _wer(request), request.user)
            else:
                aufteilen.aufheben(umsatz, request.user)
        except BankFehler as fehler:
            messages.error(request, str(fehler))
        else:
            offen = aufteilen.offener_spendenteil(umsatz) if zeilen else None
            if offen is not None:
                messages.success(request, "Aufteilung gespeichert. Bitte wählen Sie jetzt, wer "
                                 "gespendet hat.")  # fmt: skip
                return redirect(_spender_waehlen(offen))
            if zeilen:
                messages.success(request, "Aufteilung gespeichert.")
            elif umsatz.kategorie_id:
                messages.success(request, "Aufteilung aufgehoben – der Umsatz steht jetzt nur in "
                                 f"„{umsatz.kategorie}“.")  # fmt: skip
            else:
                messages.success(request, "Aufteilung aufgehoben.")
            return redirect(zurueck)
        wahl = list(zeilen)
    else:
        wahl = None  # die gespeicherten Teile oder die bisherige Kategorie mit dem ganzen Betrag
    return render(request, "bank/kategorien_aufteilen.html", {
        "u": umsatz, "zurueck": zurueck, "aufteilbar": aufteilen.aufteilbar(umsatz),
        "a": _aufteilen_maske(request, umsatz, vorhanden, zurueck, wahl,
                              auto=request.method != "POST"),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def spender_aufteilen(request, pk):
    """Einen Eingang in einem Schritt auf mehrere Spender aufteilen: je Zeile Spender und Betrag,
    beim Speichern entstehen alle Spenden (``spender_teilen``)."""
    umsatz = get_object_or_404(Umsatz, pk=pk)
    zurueck = _zurueck_zum_umsatz(
        request.POST.get("zurueck") or request.GET.get("zurueck", ""), umsatz)  # fmt: skip
    moeglich = spender_teilen.moeglich(umsatz)
    zeilen, anzahl = [], spender_teilen.ZEILEN
    if request.method == "POST" and moeglich:
        try:
            zeilen = spender_teilen.lesen(request.POST)
            if request.POST.get("mehr"):
                anzahl = len(zeilen) + 5
            else:
                fehler = spender_teilen.pruefen(umsatz, zeilen)
                if not fehler:
                    fertig = spender_teilen.speichern(umsatz, zeilen, _wer(request), request.user)
                    messages.success(request, f"{umsatz.betrag:.2f} € ".replace(".", ",")
                                     + f"auf {len(fertig)} Spender aufgeteilt: "
                                     + ", ".join(z.adresse.name for z in fertig) + ".")  # fmt: skip
                    neue = [z.adresse.name for z in fertig if z.neu]
                    if neue:
                        messages.info(request, "Neu im Adressbuch: " + ", ".join(neue) + ".")
                    return redirect(zurueck)
                for text in fehler:
                    messages.error(request, text)
        except BankFehler as fehler:
            messages.error(request, str(fehler))
    anzahl = min(max(anzahl, len(zeilen)), spender_teilen.ZEILEN_MAX)
    zeilen += [spender_teilen.Zeile() for _ in range(anzahl - len(zeilen))]
    return render(request, "bank/spender_aufteilen.html", {
        "u": umsatz, "zurueck": zurueck, "moeglich": moeglich, "zeilen": zeilen,
        "mehr_moeglich": len(zeilen) < spender_teilen.ZEILEN_MAX,
    })  # fmt: skip


def _spender_waehlen(teil) -> str:
    """Die Seite „Als Spende“ für einen Spendenteil eines aufgeteilten Umsatzes."""
    return f"{reverse('bank:spende', args=[teil.umsatz_id])}?{urlencode({'teil': teil.pk})}"


def _personen_kontext(request, umsatz, zurueck: str) -> dict:
    """Für die Seiten „ändern“: die Aufteilung auf Personen (Gehalt, Krankenkasse – ADR 0201),
    nur bei einer Kategorie dafür und nur für die, die Personalkosten sehen dürfen."""
    if not (umsatz.kategorie_id and umsatz.kategorie.personen
            and personalkosten.darf(request.user)):  # fmt: skip
        return {"personen_zeigen": False}
    return {
        "personen_zeigen": True,
        "personen_zurueck": zurueck,
        "posten": list(umsatz.personalposten.select_related("person")),
    }


def _aufteilen_maske(request, umsatz, vorhanden, zurueck, wahl=None, auto=True) -> dict:
    """Was das Formular „Auf Kategorien aufteilen“ braucht – auf der eigenen Seite und auf den
    Seiten „ändern“. Ohne ``wahl``: die gespeicherten Teile, sonst die bisherige Kategorie mit dem
    ganzen Betrag. Jede Zeile: (Kategorie oder ``aufteilen.SPENDE``, Betrag, gespeicherter
    Spendenteil oder None)."""
    if wahl is None:
        zeilen = ([(aufteilen.SPENDE if t.ist_spende else t.kategorie_id, abs(t.betrag),
                    t if t.ist_spende else None) for t in vorhanden] if vorhanden
                  else [(umsatz.kategorie_id, abs(umsatz.betrag), None)])  # fmt: skip
    else:
        zeilen = [(k, b, None) for k, b in wahl]
    leer = max(3, len(zeilen) + 2)
    zeilen += [(None, None, None)] * (min(leer, aufteilen.ZEILEN_MAX) - len(zeilen))
    dazu = [t.kategorie for t in vorhanden if t.kategorie]
    waehlbar_liste = kategorien.waehlbar()
    waehlbar_liste += [k for k in dazu if k not in waehlbar_liste]
    hat_spende = any(t.ist_spende for t in vorhanden)
    darf_spende = rollen.hat_recht(request.user, "spenden.erfassen")
    for t in vorhanden:
        if t.ist_spende and t.spende_id is None:
            t.waehlen = _spender_waehlen(t)
    # nur der vorbelegte ganze Betrag rechnet mit; Gespeichertes bleibt, wie es ist
    return {"zeilen": zeilen, "vorhanden": vorhanden, "kategorien": waehlbar_liste,
            "auto": auto and not vorhanden, "zurueck": zurueck,
            # „Spende“ als Wahl: nur bei Eingängen und nur für die, die Spenden erfassen dürfen
            "spende_wahl": hat_spende or (darf_spende and umsatz.betrag > 0),
            # der kurze Weg für lauter Spenden: nur Spender und Betrag, ohne Kategorien
            "spender_seite": darf_spende and spender_teilen.moeglich(umsatz),
            "spende_gesperrt": hat_spende and not darf_spende,
            "spendenteile": [t for t in vorhanden if t.ist_spende], "darf_spende": darf_spende,
            "SPENDE": aufteilen.SPENDE}  # fmt: skip


@mit_umsaetzen
def personalkosten_liste(request):
    """Personalkosten je Person und Monat eines Jahres (ADR 0201)."""
    if not personalkosten.darf(request.user):
        raise PermissionDenied
    jahre = personalkosten.jahre()
    heute = timezone.localdate()
    jahr = int(request.GET["jahr"]) if request.GET.get("jahr", "").isdigit() else heute.year
    return render(request, "bank/personalkosten.html", {
        "jahr": jahr, "jahre": sorted({*jahre, heute.year}, reverse=True),
        "daten": personalkosten.uebersicht(jahr),
        "monate": ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov",
                   "Dez"],
        "kategorien": Kategorie.objects.filter(personen=True),
    })  # fmt: skip


def _gegenbuchung_kontext(eintrag, zurueck: str) -> dict:
    """Was der Abschnitt „Gegenbuchung“ einer Umbuchung braucht (ADR 0246)."""
    if not eintrag.umbuchung:
        return {}
    offen = not eintrag.gegenbuchung_id and not eintrag.gegenbuchung_extern
    mehrere = umbuchungen.teil_kandidaten(eintrag) if offen else []
    vorschlag = umbuchungen.teil_vorschlag(eintrag, mehrere)
    for k in mehrere:
        k.vorgeschlagen = k.pk in vorschlag
    return {
        "gegen_zeigen": True, "gegen_zurueck": zurueck,
        "gegen_wahl": [] if eintrag.gegenbuchung_id else umbuchungen.kandidaten(eintrag),
        # die andere Bank führt den Betrag in mehreren Buchungen (ADR 0246, Nachtrag)
        "gegen_mehrere": mehrere, "gegen_vorschlag": bool(vorschlag),
        "gegen_groessere": umbuchungen.groessere(eintrag) if offen else [],
        "gegen_teile": umbuchungen.teile(eintrag) if eintrag.gegenbuchung_id else [],
    }  # fmt: skip


@require_POST
@mit_umsaetzen
def gegenbuchung(request, pk):
    """Gegenbuchung einer Umbuchung von Hand wählen oder bestätigen, dass sie außerhalb von
    bintafeln liegt (ADR 0246)."""
    eintrag = get_object_or_404(Umsatz, pk=pk)
    zurueck = request.POST.get("zurueck", "")
    erlaubt = (reverse("bank:umsatz_aendern", args=[eintrag.pk]),
               reverse("bank:kasse_buchung_aendern", args=[eintrag.pk]))  # fmt: skip
    if not zurueck.startswith(erlaubt):
        zurueck = erlaubt[0]
    aktion = request.POST.get("aktion", "")
    try:
        if aktion == "waehlen":
            wert = request.POST.get("anderer", "")
            anderer = Umsatz.objects.filter(pk=wert).first() if wert.isdigit() else None
            if anderer is None:
                raise ValueError("Bitte eine Gegenbuchung wählen.")
            umbuchungen.verknuepfen(eintrag, anderer, _wer(request))
            messages.success(request, f"Mit der Buchung vom {anderer.datum:%d.%m.%Y} im Konto "
                                      f"„{anderer.konto_name}“ verknüpft.")  # fmt: skip
        elif aktion == "mehrere":
            nummern = [n for n in request.POST.getlist("teil") if n.isdigit()]
            andere = list(Umsatz.objects.filter(pk__in=nummern))
            umbuchungen.verknuepfen_mehrere(eintrag, andere, _wer(request))
            messages.success(request, f"Mit {len(andere)} Buchungen verknüpft.")
        elif aktion in ("extern", "nicht_extern"):
            umbuchungen.extern(eintrag, aktion == "extern", _wer(request))
            messages.success(request, "Gespeichert.")
        else:
            raise ValueError("Unbekannte Aktion.")
    except ValueError as fehler:
        messages.error(request, str(fehler))
    return redirect(zurueck)


@require_POST
@mit_umsaetzen
def kategorie_setzen(request, pk):
    """Kategorie eines Umsatzes setzen; mit ``alle_gleichen`` auch für alle weiteren vom selben
    Konto ohne Kategorie."""
    eintrag = get_object_or_404(Umsatz, pk=pk)
    if request.POST.get("alle_gleichen"):
        anzahl = kategorien.gleiche_setzen(eintrag, _wer(request))
        messages.success(request, f"{anzahl} weitere Umsätze als „{eintrag.kategorie}“ "
                         "eingeordnet.")  # fmt: skip
        return redirect(_zurueck(request))
    wert = request.POST.get("kategorie", "")
    if aufteilen.mit_spende(eintrag):
        messages.error(request, aufteilen.SPERRE)
        return redirect(_zurueck(request))
    if wert == umbuchungen.WAHL:
        if eintrag.stand == Umsatz.Stand.SPENDE:
            messages.error(request, "Ein als Spende übernommener Umsatz ist keine Umbuchung.")
            return redirect(_zurueck(request))
        anderer = umbuchungen.setzen(eintrag, _wer(request))
        if anderer is not None:
            messages.success(request, "Als Umbuchung gekennzeichnet – die Gegenbuchung im Konto "
                             f"„{anderer.konto.bezeichnung}“ vom {anderer.datum:%d.%m.%Y} "
                             "ebenso.")  # fmt: skip
        return redirect(_zurueck(request))
    kategorie = Kategorie.objects.filter(pk=wert).first() if wert.isdigit() else None
    if wert and kategorie is None:
        messages.error(request, "Diese Kategorie gibt es nicht mehr.")
        return redirect(_zurueck(request))
    if eintrag.umbuchung:
        umbuchungen.aufheben(eintrag, _wer(request))  # doch keine Umbuchung
    kategorien.setzen(eintrag, kategorie, _wer(request))
    if kategorie is not None:
        # gilt gleich für alle weiteren mit demselben Empfänger ohne Kategorie (änderbar)
        anzahl = kategorien.gleiche_setzen(eintrag, _wer(request))
        if anzahl:
            messages.success(request, f"Auch {anzahl} weitere{'r' if anzahl == 1 else ''} "
                             f"Umsatz{'' if anzahl == 1 else 'e'} mit demselben Empfänger als "
                             f"„{kategorie}“ eingeordnet; künftige bekommen sie beim Abruf von "
                             "selbst.")  # fmt: skip
    return redirect(_zurueck(request))


@require_POST
@mit_umsaetzen
def kategorie_neu(request):
    """Neue Kategorie gleich aus der Auswahl heraus (``static/js/suchwahl.js``): Antwort als JSON
    mit Wert und Text für das Auswahlfeld, sonst ``fehler`` mit dem Grund (mit Status 200 – eine
    abgelehnte Eingabe ist kein Fehler der Seite)."""
    try:
        neu = kategorien.neu_anlegen(request.POST.get("name", "")[:200])
    except ValueError as fehler:
        return JsonResponse({"fehler": str(fehler)})
    return JsonResponse({"wert": str(neu.pk), "text": neu.voll})


@require_POST
@mit_umsaetzen
def kategorien_sammeln(request):
    """Dieselbe Kategorie für alle angehakten Umsätze der Liste (``kategorien.viele_setzen``)."""
    wert = request.POST.get("kategorie", "")
    if wert == umbuchungen.WAHL:
        wahl, name = umbuchungen.WAHL, "Umbuchung"
    else:
        wahl = Kategorie.objects.filter(pk=wert).first() if wert.isdigit() else None
        if wahl is None:
            messages.error(request, "Bitte eine Kategorie wählen.")
            return redirect(_zurueck(request))
        name = wahl.voll
    ids = [i for i in request.POST.getlist("id") if i.isdigit()]
    if not ids:
        messages.error(request, "Bitte zuerst die Umsätze anhaken.")
        return redirect(_zurueck(request))
    umsaetze = Umsatz.objects.filter(pk__in=ids).order_by("pk")
    geaendert, ausgelassen = kategorien.viele_setzen(umsaetze, wahl, _wer(request))
    text = f"{geaendert} {'Umsatz' if geaendert == 1 else 'Umsätze'} als „{name}“ eingeordnet."
    if ausgelassen:
        gruende = ", ".join(f"{n} {grund}" for grund, n in ausgelassen.items())
        text += f" Ausgelassen: {gruende} – diese bitte einzeln über „ändern“."
    messages.success(request, text)
    return redirect(_zurueck(request))


@never_cache
@mit_umsaetzen
def kategorien_pflegen(request):
    """Die Kategorien der Tafel: anlegen, umbenennen, Reihenfolge, abschalten."""
    if request.method == "POST" and request.POST.get("aktion") == "alphabetisch":
        kategorien.alphabetisch_ordnen()
        messages.success(request, "Die Kategorien stehen jetzt alphabetisch.")
        return redirect("bank:kategorien")
    form = KategorieForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        neu = form.save()
        messages.success(request, f"Kategorie „{neu}“ angelegt.")
        return redirect("bank:kategorien")
    return render(request, "bank/kategorien.html", {
        "form": form,
        "liste": Kategorie.objects.select_related("ober").annotate(anzahl=Count("umsaetze"))
        .order_by("reihenfolge", "name"),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
def kategorie(request, pk):
    eintrag = get_object_or_404(Kategorie, pk=pk)
    if request.method == "POST" and request.POST.get("aktion") == "loeschen":
        from apps.core import papierkorb

        papierkorb.loeschen(request.user, "Kategorie der Kontoumsätze", eintrag.name, eintrag,
                            recht="bank.umsaetze")  # fmt: skip
        messages.success(request, f"Kategorie „{eintrag}“ liegt im Papierkorb; ihre Umsätze "
                         "sind jetzt ohne Kategorie.")  # fmt: skip
        return redirect("bank:kategorien")
    form = KategorieForm(request.POST or None, instance=eintrag)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert.")
        return redirect("bank:kategorie", pk=eintrag.pk)
    return render(request, "bank/kategorie.html", {
        "form": form, "k": eintrag, "anzahl": eintrag.umsaetze.count(),
    })  # fmt: skip


def _doch_offen(eintrag) -> bool:
    """Ob sich „Keine Spende“ an diesem Umsatz zurücknehmen lässt (nur Eingänge ohne Kategorie)."""
    return (eintrag.stand == Umsatz.Stand.UEBERGANGEN and eintrag.eingang
            and not eintrag.kategorie_id)  # fmt: skip


@never_cache
@mit_umsaetzen
def umsatz_aendern(request, pk):
    """Die Ändern-Seite eines abgerufenen Umsatzes – für jeden Umsatz, auch für Ausgänge: Kategorie
    wählen, „Keine Spende“ oder eine Gegenbuchung zurücknehmen. Was von der Bank kommt, bleibt
    unverändert."""
    eintrag = get_object_or_404(
        Umsatz.objects.select_related("konto", "kategorie", "spende__adresse"), pk=pk
    )
    zurueck = request.GET.get("zurueck", "")
    if not zurueck.startswith(reverse("bank:umsaetze")):
        zurueck = reverse("bank:umsaetze")
    return render(request, "bank/umsatz_aendern.html", {
        "u": eintrag, "zurueck": zurueck, "doch_offen": _doch_offen(eintrag),
        "kategorien": kategorien.waehlbar(), "loeschbar": ablauf.loeschbar(eintrag),
        "s": eintrag.spende, "buchungsart": ausgleich.art_text(eintrag.buchungsart),
        "darf_loesen": (bankspenden.loesbar(eintrag)
                        and rollen.hat_recht(request.user, "spenden.erfassen")),
        # wie in der Liste: eine übernommene Spende hat keine Kategorie
        "kategorie_waehlbar": not (eintrag.stand == Umsatz.Stand.SPENDE
                                   and not eintrag.kategorie_id),
        "teile": (teile := aufteilen.teile(eintrag)), "aufteilbar": aufteilen.aufteilbar(eintrag),
        "a": _aufteilen_maske(request, eintrag, teile,
                              f"{request.path}?{urlencode({'zurueck': zurueck})}"),
        "spende_wege": _spende_wege(request, eintrag,
                                    f"{request.path}?{urlencode({'zurueck': zurueck})}"),
        "nur_spenden": aufteilen.nur_spenden(eintrag),
        **_personen_kontext(request, eintrag, f"{request.path}?{urlencode({'zurueck': zurueck})}"),
        "datev": _datev(request, eintrag), "datev_wahl": _datev_wahl(request, eintrag),
        "datev_umsatz": eintrag,
        # nur die geprüfte Rückkehr-Adresse weiterreichen, nie die Abfrage aus dem Aufruf
        "datev_zurueck": f"{request.path}?{urlencode({'zurueck': zurueck})}",
        "belege": eintrag.belege.all(),
        "belege_zurueck": f"{request.path}?{urlencode({'zurueck': zurueck})}#belege",
        **_gegenbuchung_kontext(eintrag, f"{request.path}?{urlencode({'zurueck': zurueck})}"),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
def zuletzt(request):
    """Die zuletzt entschiedenen Eingänge – „keine Spende“ oder als Spende übernommen. Ein Irrtum
    lässt sich hier je Zeile zurücknehmen: Der Eingang ist danach wieder offen."""
    try:
        anzahl = int(request.GET.get("anzahl", ""))
    except ValueError:
        anzahl = 0
    if anzahl not in ablauf.ZULETZT_ANZAHLEN:
        anzahl = ablauf.ZULETZT_ANZAHLEN[0]
    return render(request, "bank/zuletzt.html", {
        "umsaetze": ablauf.zuletzt_entschieden(anzahl), "anzahl": anzahl,
        "anzahlen": ablauf.ZULETZT_ANZAHLEN,
        "darf_loesen": rollen.hat_recht(request.user, "spenden.erfassen"),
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


@require_POST
@mit_umsaetzen
def umsatz_loeschen(request, pk):
    """Einen Umsatz von Hand in den Papierkorb legen (z. B. eine doppelt gelistete Buchung)."""
    eintrag = get_object_or_404(Umsatz, pk=pk)
    if eintrag.von_hand and not rollen.hat_recht(request.user, "bank.kasse"):
        raise PermissionDenied  # von Hand Gebuchtes löscht nur, wer das Konto führen darf
    try:
        ablauf.loeschen_umsatz(eintrag, request.user)
    except BankFehler as fehler:
        messages.error(request, str(fehler))
    else:
        messages.success(request, "Die Buchung liegt im Papierkorb." if eintrag.von_hand else
                         "Der Umsatz liegt im Papierkorb. Nennt die Bank ihn beim "
                         "nächsten Abruf noch, steht er danach wieder in der Liste.")  # fmt: skip
    return redirect(_zurueck(request))


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def hinweise(request):
    """Die Hinweise auf eindeutige und doppelte Spenden neu prüfen – nachgeladen, weil das Prüfen
    bei vielen Umsätzen dauert; die Liste und das zuletzt gemerkte Ergebnis stehen schon vorher da
    (``apps/bank/hinweise.py``)."""
    return render(request, "bank/_hinweise.html", hinweise_stand.pruefen())


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def spenden_auswaehlen(request):
    """Alle offenen Eingänge mit „Spende“ im Verwendungszweck – oder mit ``?angehakt=1`` die in
    den Kontoumsätzen angehakten (``angehakte_als_spenden``): Spender je Zeile vorgewählt,
    angehakte auf einmal übernehmen (ADR 0197)."""
    darf_anlegen = rollen.hat_recht(request.user, "adressen.bearbeiten")
    nur = request.session.get(ANGEHAKT_SITZUNG) if request.GET.get("angehakt") else None
    zusatz = "?angehakt=1" if nur is not None else ""
    if request.method == "POST":
        wahl = {}
        for wert in request.POST.getlist("umsatz"):
            if wert.isdigit():
                ziel = request.POST.get(f"spender_{wert}", "")
                if ziel == auswahl.NEU or ziel.isdigit():
                    wahl[int(wert)] = ziel
        fertig, ausgelassen = auswahl.uebernehmen(wahl, _wer(request), darf_anlegen)
        hinweise_stand.veraltet()
        text = f"{fertig} Spende{'n' if fertig != 1 else ''} übernommen."
        if ausgelassen:
            text += (f" {ausgelassen} ausgelassen (inzwischen erledigt, mehrere gleiche Spenden "
                     "oder kein Recht, Adressen anzulegen) – bitte einzeln prüfen.")  # fmt: skip
        messages.success(request, text)
        return redirect(reverse("bank:spenden_auswaehlen") + zusatz)
    try:
        seite = max(int(request.GET.get("seite", "1")), 1)
    except ValueError:
        seite = 1
    zeilen, anzahl, sort = auswahl.zeilen(seite, request.GET.get("sort", ""), nur=nur)
    pruefen = [z for z in zeilen if not z.sicher]
    gruende = Counter(z.hinweis.split(" – ")[0].split(" (")[0] for z in pruefen if z.hinweis)
    return render(request, "bank/spenden_auswaehlen.html", {
        "sicher": [z for z in zeilen if z.sicher], "pruefen": pruefen,
        "gruende": gruende.most_common(), "zeilen": zeilen, "anzahl": anzahl, "seite": seite,
        "sort": sort, "sortierwahl": [("datum", "Datum"), ("betrag", "Betrag"),
                                      ("name", "Name laut Bank"), ("zweck", "Verwendungszweck"),
                                      ("spender", "Spender")],
        "neu": auswahl.NEU,
        "weiter": seite * auswahl.JE_SEITE < anzahl, "darf_anlegen": darf_anlegen,
        "summe": sum((z.umsatz.betrag for z in zeilen), 0),
        "angehakt": nur is not None, "angehakt_param": "&angehakt=1" if nur is not None else "",
    })  # fmt: skip


ANGEHAKT_SITZUNG = "bank_als_spenden"


@require_POST
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def angehakte_als_spenden(request):
    """Die in den Kontoumsätzen angehakten Umsätze auf die Seite „Spenden auswählen“ bringen –
    dort je Zeile mit vorgewähltem Spender, entschieden wird erst dort. Was keine offene Einnahme
    ist (Ausgabe, Umbuchung, schon zugeordnet), bleibt draußen."""
    pks = [int(w) for w in request.POST.getlist("id") if w.isdigit()]
    gueltig = list(auswahl.angehakte(pks).values_list("pk", flat=True))
    weg = len(set(pks)) - len(gueltig)
    if not gueltig:
        messages.error(request, "Unter den angehakten Umsätzen ist kein offener Eingang, der eine "
                       "Spende werden kann (Ausgaben, Umbuchungen und schon erledigte Umsätze "
                       "bleiben draußen).")  # fmt: skip
        return redirect(_zurueck(request))
    request.session[ANGEHAKT_SITZUNG] = gueltig
    if weg:
        messages.info(request, f"{weg} angehakte{'r' if weg == 1 else ''} Umsatz"
                      f"{'' if weg == 1 else 'e'} ausgelassen: keine offene Einnahme (Ausgabe, "
                      "Umbuchung oder schon erledigt).")  # fmt: skip
    return redirect(reverse("bank:spenden_auswaehlen") + "?angehakt=1")


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def doppelte_spenden(request):
    """Doppelte Spenden (aus dem Kontoumsatz und aus einem anderen Programm): erst ansehen, dann
    die angehakten zusammenführen (ADR 0196)."""
    paare = doppelte.paare()
    if request.method == "POST":
        gewaehlt = set(request.POST.getlist("paar"))
        anzahl = doppelte.zusammenfuehren(
            [p for p in paare if f"{p.weg.pk}-{p.bleibt.pk}" in gewaehlt], request.user
        )
        hinweise_stand.veraltet()
        messages.success(request, f"{anzahl} doppelte Spende{'n' if anzahl != 1 else ''} in den "
                                  "Papierkorb gelegt; die Kontoumsätze bleiben.")  # fmt: skip
        return redirect("bank:doppelte_spenden" if doppelte.paare() else "bank:umsaetze")
    return render(request, "bank/doppelte.html", {
        "paare": paare, "summe": sum((p.weg.betrag for p in paare), 0),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def spenden_ohne_umsatz(request):
    """Geldspenden ohne Kontoumsatz: je Spende der nächstliegende Umsatz und der Grund; zugeordnet
    wird nur, was angehakt ist (ADR 0196, Nachtrag)."""
    from apps.bank import ohne_umsatz

    wert = request.GET.get("jahr", "")
    jahr = int(wert) if wert.isdigit() and 1990 < int(wert) < 2200 else timezone.localdate().year
    zeilen = ohne_umsatz.zeilen(jahr)
    if request.method == "POST":
        gewaehlt = set(request.POST.getlist("paar"))
        anzahl = ohne_umsatz.zuordnen(
            [z for z in zeilen if z.wahl and z.wahl in gewaehlt], _wer(request)
        )
        hinweise_stand.veraltet()
        messages.success(request, f"{anzahl} Kontoumsatz zugeordnet." if anzahl == 1
                         else f"{anzahl} Kontoumsätze zugeordnet.")  # fmt: skip
        return redirect(f"{reverse('bank:spenden_ohne_umsatz')}?jahr={jahr}")
    jahre = sorted({d.year for d in Spende.objects.dates("datum", "year")} | {jahr}, reverse=True)
    return render(request, "bank/spenden_ohne_umsatz.html", {
        "zeilen": zeilen, "jahr": jahr, "jahre": jahre,
        "moeglich": sum(1 for z in zeilen if z.zuordnen),
        "summe": sum((z.spende.betrag for z in zeilen), 0),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def eindeutige(request):
    """Alle eindeutigen Spenden auf einmal: erst die Liste ansehen, dann die angehakten
    übernehmen (ADR 0194)."""
    paare = bankspenden.eindeutige()
    if request.method == "POST":
        gewaehlt = {int(w) for w in request.POST.getlist("umsatz") if w.isdigit()}
        anzahl = bankspenden.eindeutige_uebernehmen(
            [u for u, _ in paare if u.pk in gewaehlt], _wer(request)
        )
        hinweise_stand.veraltet()
        messages.success(request, f"{anzahl} Spende{'n' if anzahl != 1 else ''} übernommen.")
        return redirect("bank:eindeutige" if bankspenden.eindeutige(1) else "bank:umsaetze")
    paare, sort = listen.sortieren_liste(paare, request.GET.get("sort", ""), {
        "datum": lambda p: (p[0].datum, p[0].pk), "betrag": lambda p: p[0].betrag,
        "name": lambda p: p[0].name.lower(), "zweck": lambda p: p[0].zweck.lower(),
        "spender": lambda p: p[1].name.lower(),
    }, "datum")  # fmt: skip
    return render(request, "bank/eindeutige.html", {
        "paare": paare, "summe": sum((u.betrag for u, _ in paare), 0), "sort": sort,
        "automatisch": BankEinstellungen.laden().eindeutige_automatisch,
    })  # fmt: skip


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def sammellastschrift(request, pk):
    """Eine Sammellastschrift auf die Spenden-Abos aufteilen oder die Aufteilung zurücknehmen
    (ADR 0192). Zeigt Namen und Beträge der Abos, deshalb auch nur mit ``adressen.bankdaten`` –
    die Zuordnung zu eingereichten Lastschriften (ADR 0199) auch mit ``bank.lastschriften``."""
    bankdaten = rollen.hat_recht(request.user, "adressen.bankdaten")
    darf_lastschriften = rollen.hat_recht(request.user, "bank.lastschriften")
    if not (bankdaten or darf_lastschriften):
        raise PermissionDenied
    eintrag = get_object_or_404(Umsatz, pk=pk)
    if not bankdaten and not eintrag.teile.filter(posten__isnull=False).exists():
        raise PermissionDenied
    teile = list(eintrag.teile.select_related("spende", "posten__lauf"))
    if request.method == "POST" and teile:
        try:
            weg = sammel.zuruecknehmen(eintrag, request.user)
            messages.success(request, f"Die Aufteilung ist zurückgenommen ({weg} Spenden im "
                             "Papierkorb); der Umsatz ist wieder offen.")  # fmt: skip
            return redirect("bank:sammellastschrift" if bankdaten else "bank:umsaetze",
                            **({"pk": eintrag.pk} if bankdaten else {}))  # fmt: skip
        except BankFehler as fehler:
            messages.error(request, str(fehler))
    if teile:
        return render(request, "bank/sammellastschrift.html", {
            "u": eintrag, "teile": teile, "darf_lastschriften": darf_lastschriften,
            "lauf": next((t.posten.lauf for t in teile if t.posten_id), None),
        })  # fmt: skip
    if not bankspenden.moeglich(eintrag):
        messages.error(request, "Dieser Umsatz lässt sich nicht aufteilen.")
        return redirect("bank:umsaetze")
    monat = sammel.monat_lesen(eintrag, request.POST.get("monat"))
    liste = sammel.abos(monat)
    vorschlag = sammel.vorschlagen(eintrag, liste, monat)
    gewaehlt = vorschlag.gewaehlt
    rhythmen = sammel.gewaehlte_rhythmen(liste, gewaehlt)
    # anderer Monat gewählt: Der Vorschlag dieses Monats gilt, alte Haken zählen nicht mehr
    monat_neu = request.POST.get("monat_vorher", f"{monat:%Y-%m}") != f"{monat:%Y-%m}"
    if request.method == "POST" and not monat_neu:
        gewaehlt = sammel.wahl_lesen(request.POST.getlist("abo"))
        rhythmen = set(request.POST.getlist("rhythmus")) & set(sammel.RHYTHMEN)
        if rhythmen != set(request.POST.getlist("rhythmus_vorher")) - {""}:
            # anderer Rhythmus gewählt: genau dessen Abos anhaken
            gewaehlt = sammel.nach_rhythmus(liste, rhythmen)
        elif request.POST.get("aktion") == "aufteilen":
            try:
                neu, zugeordnet = sammel.aufteilen(eintrag, gewaehlt, _wer(request), monat)
                text = f"Aufgeteilt: {neu} Spenden angelegt"
                if zugeordnet:
                    text += f", {zugeordnet} schon vorhandene zugeordnet"
                messages.success(request, text + ".")
                return redirect("bank:sammellastschrift", pk=eintrag.pk)
            except BankFehler as fehler:
                messages.error(request, str(fehler))
    gesamt = sammel.summe(liste, gewaehlt)
    return render(request, "bank/sammellastschrift.html", {
        "u": eintrag, "abos": liste, "gewaehlt": gewaehlt, "summe": gesamt,
        "rhythmen": sammel.rhythmen(liste), "rhythmen_gewaehlt": rhythmen,
        "differenz": eintrag.betrag - gesamt, "anzahl": sammel.anzahl(eintrag),
        "vorschlag": vorschlag if request.method != "POST" or monat_neu else None,
        "monat": monat, "monate": sammel.monate(eintrag),
        "monat_anders": monat != eintrag.datum.replace(day=1),
        "lauf_passt": darf_lastschriften and lastschrift_eingang.passende(eintrag),
    })  # fmt: skip


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("bank.lastschriften")
@rollen.recht_erforderlich("spenden.erfassen")
def lastschriften_zuordnen(request, pk):
    """Die Sammelbuchung auf dem Konto den eingereichten Lastschriften zuordnen (ADR 0199,
    Schritt 3): Lauf wählen (vorgewählt ist der eine, der genau passt), prüfen, bestätigen."""
    le = lastschrift_eingang
    eintrag = get_object_or_404(Umsatz, pk=pk)
    if eintrag.teile.exists():
        return redirect("bank:sammellastschrift", pk=eintrag.pk)
    if not le.zuordenbar(eintrag) or not bankspenden.moeglich(eintrag):
        messages.error(request, "Dieser Umsatz lässt sich keinen Lastschriften zuordnen.")
        return redirect("bank:umsaetze")
    wahl = le.zur_wahl(eintrag)
    passend = le.passende(eintrag, wahl)
    nummer = request.POST.get("lauf") or request.GET.get("lauf") or ""
    gewaehlt = next((o for o in wahl if str(o.lauf.pk) == nummer), None)
    if gewaehlt is None and request.method == "GET":
        gewaehlt = passend[0] if len(passend) == 1 else wahl[0] if len(wahl) == 1 else None
    posten = list(le.offene_posten(gewaehlt.lauf)) if gewaehlt else []
    haken = {str(p.pk) for p in posten}
    if request.method == "POST":
        haken &= set(request.POST.getlist("posten"))
        if gewaehlt is None:
            messages.error(request, "Bitte zuerst den Lastschriftlauf wählen.")
        elif request.POST.get("aktion") == "zuordnen":
            try:
                neu, vorhanden, ohne = le.zuordnen(eintrag, gewaehlt.lauf, haken, _wer(request))
            except BankFehler as fehler:
                messages.error(request, str(fehler))
            else:
                text = f"Zugeordnet: {neu} Spenden angelegt"
                if vorhanden:
                    text += f", {vorhanden} schon vorhandene zugeordnet"
                if ohne:
                    text += f", {ohne} ohne Spende (Adresse nicht mehr im Adressbuch)"
                messages.success(request, text + ".")
                return redirect("bank:sammellastschrift", pk=eintrag.pk)
    for p in posten:
        p.angehakt = str(p.pk) in haken
    summe = sum((p.betrag for p in posten if p.angehakt), 0)
    return render(request, "bank/lastschriften_zuordnen.html", {
        "u": eintrag, "wahl": wahl, "passend": [o.lauf.pk for o in passend], "o": gewaehlt,
        "posten": posten, "angehakt": len(haken), "summe": summe,
        "differenz": eintrag.betrag - summe, "anzahl": sammel.anzahl(eintrag),
        "ohne_adresse": [p.name for p in posten if p.adresse_id is None],
    })  # fmt: skip


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def loesen(request, pk):
    """Eine Zuordnung nachträglich ändern: doch keine Spende (Spende in den Papierkorb) oder
    falsch zugeordnet (Spende bleibt). Der Umsatz ist danach wieder offen. Die Knöpfe stehen auf
    der Seite „Umsatz ändern“; ein Aufruf ohne POST führt dorthin."""
    eintrag = get_object_or_404(Umsatz.objects.select_related("spende__adresse"), pk=pk)
    if not bankspenden.loesbar(eintrag):
        messages.error(request, "Diesem Umsatz ist keine Spende zugeordnet.")
        return redirect("bank:umsaetze")
    if request.method == "POST":
        try:
            weg = request.POST.get("aktion") == "loeschen"
            bankspenden.loesen(eintrag, request.user, spende_loeschen=weg)
            messages.success(
                request,
                "Die Spende liegt im Papierkorb, der Umsatz ist wieder offen." if weg
                else "Die Zuordnung ist gelöst; die Spende steht weiter in der Spendenliste, "
                "der Umsatz ist wieder offen.",
            )  # fmt: skip
            if request.POST.get("weiter") == "neu":
                return redirect("bank:spende", pk=eintrag.pk)
            if request.POST.get("zurueck") == "zuletzt":
                return redirect(reverse("bank:zuletzt") + "?" + urlencode(
                    {"anzahl": request.POST.get("anzahl", "")}))  # fmt: skip
            return redirect(f"{reverse('bank:umsaetze')}?stand=alle&q={eintrag.name}")
        except BankFehler as fehler:
            messages.error(request, str(fehler))
    return redirect(reverse("bank:umsatz_aendern", args=[eintrag.pk]) + "#zuordnung")


@require_POST
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
@rollen.recht_erforderlich("adressen.bearbeiten")
def anschrift_eintragen(request, pk):
    """Die (geprüfte) Anschrift aus dem Verwendungszweck beim Spender eintragen – von der Seite
    der Spende aus, wenn der Umsatz schon zugeordnet ist."""
    eintrag = get_object_or_404(Umsatz.objects.select_related("spende__adresse"), pk=pk,
                                spende__isnull=False)  # fmt: skip
    if not request.POST.get("plz", "").strip() or not request.POST.get("ort", "").strip():
        messages.error(request, "Bitte Postleitzahl und Ort angeben.")
    else:
        bankspenden.anschrift_setzen(eintrag.spende.adresse, request.POST, _wer(request))
        messages.success(request, f"Anschrift bei {eintrag.spende.adresse.name} eingetragen.")
    return redirect(reverse("spenden:bearbeiten", args=[eintrag.spende_id]) + "#spender")


@never_cache
@mit_umsaetzen
@rollen.recht_erforderlich("spenden.erfassen")
def spende(request, pk):
    """Einen Eingang als Spende übernehmen: Spender wählen (Vorschläge, Suche, neu anlegen);
    gibt es die Spende vermutlich schon, den Umsatz ihr zuordnen statt eine zweite anzulegen."""
    eintrag = get_object_or_404(Umsatz, pk=pk)
    # zurück genau dorthin, wo man in der Liste war (Filter, Seite) – dort stellt der Browser die
    # Höhe wieder her; fällt die Zeile durch den neuen Stand weg, steht da die nächste
    # … oder auf die Seite dieser Buchung, wenn man von dort kam
    zurueck = _zurueck_zum_umsatz(request.GET.get("zurueck", ""), eintrag)
    # ein Spendenteil eines aufgeteilten Umsatzes (ADR 0247): nur dessen Betrag wird Spende
    teil = None
    if request.GET.get("teil"):
        teil = get_object_or_404(Kategorieteil, pk=request.GET["teil"] if
                                 request.GET["teil"].isdigit() else 0, umsatz=eintrag,
                                 ist_spende=True)  # fmt: skip
        zurueck = reverse("bank:kategorien_aufteilen", args=[eintrag.pk])
        if teil.spende_id:
            messages.error(request, "Zu diesem Teil ist schon ein Spender gewählt.")
            return redirect(zurueck)
    elif not bankspenden.moeglich(eintrag):
        messages.error(request, "Dieser Umsatz lässt sich nicht als Spende übernehmen.")
        return redirect(zurueck)
    betrag = teil.betrag if teil else eintrag.betrag

    def fertig():
        """Nach einem Spendenteil: zum nächsten ohne Spender, sonst zurück zur Aufteilung."""
        offen = aufteilen.offener_spendenteil(eintrag) if teil else None
        return redirect(_spender_waehlen(offen) if offen else zurueck)

    darf_anlegen = rollen.hat_recht(request.user, "adressen.bearbeiten")
    im_zweck = bankspenden.anschrift_im_zweck(eintrag.zweck)
    neu = NeueAdresseForm(
        request.POST if request.POST.get("aktion") == "neu" else None,
        initial=bankspenden.namensteile(eintrag.name)
        | (im_zweck or {})
        | {"email": bankspenden.email_vorschlag(eintrag)},
    )
    doppelt, gewaehlt, anschrift_frage, gewaehlt_frage = [], None, None, None
    if request.method == "POST":
        try:
            aktion = request.POST.get("aktion")
            if aktion == "zuordnen":
                vorhandene = get_object_or_404(Spende, pk=request.POST.get("spende") or 0)
                if teil:
                    bankspenden.teil_zuordnen(teil, vorhandene, _wer(request))
                else:
                    bankspenden.zuordnen(eintrag, vorhandene, _wer(request))
                messages.success(request, "Der Umsatz ist der vorhandenen Spende zugeordnet.")
                return fertig()
            if aktion == "neu":
                if not darf_anlegen:
                    raise PermissionDenied
                if neu.is_valid():
                    gewaehlt = neu.save()
            else:
                gewaehlt = Adresse.objects.filter(pk=request.POST.get("adresse") or 0).first()
                if not gewaehlt:
                    messages.error(request, "Bitte einen Spender wählen.")
                elif (titel := request.POST.get(f"titel_{gewaehlt.pk}", "").strip()[:50]) and (
                    darf_anlegen and not gewaehlt.titel
                ):
                    # Titel laut Bank ins Adressbuch übernehmen (nur wenn dort noch keiner steht)
                    gewaehlt.titel, gewaehlt.geaendert_von = titel, _wer(request)[:150]
                    gewaehlt.geaendert_am = timezone.now()
                    gewaehlt.save()
            # Im Verwendungszweck steht eine andere Anschrift als im Adressbuch: erst entscheiden
            if gewaehlt and aktion != "neu" and bankspenden.anschrift_weicht_ab(gewaehlt, im_zweck):
                wahl = request.POST.get("anschrift")
                if wahl == "uebernehmen" and darf_anlegen:
                    bankspenden.anschrift_setzen(gewaehlt, request.POST, _wer(request))
                elif wahl != "behalten":
                    anschrift_frage, gewaehlt_frage = im_zweck, gewaehlt
                    gewaehlt = None
            if gewaehlt:
                doppelt = (
                    []
                    if "trotzdem" in request.POST
                    else bankspenden.aehnliche(eintrag, gewaehlt, betrag)
                )
                if not doppelt:
                    hatte_email = bool(gewaehlt.email)
                    uebernehmen = bankspenden.teil_uebernehmen if teil else bankspenden.uebernehmen
                    uebernehmen(teil or eintrag, gewaehlt, _wer(request), email=aktion != "neu")
                    text = f"Als Spende von {gewaehlt.name} übernommen."
                    if gewaehlt.email and not hatte_email and aktion != "neu":
                        text += f" Die E-Mail-Adresse {gewaehlt.email} steht jetzt im Adressbuch."
                    messages.success(request, text)
                    return fertig()
        except BankFehler as fehler:
            messages.error(request, str(fehler))
            return redirect(zurueck)
    q = request.GET.get("q", "").strip()
    return render(request, "bank/spende.html", {
        "u": eintrag, "vorschlaege": bankspenden.vorschlaege(eintrag), "q": q,
        "treffer": [bankspenden.anzeigen(a) for a in bankspenden.nach_namen(q, 20)] if q else [],
        "neu": neu, "titel_bank": bankspenden.titel_laut_bank(eintrag.name),
        "darf_anlegen": darf_anlegen, "doppelt": doppelt,
        "gewaehlt": gewaehlt or gewaehlt_frage,
        "anschrift_frage": anschrift_frage, "zurueck": zurueck, "teil": teil, "betrag": betrag,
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
        "meine": _meine(request), "konten": konten.geordnet(),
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


# --- Lastschriften (ADR 0199) ----------------------------------------------------------------


@never_cache
@rollen.recht_erforderlich("bank.lastschriften")
def lastschriften(request):
    """Die Lastschriftläufe und der Weg zu neuen."""
    from apps.bank.models import Lastschriftlauf

    laeufe = list(Lastschriftlauf.objects.prefetch_related("posten__teil__umsatz")[:50])
    for lauf in laeufe:
        teile = [p.teil for p in lauf.posten.all() if hasattr(p, "teil")]
        lauf.eingang_am = min((t.umsatz.datum for t in teile), default=None)
        lauf.noch_offen = len(lauf.posten.all()) - len(teile)
    return render(request, "bank/lastschriften.html", {
        "laeufe": laeufe, "glaeubiger": BankEinstellungen.laden().glaeubiger_id,
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("bank.lastschriften")
def lastschriften_neu(request):
    """Zahler wählen (vorbelegt: fällige Spenden-Abos), Betrag und Zweck je Zahler – daraus
    entsteht ein Entwurf, der vor dem Einreichen noch einmal angezeigt wird."""
    from apps.bank import lastschriften as ls
    from apps.kunden import werte

    faellig = _tag(request.POST.get("faellig") or request.GET.get("faellig")) or (
        ls.faellig_vorschlag()
    )
    zeilen = ls.kandidaten(faellig)
    if request.method == "POST":
        posten = []
        fehler = []
        nach_pk = {z["bank"].pk: z for z in zeilen}
        for wert in request.POST.getlist("bank"):
            z = nach_pk.get(int(wert)) if wert.isdigit() else None
            if z is None:
                continue
            try:
                betrag = werte.betrag(request.POST.get(f"betrag_{wert}", ""))
            except werte.UngueltigerWert:
                betrag = None
            if not betrag:
                fehler.append(z["adresse"].name)
                continue
            posten.append({"bank": z["bank"], "betrag": betrag,
                           "zweck": request.POST.get(f"zweck_{wert}", "")})  # fmt: skip
        if fehler:
            messages.error(request, "Bitte einen Betrag eintragen für: " + ", ".join(fehler))
        else:
            try:
                lauf = ls.entwurf_anlegen(posten, faellig, _wer(request))
            except BankFehler as f:
                messages.error(request, str(f))
            else:
                return redirect("bank:lastschriftlauf", pk=lauf.pk)
    return render(request, "bank/lastschriften_neu.html", {
        "zeilen": zeilen, "faellig": faellig,
        "glaeubiger": BankEinstellungen.laden().glaeubiger_id,
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("bank.lastschriften")
def lastschriftlauf(request, pk):
    """Ein Lauf: Posten und Summe; Einreichen über den eigenen Bankzugang, Freigabe in der App,
    Stand. Jeder Lauf, der nicht gerade eingereicht wird, lässt sich in den Papierkorb legen –
    das löscht ihn nur in bintafeln, nie bei der Bank."""
    from apps.bank import lastschriften as ls
    from apps.bank.models import Lastschriftlauf
    from apps.core import papierkorb

    lauf = get_object_or_404(Lastschriftlauf, pk=pk)
    eigene = list(
        Bankkonto.objects.select_related("zugang")
        .filter(zugang__benutzer=request.user, zugang__stand=Bankzugang.Stand.FERTIG)
    )  # fmt: skip
    if request.method == "POST":
        aktion = request.POST.get("aktion")
        try:
            if aktion == "einreichen":
                konto = next((k for k in eigene if str(k.pk) == request.POST.get("konto")), None)
                if konto is None:
                    raise BankFehler("Bitte ein Konto Ihres Bankzugangs wählen.")
                ls.einreichen(lauf, konto.zugang, konto, _wer(request), request.POST.get("pin", ""))
            elif aktion == "standard":
                # nur ein eigenes Konto: Fremde Bankzugänge sieht und wählt hier niemand
                konto = next((k for k in eigene if str(k.pk) == request.POST.get("konto")), None)
                if konto is None:
                    raise BankFehler("Bitte ein Konto Ihres Bankzugangs wählen.")
                e = BankEinstellungen.laden()
                e.lastschrift_konto = konto
                e.save(update_fields=["lastschrift_konto"])
                messages.success(request, f"„{konto}“ ist jetzt Standardkonto für Lastschriften.")
            elif (
                aktion in ("freigegeben", "abbrechen")
                and lauf.zugang_id
                and (lauf.zugang.benutzer_id == request.user.pk)
            ):
                (ablauf.freigegeben if aktion == "freigegeben" else ablauf.abbrechen)(lauf.zugang)
            elif aktion == "verwerfen" and lauf.stand != Lastschriftlauf.Stand.LAEUFT:
                if lastschrift_eingang.zugeordnet(lauf):
                    raise BankFehler("Diesem Lauf ist schon ein Kontoumsatz zugeordnet. Bitte "
                                     "zuerst dort die Aufteilung zurücknehmen.")  # fmt: skip
                papierkorb.loeschen(request.user, "Lastschriftlauf", str(lauf), lauf,
                                    recht="bank.lastschriften")  # fmt: skip
                messages.success(request, f"„{lauf}“ in den Papierkorb gelegt.")
                return redirect("bank:lastschriften")
        except BankFehler as f:
            messages.error(request, str(f))
        return redirect("bank:lastschriftlauf", pk=lauf.pk)
    s = ls.fortschreiben(lauf)
    darf_umsaetze = rollen.hat_recht(request.user, "bank.umsaetze") and rollen.hat_recht(
        request.user, "spenden.erfassen"
    )
    eingereicht = lauf.stand == Lastschriftlauf.Stand.EINGEREICHT
    return render(request, "bank/lastschriftlauf.html", {
        "darf_umsaetze": darf_umsaetze,
        "zugeordnet": (zugeordnet := lastschrift_eingang.zugeordnet(lauf)),
        "eingaenge": lastschrift_eingang.eingaenge_zum(lauf) if eingereicht else [],
        "offen": lastschrift_eingang.offene_posten(lauf).count() if zugeordnet else 0,
        "lauf": lauf, "posten": lauf.posten.select_related("teil"), "konten": eigene, "s": s,
        "standard_konto": BankEinstellungen.laden().lastschrift_konto_id,
        "eigener_zugang": lauf.zugang_id and lauf.zugang.benutzer_id == request.user.pk,
    })  # fmt: skip
