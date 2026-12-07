import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.core import listen, papierkorb
from apps.gebaeude import ablauf
from apps.gebaeude.forms import (
    BatterieWarnungForm,
    EnergieForm,
    GeraetFormSet,
    HeizungVorgabenForm,
    TuerfreigabeForm,
    VorheizenEinstellungenForm,
)
from apps.gebaeude.models import Abschnitt, GebaeudeEinstellungen, Geraet
from apps.konten import rollen
from apps.konten.views import nicht_in_demo

SCHLUESSEL_KOPF = "X-Gebaeude-Schluessel"
SITZUNG = "gebaeude_schluessel"  # der neue Schlüssel, einmal zum Abschreiben
TUER_EINGABE = "gebaeude_tuer_eingabe"  # abgelehnte Eingabe der Türfreigabe, zum Berichtigen


@never_cache
@rollen.recht_erforderlich("gebaeude.sehen")
def batterien(request):
    """Ladestand der Batterien als Kacheln mit Balken, angeordnet wie eingerichtet – oder die
    schwächste zuerst (gemerkt am Konto)."""
    if umleitung := listen.filter_merken(request, "gebaeude-batterien", ["sortierung"]):
        return umleitung
    schwach = request.GET.get("sortierung") == "schwach"
    kontext = {
        "bloecke": ablauf.batterien(schwaechste_zuerst=schwach),
        "schwach": schwach,
        "warnungen": ablauf.batterie_warnungen(),
        "grenze": GebaeudeEinstellungen.laden().warnen_unter,
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf": _rechte(request.user),
    }
    vorlage = "gebaeude/_batterien.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/batterien.html", kontext)


@never_cache
@rollen.recht_erforderlich("gebaeude.batterie_warnung")
def batterie_eule(request):
    """Die Eule der Batteriewarnung in der Kopfzeile (ADR 0219); fragt jede Minute nach."""
    e = GebaeudeEinstellungen.laden()
    return render(request, "gebaeude/_batterie_eule.html", {
        "warnungen": ablauf.batterie_warnungen(request.user),
        "grenze": e.warnen_unter, "tage": e.erinnern_nach,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("gebaeude.batterie_warnung")
def batterie_gelesen(request):
    """„Gelesen“: Ruhe für die gezeigten Warnungen, bis die eingestellten Tage um sind."""
    ablauf.batterie_gelesen(request.user, request.POST.getlist("warnung"))
    if request.headers.get("HX-Request"):
        return batterie_eule(request)
    return redirect("gebaeude:batterien" if rollen.hat_recht(request.user, "gebaeude.sehen")
                    else "core:start")  # fmt: skip


@never_cache
@rollen.recht_erforderlich("gebaeude.fenster", "gebaeude.sehen")
def fenster(request):
    """Alle Fenster und Türen als Bilder: zu grün, offen rot (ADR 0228); angeordnet wie
    eingerichtet, erneuert sich alle 30 Sekunden."""
    bloecke = ablauf.fenster()
    alle = [g for b in bloecke for g in b.geraete]
    kontext = {
        "bloecke": bloecke,
        "offen": [g for g in alle if g.stand == "offen"],
        "unbekannt": sum(g.stand == "unbekannt" for g in alle),
        "anzahl": len(alle),
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf": _rechte(request.user),
    }
    vorlage = "gebaeude/_fenster.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/fenster.html", kontext)


@never_cache
@rollen.recht_erforderlich("gebaeude.sehen")
def heizung(request):
    """Heizkörper zum Stellen (Temperatur, Vorgaben, wärmer/kälter) und zugehörige Schalter wie
    die Komfortschaltung (ADR 0229); erneuert sich alle 30 Sekunden."""
    darf = _rechte(request.user)
    bloecke = ablauf.heizung()
    for g in (g for b in bloecke for g in b.geraete):  # Tasten wie die Schranke: Recht „sehen“
        g.darf_schalten = g.schaltbar and darf[_recht_zum_schalten(g)]
    kontext = {
        "bloecke": bloecke,
        "vorgaben": ablauf.vorgaben(),
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf": darf,
        "von": ablauf.GRAD_VON, "bis": ablauf.GRAD_BIS,
    }  # fmt: skip
    vorlage = "gebaeude/_heizung.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/heizung.html", kontext)


@never_cache
@rollen.recht_erforderlich("gebaeude.sehen")
def schalter(request):
    """Schalter wie die Kundenmonitore, daneben der Monitor als kleine Vorschau (ADR 0230)."""
    darf = _rechte(request.user)
    bloecke = ablauf.schalter(request.user)
    for g in (g for b in bloecke for g in b.geraete):
        g.darf_schalten = g.schaltbar and darf["schalten"]
    kontext = {
        "bloecke": bloecke,
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf": darf,
    }
    vorlage = "gebaeude/_schalter.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/schalter.html", kontext)


@never_cache
@rollen.recht_erforderlich("gebaeude.sehen")
def schranke(request):
    """Die Schranke als Bild mit dem Knopf zum Öffnen (ADR 0244); erneuert sich alle 5 Sekunden,
    damit man sieht, wann Home Assistant das Öffnen bestätigt."""
    darf = _rechte(request.user)
    bloecke = ablauf.schranke()
    geraete = [g for b in bloecke for g in b.geraete]
    for g in geraete:  # Tasten: Recht „sehen“ genügt
        g.darf_schalten = g.schaltbar and darf[_recht_zum_schalten(g)]
    anzahl = request.GET.get("anzahl", "")
    anzahl = (
        int(anzahl)
        if anzahl in {str(n) for n in ablauf.PROTOKOLL_ANZAHL}
        else ablauf.PROTOKOLL_ANZAHL[0]
    )
    kontext = {
        "bloecke": bloecke,
        "anzahl": anzahl,
        "anzahlen": ablauf.PROTOKOLL_ANZAHL,
        "mehrere": len(geraete) > 1,
        # wer wann geöffnet hat, nur mit eigenem Recht (zunächst nur der Admin)
        "protokoll": ablauf.schranke_protokoll(geraete, anzahl)
        if darf["schranke_protokoll"]
        else None,
        "verbunden": ablauf.verbunden(),
        "kontakt": GebaeudeEinstellungen.laden().letzter_kontakt,
        "darf": darf,
    }
    vorlage = "gebaeude/_schranke.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/schranke.html", kontext)


TITEL = {
    Abschnitt.Seite.BATTERIEN: ("Batterien", "gebaeude:batterien"),
    Abschnitt.Seite.FENSTER: ("Fenster und Türen", "gebaeude:fenster"),
    Abschnitt.Seite.HEIZUNG: ("Heizung", "gebaeude:heizung"),
    Abschnitt.Seite.SCHALTER: ("Kundenmonitore", "gebaeude:schalter"),
    Abschnitt.Seite.SCHRANKE: ("Schranke", "gebaeude:schranke"),
}


def _seite(seite: str) -> str:
    if seite not in Abschnitt.Seite.values:
        raise Http404
    return seite


@never_cache
@rollen.recht_erforderlich("gebaeude.einrichten")
def anordnen(request, seite):
    """Überschriften und Gruppen einer Seite einrichten, Kacheln verschieben (ADR 0220)."""
    seite = _seite(seite)
    ablauf.anordnen_beginnen(seite)
    titel, adresse = TITEL[seite]
    return render(request, "gebaeude/anordnen.html", {
        "seite": seite, "titel": titel, "zurueck": reverse(adresse),
        "bloecke": ablauf.aufbau(seite, ablauf.seiten_geraete(seite)),
        "breiten": Abschnitt.Breite.choices,
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("gebaeude.einrichten")
def anordnen_speichern(request, seite):
    """Speichert die Anordnung, wie sie auf der Seite zu sehen ist (JSON, nach jeder Änderung)."""
    seite = _seite(seite)
    try:
        bloecke = json.loads(request.body or b"[]") if len(request.body) <= 200_000 else None
    except ValueError:
        bloecke = None
    if not isinstance(bloecke, list):
        return HttpResponse(status=400)
    ablauf.anordnung_speichern(seite, bloecke)
    return HttpResponse(status=204)


@require_POST
@rollen.recht_erforderlich("gebaeude.einrichten")
def abschnitt_neu(request, seite):
    seite = _seite(seite)
    art = request.POST.get("art")
    if art not in Abschnitt.Art.values:
        return HttpResponse(status=400)
    a = ablauf.abschnitt_neu(seite, art)
    return redirect(reverse("gebaeude:anordnen", args=[seite]) + f"#abschnitt-{a.pk}")


@require_POST
@rollen.recht_erforderlich("gebaeude.einrichten")
def abschnitt_loeschen(request, pk):
    """Überschrift oder Gruppe in den Papierkorb; ihre Kacheln stehen danach unter „Weitere“."""
    a = get_object_or_404(Abschnitt, pk=pk)
    papierkorb.loeschen(request.user, "Abschnitt einer Gebäude-Seite",
                        f"{a.get_art_display()} „{a}“ ({a.get_seite_display()})", a,
                        recht="gebaeude.einrichten")  # fmt: skip
    messages.success(request, f"„{a}“ liegt im Papierkorb.")
    return redirect("gebaeude:anordnen", seite=a.seite)


@require_POST
@rollen.recht_erforderlich("gebaeude.einrichten")
def geraet_entfernen(request, pk):
    """Ein gemeldetes Gerät aus der Liste in den Papierkorb, z. B. weil es in Home Assistant
    gestrichen wurde – samt seinen Schaltaufträgen und Batteriewarnungen."""
    g = get_object_or_404(Geraet, pk=pk)
    papierkorb.loeschen(request.user, "Gerät aus Home Assistant",
                        f"{g.name or g.kennung} ({g.kennung})", g,
                        recht="gebaeude.einrichten")  # fmt: skip
    messages.success(request, f"„{g.name or g.kennung}“ liegt im Papierkorb.")
    return redirect(reverse("gebaeude:einrichten") + "#geraete")


@csrf_exempt
@require_POST
def melden(request):
    """Home Assistant meldet Zustände und holt Schaltaufträge ab – ohne Anmeldung, nur mit dem
    Schlüssel aus den Einstellungen."""
    if not ablauf.schluessel_gilt(request.headers.get(SCHLUESSEL_KOPF, "")):
        return JsonResponse({"fehler": "Schlüssel fehlt oder ist falsch."}, status=403)
    try:
        daten = json.loads(request.body or b"{}") if len(request.body) <= 512_000 else None
    except ValueError:
        daten = None
    zeilen = daten.get("geraete") if isinstance(daten, dict) else None
    if not isinstance(zeilen, list):
        return JsonResponse({"fehler": 'Erwartet wird {"geraete": [...]}.'}, status=400)
    return JsonResponse({"auftraege": ablauf.melden(zeilen)})


def _rechte(benutzer) -> dict:
    return {r: rollen.hat_recht(benutzer, f"gebaeude.{r}")
            for r in ("fenster", "fenster_zeit", "sehen", "schalten", "einrichten",
                      "schranke_protokoll")}  # fmt: skip


@login_required
def start(request):
    """Frühere Adresse der Seite „Heizung, Fenster, Licht“ (gibt es nicht mehr): weiter zu
    „Fenster und Türen“, damit Lesezeichen und Apps auf dem Home-Bildschirm weiter gehen."""
    darf = _rechte(request.user)
    if not (darf["fenster"] or darf["sehen"]):
        raise PermissionDenied
    return redirect("gebaeude:fenster")


def _recht_zum_schalten(geraet) -> str:
    """Eine Taste (Schranke, Tor) drückt, wer die Seite ganz sehen darf; Heizung und Licht
    schaltet nur, wer schalten darf."""
    return "sehen" if geraet.art == Geraet.Art.TASTE else "schalten"


@require_POST
@login_required
def schalten(request, pk):
    darf = _rechte(request.user)
    if not (darf["sehen"] or darf["schalten"]):  # vor der Suche nach dem Gerät (ADR 0065)
        raise PermissionDenied
    geraet = get_object_or_404(Geraet, pk=pk)
    if not darf[_recht_zum_schalten(geraet)]:
        raise PermissionDenied
    wer = request.user.get_full_name() or request.user.get_username()
    # zurück auf die Seite, von der geschaltet wurde (nur diese)
    seite = request.POST.get("seite")
    try:
        auftrag = ablauf.schalten(geraet, request.POST.get("aktion", ""), wer,
                                  grad=request.POST.get("grad"))  # fmt: skip
    except ablauf.GebaeudeFehler as fehler:
        messages.error(request, str(fehler))
    else:
        # Auf der Heizungsseite zeigt die Kachel selbst, was gerade geschaltet wird; eine Zeile
        # oben schöbe die ganze Seite nach unten.
        if seite not in ("heizung", "schranke"):
            messages.success(request, f"{auftrag.text} – wird geschaltet, sobald Home Assistant "
                             "sich meldet (meist in unter einer Minute).")  # fmt: skip
    ziel = {"schalter": "gebaeude:schalter", "schranke": "gebaeude:schranke"}
    return redirect(ziel.get(seite, "gebaeude:heizung"))


def _geraete_liste():
    """Geräte in der gespeicherten Reihenfolge – so, wie ↑/↓ sie in der Liste ordnen."""
    return Geraet.objects.order_by("reihenfolge", "raum", "name", "pk")


@never_cache
@rollen.recht_erforderlich("gebaeude.einrichten")
def einrichten(request):
    """Verbindung zu Home Assistant und die Geräte: was auf der Seite steht, wie es heißt und
    was sich schalten lässt."""
    if request.method == "POST" and "schluessel" in request.POST:
        return _schluessel(request)
    e = GebaeudeEinstellungen.laden()
    warnung_post = request.method == "POST" and "batteriewarnung" in request.POST
    warnung = BatterieWarnungForm(request.POST if warnung_post else None, instance=e,
                                  prefix="warnung")  # fmt: skip
    vorgaben_post = request.method == "POST" and "heizungvorgaben" in request.POST
    vorgaben = HeizungVorgabenForm(request.POST if vorgaben_post else None, instance=e,
                                   prefix="heizung")  # fmt: skip
    energie_post = request.method == "POST" and "energie" in request.POST
    strom = EnergieForm(request.POST if energie_post else None, instance=e, prefix="energie")
    vorheizen_post = request.method == "POST" and "vorheizeneinstellungen" in request.POST
    vorheizen = VorheizenEinstellungenForm(request.POST if vorheizen_post else None, instance=e,
                                           prefix="vorheizen")  # fmt: skip
    tuer_post = request.method == "POST" and "tuerfreigabe" in request.POST
    tuer = TuerfreigabeForm(request.POST if tuer_post else None, instance=e, prefix="tuer")
    if warnung_post:
        if warnung.is_valid():
            warnung.save()
            ablauf.batterien_pruefen()
            messages.success(request, "Gespeichert.")
            return redirect(reverse("gebaeude:einrichten") + "#batteriewarnung")
        formset = GeraetFormSet(queryset=_geraete_liste())
    elif vorgaben_post:
        if vorgaben.is_valid():
            vorgaben.save()
            messages.success(request, "Gespeichert.")
            return redirect(reverse("gebaeude:einrichten") + "#heizung")
        formset = GeraetFormSet(queryset=_geraete_liste())
    elif energie_post:
        if strom.is_valid():
            strom.save()
            messages.success(request, "Gespeichert.")
            return redirect(reverse("gebaeude:einrichten") + "#energie")
        formset = GeraetFormSet(queryset=_geraete_liste())
    elif vorheizen_post:
        if vorheizen.is_valid():
            vorheizen.save()
            messages.success(request, "Gespeichert.")
            return redirect(reverse("gebaeude:einrichten") + "#vorheizen")
        formset = GeraetFormSet(queryset=_geraete_liste())
    elif tuer_post:
        if tuer.is_valid():
            tuer.save()
            messages.success(request, "Gespeichert.")
            return redirect(reverse("gebaeude:einrichten") + "#tuerfreigabe")
        formset = GeraetFormSet(queryset=_geraete_liste())
    else:
        formset = GeraetFormSet(request.POST or None, queryset=_geraete_liste())
        if request.method == "POST" and formset.is_valid():
            formset.save()
            messages.success(request, "Gespeichert.")
            return redirect("gebaeude:einrichten")
    return render(request, "gebaeude/einrichten.html", {
        "formset": formset, "e": e, "verbunden": ablauf.verbunden(),
        "tuer": tuer, "warnung": warnung, "vorgaben": vorgaben, "strom": strom,
        "vorheizen": vorheizen,
        "tuer_eingerichtet": ablauf.tuer_eingerichtet(),
        "neuer_schluessel": request.session.pop(SITZUNG, ""),
        "adresse": request.build_absolute_uri(reverse("gebaeude:melden")),
        "kopf": SCHLUESSEL_KOPF,
        "kennungen": list(Geraet.objects.values_list("kennung", flat=True)[:50]),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("gebaeude.einrichten")
def tuerfreigabe(request):
    """Rufnummern, die die Tür per Anruf öffnen dürfen: ansehen, hinzufügen, entfernen. Die Liste
    führt Home Assistant; bintafeln zeigt, was es zuletzt gemeldet hat, und schickt Aufträge."""
    stand = ablauf.tuerfreigabe()
    if stand is None:
        raise Http404
    if request.method == "POST":
        return _tuerfreigabe_aendern(request)
    vorlage = "gebaeude/_tuerfreigabe.html" if request.headers.get("HX-Request") else None
    return render(request, vorlage or "gebaeude/tuerfreigabe.html", {
        "stand": stand, "verbunden": ablauf.verbunden(),
        "nummer": request.session.pop(TUER_EINGABE, {}),
    })  # fmt: skip


def _tuerfreigabe_aendern(request):
    wer = request.user.get_full_name() or request.user.get_username()
    try:
        if "entfernen" in request.POST:
            ablauf.tuer_entfernen(request.POST["entfernen"], wer)
            meldung = "Die Rufnummer wird entfernt"
        else:
            ablauf.tuer_hinzufuegen(request.POST.get("nummer", ""), request.POST.get("name", ""),
                                    wer)  # fmt: skip
            meldung = "Die Rufnummer wird eingetragen"
    except ablauf.GebaeudeFehler as fehler:
        messages.error(request, str(fehler))
        # die Eingabe bleibt für den nächsten Aufruf stehen, damit man sie berichtigen kann
        request.session[TUER_EINGABE] = {"nummer": request.POST.get("nummer", "")[:40],
                                         "name": request.POST.get("name", "")[:50]}  # fmt: skip
    else:
        messages.success(request, f"{meldung}, sobald Home Assistant sich meldet (meist in "
                         "unter einer Minute). Die Liste zeigt es danach.")  # fmt: skip
    return redirect("gebaeude:tuerfreigabe")


@nicht_in_demo
def _schluessel(request):
    if request.POST["schluessel"] == "sperren":
        ablauf.schluessel_sperren()
        messages.success(request, "Der Schlüssel ist gesperrt. Home Assistant kann nichts mehr "
                         "melden oder schalten, bis ein neuer eingetragen ist.")  # fmt: skip
    else:
        request.session[SITZUNG] = ablauf.schluessel_neu()
    return redirect(reverse("gebaeude:einrichten") + "#verbindung")


@rollen.recht_erforderlich("gebaeude.einrichten")
def vorlage(request):
    """Die Konfiguration für Home Assistant als Textdatei – ohne Schlüssel."""
    from django.template.loader import render_to_string

    text = render_to_string("gebaeude/home_assistant.yaml", {
        "adresse": request.build_absolute_uri(reverse("gebaeude:melden")),
        "kopf": SCHLUESSEL_KOPF,
        "erlaubt": mark_safe(ablauf.dienste_text()),  # noqa: S308 – feste Werte aus dem Code
    })  # fmt: skip
    antwort = HttpResponse(text, content_type="text/plain; charset=utf-8")
    antwort["Content-Disposition"] = 'attachment; filename="bintafeln-home-assistant.yaml"'
    return antwort
