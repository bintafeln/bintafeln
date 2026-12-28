"""Serienbriefe (ADR 0047): Vorlagen pflegen, Empfänger wählen, PDF oder E-Mails."""

import io
from urllib.parse import urlencode

from auditlog.models import LogEntry
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import herkunft, mail, menue, papierkorb
from apps.core.html import bereinigen
from apps.core.pdf import im_fenster, pdf_antwort
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.serienbriefe import empfaenger as emp
from apps.serienbriefe import frei, gestaltung, grafiken, versand
from apps.serienbriefe.brief import briefe_pdf
from apps.serienbriefe.forms import AuswahlForm, VorlageForm
from apps.serienbriefe.models import Grafik, Versand, Vorlage

VORSCHAU_SKALA = 1.5  # A4 ≈ 890 × 1260 Pixel: scharf auch auf hochauflösenden Bildschirmen


_VERBOTEN = str.maketrans({z: " " for z in '/\\:*?"<>|'})


def _dateiname(empfaenger: list, vorlage, jahr) -> str:
    """Name des erzeugten PDFs: bei einem Empfänger sein Name und das Jahr („Erika Beispiel
    2026.pdf“), bei mehreren oder ohne Empfänger der Name der Vorlage und das Jahr."""
    einer = len(empfaenger) == 1 and not empfaenger[0].schluessel.startswith(emp.OHNE)
    name = empfaenger[0].name if einer else vorlage.name
    name = " ".join(str(name or "Brief").translate(_VERBOTEN).split())[:80]
    return f"{name} {jahr or timezone.localdate().year}.pdf"


@rollen.recht_erforderlich("serienbriefe.erstellen")
def vorlagen(request):
    return render(request, "serienbriefe/vorlagen.html", {
        "vorlagen": Vorlage.objects.all(), "versaende": Versand.objects.all()[:30],
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def vorlage(request, pk=None):
    v = get_object_or_404(Vorlage, pk=pk) if pk else Vorlage()
    form = VorlageForm(request.POST or None, instance=v)
    # Aus der Vorschau eines Serienbriefs geöffnet („Text ändern“): danach dorthin zurück
    zurueck = _zurueck_zum_brief(request)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Vorlage „{v.name}“ gespeichert.")
        # das sofortige Speichern (autosave.js) braucht die Vorschau des Briefs nicht
        selbst = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        return redirect("serienbriefe:vorlagen" if selbst or not zurueck else zurueck)
    return render(request, "serienbriefe/vorlage.html", {
        "form": form, "v": v, "karten": emp.karten(), "zurueck": zurueck,
    })  # fmt: skip


WEITER = "serienbrief_weiter"  # Auswahl der Vorschau, während der Brieftext geändert wird


def _zurueck_zum_brief(request) -> str:
    """``?zurueck=`` der Vorlagen-Seite – nur die Seite „Serienbrief erstellen“ selbst."""
    wert = request.GET.get("zurueck", "")
    return wert if wert.startswith(reverse("serienbriefe:erstellen") + "?") else ""


def _vorschau_pdf(request, frei_zeichnen=True) -> bytes:
    """Der Brief aus dem (noch nicht gespeicherten) Formular mit einem erfundenen Empfänger.
    ``frei_zeichnen=False``: ohne frei gesetzte Grafiken – die Live-Vorschau legt sie selbst zum
    Verschieben darüber (static/js/brief_frei.js)."""
    d = request.POST
    v = Vorlage(name=d.get("name", ""), betreff=d.get("betreff", ""),
                text=gestaltung.speichern(d.get("text", "")), briefkopf=bool(d.get("briefkopf")),
                fusszeile=gestaltung.speichern(d.get("fusszeile", "")),
                freie_grafiken=frei.lesen(d.get("freie_grafiken", "")) if frei_zeichnen else [],
                )  # fmt: skip
    beispiel = emp.Empfaenger("vorschau", "Erika Beispiel", emp.BEISPIEL_ANSCHRIFT,
                              "erika@example.org", emp.beispiel())  # fmt: skip
    betreff, html = gestaltung.brief(v, beispiel, _allgemein(timezone.localdate().year))
    return briefe_pdf([(beispiel.anschrift, betreff, html)], v)


@im_fenster
@require_POST
@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def vorlage_vorschau(request):
    return pdf_antwort(_vorschau_pdf(request), "vorschau.pdf")


@require_POST
@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def vorlage_bild(request):
    """Live-Vorschau neben dem Editor: die erste Seite des Vorschau-PDFs als PNG; die Zahl der
    Seiten steht im Kopf ``X-Seiten``. Frei gesetzte Grafiken fehlen im Bild, die Seite zeigt sie
    verschiebbar darüber."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(_vorschau_pdf(request, frei_zeichnen=False))
    try:
        seiten = len(pdf)
        bild = pdf[0].render(scale=VORSCHAU_SKALA).to_pil().convert("RGB")
    finally:
        pdf.close()
    puffer = io.BytesIO()
    bild.save(puffer, "PNG", optimize=True)
    antwort = HttpResponse(puffer.getvalue(), content_type="image/png")
    antwort["X-Seiten"] = str(seiten)
    return antwort


def _grafik_daten(g: Grafik) -> dict:
    loeschen = reverse("serienbriefe:grafik_loeschen", args=[g.pk])
    return {"id": g.pk, "name": g.name, "adresse": grafiken.adresse(g), "breite": g.breite,
            "hoehe": g.hoehe, "loeschen": loeschen}  # fmt: skip


@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def grafiken_liste(request):
    """GET: alle Grafiken für den Editor; POST: eine neue hochladen (Feld ``datei``)."""
    if request.method == "POST":
        datei = request.FILES.get("datei")
        if not datei:
            return JsonResponse({"fehler": "Bitte eine Bilddatei wählen."}, status=400)
        try:
            g = grafiken.speichern(datei, von=request.user.get_username(),
                                   freistellen=bool(request.POST.get("freistellen")))  # fmt: skip
        except grafiken.GrafikFehler as fehler:
            return JsonResponse({"fehler": str(fehler)}, status=400)
        return JsonResponse(_grafik_daten(g), status=201)
    return JsonResponse({"grafiken": [_grafik_daten(g) for g in Grafik.objects.all()]})


@rollen.recht_erforderlich("serienbriefe.erstellen")
def grafik(request, pk):
    g = get_object_or_404(Grafik, pk=pk)
    antwort = FileResponse(g.bild.open("rb"))
    antwort["Cache-Control"] = "private, max-age=86400"
    return antwort


@require_POST
@rollen.recht_erforderlich("serienbriefe.erstellen")
def grafik_loeschen(request, pk):
    """In den Papierkorb; Vorlagen, die sie noch zeigen, drucken die Stelle einfach leer."""
    g = get_object_or_404(Grafik, pk=pk)
    papierkorb.loeschen(request.user, "Grafik für Serienbriefe", g.name, g,
                        recht="serienbriefe.erstellen")  # fmt: skip
    return JsonResponse({"geloescht": pk})


@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def versand_beispiel(request, pk):
    """Der verschickte Brief mit einem erfundenen Empfänger."""
    vs = get_object_or_404(Versand, pk=pk)
    if not versand.hat_beispiel(vs):
        raise Http404
    return pdf_antwort(versand.beispiel_pdf(vs), f"beispiel-{vs.am:%Y-%m-%d}.pdf")


@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def versand_briefe(request, pk):
    """Alle verschickten Briefe, solange sie aufbewahrt werden."""
    vs = get_object_or_404(Versand, pk=pk)
    inhalt = versand.briefe(vs)
    if inhalt is None:
        raise Http404
    # Die Briefe enthalten Personendaten: Der Abruf steht im Änderungsprotokoll
    LogEntry.objects.log_create(vs, force_log=True, action=LogEntry.Action.ACCESS,
                                actor=request.user, changes={})  # fmt: skip
    return pdf_antwort(inhalt, f"serienbrief-{vs.am:%Y-%m-%d}.pdf")


@require_POST
@rollen.recht_erforderlich("serienbriefe.erstellen")
def vorlage_duplizieren(request, pk):
    neu = get_object_or_404(Vorlage, pk=pk).duplizieren()
    messages.success(
        request, f"Kopie „{neu.name}“ angelegt – jetzt nach Wunsch umbenennen und ändern."
    )
    return redirect("serienbriefe:vorlage", neu.pk)


@require_POST
@rollen.recht_erforderlich("serienbriefe.erstellen")
def vorlage_loeschen(request, pk):
    v = get_object_or_404(Vorlage, pk=pk)
    papierkorb.loeschen(request.user, "Serienbrief-Vorlage", v.name, v,
                        recht="serienbriefe.erstellen")  # fmt: skip
    messages.success(request, f"Vorlage „{v.name}“ in den Papierkorb gelegt.")
    return redirect("serienbriefe:vorlagen")


def _allgemein(jahr: int) -> dict:
    return emp.allgemein(jahr)


def _auswahl_kennung(d: dict) -> str:
    """Kurze Kennung der Empfänger-Auswahl (ohne die Vorlage): Für sie gilt das An- und Abhaken
    einzelner Empfänger."""
    import hashlib

    teile = []
    for name in ("quelle", "versandart", "jahr", "nur_einwilligung",
                 "mindestbetrag", "mitgliedsarten", "nur_offen", "kundengruppen",
                 "liste_ids", "exemplare", "einzelne"):  # fmt: skip
        wert = d.get(name)
        if hasattr(wert, "values_list"):
            wert = sorted(wert.values_list("pk", flat=True))
        teile.append(f"{name}={wert}")
    return hashlib.sha256("|".join(teile).encode()).hexdigest()[:16]


def _beschreibung(d: dict, namen: dict) -> str:
    """Für die Liste der Versände: was angehakt war, z. B. „Mitglieder, Partner · 2026“."""
    teile = [", ".join(namen.get(w, w).split(" (")[0] for w in d["quelle"])]
    if d.get("einzelne"):
        anzahl = len(d["einzelne"])
        teile = [t for t in teile if t] + [f"{anzahl} einzeln gewählt"]
    if "spender" in d["quelle"] or d.get("nur_offen"):
        teile.append(str(d["jahr"]))
    if d.get("nur_offen"):
        teile.append("offener Beitrag")
    return " · ".join(teile)[:300]


@require_POST
@login_required
def vorlage_merken(request):
    """Merkt die eben in einem Auswahlmenü gewählte Vorlage fürs eigene Konto – schon beim Wählen
    (``static/js/vorlage_merken.js``). Ändert nichts außer dieser Vorwahl."""
    from apps.serienbriefe import merken

    ort, wert = request.POST.get("ort", ""), request.POST.get("vorlage", "")
    if ort not in merken.ORTE or not (wert == "" or wert.isdigit()):
        raise Http404
    if wert in ("", merken.OHNE) or Vorlage.objects.filter(pk=wert).exists():
        merken.merken(request.user, ort, wert)
    return HttpResponse(status=204)


@im_fenster
@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def erstellen(request):
    # Im Adressbuch zusammengestellte Liste: gilt für diese Sitzung, gespeichert wird sie nicht
    liste_ids = sorted(request.session.get(emp.LISTE_SITZUNG) or [])
    from apps.serienbriefe import merken

    ort = "einladung" if request.GET.get("ort") == "einladung" else "serienbrief"
    gewaehlt = request.GET.get("vorlage", "")
    if gewaehlt.isdigit() and Vorlage.objects.filter(pk=gewaehlt).exists():
        merken.merken(request.user, ort, gewaehlt)  # z. B. die Einladung zur Versammlung
    initial = {"vorlage": gewaehlt or merken.gemerkt(request.user, "serienbrief")}
    # Feste Gruppe aus einem Ablauf vorwählen, z. B. „mitglieder“ für die Jahreshauptversammlung
    if request.GET.get("quelle") in emp.GRUPPEN:
        initial["quelle"] = [request.GET["quelle"]]
    if request.GET.get("jahr", "").isdigit():  # z. B. das Jahr der Versammlung für {tagesordnung}
        initial["jahr"] = request.GET["jahr"]
    if liste_ids and request.GET.get("liste"):
        initial["quelle"] = ["liste"]
    post = request.POST if request.method == "POST" else None
    if post is None and request.GET.get("weiter") and request.session.get(WEITER):
        # zurück vom Ändern des Brieftexts: dieselbe Auswahl, dieselben Häkchen, neue Vorschau
        from django.http import QueryDict

        post = QueryDict(mutable=True)
        for name, werte in request.session[WEITER].items():
            post.setlist(name, werte)
        post["schritt"] = "vorschau"
    form = AuswahlForm(post, benutzer=request.user, liste=len(liste_ids), initial=initial)
    form.fields["vorlage"].widget.attrs.update(
        {"data-vorlage-merken": reverse("serienbriefe:vorlage_merken"), "data-ort": "serienbrief"}
    )
    namen = dict(form.fields["quelle"].choices)
    einzelne = []  # schon gewählte einzelne Empfänger wieder zeigen
    if "einzelne" in form.fields and form.is_bound:
        pks = [p for p in form["einzelne"].value() or [] if str(p).isdigit()]
        einzelne = list(form.fields["einzelne"].queryset.filter(pk__in=pks)
                        .order_by("nachname", "vorname", "organisation"))  # fmt: skip
    von = herkunft.von(request)
    kontext = {
        "form": form, "liste_anzahl": len(liste_ids), "einzelne": einzelne,
        "von": von, "von_titel": menue.aktiver_titel(request) if von else "",
        # Zusatzfelder erscheinen nur zu passenden Häkchen (static/js/zeigen_bei.js)
        "kategorie_werte": " ".join(w for w in namen if w.startswith(emp.KATEGORIE)),
    }  # fmt: skip
    if post is not None and form.is_valid():
        d = form.cleaned_data
        if post.get("schritt") == "text":
            # Brieftext ändern: Auswahl und Häkchen merken, Vorlage öffnen, danach hierher zurück
            request.session[WEITER] = {
                n: post.getlist(n) for n in post if n not in ("csrfmiddlewaretoken", "schritt")
            }
            hierher = herkunft.anhaengen(reverse("serienbriefe:erstellen") + "?weiter=1", von)
            ziel = reverse("serienbriefe:vorlage", args=[d["vorlage"].pk])
            return redirect(herkunft.anhaengen(f"{ziel}?{urlencode({'zurueck': hierher})}", von))
        d["liste_ids"] = liste_ids if "liste" in d["quelle"] else []
        if emp.OHNE in d["quelle"]:  # allgemeiner Brief: keine Anschrift nötig
            erreichbar, ohne = emp.ohne_empfaenger(d.get("exemplare") or 1), []
        else:
            alle = emp.zusammen(d["quelle"], d, request.user)
            erreichbar, ohne = emp.aufteilen(alle, d["versandart"])
        # Einzelne Empfänger abgehakt? Gilt nur, solange die Auswahl darüber dieselbe ist –
        # sonst wären nach einem anderen Filter alle neu Dazugekommenen stillschweigend aus.
        kennung = _auswahl_kennung(d)
        angehakt = None
        if post.get("auswahl_fuer") == kennung:
            angehakt = set(post.getlist("an"))
        liste = [(e, angehakt is None or e.schluessel in angehakt) for e in erreichbar]
        kontext |= {"liste": liste, "auswahl_fuer": kennung}
        erreichbar = [e for e, an in liste if an]
        if post.get("schritt") in ("pdf", "senden") and not erreichbar:
            messages.error(request, "Bitte mindestens einen Empfänger anhaken.")
        allgemein = _allgemein(d["jahr"])
        v = d["vorlage"]
        merken.merken(request.user, "serienbrief", v)
        schritt = post.get("schritt", "vorschau")
        if schritt == "pdf" and erreichbar:
            inhalt = briefe_pdf(
                [(e.anschrift, *gestaltung.brief(v, e, allgemein)) for e in erreichbar], v
            )
            Versand.objects.create(von=request.user.get_username(), art=Versand.Art.BRIEF,
                                   vorlage=v.name, betreff=v.betreff,
                                   auswahl=_beschreibung(d, namen), anzahl=len(erreichbar),
                                   empfaenger=[e.schluessel for e in erreichbar])  # fmt: skip
            return pdf_antwort(inhalt, _dateiname(erreichbar, v, d["jahr"]))
        if schritt == "senden" and erreichbar:
            return _senden(request, v, d, erreichbar, allgemein, _beschreibung(d, namen))
        kontext |= {
            "erreichbar": erreichbar, "ohne": ohne, "d": d,
            "beispiel": erreichbar[0] if erreichbar else None,
            "beispiel_betreff": emp.einsetzen(v.betreff, erreichbar[0], allgemein)
            if erreichbar else "",
            # bereinigtes HTML mit maskierten Werten (gestaltung.einsetzen)
            "beispiel_text": bereinigen(gestaltung.brief(v, erreichbar[0], allgemein)[1])
            if erreichbar else "",
            "beispiel_fuss": bereinigen(gestaltung.als_html(v.fusszeile)),
            "mail_bereit": mail.eingerichtet(),
        }  # fmt: skip
    return render(request, "serienbriefe/erstellen.html", kontext)


@never_cache
@rollen.recht_erforderlich("serienbriefe.erstellen")
def empfaenger_suchen(request):
    """Treffer für „Einzelne Empfänger dazunehmen“ (static/js/serienbrief_einzelne.js)."""
    if not rollen.hat_recht(request.user, "adressen.sehen"):
        raise PermissionDenied
    return render(request, "serienbriefe/_einzelne_treffer.html",
                  {"treffer": emp.einzeln_finden(request.GET.get("q", ""))})  # fmt: skip


@nicht_in_demo
def _senden(request, v, d, erreichbar, allgemein, auswahl):
    """Jede Mail einzeln (keine fremden Adressen im Verteiler)."""
    gesendet, fehler = [], []
    for e in erreichbar:
        try:
            betreff, text, html, bilder = gestaltung.mail(v, e, allgemein)
            mail.senden(betreff, text, [e.email], html=html, art="serienbrief", bilder=bilder)
        except mail.MailFehler as grund:
            fehler.append(f"{e.name}: {grund}")
            if len(fehler) >= 3 and not gesendet:
                break  # Mailserver geht offenbar gar nicht
        else:
            gesendet.append(e)
    if gesendet:
        Versand.objects.create(von=request.user.get_username(), art=Versand.Art.EMAIL,
                               vorlage=v.name, betreff=v.betreff, auswahl=auswahl,
                               anzahl=len(gesendet),
                               empfaenger=[e.schluessel for e in gesendet])  # fmt: skip
        messages.success(request, f"{len(gesendet)} E-Mail{'s' if len(gesendet) != 1 else ''} "
                                  "gesendet.")  # fmt: skip
    for f in fehler[:10]:
        messages.error(request, f"Nicht gesendet: {f}")
    return redirect("serienbriefe:vorlagen")
