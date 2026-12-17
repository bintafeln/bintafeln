"""Öffentliches Antragsformular, ohne Anmeldung, in 29 Sprachen (ADR 0024)."""

import datetime as dt
import hashlib
import logging
from urllib.parse import urlparse

from django.conf import settings
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join, strip_tags
from django.views.decorators.http import require_POST

from apps.antraege import ausweis_scan, herkunftsland, nachweise, sprachen
from apps.antraege.forms import MAX_ANHAENGE, AntragForm
from apps.antraege.models import AntragEinstellungen, AntragText, AntragVersuch
from apps.core import besucher, html, mail
from apps.core.models import TafelEinstellungen

logger = logging.getLogger(__name__)


def besucher_ip(request) -> str:
    """Adresse der Besucher (siehe ``apps.core.besucher``)."""
    return besucher.ip(request)


def _schluessel(request) -> str:
    """Nur eine Prüfsumme der Adresse wird gespeichert, nie die Adresse selbst."""
    roh = f"{settings.SECRET_KEY}|{besucher_ip(request)}".encode()
    return hashlib.sha256(roh).hexdigest()


def zu_viele(request, hoechstens: int) -> bool:
    """True, wenn dieser Internetanschluss in der letzten Stunde mehr als ``hoechstens`` Anträge
    gesendet hat. ``hoechstens`` kommt aus den Antrag-Einstellungen; 0 schaltet die Sperre ab."""
    if hoechstens <= 0:
        return False
    grenze = timezone.now() - dt.timedelta(hours=1)
    AntragVersuch.objects.create(schluessel=_schluessel(request))
    anzahl = AntragVersuch.objects.filter(schluessel=_schluessel(request), zeitpunkt__gte=grenze)
    return anzahl.count() > hoechstens


def _kontext(code):
    s = sprachen.sprache(code)
    texte = sprachen.texte(s.code)
    tafel = TafelEinstellungen.laden()
    e = AntragEinstellungen.laden()
    eigene = AntragText.objects.filter(sprache=s.code).first() or AntragText(sprache=s.code)
    tafel_name = tafel.name or "Tafel"
    return {
        "s": s,
        "t": texte,
        "sprachen": sprachen.SPRACHEN,
        "eigene": eigene,
        "e": e,
        "tafel": tafel,
        "tafel_name": tafel_name,
        "eigenes_css": html.css_bereinigen(e.eigenes_css),
        "sprach_hinweise": sprachen.hinweise(),
        "land_sprache": sprachen.LAND_SPRACHE,
        "kopf": eigener_bereich(eigene, "kopf", tafel=tafel_name),
        "fuss": eigener_bereich(eigene, "fuss", tafel=tafel_name),
        "rechtslinks": e.rechtslinks(s.code),
    }


def _ueberschrift(kontext) -> str:
    return kontext["eigene"].ueberschrift or kontext["t"]["titel"]


def herkunft(request) -> str:
    """Adresse der Seite, von der die Antragstellenden kamen (z. B. die Tafel-Homepage) – für den
    „Zurück"-Knopf. Die erste Seite von außerhalb des Antrags wird in der Sitzung gemerkt, damit
    Sprachwahl und Absenden (Verweise innerhalb von /antrag/) sie nicht überschreiben."""
    teile = urlparse(request.META.get("HTTP_REFERER", ""))
    intern = teile.netloc == request.get_host() and teile.path.startswith("/antrag")
    if teile.scheme in ("http", "https") and teile.netloc and not intern:
        request.session["antrag_herkunft"] = teile.geturl()
    return request.session.get("antrag_herkunft", "")


def start(request):
    """Ohne Sprache in der Adresse: die des Browsers, sonst Deutsch."""
    herkunft(request)  # Herkunft schon hier merken, falls der Verweis beim Umleiten verloren geht
    wahl = request.GET.get("sprache") or sprachen.aus_browser(
        request.META.get("HTTP_ACCEPT_LANGUAGE", "")
    )
    return redirect("antrag:formular", sprache=sprachen.sprache(wahl).code)


def formular(request, sprache):
    if sprache not in sprachen.NACH_CODE:
        return redirect("antrag:start")
    kontext = _kontext(sprache)
    e, t = kontext["e"], kontext["t"]
    kontext["zurueck"] = herkunft(request)
    kontext["ueberschrift"] = _ueberschrift(kontext)
    kontext["einleitung"] = html.anzeigen(
        kontext["eigene"].einleitung, t["einleitung"], tafel=kontext["tafel_name"]
    )
    kontext["anhaenge_hinweis"] = anhaenge_hinweis(kontext["eigene"])
    if not e.aktiv:
        return render(request, "antraege/geschlossen.html", kontext)
    # Aufruf aus dem Ausland (ADR 0281): sperren oder nur am Antrag vermerken
    aus = "" if e.ausland == e.Gebiet.AUS else herkunftsland.ausland(besucher_ip(request))
    if aus and e.ausland == e.Gebiet.SPERREN:
        return _ausland(request, kontext, aus, sprache)
    form = AntragForm(request.POST or None, texte=t, einstellungen=e)
    if request.method == "POST":
        if form.ist_bot:  # so tun, als sei alles gut
            request.session["antrag_nummer"] = ""
            return redirect("antrag:danke", sprache=sprache)
        if zu_viele(request, e.max_je_stunde):
            kontext["fehler"] = t["fehler_zu_viele"]
        else:
            # Hochgeladene Nachweise sofort verschlüsselt ablegen – so bleiben sie erhalten, auch
            # wenn ein anderes Feld fehlt und das Formular noch einmal erscheint (ADR 0105).
            # Nur, wenn die Tafel Nachweise im Formular überhaupt anbietet.
            dateien = request.FILES.getlist("anhaenge") if "anhaenge" in form.fields else []
            datei_fehler = nachweise.hinzufuegen(request, dateien, t)
            hat_nachweis = nachweise.eintraege(request).exists()
            if getattr(form, "nachweise_pflicht", False) and not hat_nachweis:
                datei_fehler.append(t["fehler_pflicht"])
            if form.is_valid() and not datei_fehler:
                antrag = form.speichern(sprache)
                if aus:
                    antrag.gesendet_aus = aus
                    antrag.save(update_fields=["gesendet_aus"])
                nachweise.anhaengen(request, antrag)
                ausweis_scan.neuen_pruefen(antrag.pk)  # Ausweise im Hintergrund prüfen (ADR 0107)
                request.session["antrag_nummer"] = antrag.nummer
                request.session["antrag_mail"] = _bestaetigen(request, antrag)
                _benachrichtigen(request, antrag, e)
                return redirect("antrag:danke", sprache=sprache)
            if datei_fehler and "anhaenge" in form.fields:
                form.add_error("anhaenge", datei_fehler[0])  # am Feld, nicht nur oben
            kontext["fehler"] = datei_fehler[0] if datei_fehler else t["fehler_formular"]
            kontext["fehlerliste"] = _fehlerliste(form)
    vorhanden = nachweise.eintraege(request)
    return render(request, "antraege/formular.html",
                  {**kontext, "form": form, "max_anhaenge": MAX_ANHAENGE, "nachweise": vorhanden,
                   "nachweise_pflicht": getattr(form, "nachweise_pflicht", False)
                   and not vorhanden.exists()})  # fmt: skip


def _ausland(request, kontext, land: str, sprache: str):
    """Statt des Formulars: „Wir nehmen nur Anmeldungen aus Deutschland an“ – auf Deutsch und in
    der Sprache des Landes. Gezählt wird je Sitzung und Tag einmal, nur das Land."""
    heute = timezone.localdate().isoformat()
    if request.session.get("antrag_ausland") != heute:
        request.session["antrag_ausland"] = heute
        herkunftsland.zaehlen(land)
    hinweise = []
    for code in herkunftsland.hinweis_sprachen(land, sprache):
        s, t = sprachen.sprache(code), sprachen.texte(code)
        hinweise.append({"sprache": s, "text": t["ausland"], "inland": t["ausland_inland"]})
    return render(
        request, "antraege/ausland.html",
        {**kontext, "hinweise": hinweise, "land": herkunftsland.landname(land)}, status=403,
    )  # fmt: skip


def _fehlerliste(form) -> list[tuple[str, str, str]]:
    """Je fehlerhaftem Feld (Sprungziel, Bezeichnung, Fehler) – für den großen Kasten oben, damit
    niemand übersieht, dass der Antrag nicht abgeschickt ist und was fehlt."""
    liste = []
    for feld in form:
        if feld.errors:
            bezeichnung = strip_tags(str(feld.label)).strip().rstrip("*").strip()
            liste.append((feld.id_for_label or f"id_{feld.name}", bezeichnung, feld.errors[0]))
    return liste


@require_POST
def nachweis_entfernen(request, sprache, pk):
    """Einen schon hochgeladenen Nachweis wieder wegnehmen (vor dem Absenden)."""
    if sprache not in sprachen.NACH_CODE:
        return redirect("antrag:start")
    nachweise.entfernen(request, pk)
    return redirect("antrag:formular", sprache=sprache)


def eigener_bereich(eigene: AntragText, feld: str, **werte) -> str:
    """Eigener Text ohne mitgelieferte Fassung (Hinweis zu den Nachweisen, Kopf- und Fußbereich);
    fehlt er in der Sprache, gilt der deutsche (oder keiner)."""
    text = getattr(eigene, feld)
    if not text.strip() and eigene.sprache != "de":
        deutsch = AntragText.objects.filter(sprache="de").first()
        text = getattr(deutsch, feld) if deutsch else ""
    return html.anzeigen(text, "", **werte) if text.strip() else ""


def anhaenge_hinweis(eigene: AntragText) -> str:
    return eigener_bereich(eigene, "anhaenge_hinweis")


def _bestaetigung(kontext, nummer: str) -> str:
    """Text der Seite nach dem Absenden (eigen oder mitgeliefert), Platzhalter eingesetzt."""
    return html.anzeigen(
        kontext["eigene"].bestaetigung,
        kontext["t"]["bestaetigung"],
        nummer=nummer,
        tafel=kontext["tafel_name"],
    )


def danke(request, sprache):
    kontext = _kontext(sprache)
    kontext["nummer"] = request.session.pop("antrag_nummer", None)
    kontext["mail_an"] = request.session.pop("antrag_mail", "")
    if kontext["nummer"] is None:  # direkt aufgerufen
        return redirect("antrag:formular", sprache=kontext["s"].code)
    t = kontext["t"]
    kontext["zurueck"] = request.session.get("antrag_herkunft", "")
    kontext["ueberschrift"] = _ueberschrift(kontext)
    # Die Antragsnummer erscheint bewusst nicht, auch nicht als {nummer} im eigenen Text
    kontext["bestaetigung"] = _bestaetigung(kontext, "")
    kontext["danke_text"] = t["danke_eingang"]
    kontext["mail_text"] = t["mail_gesendet"].format(email=kontext["mail_an"])
    return render(request, "antraege/danke.html", kontext)


def _mail_teil(antrag, kontext) -> tuple[str, str]:
    """Betreff und HTML-Inhalt der Bestätigung in einer Sprache."""
    t, eigene, tafel = kontext["t"], kontext["eigene"], kontext["tafel_name"]
    werte = {"nummer": "", "vorname": antrag.vorname, "nachname": antrag.nachname,
             "tafel": tafel}  # fmt: skip
    betreff = html.einsetzen(eigene.mail_betreff or t["mail_betreff"], tafel=tafel, nummer="")
    if eigene.mail_text.strip():
        return betreff, html.anzeigen(eigene.mail_text, "", **werte)
    return betreff, format_html(
        "<p>{}</p><p><strong>{}</strong></p>{}<p>{}<br>{}</p>",
        t["mail_anrede"],
        t["danke_eingang"],
        _bestaetigung(kontext, ""),
        t["mail_gruss"],
        tafel,
    )


def antwortmail(request, antrag, eigene: AntragText | None = None) -> tuple[str, str, str]:
    """Betreff, Klartext und HTML der Bestätigung: Deutsch und darunter die Sprache zur
    Staatsangehörigkeit (eigene Fassung oder mitgelieferte). Die Antragsnummer steht bewusst
    nicht in der Mail ({nummer} bleibt leer): Antragsteller sollen sie nicht als Platz in einer
    Reihenfolge verstehen. ``eigene``: noch nicht gespeicherte Texte (Vorschau)."""
    teile = []
    for code in sprachen.mail_sprachen(antrag):
        k = _kontext(code)
        if eigene is not None and eigene.sprache == code:
            k["eigene"] = eigene
        betreff, inhalt = _mail_teil(antrag, k)
        teile.append((k["s"], betreff, inhalt))
    betreff = " / ".join(dict.fromkeys(b for _, b, _ in teile))
    abschnitte = ((s.code, "rtl" if s.rtl else "ltr", i) for s, _, i in teile)
    inhalt = format_html_join(
        format_html("<{}>", "hr"), '<div lang="{}" dir="{}">{}</div>', abschnitte
    )
    kontext = _kontext("de")
    logo = kontext["tafel"].logo
    gestaltet = render_to_string(
        "mail/rahmen.html",
        {**kontext, "inhalt": inhalt, "betreff": betreff,
         "logo_url": request.build_absolute_uri(logo.url) if logo else ""},
    )  # fmt: skip
    text = "\n\n----------\n\n".join(html.als_text(i) for _, _, i in teile)
    return betreff, text, gestaltet


def _bestaetigen(request, antrag) -> str:
    """Bestätigung (siehe ``antwortmail``); liefert die Adresse, wenn sie verschickt wurde."""
    if not antrag.email or not mail.eingerichtet():
        return ""
    betreff, text, gestaltet = antwortmail(request, antrag)
    try:
        mail.senden(betreff, text, [antrag.email], html=gestaltet, art="antrag")
    except mail.MailFehler as fehler:
        logger.warning("Bestätigung für Antrag %s nicht gesendet: %s", antrag.nummer, fehler)
        return ""
    return antrag.email


def _benachrichtigen(request, antrag, e) -> None:
    """Mail an ausgewählte Mitarbeitende, ohne persönliche Angaben."""
    an = [b.email for b in e.benachrichtigen.filter(is_active=True) if b.email]
    if not an or not mail.eingerichtet():
        return
    from apps.core import benachrichtigung

    link = request.build_absolute_uri(reverse("antraege:antrag", args=[antrag.pk]))
    benachrichtigung.melden(
        "antrag_neu", an, f"Neuer Antrag {antrag.nummer}",
        f"Es ist ein neuer Antrag eingegangen ({antrag.get_art_display()}).\n\n{link}",
        schluessel=antrag.pk,
    )  # fmt: skip


def rechtstext(request, sprache, art):
    """Öffentliche Seite mit dem hinterlegten Datenschutz-, Impressum- oder Einverständnistext
    (ADR 0094). 404, wenn die Sprache unbekannt ist oder kein Text hinterlegt wurde."""
    from django.http import Http404

    from apps.core.models import TafelEinstellungen

    if sprache not in sprachen.NACH_CODE or art not in TafelEinstellungen.RECHTSTEXTE:
        raise Http404
    kontext = _kontext(sprache)
    roh = getattr(kontext["tafel"], f"{art}_text", "")
    if not (roh or "").strip():
        raise Http404
    kontext["ueberschrift"] = kontext["t"][art]
    kontext["rechtstext"] = html.bereinigen(roh)
    # Nur den jeweiligen Text zeigen: ohne Sprachwahl (der Text ist einsprachig) und ohne die
    # Fußzeile mit den anderen Links.
    kontext["nur_rechtstext"] = True
    # „Zurück" führt dorthin, woher man kam (Antrag, App-Footer, Anmeldeseite …), nicht immer zum
    # Antrag. Nur ein Verweis von derselben Seite wird übernommen; sonst kein Link (der
    # Zurück-Knopf des Browsers genügt).
    from django.utils.http import url_has_allowed_host_and_scheme

    herkunft = request.META.get("HTTP_REFERER", "")
    if herkunft and url_has_allowed_host_and_scheme(
        herkunft, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        kontext["zurueck"] = herkunft
    return render(request, "antraege/rechtstext.html", kontext)
