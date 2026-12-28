"""Regeln der Warteliste (ADR 0051), übernommen aus dem bisherigen Neuanmeldungs-Programm.

Ablauf: neu → (nach einem Tag) wartend → eingeladen (Termin, Mail) → erschienen | entschuldigt
| „Bescheid fehlt“ (war da, ohne gültigen Bescheid; meldet sich die Person: „Bescheid liegt vor“)
| nach N Tagen ohne Rückmeldung „Streichen möglich“ bzw. gestrichen. Daneben „Wartezeit bis“
(nicht einladen bis zu einem Datum). Aufgenommen ist, wer mit dem Aufnahme-Assistenten in den
Kundenstamm kam (Antrag erledigt mit Kundennummer).
"""

import datetime as dt
import json
from functools import cache
from pathlib import Path

from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from apps.antraege import aufnahme, sprachen
from apps.antraege.models import Antrag, AntragAnmerkung
from apps.core import mail
from apps.core.models import TafelEinstellungen
from apps.kunden.models import Haushalt, KundenEinstellungen
from apps.warteliste.models import (
    AbgleichEntscheidung,
    DubletteIgnoriert,
    Einladung,
    Streichung,
    Termin,
    WartelisteEinstellungen,
    WartelisteText,
    Wartestand,
)

S = Wartestand.Status
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
DUBLETTE_AB = 0.85  # Namensähnlichkeit, ab der zwei Anträge als mögliche Dublette gelten


# ── Wartestände und Automatik ────────────────────────────────────────────────


def wartestaende_anlegen() -> None:
    """Jeder Antrag bekommt einen Wartestand (gelöschte Anträge liegen im Papierkorb)."""
    fehlend = Antrag.objects.filter(wartestand__isnull=True)
    Wartestand.objects.bulk_create([Wartestand(antrag=a) for a in fehlend],
                                   ignore_conflicts=True)  # fmt: skip


def _setzen(ws, status, **felder) -> None:
    ws.status = status
    for k, v in felder.items():
        setattr(ws, k, v)
    ws.geaendert_am = timezone.now()
    ws.save()


def abschluesse_uebernehmen(wartestaende=None) -> None:
    """Aufgenommen (Aufnahme-Assistent) und abgelehnt (in den Anträgen) sofort übernehmen – schnell
    genug für jeden Seitenaufruf, z. B. die Terminliste nach einer Aufnahme."""
    offen = (wartestaende if wartestaende is not None else Wartestand.objects).exclude(
        status__in=Wartestand.ABGESCHLOSSEN
    )
    offen.filter(antrag__status=Antrag.Status.ERLEDIGT).exclude(antrag__kundennummer="").update(
        status=S.AUFGENOMMEN, geaendert_am=timezone.now()
    )
    offen.filter(antrag__status=Antrag.Status.ABGELEHNT).update(
        status=S.GESTRICHEN, geaendert_am=timezone.now()
    )


def automatik(heute: dt.date | None = None) -> None:
    """Status nach Fristen fortschreiben und die Streichungsliste kürzen (läuft regelmäßig)."""
    heute = heute or timezone.localdate()
    e = WartelisteEinstellungen.laden()
    wartestaende_anlegen()
    abschluesse_uebernehmen()
    beginn = timezone.make_aware(dt.datetime.combine(heute, dt.time()))
    Wartestand.objects.filter(status=S.NEU, antrag__eingegangen_am__lt=beginn).update(
        status=S.WARTEND
    )
    Wartestand.objects.filter(status=S.WARTEZEIT, wartezeit_bis__lt=heute).update(
        status=S.WARTEZEIT_UM
    )
    faellig = Wartestand.objects.filter(
        termin__datum__lt=heute - dt.timedelta(days=e.streichen_nach_tagen)
    )  # fmt: skip
    if e.automatik == e.Automatik.MOEGLICH:
        faellig.filter(status=S.EINGELADEN).update(status=S.STREICHEN_MOEGLICH)
    elif e.automatik == e.Automatik.STREICHEN:
        for ws in faellig.filter(status__in=[S.EINGELADEN, S.STREICHEN_MOEGLICH]):
            streichen(ws, "Automatik", Streichung.Weg.AUTOMATIK)
    Streichung.objects.filter(
        gestrichen_am__lt=timezone.now() - dt.timedelta(days=e.streichungsliste_tage)
    ).delete()


# ── Status ───────────────────────────────────────────────────────────────────


def anmerken(antrag, text: str, von: str) -> None:
    AntragAnmerkung.objects.create(antrag=antrag, text=text, von=von)


@transaction.atomic
def streichen(ws, von: str, weg=Streichung.Weg.HAND) -> None:
    """Streichen: Eintrag in die Streichungsliste, Antrag gilt als abgelehnt."""
    a = ws.antrag
    Streichung.objects.create(antragsnummer=a.nummer, name=a.name,
                              termin_text=str(ws.termin) if ws.termin else "", weg=weg,
                              von=von)  # fmt: skip
    _setzen(ws, S.GESTRICHEN)
    if a.status != Antrag.Status.ABGELEHNT:
        a.status_setzen(Antrag.Status.ABGELEHNT, von)
    from apps.warteliste import vorberechnung  # ein Antrag weniger offen → beide neu rechnen

    vorberechnung.veraltet(dubletten=True, abgleich=True)


def status_setzen(ws, status: str, von: str, wartezeit_bis: dt.date | None = None) -> None:
    if status == S.GESTRICHEN:
        streichen(ws, von)
        return
    if status == S.WARTEZEIT:
        if not wartezeit_bis:
            raise ValueError("Für „Wartezeit“ bitte das Datum angeben.")
        _setzen(ws, S.WARTEZEIT, wartezeit_bis=wartezeit_bis)
        anmerken(ws.antrag, f"Wartezeit bis {wartezeit_bis:%d.%m.%Y}", von)
        return
    if status == S.ENTSCHULDIGT and ws.termin:
        anmerken(ws.antrag, f"Entschuldigt für den Termin {ws.termin}", von)
    if status == S.BESCHEID_FEHLT:
        # War da, aber ohne gültigen Bescheid: bleibt stehen, bis die Person sich meldet – keine
        # Mail, kein Streichen von selbst.
        wann = f" beim Termin {ws.termin}" if ws.termin else ""
        _setzen(ws, S.BESCHEID_FEHLT, wartezeit_bis=None)
        anmerken(ws.antrag, f"Kein gültiger Bescheid{wann}", von)
        return
    if status == S.BESCHEID_DA:
        # Hat sich gemeldet: wie „wartend“ bei der nächsten Einladung, alten Termin lösen.
        _setzen(ws, S.BESCHEID_DA, termin=None, wartezeit_bis=None)
        anmerken(ws.antrag, "Bescheid liegt vor", von)
        return
    if status == S.WIEDER_BEREIT:
        # Zurückgemeldet (z. B. Unterlagen da): wie „wartend" bei der nächsten Einladung
        # berücksichtigt, aber als eigener Status erkennbar; alten (verpassten) Termin lösen.
        _setzen(ws, S.WIEDER_BEREIT, termin=None, wartezeit_bis=None)
        anmerken(ws.antrag, "Wieder bereit für eine Einladung", von)
        return
    if ws.status == S.GESTRICHEN and ws.antrag.status == Antrag.Status.ABGELEHNT:
        ws.antrag.status_setzen(Antrag.Status.IN_BEARBEITUNG, von)  # Streichen zurückgenommen
    _setzen(ws, status, wartezeit_bis=None)


# ── Mails ────────────────────────────────────────────────────────────────────


def ort(termin, e=None) -> str:
    if termin and termin.ort.strip():
        return termin.ort.strip()
    e = e or WartelisteEinstellungen.laden()
    if e.ort.strip():
        return e.ort.strip()
    t = TafelEinstellungen.laden()
    return "\n".join(x for x in (t.name, t.strasse, f"{t.plz} {t.ort}".strip()) if x)


def _werte(antrag, termin, e, deutsch=True) -> dict:
    """Platzhalter; außer im deutschen Teil ohne deutsche Wochentage und „Uhr“."""
    datum = f"{termin.datum:%d.%m.%Y}"
    return {
        "vorname": antrag.vorname, "nachname": antrag.nachname,
        "datum": f"{TAGE[termin.datum.weekday()]} {datum}" if deutsch else datum,
        "von": f"{termin.von:%H:%M}", "bis": f"{termin.bis:%H:%M}" if termin.bis else "",
        "ort": ort(termin, e).replace("\n", ", "),
    }  # fmt: skip


def einsetzen(vorlage: str, werte: dict) -> str:
    for k, v in werte.items():
        vorlage = vorlage.replace("{" + k + "}", v)
    return vorlage


UEBERSETZUNGEN = Path(__file__).resolve().parent / "uebersetzungen"
EINLADUNG = ["betreff", "anrede", "einleitung", "schluss", "mitbringen", "gruss"]
ABSAGE = ["absage_betreff", "anrede", "absage_text", "gruss"]


@cache
def mitgeliefert(code: str) -> dict[str, str]:
    """Mitgelieferte Übersetzung der Vorgabetexte und Beschriftungen (uebersetzungen/)."""
    pfad = UEBERSETZUNGEN / f"{code}.json"
    return json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else {}


def vorgabe(feld: str) -> str:
    return WartelisteEinstellungen._meta.get_field(feld).default


def text_in(code: str, feld: str, e, eigene=None) -> str | None:
    """Text eines Feldes in einer Sprache: der deutsche Text der Tafel; sonst die eigene
    Übersetzung, ohne sie die mitgelieferte (nur solange der deutsche Text der Vorgabe
    entspricht). ``None``: keine Übersetzung."""
    deutsch = getattr(e, feld)
    if code == "de" or not deutsch.strip():
        return deutsch
    if eigene is not None and getattr(eigene, feld).strip():
        return getattr(eigene, feld)
    if deutsch.strip() == vorgabe(feld).strip():
        return mitgeliefert(code).get(feld)
    return None


def fehlende(code: str, e=None) -> list[str]:
    """Felder, für die in ``code`` eine Übersetzung fehlt (die Mail kommt dann nur deutsch)."""
    e = e or WartelisteEinstellungen.laden()
    eigene = WartelisteText.objects.filter(sprache=code).first()
    return [f for f in WartelisteEinstellungen.TEXTFELDER
            if text_in(code, f, e, eigene) is None]  # fmt: skip


def sprachen_mit_luecke(e=None) -> list:
    """Sprachen, in denen ein geänderter deutscher Text keine Übersetzung hat (die Mail kommt
    dort nur deutsch) – alle Sprachen mit einer Abfrage."""
    e = e or WartelisteEinstellungen.laden()
    if not eigene_deutsche_texte(e):
        return []
    eigene = {t.sprache: t for t in WartelisteText.objects.all()}
    return [s for s in sprachen.SPRACHEN if s.code != "de"
            and any(text_in(s.code, f, e, eigene.get(s.code)) is None
                    for f in WartelisteEinstellungen.TEXTFELDER)]  # fmt: skip


EINLADUNG_ZWECK = "ihre Einladungs- und Absagemails zu einem Anmeldetermin"


def eigene_deutsche_texte(e=None) -> dict[str, str]:
    """Deutsche Texte, die von der Vorgabe abweichen (nur sie braucht es zu übersetzen)."""
    e = e or WartelisteEinstellungen.laden()
    return {f: getattr(e, f) for f in WartelisteEinstellungen.TEXTFELDER
            if getattr(e, f).strip() and getattr(e, f).strip() != vorgabe(f).strip()}  # fmt: skip


def ki_uebersetzen(code: str) -> int:
    """Übersetzt die eigenen deutschen Texte mit KI (ADR 0082) und speichert sie als Texte der
    Sprache ``code``; liefert die Zahl der übernommenen Texte."""
    from apps.antraege import uebersetzen

    texte = eigene_deutsche_texte()
    if not texte or code == "de":
        return 0
    neu = uebersetzen.uebersetzen(texte, code, zweck=EINLADUNG_ZWECK)
    ziel = WartelisteText.objects.filter(sprache=code).first() or WartelisteText(sprache=code)
    for feld, wert in neu.items():
        setattr(ziel, feld, wert)
    ziel.save()
    return len(neu)


def _teil(antrag, termin, e, code: str, absage: bool) -> dict | None:
    """Inhalt der Mail in einer Sprache; ``None``, wenn eine Übersetzung fehlt."""
    eigene = None if code == "de" else WartelisteText.objects.filter(sprache=code).first()
    texte = {f: text_in(code, f, e, eigene) for f in (ABSAGE if absage else EINLADUNG)}
    if any(t is None for t in texte.values()):
        return None
    w = _werte(antrag, termin, e, deutsch=code == "de")
    if code == "de":
        zeit = f"{w['von']} Uhr" + (f" bis {w['bis']} Uhr" if w["bis"] else "")
    else:
        zeit = w["von"] + (f" – {w['bis']}" if w["bis"] else "")
    s = sprachen.sprache(code)
    from apps.core import html as kernhtml

    def formatiert(roh):  # Für die HTML-Mail: eigenes HTML bereinigt, reiner Text mit Umbrüchen.
        return kernhtml.anzeigen(roh, roh, **w)

    def klar(roh):  # Für die Nur-Text-Mail: HTML entfernt.
        return kernhtml.als_text(einsetzen(roh, w))

    haupttext = texte["absage_text" if absage else "einleitung"]
    return {
        "code": code, "rtl": s.rtl, "l": mitgeliefert(code) or mitgeliefert("de"),
        "betreff": einsetzen(texte["absage_betreff" if absage else "betreff"], w),
        "anrede": einsetzen(texte["anrede"], w),
        "einleitung": klar(haupttext), "einleitung_html": formatiert(haupttext),
        "schluss": "" if absage else klar(texte["schluss"]),
        "schluss_html": "" if absage else formatiert(texte["schluss"]),
        "mitbringen": [] if absage else [z.strip() for z in texte["mitbringen"].splitlines()
                                         if z.strip()],
        "gruss": klar(texte["gruss"]), "gruss_html": formatiert(texte["gruss"]),
        "datum": w["datum"], "zeit": zeit, "ort": ort(termin, e), "absage": absage,
    }  # fmt: skip


def mail_inhalt(antrag, termin, absage=False) -> tuple[str, str, str]:
    """(Betreff, Text, HTML) der Einladung oder Absage: Deutsch und darunter die Sprache zur
    Staatsangehörigkeit bzw. des Antrags (wie die Antragsbestätigung), wenn es für alle Texte
    eine Übersetzung gibt."""
    e = WartelisteEinstellungen.laden()
    teile = [t for code in sprachen.mail_sprachen(antrag)
             if (t := _teil(antrag, termin, e, code, absage))]  # fmt: skip
    betreff = " / ".join(dict.fromkeys(t["betreff"] for t in teile))
    text = "\n----------\n\n".join(
        render_to_string("warteliste/mail.txt", t).strip() + "\n" for t in teile
    )
    tafel = TafelEinstellungen.laden()
    html = render_to_string("warteliste/mail.html", {
        "teile": teile, "betreff": betreff, "absage": absage, "tafel": tafel,
        "tafel_name": tafel.name or "Tafel", "logo_url": _logo_url(tafel),
        "kopfzeile_html": _kopfzeile_html(e),
    })  # fmt: skip
    return betreff, text, html


def _logo_url(tafel) -> str:
    """Absolute Adresse des Tafel-Logos für die Mail (Mailprogramme brauchen eine volle Adresse).
    Im Entwicklungsmodus ohne Domain die relative Adresse – reicht für die Vorschau."""
    from django.conf import settings

    if not tafel.logo:
        return ""
    return f"https://{settings.DOMAIN}{tafel.logo.url}" if settings.DOMAIN else tafel.logo.url


def _kopfzeile_html(e):
    """Bereinigte Kopfzeile (für alle Sprachen gleich); leer, wenn nichts hinterlegt ist."""
    from apps.core import html as kernhtml

    return kernhtml.anzeigen(e.kopfzeile, "") if e.kopfzeile.strip() else ""


def _wegbeschreibung_anhang(e) -> list[tuple[str, bytes, str]]:
    """Die hinterlegte Wegbeschreibung als Mail-Anhang (nur der Einladung). Fehlt die Datei oder
    lässt sie sich nicht lesen, wird einfach nichts angehängt."""
    import contextlib
    import mimetypes
    import os

    if not e.wegbeschreibung:
        return []
    try:
        e.wegbeschreibung.open("rb")
        daten = e.wegbeschreibung.read()
    except OSError:
        return []
    finally:
        with contextlib.suppress(Exception):
            e.wegbeschreibung.close()
    name = os.path.basename(e.wegbeschreibung.name) or "Wegbeschreibung"
    typ = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return [(name, daten, typ)]


def _senden(antrag, termin, absage=False) -> str:
    """Leer bei Erfolg, sonst der Fehler (verständlich)."""
    if not antrag.email:
        return "keine E-Mail-Adresse"
    betreff, text, html = mail_inhalt(antrag, termin, absage)
    anhaenge = [] if absage else _wegbeschreibung_anhang(WartelisteEinstellungen.laden())
    try:
        mail.senden(betreff, text, [antrag.email], html=html, anhaenge=anhaenge,
                    art="warteliste")  # fmt: skip
    except mail.MailFehler as fehler:
        return str(fehler)
    return ""


# ── Einladen und Absagen ─────────────────────────────────────────────────────


def einlade_hindernis(a, heute=None) -> str:
    """Warum ein Antrag nicht eingeladen wird (abgeschlossen, Wartezeit, offene Sperrzeit); leer,
    wenn nichts dagegen spricht. Dieselbe Prüfung nutzt die Vorschau vor dem Senden."""
    heute = heute or timezone.localdate()
    ws, _ = Wartestand.objects.get_or_create(antrag=a)
    if ws.status in Wartestand.ABGESCHLOSSEN:
        return f"{ws.get_status_display()} – nicht eingeladen"
    if ws.status == S.BESCHEID_FEHLT:
        return "Bescheid fehlt – erst einladen, wenn der Bescheid vorliegt"
    if ws.status == S.WARTEZEIT and ws.wartezeit_bis and ws.wartezeit_bis >= heute:
        return f"Wartezeit bis {ws.wartezeit_bis:%d.%m.%Y} – nicht eingeladen"
    if hinweis := sperre_offen(a, heute):
        return f"{hinweis} – erst im Abgleich prüfen, nicht eingeladen"
    return ""


def einladen(antraege, termin, von: str, mail_senden=True, heute=None) -> list[dict]:
    """Lädt zum Termin ein; liefert je Antrag {antrag, ok, hinweis}."""
    heute = heute or timezone.localdate()
    ergebnisse = []
    gesendet = 0
    for a in antraege:
        if hindernis := einlade_hindernis(a, heute):
            ergebnisse.append({"antrag": a, "ok": False, "hinweis": hindernis})
            continue
        ws = Wartestand.objects.get(antrag=a)
        fehler = _senden(a, termin) if mail_senden else ""
        weg = "E-Mail" if mail_senden and not fehler else "ohne Mail"
        Einladung.objects.create(antrag=a, termin=termin, termin_text=str(termin), von=von,
                                 weg=weg, fehler=fehler if mail_senden else "")  # fmt: skip
        _setzen(ws, S.EINGELADEN, termin=termin, eingeladen_am=timezone.now(), wartezeit_bis=None)
        if a.status == Antrag.Status.NEU:
            a.status_setzen(Antrag.Status.IN_BEARBEITUNG, von)
        if not mail_senden:
            hinweis = "eingeladen (ohne Mail – bitte anrufen oder Brief)"
        elif fehler:
            hinweis = f"eingeladen, Mail nicht gesendet: {fehler} – bitte anrufen oder Brief"
        else:
            hinweis = f"Einladung an {a.email} gesendet"
            gesendet += 1
        ergebnisse.append({"antrag": a, "ok": not fehler, "hinweis": hinweis})
    if gesendet:
        _in_versaende(termin, von, gesendet)
    return ergebnisse


def _in_versaende(termin, von: str, gesendet: int) -> None:
    """Die Einladungen zu einem Termin stehen als eine Zeile in der Liste „Versände“ der
    Serienbriefe – nur die Anzahl; wer eingeladen ist, steht am Termin."""
    from apps.serienbriefe import versand
    from apps.serienbriefe.models import Versand

    versand.eintragen(
        art=Versand.Art.EMAIL, von=von, name="Einladung zum Termin", mail_art="warteliste",
        betreff=f"Einladung zum Termin am {termin.datum:%d.%m.%Y}",
        auswahl="Warteliste · Einladung zum Termin", anzahl=gesendet,
    )  # fmt: skip


def absagen(termin, antraege, von: str) -> list[dict]:
    """Termin für diese Antragsteller absagen: Mail, danach wieder wartend (ohne Termin)."""
    ergebnisse = []
    for a in antraege:
        ws = Wartestand.objects.filter(antrag=a, termin=termin).first()
        if ws is None:
            continue
        fehler = _senden(a, termin, absage=True)
        Einladung.objects.create(
            antrag=a, termin=termin, termin_text=str(termin), art=Einladung.Art.ABSAGE, von=von,
            weg="ohne Mail" if fehler else "E-Mail", fehler=fehler,
        )  # fmt: skip
        _setzen(ws, S.WARTEND, termin=None)
        ergebnisse.append({"antrag": a, "ok": not fehler,
                           "hinweis": f"Absage nicht gesendet: {fehler} – bitte anrufen"
                           if fehler else f"Absage an {a.email} gesendet"})  # fmt: skip
    return ergebnisse


# ── Dubletten unter den Anträgen ─────────────────────────────────────────────


def dubletten() -> list[dict]:
    """Paare offener Anträge mit sehr ähnlichem Namen (oder gleichem Geburtsdatum und Namen)."""
    antraege = list(
        Antrag.objects
        .exclude(wartestand__status__in=Wartestand.ABGESCHLOSSEN)
        .order_by("eingegangen_am")
    )  # fmt: skip
    ignoriert = set(DubletteIgnoriert.objects.values_list("a_id", "b_id"))
    # Namen einmal normalisieren statt bei jedem Paarvergleich neu – sonst dauert die Suche bei
    # vielen offenen Anträgen zu lange. Ergebnis bleibt gleich (dieselbe Ähnlichkeitsrechnung).
    norm = [(a, aufnahme.normal(a.vorname), aufnahme.normal(a.nachname)) for a in antraege]
    paare = []
    for i, (a, av, an) in enumerate(norm):
        for b, bv, bn in norm[i + 1 :]:
            if (min(a.pk, b.pk), max(a.pk, b.pk)) in ignoriert:
                continue
            name = aufnahme._aehnlichkeit_n(av, an, bv, bn)
            gleich_geb = a.geburtsdatum and a.geburtsdatum == b.geburtsdatum
            if name >= DUBLETTE_AB or (gleich_geb and name >= 0.6):
                gruende = [f"Name zu {round(name * 100)} % ähnlich"]
                if gleich_geb:
                    gruende.append("gleiches Geburtsdatum")
                if a.email and a.email.lower() == b.email.lower():
                    gruende.append("gleiche E-Mail")
                paare.append({"a": a, "b": b, "punkte": round(name * 100) + (20 if gleich_geb
                              else 0), "gruende": gruende})  # fmt: skip
    return sorted(paare, key=lambda p: -p["punkte"])


def ignorieren(a, b, benutzer) -> None:
    x, y = sorted([a.pk, b.pk])
    DubletteIgnoriert.objects.get_or_create(a_id=x, b_id=y, defaults={"von": benutzer})
    from apps.warteliste import vorberechnung

    vorberechnung.veraltet(dubletten=True)


@transaction.atomic
def zusammenfuehren(behalten, weg, von: str) -> None:
    """Den doppelten Antrag streichen und beim anderen vermerken."""
    from apps.antraege import mehrfach

    anmerken(behalten, mehrfach.text(f"{timezone.localtime(weg.eingegangen_am):%d.%m.%Y}",
                                     weg.nummer), von)  # fmt: skip
    ws, _ = Wartestand.objects.get_or_create(antrag=weg)
    streichen(ws, von, Streichung.Weg.DUBLETTE)


# ── Abgleich mit dem Kundenstamm ─────────────────────────────────────────────


def _alter(geburt: dt.date | None, heute: dt.date) -> int | None:
    if not geburt:
        return None
    return heute.year - geburt.year - ((heute.month, heute.day) < (geburt.month, geburt.day))


def _ausnahme(haushalt, heute, e, antrag=None) -> tuple[list[str], list[str]]:
    """Ausnahme von der Sperrzeit: (Gründe, wer sie nicht erfüllt).

    Die Ausnahme gilt nur, wenn **jede erwachsene Person** des Haushalts eine der Bedingungen
    erfüllt (Alter ab ``ausnahme_ab_alter`` oder das Ja/Nein-Feld, z. B. „Schwerbehindert“; am
    Haushalt gesetzt gilt das Feld für alle). Ist eine Person jünger und hat das Merkmal nicht,
    greift die Ausnahme für den ganzen Haushalt nicht. Kinder zählen nicht mit.

    Mit ``antrag`` zählen auch dessen Personen: Wer sich neu anmeldet, kommt mit dem Haushalt
    von heute – der Kundenstamm kennt oft nur den früheren (z. B. allein die Hauptperson). Wer
    dort mit demselben Geburtsdatum steht, ist schon beurteilt; für die übrigen zählt das Alter."""
    feld = e.ausnahme_feld if e.ausnahme_feld and e.ausnahme_feld.aktiv else None
    if not e.ausnahme_ab_alter and feld is None:
        return [], []
    haushalt_hat = feld is not None and haushalt.zusatz.get(feld.schluessel) is True
    kind_bis = KundenEinstellungen.laden().kind_bis_alter
    gruende, fehlt = [], []
    for p in haushalt.personen.all():
        alter = _alter(p.geburtsdatum, heute)
        if alter is not None and alter <= kind_bis:
            continue
        name = f"{p.vorname} {p.nachname}".strip()
        if feld is not None and (haushalt_hat or p.zusatz.get(feld.schluessel) is True):
            gruende.append(feld.bezeichnung)
        elif e.ausnahme_ab_alter and alter is not None and alter >= e.ausnahme_ab_alter:
            gruende.append(f"{alter} Jahre")
        else:
            fehlt.append(f"{name} ({alter} Jahre)" if alter is not None else name)
    if antrag is not None:
        bekannt = {p.geburtsdatum for p in haushalt.personen.all() if p.geburtsdatum}
        for p in [antrag, *antrag.personen.all()]:
            alter = _alter(p.geburtsdatum, heute)
            if p.geburtsdatum in bekannt or (alter is not None and alter <= kind_bis):
                continue
            if e.ausnahme_ab_alter and alter is not None and alter >= e.ausnahme_ab_alter:
                gruende.append(f"{alter} Jahre")
            else:
                name = f"{p.vorname} {p.nachname}".strip()
                fehlt.append(f"{name} ({alter} Jahre, im Antrag)" if alter is not None
                             else f"{name} (im Antrag)")  # fmt: skip
    if fehlt or not gruende:
        return [], fehlt
    return list(dict.fromkeys(gruende)), []


def _sperre_bis(haushalt, heute) -> tuple[bool, dt.date | None]:
    """(gesperrt?, Ende der Sperre) – aus den aktiven Sperren bzw. dem Status „gesperrt“. Ohne
    Enddatum (unbefristet) ist das Ende None."""
    aktive = [s for s in haushalt.sperren.all() if s.ist_aktiv(heute)]
    if not aktive and haushalt.status != haushalt.Status.GESPERRT:
        return False, None
    if not aktive or any(s.bis is None for s in aktive):
        return True, None
    return True, max(s.bis for s in aktive)


def hinweise(haushalt, person, heute, e=None, antrag=None) -> list[dict]:
    """Was der Treffer im Kundenstamm für den Antrag bedeutet: {text, art} (ok/info/sperr).
    ``antrag``: Seine Personen zählen bei der Ausnahme von der Sperrzeit mit."""
    e = e or WartelisteEinstellungen.laden()
    erg = []
    frei, fehlt = _ausnahme(haushalt, heute, e, antrag)
    gesperrt, sperre_ende = _sperre_bis(haushalt, heute)
    if gesperrt:
        # Gesperrte werden nicht eingeladen: Wartezeit bis zum Ablauf der Sperre (unbefristet:
        # zunächst ein Jahr, dann erneut prüfen). Eine Ausnahme von der Sperrzeit ändert das nicht.
        frei = []
        if sperre_ende:
            erg.append({"text": f"Haushalt ist gesperrt bis {sperre_ende:%d.%m.%Y} – nicht "
                        "einladen", "art": "sperr",
                        "bis": sperre_ende + dt.timedelta(days=1)})  # fmt: skip
        else:
            erg.append({"text": "Haushalt ist unbefristet gesperrt – nicht einladen (Wartezeit "
                        "zunächst ein Jahr, dann erneut prüfen)", "art": "sperr",
                        "bis": heute + dt.timedelta(days=365)})  # fmt: skip
    bis = haushalt.ausweis_gueltig_bis
    vorbei = False  # Sperrzeit schon abgelaufen: ob es eine Ausnahme gäbe, spielt keine Rolle
    if bis is None:
        erg.append({"text": "Ausweis ohne Ablaufdatum im Kundenstamm", "art": "info"})
    elif bis >= heute:
        erg.append({"text": f"Ausweis noch gültig bis {bis:%d.%m.%Y} – Verlängerung statt "
                    "Neuanmeldung", "art": "info", "gueltig": True})  # fmt: skip
    else:
        sperre = aufnahme.monat_plus(bis, e.sperrzeit_monate, False) if e.sperrzeit_monate else bis
        if frei:
            erg.append({"text": f"Ausweis abgelaufen am {bis:%d.%m.%Y}; keine Sperrzeit "
                        f"({', '.join(frei)}) – direkt verlängern", "art": "ok"})  # fmt: skip
        elif heute < sperre:
            erg.append({"text": f"Ausweis abgelaufen am {bis:%d.%m.%Y} – Sperrzeit bis "
                        f"{sperre:%d.%m.%Y}", "art": "sperr", "bis": sperre})  # fmt: skip
        else:
            vorbei = True
            erg.append({"text": f"Ausweis abgelaufen am {bis:%d.%m.%Y} – Sperrzeit vorbei, "
                        "Neuanmeldung möglich", "art": "ok"})  # fmt: skip
    if frei and bis and bis >= heute:
        erg.append({"text": f"Ausnahme von der Sperrzeit: {', '.join(frei)}", "art": "ok"})
    if fehlt and not gesperrt and not vorbei:
        erg.append({"text": "Keine Ausnahme von der Sperrzeit: nicht alle Erwachsenen erfüllen "
                    f"eine Bedingung ({', '.join(fehlt)})", "art": "info"})  # fmt: skip
    return erg


def _wartezeit_bis(hinw: list[dict]) -> dt.date | None:
    """Das späteste Ende aus Sperre und Sperrzeit (None = keine Wartezeit)."""
    return max((h["bis"] for h in hinw if h.get("bis")), default=None)


def _offene_treffer(a, heute, e) -> list[dict]:
    """Treffer eines Antrags, die noch niemand geprüft hat (mit Hinweisen und Folge)."""
    entschieden = set(AbgleichEntscheidung.objects.filter(antrag=a)
                      .values_list("kundennummer", flat=True))  # fmt: skip
    treffer = [t for t in aufnahme.treffer(a)
               if t["haushalt"].kundennummer not in entschieden]  # fmt: skip
    for t in treffer:
        t["hinweise"] = hinweise(t["haushalt"], t["person"], heute, e, a)
        t["folge"] = folge(t["hinweise"])
    return treffer


def folge(hinw: list[dict]) -> str:
    """Was „Ja, derselbe Haushalt“ auslöst (für den Knopf)."""
    sperre = _wartezeit_bis(hinw)
    if sperre:
        return f"Wartezeit bis {sperre:%d.%m.%Y}"
    if any(h.get("gueltig") for h in hinw):
        return "als Verlängerung vermerken"
    return "mit dem Kunden verknüpfen"


def kundenabgleich(antraege, heute=None) -> list[dict]:
    """Je Antrag die ähnlichsten, noch nicht geprüften Haushalte mit Hinweisen; Anträge mit
    Sperrzeit zuerst. Anträge, bei denen schon „derselbe Haushalt“ bestätigt ist, fehlen."""
    heute = heute or timezone.localdate()
    e = WartelisteEinstellungen.laden()
    ergebnis = []
    for a in antraege:
        if a.abgleich.filter(gleich=True).exists():
            continue
        treffer = _offene_treffer(a, heute, e)
        if not treffer:
            continue
        sperr = any(h["art"] == "sperr" for t in treffer for h in t["hinweise"])
        ergebnis.append({"antrag": a, "treffer": treffer, "sperr": sperr})
    return sorted(ergebnis, key=lambda x: (not x["sperr"], -x["treffer"][0]["punkte"]))


def sperre_offen(a, heute=None, e=None) -> str:
    """Hinweis, wenn ein ungeprüfter ähnlicher Haushalt in der Sperrzeit ist (sonst "")."""
    if AbgleichEntscheidung.objects.filter(antrag=a, gleich=True).exists():
        return ""
    heute = heute or timezone.localdate()
    e = e or WartelisteEinstellungen.laden()
    for t in _offene_treffer(a, heute, e):
        for h in t["hinweise"]:
            if h["art"] == "sperr":
                return f"möglicherweise Kunde {t['haushalt'].kundennummer}: {h['text']}"
    return ""


def offene_sperren(antraege, heute=None) -> dict[int, str]:
    """{Antrag-pk: Hinweis} für die Warteliste; zehn Minuten zwischengespeichert, weil der
    Vergleich mit dem ganzen Kundenstamm dauert."""
    from django.core.cache import cache

    heute = heute or timezone.localdate()
    e = WartelisteEinstellungen.laden()
    stand = (AbgleichEntscheidung.objects.count(),
             Haushalt.objects.order_by("-geaendert_am").values_list("geaendert_am", flat=True)
             .first())  # fmt: skip
    # Ergebnis je Antrag zehn Minuten zwischenspeichern; den ähnlichen Haushalt sucht aufnahme über
    # den Trigramm-Index, der Cache spart nur die wiederholte Abfrage beim erneuten Seitenaufbau.
    ergebnis = {}
    for a in antraege:
        schluessel = f"warteliste-sperre-{a.pk}-{hash(stand)}"
        hinweis = cache.get(schluessel)
        if hinweis is None:
            hinweis = sperre_offen(a, heute, e)
            cache.set(schluessel, hinweis, 600)
        if hinweis:
            ergebnis[a.pk] = hinweis
    return ergebnis


@transaction.atomic
def entscheiden(a, kundennummer: str, gleich: bool, von: str, heute=None,
                von_hand: bool = False) -> str:  # fmt: skip
    """Ergebnis der Prüfung eines Treffers festhalten und anwenden; liefert eine Meldung.
    Derselbe Haushalt in der Sperrzeit → Wartezeit bis zum Ende der Sperrzeit; Ausweis noch
    gültig → Antrag als Verlängerung mit Kundennummer; sonst nur verknüpfen. ``von_hand``: die
    Kundennummer wurde auf der Antragsseite eingetippt (kein Treffer) und gilt auch statt einer
    schon im Antrag stehenden."""
    from apps.warteliste import vorberechnung

    heute = heute or timezone.localdate()
    stand = vorberechnung.abgleich_signatur()  # nur diesen Antrag erneuern, nicht alles verwerfen
    if not gleich:
        AbgleichEntscheidung.objects.update_or_create(
            antrag=a, kundennummer=kundennummer,
            defaults={"gleich": False, "von": von, "ergebnis": "anderer Haushalt"})  # fmt: skip
        vorberechnung.abgleich_antrag_erneuern(a.pk, stand)
        return f"Antrag {a.nummer}: Kunde {kundennummer} ist ein anderer Haushalt."
    h = Haushalt.objects.filter(kundennummer=kundennummer).first()
    if h is None:
        if von_hand:
            raise ValueError(f"Eine Kundennummer {kundennummer} gibt es im Kundenstamm nicht.")
        raise ValueError(f"Kunde {kundennummer} gibt es nicht mehr.")
    hinw = hinweise(h, h.hauptperson, heute, antrag=a)
    texte = "; ".join(x["text"] for x in hinw)
    anmerken(a, f"Abgleich: derselbe Haushalt wie Kunde {kundennummer} ({texte}).", von)
    sperre = _wartezeit_bis(hinw)
    ws, _ = Wartestand.objects.get_or_create(antrag=a)
    if sperre:
        status_setzen(ws, S.WARTEZEIT, von, wartezeit_bis=sperre)
        ergebnis = f"Wartezeit bis {sperre:%d.%m.%Y}"
    elif any(x.get("gueltig") for x in hinw):
        a.art = Antrag.Art.VERLAENGERUNG
        ergebnis = "als Verlängerung vermerkt"
    else:
        ergebnis = "mit dem Kunden verknüpft"
    if not a.kundennummer or von_hand:
        a.kundennummer = h.kundennummer
    a.save(update_fields=["art", "kundennummer"])
    AbgleichEntscheidung.objects.update_or_create(
        antrag=a, kundennummer=kundennummer,
        defaults={"gleich": True, "von": von, "ergebnis": ergebnis})  # fmt: skip
    vorberechnung.abgleich_antrag_erneuern(a.pk, stand)
    return f"Antrag {a.nummer}: derselbe Haushalt wie Kunde {kundennummer} – {ergebnis}."


def offene_antraege():
    return (Antrag.objects
            .exclude(wartestand__status__in=Wartestand.ABGESCHLOSSEN)
            .filter(Q(status__in=Antrag.OFFEN)))  # fmt: skip


def vorbei(jetzt=None) -> Q:
    """Termine, die vorbei sind: an einem früheren Tag oder heute schon zu Ende (Ende = „bis“,
    ohne „bis“ der Beginn)."""
    jetzt = timezone.localtime(jetzt) if jetzt else timezone.localtime()
    ende_vorbei = Q(bis__lt=jetzt.time()) | Q(bis__isnull=True, von__lt=jetzt.time())
    return Q(datum__lt=jetzt.date()) | (Q(datum=jetzt.date()) & ende_vorbei)


def kommende_termine(jetzt=None):
    """Termine, die noch bevorstehen oder heute noch laufen."""
    return Termin.objects.exclude(vorbei(jetzt))


# ── Auskunft nach Art. 15 ────────────────────────────────────────────────────


def auskunft(antrag, pdf) -> None:
    ws = Wartestand.objects.filter(antrag=antrag).select_related("termin").first()
    einladungen = list(antrag.einladungen.all())
    if ws is None and not einladungen:
        return
    pdf.ueberschrift("Warteliste")
    if ws:
        pdf.angaben([
            ("Stand", ws.get_status_display()),
            ("Wartezeit bis", f"{ws.wartezeit_bis:%d.%m.%Y}" if ws.wartezeit_bis else ""),
            ("Termin", str(ws.termin) if ws.termin else ""),
        ])  # fmt: skip
    pdf.tabelle(["Am", "Art", "Termin", "Weg"],
                [[f"{timezone.localtime(e.gesendet_am):%d.%m.%Y %H:%M}", e.get_art_display(),
                  e.termin_text, e.weg] for e in einladungen],
                breiten=[0.2, 0.15, 0.4, 0.25])  # fmt: skip
