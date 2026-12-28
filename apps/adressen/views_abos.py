"""Dauerspender: Übersicht nach Rhythmus und Einlesen der Excel-Listen (ADR 0272)."""

import datetime as dt
import io
from decimal import Decimal

from django.contrib import messages
from django.core import signing
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.adressen import abos
from apps.adressen.models import AboAbschnitt, AboZeitraum, AdressEinstellungen
from apps.core import listenexport
from apps.konten import rollen

SALZ = "adressen.dauerspender"
GILT = 2 * 60 * 60  # so lange darf die Vorschau offen stehen
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]  # fmt: skip


def _euro(betrag) -> str:
    return f"{betrag:.2f}".replace(".", ",") + " €"


def _monat(request) -> dt.date:
    heute = timezone.localdate()
    try:
        return dt.date(int(request.GET.get("jahr") or heute.year),
                       int(request.GET.get("monat") or heute.month), 1)  # fmt: skip
    except ValueError:
        return heute.replace(day=1)


@never_cache
@rollen.recht_erforderlich("adressen.bankdaten")
def uebersicht(request):
    """Wer im gewählten Monat ein Spenden-Abo hat – getrennt nach Rhythmus."""
    monat = _monat(request)
    gruppen = abos.uebersicht(monat)
    if request.GET.get("aktion"):
        ziel = io.StringIO()
        schreiber = listenexport.schreiber(ziel)
        schreiber.writerow(
            ["Rhythmus", "Nummer", "Nachname", "Vorname", "Betrag", "Seit", "Letzte Zahlung"]
        )
        for g in gruppen:
            for b in g["zeilen"]:
                schreiber.writerow([
                    g["name"], b.adresse.nummer_anzeige, b.nachname, b.vorname, _euro(b.betrag),
                    f"{b.seit:%m.%Y}" if b.seit else "", f"{b.bis:%m.%Y}" if b.bis else "",
                ])  # fmt: skip
        titel = f"Dauerspender {MONATE[monat.month - 1]} {monat.year}"
        return listenexport.ausliefern(request, titel, f"dauerspender-{monat:%Y-%m}",
                                       ziel.getvalue(), weiter=request.path)  # fmt: skip
    erstes = AboAbschnitt.objects.order_by("von").values_list("von", flat=True).first()
    heute = timezone.localdate()
    jahre = range(min(erstes.year if erstes else heute.year, monat.year),
                  max(heute.year, monat.year) + 2)  # fmt: skip
    return render(request, "adressen/dauerspender.html", {
        "gruppen": gruppen, "monat": monat, "monate": list(enumerate(MONATE, 1)),
        "jahre": jahre, "monatsname": MONATE[monat.month - 1],
        "anzahl": sum(len(g["zeilen"]) for g in gruppen),
        "leer": request.GET.get("leer", ""),
    })  # fmt: skip


# --- Einlesen -------------------------------------------------------------------------------------


def _packen(liste: abos.Liste) -> str:
    return signing.dumps({
        "jahr": liste.jahr,
        "zeilen": [[z.blatt, z.rhythmus, z.name, z.laeuft,
                    [[v.isoformat(), b.isoformat(), str(w) if w else ""] for v, b, w in z.stuecke]]
                   for z in liste.zeilen],
    }, salt=SALZ, compress=True)  # fmt: skip


def _auspacken(text: str) -> abos.Liste:
    try:
        daten = signing.loads(text, salt=SALZ, max_age=GILT)
    except signing.BadSignature as fehler:
        raise abos.Fehler("Die Vorschau ist abgelaufen. Bitte die Datei noch einmal "
                          "einlesen.") from fehler  # fmt: skip
    zeilen = [
        abos.Zeile(blatt, rhythmus, name, [
            (dt.date.fromisoformat(v), dt.date.fromisoformat(b), Decimal(w) if w else None)
            for v, b, w in stuecke
        ], laeuft=laeuft)
        for blatt, rhythmus, name, laeuft, stuecke in daten["zeilen"]
    ]  # fmt: skip
    return abos.Liste(daten["jahr"], zeilen, [])


def _spanne(von: dt.date, bis: dt.date) -> str:
    if (von.year, von.month) == (bis.year, bis.month):
        return f"{MONATE[von.month - 1]} {von.year}"
    return f"{MONATE[von.month - 1]} bis {MONATE[bis.month - 1]} {bis.year}"


def _beschreiben(liste: abos.Liste) -> None:
    """Text je Zeile für die Vorschau."""
    for nummer, z in enumerate(liste.zeilen):
        z.nummer = nummer
        z.rhythmus_name = abos.NAMEN[z.rhythmus]
        z.verlauf = [f"{_spanne(v, b)}: {_euro(w)}" for v, b, w in z.stuecke if w]
        z.merkmale = []
        if z.spaeter_begonnen:
            z.merkmale.append(f"beginnt {MONATE[z.erste.month - 1]}")
        if not z.laeuft:
            z.merkmale.append(f"endet {MONATE[z.letzte.month - 1]}")
        if z.wechsel:
            z.merkmale.append("Betrag wechselt")
        if z.luecke:
            z.merkmale.append("mit Unterbrechung")


def _vorschau(request, liste: abos.Liste, einzugstag: int, wahl=None, kein_abo=None):
    abos.zuordnen(liste)
    _beschreiben(liste)
    for z in liste.zeilen:
        z.gewaehlt = wahl.get(z.nummer) if wahl is not None else z.vorwahl
    # dieselbe Adresse bei mehreren Zeilen desselben Blatts: jede kennzeichnen und die anderen
    # nennen (auf verschiedenen Blättern ist sie erlaubt – je Rhythmus ein Abo)
    doppelt = abos.doppelt_gewaehlt(liste, {z.nummer: z.gewaehlt for z in liste.zeilen
                                            if z.gewaehlt})  # fmt: skip
    je_adresse: dict[int, list] = {}
    for z in liste.zeilen:
        if z.gewaehlt:
            je_adresse.setdefault(z.gewaehlt, []).append(z)
    for z in liste.zeilen:
        z.doppelt = [f"{liste.zeilen[n].name} ({liste.zeilen[n].rhythmus_name})"
                     for n in doppelt.get(z.nummer, [])]  # fmt: skip
        z.auch = [a.rhythmus_name for a in je_adresse.get(z.gewaehlt, [])
                  if a is not z and a.rhythmus != z.rhythmus]  # fmt: skip
    fehlen = abos.nicht_in_der_liste(liste, {z.gewaehlt for z in liste.zeilen if z.gewaehlt})
    for b in fehlen:
        b.haken = kein_abo is None or b.pk in kein_abo
        staende = b.abos_im_monat(liste.bis) or next(
            (s for s in (b.abos_im_monat(m) for m in abos._monate(liste.von, liste.bis)) if s), []
        )
        b.stand_text = "; ".join(f"{abos.NAMEN.get(r, r)}, {_euro(w)}" for r, w in staende)
    return render(request, "adressen/dauerspender_einlesen.html", {
        "liste": liste, "daten": _packen(liste), "fehlen": fehlen, "einzugstag": einzugstag,
        "alle_streichen": all(b.haken for b in fehlen),
        "zeitraum": _spanne(liste.von, liste.bis),
        "offen": sum(1 for z in liste.zeilen if not z.gewaehlt),
        "doppelt": sum(1 for z in liste.zeilen if z.doppelt),
        "doppelt_erste": next((z.nummer for z in liste.zeilen if z.doppelt), None),
        "blaetter": [(abos.NAMEN[r], sum(1 for z in liste.zeilen if z.rhythmus == r))
                     for r in abos.RHYTHMEN if any(z.rhythmus == r for z in liste.zeilen)],
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("adressen.bankdaten")
def einlesen(request):
    """Excel-Liste der Dauerspender: erst ansehen und zuordnen, dann eintragen."""
    einstellungen = AdressEinstellungen.laden()
    if request.method != "POST":
        vorhanden = abos.mit_abo()
        for b in vorhanden:
            teile = ([f"{abos.NAMEN.get(b.abo, b.abo)}, {_euro(b.abo_betrag)}"]
                     if b.abo and b.abo_betrag else [])  # fmt: skip
            teile += [f"{w['name']}, {_euro(w['betrag'])}" for w in abos.weitere(b)
                      if w["bis"] is None]  # fmt: skip
            b.stand_text = "; ".join(teile) or "kein laufendes Abo"
            jahre = {j for a in b.abo_abschnitte.all() for j in range(a.von.year, a.bis.year + 1)}
            b.jahre_text = ", ".join(str(j) for j in sorted(jahre)) or "–"
        return render(request, "adressen/dauerspender_einlesen.html", {
            "einzugstag": einstellungen.abo_einzugstag, "vorhanden": vorhanden,
            "zeitraeume": [_spanne(von, bis) for von, bis in AboZeitraum.spannen()],
        })  # fmt: skip
    try:
        einzugstag = int(request.POST.get("einzugstag") or einstellungen.abo_einzugstag)
        if not 1 <= einzugstag <= 28:
            raise ValueError
    except ValueError:
        messages.error(request, "Der Tag der Abbuchung muss zwischen 1 und 28 liegen.")
        return redirect("adressen:dauerspender_einlesen")
    try:
        if "daten" not in request.POST:
            datei = request.FILES.get("datei")
            if datei is None:
                raise abos.Fehler("Bitte eine Excel-Datei wählen.")
            if datei.size > abos.HOECHSTENS:
                raise abos.Fehler("Die Datei ist zu groß (höchstens 5 MB).")
            liste = abos.lesen(datei.read())
            if einzugstag != einstellungen.abo_einzugstag:
                einstellungen.abo_einzugstag = einzugstag
                einstellungen.save()
            for hinweis in liste.hinweise:
                messages.warning(request, hinweis)
            return _vorschau(request, liste, einzugstag)
        liste = _auspacken(request.POST["daten"])
        wahl = {n: int(pk) for n in range(len(liste.zeilen))
                if (pk := request.POST.get(f"adresse_{n}", "")).isdigit()}  # fmt: skip
        kein_abo = {int(pk) for pk in request.POST.getlist("kein_abo") if pk.isdigit()}
        try:
            zahlen = abos.uebernehmen(liste, wahl, kein_abo, request.user.get_username(),
                                      einzugstag)  # fmt: skip
        except abos.Fehler as fehler:
            messages.error(request, str(fehler))
            return _vorschau(request, liste, einzugstag, wahl, kein_abo)
    except abos.Fehler as fehler:
        messages.error(request, str(fehler))
        return redirect("adressen:dauerspender_einlesen")
    text = (f"{zahlen['eingetragen']} Spenden-Abos für {_spanne(liste.von, liste.bis)} "
            "eingetragen")  # fmt: skip
    if zahlen["kein_abo"]:
        text += f", bei {zahlen['kein_abo']} für diesen Zeitraum „kein Abo“ vermerkt"
    if zahlen["gestrichen"]:
        text += f" ({zahlen['gestrichen']} Abos gestrichen)"
    ohne = len(liste.zeilen) - len(wahl)
    messages.success(request, text + ".")
    if ohne:
        messages.warning(request, f"{ohne} Zeilen der Liste sind keiner Adresse zugeordnet und "
                         "wurden nicht eingetragen.")  # fmt: skip
    return redirect(_ziel(liste))


def _ziel(liste: abos.Liste) -> str:
    return f"{reverse('adressen:dauerspender')}?monat={liste.bis.month}&jahr={liste.bis.year}"


@require_POST
@rollen.recht_erforderlich("adressen.bankdaten")
def austragen(request):
    """Neu anfangen: bei den angehakten Adressen das Spenden-Abo samt eingelesenem Verlauf
    herausnehmen (IBAN und Mandat bleiben)."""
    pks = {int(pk) for pk in request.POST.getlist("bank") if pk.isdigit()}
    if not pks:
        messages.error(request, "Bitte zuerst anhaken, wessen Abo ausgetragen werden soll.")
    else:
        zahl = abos.austragen(pks, request.user.get_username())
        text = (f"{zahl} Spenden-Abo{'s' if zahl != 1 else ''} ausgetragen. "
                "IBAN und Mandat sind geblieben.")  # fmt: skip
        if not AboZeitraum.objects.exists() and not abos.mit_abo():
            text += " Es ist nichts mehr eingetragen – Sie können die Listen neu einlesen."
        messages.success(request, text)
    return redirect("adressen:dauerspender_einlesen")
