"""Wechselwunsch eines Kunden: andere Uhrzeit, anderer Tag oder andere Ausgabestelle (ADR 0173).

Am Einlass oder im Büro wird der Wunsch Schritt für Schritt eingegrenzt (``moeglichkeiten()``
bietet nur Kundengruppen mit freiem Platz an) und als ``Wechselwunsch`` samt Notiz festgehalten.
Entschieden wird er von jemandem mit dem Recht ``kunden.wechsel_entscheiden``; der Kunde bekommt
die Antwort per E-Mail. Damit das geht, prüft ``erreichbar()`` vorher, ob am Haushalt E-Mail und
Telefon stehen; fehlendes wird beim Eintragen nachgetragen.
"""

import datetime as dt
import hashlib
import json
import secrets
from functools import cache
from pathlib import Path

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.html import escape, linebreaks

from apps.ausgabe.ampel import WOCHENTAGE, wochentage
from apps.core import mail
from apps.kunden import gruppen, historie, verlegung
from apps.kunden.models import (
    Abholung,
    Ausgabestelle,
    GeplanterWechsel,
    Haushalt,
    HaushaltEreignis,
    Kundengruppe,
    Notiz,
    Wechselwunsch,
)

RICHTUNGEN = [("frueher", "früher"), ("spaeter", "später"), ("egal", "egal, nur anders")]
TAGNAMEN = dict(zip(
    WOCHENTAGE,
    ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    strict=True,
))  # fmt: skip


class WechselFehler(ValueError):
    pass


def _name(benutzer) -> str:
    return (benutzer.get_full_name() or benutzer.get_username())[:150]


def gruppe_text(g: Kundengruppe | None) -> str:
    """„Zentrale – Mi 12:30 (Mi, 12:30 Uhr)“: so, dass man es am Einlass vorlesen kann."""
    if g is None:
        return "keine Kundengruppe"
    teile = [", ".join(wochentage(g.wochentage))]
    if g.uhrzeit:
        teile.append(f"{g.uhrzeit:%H:%M} Uhr")
    zusatz = ", ".join(t for t in teile if t)
    stelle = f"{g.ausgabestelle.name} – " if g.ausgabestelle_id else ""
    return f"{stelle}{g.name}" + (f" ({zusatz})" if zusatz else "")


def arten(h: Haushalt) -> list[tuple[str, str]]:
    """Was sich ändern kann. Ohne Kundengruppe (oder ohne Ausgabestelle) gibt es keinen
    „selben Tag“ – dann bleibt nur die Wahl der Ausgabestelle."""
    eigene = h.kundengruppe
    if eigene is None or eigene.ausgabestelle_id is None:
        return [(Wechselwunsch.Art.STELLE.value, "eine Ausgabestelle wählen")]
    return [(a.value, a.label) for a in Wechselwunsch.Art if a != Wechselwunsch.Art.TAFEL]


def tage_zur_wahl(h: Haushalt) -> list[tuple[str, str]]:
    """Andere Wochentage, an denen die eigene Ausgabestelle ausgibt."""
    eigene = h.kundengruppe
    if eigene is None or eigene.ausgabestelle_id is None:
        return []
    meine = set(wochentage(eigene.wochentage))
    da = set()
    for g in Kundengruppe.objects.filter(
        aktiv=True, intern=False, ausgabestelle=eigene.ausgabestelle_id
    ):
        da |= set(wochentage(g.wochentage))
    return [(t, TAGNAMEN[t]) for t in WOCHENTAGE if t in da and t not in meine]


def stellen_zur_wahl(h: Haushalt) -> list[Ausgabestelle]:
    """Andere aktive Ausgabestellen mit mindestens einer Kundengruppe."""
    eigene = h.kundengruppe.ausgabestelle_id if h.kundengruppe_id else None
    return list(
        Ausgabestelle.objects.filter(aktiv=True, kundengruppe__aktiv=True,
                                     kundengruppe__intern=False)
        .exclude(pk=eigene).distinct().order_by("name")
    )  # fmt: skip


def moeglichkeiten(h: Haushalt, was: str, richtung: str = "", tag: str = "",
                   stelle: int | None = None) -> list[dict]:  # fmt: skip
    """Die Kundengruppen, die zum Wunsch passen und aktuell einen freien Platz haben (geplante
    Zuzüge zählen als belegt, ``aufnahme.freie_gruppen``). Je Eintrag: gruppe, frei, text."""
    from apps.antraege.aufnahme import freie_gruppen

    eigene = h.kundengruppe
    meine_tage = set(wochentage(eigene.wochentage)) if eigene else set()
    passend = []
    for eintrag in freie_gruppen(h):
        g = eintrag["gruppe"]
        if eintrag["eigene"] or g.intern:
            continue
        tage = set(wochentage(g.wochentage))
        if was == Wechselwunsch.Art.UHRZEIT:
            if eigene is None or g.ausgabestelle_id != eigene.ausgabestelle_id:
                continue
            if not tage & meine_tage:
                continue
            beide = g.uhrzeit is not None and eigene.uhrzeit is not None
            if richtung == "frueher" and not (beide and g.uhrzeit < eigene.uhrzeit):
                continue
            if richtung == "spaeter" and not (beide and g.uhrzeit > eigene.uhrzeit):
                continue
        elif was == Wechselwunsch.Art.TAG:
            if eigene is None or g.ausgabestelle_id != eigene.ausgabestelle_id:
                continue
            if tag not in tage:
                continue
        elif was == Wechselwunsch.Art.STELLE:
            if stelle is None or g.ausgabestelle_id != stelle:
                continue
        else:
            continue
        passend.append({"gruppe": g, "frei": eintrag["frei"], "text": gruppe_text(g)})
    passend.sort(key=lambda e: (
        min((WOCHENTAGE.index(t) for t in wochentage(e["gruppe"].wochentage)), default=9),
        e["gruppe"].uhrzeit or dt.time(0), e["gruppe"].name,
    ))  # fmt: skip
    return passend


def erreichbar(h: Haushalt) -> dict:
    """Stehen am Haushalt eine E-Mail-Adresse und eine Telefonnummer? Die Antwort auf den Wunsch
    geht per E-Mail; das Telefon ist für Rückfragen."""
    return {"email": bool(h.email.strip()), "telefon": bool(h.telefon.strip())}


def beschreibung(h: Haushalt, was: str, richtung: str = "", tag: str = "", stelle=None,
                 gruppe: Kundengruppe | None = None) -> str:  # fmt: skip
    if was == Wechselwunsch.Art.UHRZEIT:
        wie = dict(RICHTUNGEN).get(richtung, "")
        text = "andere Uhrzeit am selben Tag" + (f" ({wie})" if wie and richtung != "egal" else "")
    elif was == Wechselwunsch.Art.TAG:
        text = "anderer Tag" + (f": {TAGNAMEN[tag]}" if tag in TAGNAMEN else "")
    else:
        text = "andere Ausgabestelle" + (f": {stelle.name}" if stelle else "")
    if gruppe is not None:
        text += f" → {gruppe_text(gruppe)}"
    else:
        text += " – dazu ist aktuell nichts frei"
    return text[:300]


@transaction.atomic
def eintragen(h: Haushalt, benutzer, was: str, richtung: str = "", tag: str = "",
              stelle: Ausgabestelle | None = None, gruppe: Kundengruppe | None = None,
              anmerkung: str = "", email: str = "", telefon: str = "",
              ohne_email: bool = False, eingetragen_an=None) -> Wechselwunsch:  # fmt: skip
    """Hält den Wunsch fest. Fehlende E-Mail-Adresse und Telefonnummer werden – wenn angegeben –
    am Haushalt gespeichert. Ohne E-Mail-Adresse geht es nur mit ``ohne_email`` (ausdrücklich:
    der Kunde hat keine); ganz ohne Kontakt gar nicht."""
    if was not in dict(arten(h)):
        raise WechselFehler("Bitte wählen, was sich ändern soll.")
    if gruppe is not None:
        erlaubt = {e["gruppe"].pk for e in moeglichkeiten(
            h, was, richtung, tag, stelle.pk if stelle else None)}  # fmt: skip
        if gruppe.pk not in erlaubt:
            raise WechselFehler(
                "Diese Kundengruppe passt nicht zum Wunsch oder ist nicht mehr frei."
            )
    if Wechselwunsch.objects.filter(
        kundennummer=h.kundennummer, status=Wechselwunsch.Status.OFFEN
    ).exists():
        raise WechselFehler("Zu diesem Kunden ist schon ein Wechselwunsch offen.")
    email, telefon = email.strip(), " ".join(telefon.split())[:50]
    da = erreichbar(h)
    if not da["email"] and not email and not ohne_email:
        raise WechselFehler(
            "Bitte die E-Mail-Adresse des Kunden eintragen – oder anhaken, dass er keine hat."
        )
    if not da["telefon"] and not telefon and not (da["email"] or email):
        raise WechselFehler(
            "Ohne E-Mail-Adresse und ohne Telefonnummer können wir den Kunden nicht erreichen. "
            "Bitte mindestens eines eintragen."
        )
    if (email and not da["email"]) or (telefon and not da["telefon"]):
        vorher = historie.schnappschuss(h)
        if email and not da["email"]:
            h.email = email
        if telefon and not da["telefon"]:
            h.telefon = telefon
        h.geaendert_am, h.geaendert_von = timezone.now(), _name(benutzer)
        h.save(update_fields=["email", "telefon", "geaendert_am", "geaendert_von"])
        historie.festhalten(
            h.kundennummer, vorher, historie.schnappschuss(h),
            quelle=HaushaltEreignis.Quelle.BEARBEITUNG, von=_name(benutzer),
            zusatz="Kontakt beim Wechselwunsch nachgetragen",
        )  # fmt: skip
    text = beschreibung(h, was, richtung, tag, stelle, gruppe)
    wunsch = Wechselwunsch.objects.create(
        kundennummer=h.kundennummer, art=was, bisher=gruppe_text(h.kundengruppe)[:150],
        wunsch=text, wunsch_gruppe=gruppe, anmerkung=" ".join(anmerkung.split())[:300],
        ohne_email=not h.email.strip(), stelle=eingetragen_an, von=_name(benutzer),
    )  # fmt: skip
    Notiz.objects.create(
        zweck=Notiz.Zweck.WECHSEL,
        kundennummer=h.kundennummer, benutzer=benutzer, verfasst_von=_name(benutzer)[:100],
        text=(f"Will wechseln: {text}" + (f" – {wunsch.anmerkung}" if wunsch.anmerkung else "")
              + ". Die Verwaltung prüft das.")[:1000],
    )  # fmt: skip
    return wunsch


def offene():
    return Wechselwunsch.objects.filter(status=Wechselwunsch.Status.OFFEN)


def platz_text(frei: int | None) -> str:
    """„3 freie Plätze“, „1 freier Platz“, „voll“ – ohne Höchstzahl nichts."""
    if frei is None:
        return ""
    if frei <= 0:
        return "voll"
    return "1 freier Platz" if frei == 1 else f"{frei} freie Plätze"


def plaetze(g: Kundengruppe | None) -> dict | None:
    """Wie voll die Kundengruppe gerade ist: belegt (Haushalte, ohne beendete; laufende Angebote
    und geplante Zuzüge zählen mit, wie in ``aufnahme.freie_gruppen``), Höchstzahl, frei, Text."""
    from apps.kunden import gruppen as gruppen_modul

    if g is None:
        return None
    belegt = g.haushalte.exclude(status__in=Haushalt.NICHT_MEHR).count()
    belegt += gruppen_modul.reservierte_zugaenge().get(g.pk, 0)
    frei = None if g.maximum is None else g.maximum - belegt
    return {"belegt": belegt, "maximum": g.maximum, "frei": frei, "voll": frei is not None
            and frei <= 0, "text": platz_text(frei)}  # fmt: skip


def geschlossen_bis(heute: dt.date | None = None) -> dict:
    """Je Ausgabestelle, die heute geschlossen hat (``Schliesszeit``), der letzte geschlossene
    Tag – schließt eine weitere Schließzeit lückenlos an, deren Ende. Ein Wechsel dorthin gilt
    sinnvoll erst ab diesem Tag: vorher ist dort keine Ausgabe."""
    from apps.ausgabe.models import Schliesszeit

    heute = heute or timezone.localdate()
    ende: dict = {}
    for z in Schliesszeit.objects.filter(bis__gte=heute).order_by("von"):
        bis = ende.get(z.ausgabestelle_id)
        if (bis is None and z.von <= heute) or (bis and z.von <= bis + dt.timedelta(days=1)):
            ende[z.ausgabestelle_id] = max(bis or z.bis, z.bis)
    return ende


def _mit_schliesszeit(liste: list[dict]) -> list[dict]:
    """Trägt je Eintrag ``zu_bis`` ein: bis wann die Ausgabestelle der Gruppe geschlossen hat."""
    ende = geschlossen_bis() if liste else {}
    for e in liste:
        e["zu_bis"] = ende.get(e["gruppe"].ausgabestelle_id)
    return liste


def ziele(h: Haushalt | None, wunsch: Wechselwunsch) -> list[dict]:
    """Was beim Genehmigen zur Wahl steht: alle Kundengruppen mit freiem Platz, die gewünschte
    immer dabei (auch wenn sie inzwischen voll ist – dann mit Hinweis). Ebenso die Gruppe, die dem
    Kunden schon angeboten ist: Solange das Angebot läuft, hält er selbst dort den Platz – sie
    gilt deshalb als voll und stünde sonst nicht zur Wahl, obwohl genau er dorthin soll."""
    from apps.antraege.aufnahme import freie_gruppen

    liste = [
        {"gruppe": e["gruppe"], "text": gruppe_text(e["gruppe"]), "voll": False,
         "plaetze": platz_text(e["frei"])}
        for e in freie_gruppen(h) if not e["eigene"]
    ]  # fmt: skip
    eigene = h.kundengruppe_id if h is not None else None
    for g, reserviert in ((wunsch.wunsch_gruppe, False),
                          (wunsch.angebot_gruppe, wunsch.angebot_laeuft)):  # fmt: skip
        if g is None or not g.aktiv or g.pk == eigene:
            continue
        eintrag = next((e for e in liste if e["gruppe"].pk == g.pk), None)
        if eintrag is None:
            eintrag = {"gruppe": g, "text": gruppe_text(g), "voll": not reserviert}
            liste.insert(0, eintrag)
        eintrag["reserviert"] = reserviert
    return _mit_schliesszeit(liste)


def vorwahl(wunsch: Wechselwunsch) -> tuple[int | None, dt.date | None]:
    """Kundengruppe und Datum, die beim Entscheiden vorgewählt sind: was dem Kunden angeboten ist
    und worauf er (noch) nicht geantwortet hat, sonst sein Wunsch."""
    if wunsch.angebot_gruppe_id and wunsch.angebot_am and not wunsch.angebot_antwort:
        return wunsch.angebot_gruppe_id, wunsch.angebot_ab
    return wunsch.wunsch_gruppe_id, None


def _antwort_texte(h: Haushalt | None, kern, antwort: str, tafel: str) -> tuple[str, str]:
    """Text- und HTML-Fassung einer Antwort an den Kunden: immer Deutsch, darunter – wenn bekannt –
    dasselbe in seiner Sprache (wie beim Angebot). ``kern(t)`` liefert den Inhalt aus den Texten
    einer Sprache; die freie ``antwort`` der Verwaltung steht nur im deutschen Teil."""
    zweite = zweitsprache(h)
    teile_text, teile_html = [], []
    for sprache in [None, zweite] if zweite else [None]:
        t = texte(sprache.code if sprache else "de")
        absaetze = [t["gruss"], kern(t), antwort if sprache is None else "",
                    t["gruss_ende"] + (f"\nIhre {tafel}" if tafel and sprache is None
                                       else f"\n{tafel}" if tafel else "")]  # fmt: skip
        text = "\n\n".join(a for a in absaetze if a)
        teile_text.append(text)
        richtung = ' dir="rtl"' if sprache and sprache.rtl else ""
        teile_html.append(f'<div lang="{sprache.code if sprache else "de"}"{richtung}>'
                          f"{linebreaks(text, autoescape=True)}</div>")  # fmt: skip
    return ("\n\n" + "–" * 20 + "\n\n").join(teile_text), "<hr>".join(teile_html)


def _mailen(wunsch: Wechselwunsch, h: Haushalt | None, betreff: str, kern,
            antwort: str = "") -> str:  # fmt: skip
    """Schickt die Antwort an den Kunden (Deutsch und seine Sprache, ``_antwort_texte()``);
    liefert, was daraus wurde (steht am Wunsch)."""
    from apps.core.models import TafelEinstellungen

    if h is None or not h.email.strip():
        return "keine E-Mail-Adresse – bitte anrufen oder am Einlass Bescheid sagen"
    tafel = TafelEinstellungen.laden().name
    betreff = f"{betreff} – {tafel}" if tafel else betreff
    text, inhalt = _antwort_texte(h, kern, antwort, tafel)
    # gestaltet wie das Angebot
    html, bilder = mail.gestaltet(inhalt, betreff)
    try:
        mail.senden(betreff, text, [h.email.strip()], html=html, bilder=bilder,
                    art="kunde")  # fmt: skip
    except mail.MailFehler as fehler:
        return f"nicht gesendet: {fehler}"[:200]
    return f"gesendet am {timezone.localtime():%d.%m.%Y %H:%M}"


def _umziehen(h: Haushalt, gruppe: Kundengruppe, von: str) -> None:
    """Der Wechsel gilt sofort: neue Kundengruppe, Historie, Notiz für den neuen Ausweis."""
    vorher = historie.schnappschuss(h)
    h.kundengruppe = gruppe
    h.geaendert_am, h.geaendert_von = timezone.now(), von
    h.save(update_fields=["kundengruppe", "geaendert_am", "geaendert_von"])
    gruppen.pruefen(h, timezone.localdate())  # ohne gültigen Ausweis keine Kundengruppe
    historie.festhalten(
        h.kundennummer, vorher, historie.schnappschuss(h),
        quelle=HaushaltEreignis.Quelle.BEARBEITUNG, von=von, zusatz="Wechselwunsch genehmigt",
    )  # fmt: skip
    # eine frühere „Ausweis drucken“-Notiz ist mit diesem Wechsel überholt
    verlegung.ausweis_notiz(h.kundennummer, f"Ausweis drucken (Wechsel zu {gruppe.name})", von)
    # … und gleich bei den Ausweisen, die zu drucken sind (ADR 0182)
    from apps.kunden import an_stelle

    an_stelle.ausweis_melden(h, von, f"Wechsel zu {gruppe.name}")


@transaction.atomic
def genehmigen(wunsch: Wechselwunsch, benutzer, gruppe: Kundengruppe, ab: dt.date | None = None,
               antwort: str = "", von: str = "") -> Wechselwunsch:  # fmt: skip
    """Verlegt den Kunden in ``gruppe`` – sofort oder, mit späterem ``ab``, als geplanten Wechsel
    zum Stichtag – und schreibt ihm. Ohne ``benutzer`` (der Kunde hat ein Angebot selbst
    bestätigt) steht ``von`` als Name da."""
    if wunsch.status != Wechselwunsch.Status.OFFEN:
        raise WechselFehler("Dieser Wunsch ist schon entschieden.")
    h = Haushalt.objects.select_for_update().filter(kundennummer=wunsch.kundennummer).first()
    if h is None:
        raise WechselFehler("Diesen Kunden gibt es nicht mehr.")
    if not gruppe.aktiv:
        raise WechselFehler("Diese Kundengruppe gibt es nicht mehr.")
    heute = timezone.localdate()
    ab = ab or heute
    if ab < heute:
        raise WechselFehler("Der Wechsel kann nicht in der Vergangenheit liegen.")
    von = von or _name(benutzer)
    if ab > heute:
        verlegung.planen(h, gruppe, ab, von, ausweis_melden=True)
    else:
        verlegung.entfernen(h)  # ein älterer Plan wäre jetzt überholt
        _umziehen(h, gruppe, von)
    ziel = gruppe_text(gruppe)
    wann = "ab sofort" if ab <= heute else f"ab dem {ab:%d.%m.%Y}"
    antwort = " ".join(antwort.split())[:500]

    def kern(t):
        gilt = (t["gilt_sofort"].format(ziel=ziel) if ab <= heute
                else t["gilt_ab"].format(ab=f"{ab:%d.%m.%Y}", ziel=ziel))  # fmt: skip
        return f"{t['genehmigt']}. {gilt}\n{t['ausweis']}"

    wunsch.status, wunsch.neue_gruppe, wunsch.ab = Wechselwunsch.Status.GENEHMIGT, ziel[:150], ab
    wunsch.entschieden_am, wunsch.entschieden_von, wunsch.antwort = timezone.now(), von, antwort
    wunsch.mail_stand = _mailen(wunsch, h, "Ihr Wechselwunsch ist genehmigt", kern, antwort)
    wunsch.save()
    Notiz.objects.create(
        zweck=Notiz.Zweck.WECHSEL,
        kundennummer=h.kundennummer, benutzer=benutzer, verfasst_von=von[:100],
        text=f"Wechselwunsch genehmigt: {wann} {ziel}."[:1000],
    )  # fmt: skip
    return wunsch


@transaction.atomic
def ablehnen(wunsch: Wechselwunsch, benutzer, antwort: str = "") -> Wechselwunsch:
    if wunsch.status != Wechselwunsch.Status.OFFEN:
        raise WechselFehler("Dieser Wunsch ist schon entschieden.")
    h = Haushalt.objects.filter(kundennummer=wunsch.kundennummer).first()
    von = _name(benutzer)
    antwort = " ".join(antwort.split())[:500]
    stumm = keine_antwort(wunsch)
    wunsch.status = Wechselwunsch.Status.ABGELEHNT
    wunsch.entschieden_am, wunsch.entschieden_von, wunsch.antwort = timezone.now(), von, antwort
    wunsch.mail_stand = _mailen(wunsch, h, "Ihr Wechselwunsch", lambda t: t["abgelehnt"], antwort)
    wunsch.save()
    if h is not None:
        Notiz.objects.create(
            zweck=Notiz.Zweck.WECHSEL,
            kundennummer=h.kundennummer, benutzer=benutzer, verfasst_von=von[:100],
            text=(_ohne_antwort_text(wunsch) if stumm else
                  "Wechselwunsch abgelehnt" + (f": {antwort}" if antwort else "."))[:1000],
        )  # fmt: skip
    return wunsch


def keine_antwort(wunsch: Wechselwunsch, heute: dt.date | None = None) -> bool:
    """Platz angeboten, der Kunde hat bis zum Ende der Frist nicht per E-Mail reagiert."""
    heute = heute or timezone.localdate()
    return bool(wunsch.angebot_am and not wunsch.angebot_antwort
                and wunsch.angebot_bis and wunsch.angebot_bis < heute)  # fmt: skip


def _ohne_antwort_text(wunsch: Wechselwunsch) -> str:
    """Für den Einlass deutlich: kein Wechsel, weil der Kunde nicht reagiert hat."""
    return "Kein Wechsel, da Kunde auf Mail nicht reagiert hat."


# --- Platz per E-Mail anbieten, der Kunde bestätigt über einen Link (ADR 0175) -----------------

ANGEBOT_TAGE = 7


def _pruefsumme(schluessel: str) -> str:
    return hashlib.sha256(schluessel.encode()).hexdigest()


TEXTE = Path(__file__).resolve().parent / "wechsel_texte"


@cache
def texte(code: str) -> dict[str, str]:
    """Texte des Angebots in einer Sprache (``wechsel_texte/<code>.json``, Grundlage Deutsch)."""
    deutsch = json.loads((TEXTE / "de.json").read_text(encoding="utf-8"))
    datei = TEXTE / f"{code}.json"
    if code == "de" or not datei.is_file():
        return deutsch
    return {**deutsch, **json.loads(datei.read_text(encoding="utf-8"))}


def zweitsprache(h: Haushalt | None):
    """Sprache zur Staatsangehörigkeit der Hauptperson (wie bei den Mails der Anträge); ``None``,
    wenn das Deutsch ist oder nichts bekannt."""
    return zweitsprache_von(h.hauptperson if h else None)


def zweitsprache_von(hp):
    """Wie ``zweitsprache()``, für eine schon geladene Hauptperson (Listen mit vielen Kunden)."""
    from types import SimpleNamespace

    from apps.antraege import sprachen

    if not hp or not hp.staatsangehoerigkeit:
        return None
    code = sprachen.mail_sprachen(
        SimpleNamespace(staatsangehoerigkeit=hp.staatsangehoerigkeit, sprache="")
    )[-1]
    return None if code == "de" else sprachen.sprache(code)


def ort_der_gruppe(gruppe: Kundengruppe, h: Haushalt | None = None) -> dict:
    """Wo die Ausgabestelle der Gruppe ist: Name, Anschrift und ein Link zu Google Maps – der Weg
    von der Wohnung des Kunden dorthin, ohne dessen Anschrift nur die Ausgabestelle auf der Karte.
    Leer ohne Anschrift der Ausgabestelle. Nur Links (``apps.core.karten``); an Google geht erst
    etwas, wenn der Kunde den Link antippt."""
    from apps.core import karten

    stelle = getattr(gruppe, "ausgabestelle", None)
    ziel = karten.anschrift(stelle.strasse, stelle.plz, stelle.ort) if stelle else ""
    if not ziel:
        return {}
    von = karten.anschrift(h.strasse, h.plz, h.ort) if h else ""
    return {"name": str(stelle), "anschrift": ziel,
            "karte": karten.route(ziel, von) if von else karten.zeigen(ziel)}  # fmt: skip


def _angebot_mail(tafel: str, ziel: str, ab: dt.date, bis: dt.date, zusatz: str,
                  link: str, zweite=None, genehmigt: bool = False,
                  ort: dict | None = None) -> tuple[str, str]:  # fmt: skip
    """Text- und HTML-Fassung der Mail mit dem Angebot: immer Deutsch, darunter – wenn bekannt –
    dasselbe in der Sprache des Kunden (``zweite``). Kundengruppe und Zusatz bleiben, wie sie
    sind. ``genehmigt``: Der Kunde hat selbst gefragt, die Mail beginnt mit „Ihr Wunsch zu
    wechseln ist genehmigt“ statt mit dem Angebot."""
    knopf = ("display:inline-block;padding:12px 22px;margin:6px 8px 6px 0;border-radius:8px;"
             "font-weight:bold;text-decoration:none;")  # fmt: skip
    adresse = escape(link)
    teile_text, teile_html = [], []
    for sprache in [None, zweite] if zweite else [None]:
        t = texte(sprache.code if sprache else "de")
        anfang = t["genehmigt" if genehmigt else "angebot"]
        kopf = f"{anfang}: {ziel}. {t['ab'].format(ab=f'{ab:%d.%m.%Y}')}"
        bitte = t["bitte"].format(bis=f"{bis:%d.%m.%Y}")
        gruss = t["gruss_ende"] + (f"\n{tafel}" if tafel else "")
        # wo das ist: Name und Anschrift der Ausgabestelle, darunter der Weg dorthin
        wo_text = wo_html = ""
        if ort:
            wo_text = (f"{t['wo']}:\n{ort['name']}\n{ort['anschrift']}\n"
                       f"{t['weg']}:\n{ort['karte']}")  # fmt: skip
            wo_html = (f"<p><strong>{escape(t['wo'])}:</strong><br>{escape(ort['name'])}<br>"
                       f"{escape(ort['anschrift'])}<br>"
                       f'<a href="{escape(ort["karte"])}">{escape(t["weg"])}</a></p>')  # fmt: skip
        teile_text.append("\n\n".join(x for x in (
            t["gruss"], kopf, wo_text, bitte, f"{t['ja']}:\n{link}?antwort=ja",
            f"{t['nein']}:\n{link}?antwort=nein", zusatz if sprache is None else "", gruss,
        ) if x))  # fmt: skip
        richtung = ' dir="rtl"' if sprache and sprache.rtl else ""
        teile_html.append("".join([
            f'<div lang="{sprache.code if sprache else "de"}"{richtung}>',
            f"<p>{escape(t['gruss'])}</p><p>{escape(kopf)}</p>{wo_html}<p>{escape(bitte)}</p><p>",
            f'<a href="{adresse}?antwort=ja" style="{knopf}background:#1a7f37;color:#ffffff">',
            f"{escape(t['ja'])}</a>",
            f'<a href="{adresse}?antwort=nein" style="{knopf}background:#eeeeee;color:#222222">',
            f"{escape(t['nein'])}</a></p>",
            f"<p>{escape(zusatz)}</p>" if zusatz and sprache is None else "",
            f"<p>{escape(t['gruss_ende'])}", f"<br>{escape(tafel)}" if tafel else "", "</p></div>",
        ]))  # fmt: skip
    return ("\n\n" + "–" * 20 + "\n\n").join(teile_text), "<hr>".join(teile_html)


def angebot_pruefen(
    h: Haushalt | None, gruppe: Kundengruppe, ab: dt.date | None,
    wunsch: Wechselwunsch | None = None, auch_voll: bool = False,
) -> dt.date:  # fmt: skip
    """Ob sich ``gruppe`` dem Kunden anbieten lässt; liefert das Datum des Wechsels. Angeboten
    wird nur ein freier Platz – für eine volle Gruppe bleibt das Vormerken (``vormerken()``).
    ``auch_voll``: beim Genehmigen entscheidet die Verwaltung, auch über die Höchstzahl hinaus."""
    from apps.antraege.aufnahme import freie_gruppen

    if wunsch is not None:
        if wunsch.status != Wechselwunsch.Status.OFFEN:
            raise WechselFehler("Dieser Wunsch ist schon entschieden.")
        if wunsch.angebot_laeuft:
            raise WechselFehler("Zu diesem Wunsch läuft schon ein Angebot.")
    if h is None:
        raise WechselFehler("Diesen Kunden gibt es nicht mehr.")
    if not h.email.strip():
        raise WechselFehler("Bei diesem Kunden steht keine E-Mail-Adresse – ein Angebot per "
                            "E-Mail geht nicht. Bitte anrufen.")  # fmt: skip
    if not gruppe.aktiv:
        raise WechselFehler("Diese Kundengruppe gibt es nicht mehr.")
    if h.kundengruppe_id == gruppe.pk:
        raise WechselFehler("In dieser Kundengruppe ist der Kunde schon.")
    if not auch_voll and all(e["gruppe"].pk != gruppe.pk for e in freie_gruppen(h)):
        raise WechselFehler(f"„{gruppe.name}“ ist voll – ein Platz lässt sich dort nicht "
                            "anbieten, nur vormerken.")  # fmt: skip
    heute = timezone.localdate()
    # ohne Datum: heute – hat die Ausgabestelle gerade geschlossen, der letzte geschlossene Tag
    ab = ab or max(heute, geschlossen_bis(heute).get(gruppe.ausgabestelle_id) or heute)
    if ab < heute:
        raise WechselFehler("Der Wechsel kann nicht in der Vergangenheit liegen.")
    return ab


def angebot_vorschau(h: Haushalt, gruppe: Kundengruppe, ab: dt.date, zusatz: str,
                     link: str = "", genehmigt: bool = False) -> dict:  # fmt: skip
    """Die Mail mit dem Angebot, wie der Kunde sie bekommt – zum Ansehen vor dem Senden (ohne
    ``link`` mit einem Platzhalter statt des echten Schlüssels) und zum Senden selbst."""
    from apps.core.models import TafelEinstellungen

    tafel = TafelEinstellungen.laden().name
    bis = timezone.localdate() + dt.timedelta(days=ANGEBOT_TAGE)
    zusatz = " ".join(zusatz.split())[:500]
    zweite = zweitsprache(h)
    text, html = _angebot_mail(tafel, gruppe_text(gruppe), ab, bis, zusatz,
                               link or "https://…/bestaetigen", zweite, genehmigt,
                               ort_der_gruppe(gruppe, h))  # fmt: skip
    betreff = ("Ihr Wechselwunsch ist genehmigt – bitte bestätigen" if genehmigt
               else "Wir können Ihnen einen Platz anbieten")  # fmt: skip
    betreff = f"{betreff} – {tafel}" if tafel else betreff
    html, bilder = mail.gestaltet(html, betreff)  # Balken mit Logo und Farbe der Tafel
    return {"betreff": betreff, "text": text, "html": html, "bilder": bilder,
            "an": h.email.strip(), "bis": bis, "zusatz": zusatz, "sprache": zweite,
            "ziel": gruppe_text(gruppe)}  # fmt: skip


@transaction.atomic
def anbieten(wunsch: Wechselwunsch, benutzer, gruppe: Kundengruppe, ab: dt.date | None,
             zusatz: str, link_bauen, genehmigt: bool = False) -> Wechselwunsch:  # fmt: skip
    """Bietet dem Kunden per E-Mail einen Platz in ``gruppe`` an. ``link_bauen(schluessel)``
    liefert die vollständige Adresse der Bestätigungsseite. Der Platz ist reserviert, solange
    das Angebot läuft (``gruppen.reservierte_zugaenge``). Geht die Mail nicht hinaus, bleibt
    alles, wie es war. ``genehmigt``: siehe ``genehmigen_und_fragen()``."""
    h = Haushalt.objects.filter(kundennummer=wunsch.kundennummer).first()
    ab = angebot_pruefen(h, gruppe, ab, wunsch, auch_voll=genehmigt)
    schluessel = secrets.token_urlsafe(32)
    post = angebot_vorschau(h, gruppe, ab, zusatz, link_bauen(schluessel), genehmigt)
    von, ziel, bis, zusatz = _name(benutzer), post["ziel"], post["bis"], post["zusatz"]
    try:
        # vertraulich: Der Link in der Mail ist der Schlüssel, er gehört nicht ins Mail-Archiv des
        # Programms. In „Gesendet“ beim Anbieter steht die Mail wie jede andere an Kunden.
        mail.senden(post["betreff"], post["text"], [post["an"]], html=post["html"], art="kunde",
                    vertraulich=True, bilder=post["bilder"], ins_postfach=True)  # fmt: skip
    except mail.MailFehler as fehler:
        raise WechselFehler(f"Die E-Mail ging nicht hinaus: {fehler}") from None
    wunsch.angebot_gruppe, wunsch.angebot_text, wunsch.angebot_ab = gruppe, ziel[:150], ab
    wunsch.angebot_am, wunsch.angebot_von, wunsch.angebot_bis = timezone.now(), von, bis
    wunsch.angebot_zusatz, wunsch.angebot_schluessel = zusatz, _pruefsumme(schluessel)
    wunsch.angebot_antwort, wunsch.angebot_antwort_am = "", None
    wunsch.angebot_genehmigt = genehmigt
    wunsch.save()
    anfang = "Wechselwunsch genehmigt" if genehmigt else "Platz angeboten"
    Notiz.objects.create(
        zweck=Notiz.Zweck.WECHSEL,
        kundennummer=h.kundennummer, benutzer=benutzer, verfasst_von=von[:100],
        text=(f"{anfang}: {ziel}, ab {ab:%d.%m.%Y}. Der Kunde soll bis "
              f"{bis:%d.%m.%Y} per E-Mail bestätigen.")[:1000],
    )  # fmt: skip
    return wunsch


def genehmigen_und_fragen(
    wunsch: Wechselwunsch, benutzer, gruppe: Kundengruppe, ab: dt.date | None, zusatz: str,
    link_bauen,
) -> Wechselwunsch:  # fmt: skip
    """„Genehmigen“ in der Liste (ADR 0182): Der Kunde bekommt die Mail „Ihr Wunsch zu wechseln
    ist genehmigt“ mit dem Link zum Bestätigen und zieht erst um, wenn er dort „Ja“ drückt – wie
    beim Angebot, der Platz ist so lange reserviert. Steht keine E-Mail-Adresse am Kunden, kann
    er nicht bestätigen: Dann gilt der Wechsel wie bisher sofort (``genehmigen()``)."""
    h = Haushalt.objects.filter(kundennummer=wunsch.kundennummer).first()
    if h is None or not h.email.strip():
        return genehmigen(wunsch, benutzer, gruppe, ab, zusatz)
    return anbieten(wunsch, benutzer, gruppe, ab, zusatz, link_bauen, genehmigt=True)


def angebot_finden(schluessel: str) -> Wechselwunsch | None:
    """Der Wunsch zu einem Schlüssel aus dem Link – auch wenn das Angebot schon beantwortet oder
    abgelaufen ist (die Seite sagt das dann)."""
    if not schluessel or len(schluessel) > 100:
        return None
    return (
        Wechselwunsch.objects.filter(angebot_schluessel=_pruefsumme(schluessel))
        .select_related("angebot_gruppe__ausgabestelle")
        .first()
    )


@transaction.atomic
def angebot_beantworten(wunsch: Wechselwunsch, ja: bool) -> Wechselwunsch:
    """Der Kunde hat über den Link geantwortet. „Ja“ führt den Wechsel aus (wie genehmigt, zum
    angebotenen Datum); „Nein“ lässt den Wunsch offen, die Verwaltung sieht die Antwort."""
    wunsch = Wechselwunsch.objects.select_for_update().get(pk=wunsch.pk)
    if not wunsch.angebot_laeuft:
        raise WechselFehler("Dieses Angebot gilt nicht mehr.")
    wunsch.angebot_antwort, wunsch.angebot_antwort_am = ("ja" if ja else "nein"), timezone.now()
    wunsch.save(update_fields=["angebot_antwort", "angebot_antwort_am"])
    if not ja:
        Notiz.objects.create(
            zweck=Notiz.Zweck.WECHSEL,
            kundennummer=wunsch.kundennummer, verfasst_von="Kunde (per E-Mail)",
            text=f"Angebotenen Platz abgelehnt: {wunsch.angebot_text}."[:1000],
        )  # fmt: skip
        return wunsch
    gruppe = wunsch.angebot_gruppe
    if gruppe is None:
        raise WechselFehler("Die angebotene Kundengruppe gibt es nicht mehr.")
    ab = max(wunsch.angebot_ab or timezone.localdate(), timezone.localdate())
    # eingetragen hat es niemand von der Tafel: der Kunde hat über den Link bestätigt
    return genehmigen(wunsch, None, gruppe, ab, wunsch.angebot_zusatz,
                      von="automatisch (vom Kunden bestätigt)")  # fmt: skip


ANGEBOT_ZEIGEN_TAGE = 14  # so lange steht ein beantwortetes/abgelaufenes Angebot am Kunden


def angebot_am_kunden(kundennummer: str, heute: dt.date | None = None) -> Wechselwunsch | None:
    """Das jüngste Angebot eines Platzes für die Kundenseite („Angaben“): solange es läuft, und
    noch 14 Tage nach der Antwort bzw. dem Ablauf der Frist."""
    heute = heute or timezone.localdate()
    w = (
        Wechselwunsch.objects.filter(kundennummer=kundennummer, angebot_am__isnull=False)
        .select_related("angebot_gruppe__ausgabestelle")
        .order_by("-angebot_am")
        .first()
    )
    if w is None or w.angebot_laeuft:
        return w
    zuletzt = (timezone.localtime(w.angebot_antwort_am).date() if w.angebot_antwort_am
               else w.angebot_bis)  # fmt: skip
    grenze = heute - dt.timedelta(days=ANGEBOT_ZEIGEN_TAGE)
    if not zuletzt or zuletzt < grenze or _letzter_besuch(kundennummer) > zuletzt:
        return None  # … und nicht mehr, sobald der Kunde danach wieder abgeholt hat
    return w


def _letzter_besuch(kundennummer: str) -> dt.date:
    tag = (Abholung.objects.filter(haushalt__kundennummer=kundennummer)
           .aggregate(m=Max("datum"))["m"])  # fmt: skip
    return tag or dt.date.min


VORGANG_NOTIZEN_TAGE = 14  # so lange bleiben die früheren Notizen eines entschiedenen Vorgangs


def erledigte_notizen(heute: dt.date | None = None) -> list[Notiz]:
    """Notizen zum Wechselwunsch oder Platzangebot, die weg können: Der Vorgang ist entschieden
    (kein offener Wunsch, kein geplanter Wechsel mehr) und der Kunde hat nach der Notiz, der
    Entscheidung und dem Tag des Wechsels zum ersten Mal wieder abgeholt. Die früheren Notizen des
    Vorgangs („Will wechseln“, „Platz angeboten“ …) gehen außerdem 14 Tage nach der Entscheidung,
    auch ohne Besuch; die Notiz mit der Entscheidung selbst bleibt bis zum Besuch. „Ausweis
    drucken“ gehört nicht dazu – das verschwindet erst, wenn der Ausweis gedruckt ist
    (``an_stelle.ausweis_gedruckt()``)."""
    heute = heute or timezone.localdate()
    notizen = list(Notiz.objects.filter(zweck=Notiz.Zweck.WECHSEL))
    nummern = {n.kundennummer for n in notizen}
    if not nummern:
        return []
    offen = set(Wechselwunsch.objects.filter(kundennummer__in=nummern,
                                             status=Wechselwunsch.Status.OFFEN)
                .values_list("kundennummer", flat=True))  # fmt: skip
    offen |= set(GeplanterWechsel.objects.filter(haushalt__kundennummer__in=nummern,
                                                 erledigt_am__isnull=True)
                 .values_list("haushalt__kundennummer", flat=True))  # fmt: skip
    entschieden: dict[str, dt.date] = {}
    zuletzt: dict[str, dt.datetime] = {}  # wann zuletzt entschieden wurde
    for w in Wechselwunsch.objects.filter(kundennummer__in=nummern, entschieden_am__isnull=False):
        tag = max(timezone.localtime(w.entschieden_am).date(), w.ab or dt.date.min)
        entschieden[w.kundennummer] = max(tag, entschieden.get(w.kundennummer, dt.date.min))
        if w.kundennummer not in zuletzt or w.entschieden_am > zuletzt[w.kundennummer]:
            zuletzt[w.kundennummer] = w.entschieden_am
    grenze = heute - dt.timedelta(days=VORGANG_NOTIZEN_TAGE)

    def frueher_und_alt(n) -> bool:
        am = zuletzt.get(n.kundennummer)
        return bool(am and n.erstellt_am < am and timezone.localtime(am).date() <= grenze)

    besuch = dict(Abholung.objects.filter(haushalt__kundennummer__in=nummern)
                  .values_list("haushalt__kundennummer").annotate(m=Max("datum")))  # fmt: skip
    nie = dt.date.min
    return [
        n for n in notizen
        if n.kundennummer not in offen
        and (besuch.get(n.kundennummer, nie)
             > max(timezone.localtime(n.erstellt_am).date(), entschieden.get(n.kundennummer, nie))
             or frueher_und_alt(n))
    ]  # fmt: skip


@transaction.atomic
def angebot_zusage_eintragen(wunsch: Wechselwunsch, benutzer) -> Wechselwunsch:
    """Der Kunde hat auf anderem Weg zugesagt (Antwort-Mail, Telefon, am Einlass) statt über den
    Link: Die Verwaltung trägt die Zusage ein. Wirkt wie die Bestätigung über den Link – der
    Kunde zieht zum angebotenen Datum um und bekommt die Bestätigung."""
    wunsch = Wechselwunsch.objects.select_for_update().get(pk=wunsch.pk)
    if not wunsch.angebot_laeuft:
        raise WechselFehler("Dieses Angebot gilt nicht mehr.")
    gruppe = wunsch.angebot_gruppe
    if gruppe is None:
        raise WechselFehler("Die angebotene Kundengruppe gibt es nicht mehr.")
    wunsch.angebot_antwort, wunsch.angebot_antwort_am = "ja", timezone.now()
    wunsch.save(update_fields=["angebot_antwort", "angebot_antwort_am"])
    ab = max(wunsch.angebot_ab or timezone.localdate(), timezone.localdate())
    return genehmigen(wunsch, None, gruppe, ab, wunsch.angebot_zusatz,
                      von=f"{_name(benutzer)} (Zusage des Kunden eingetragen)"[:150])  # fmt: skip


# --- Von der Tafel aus: Platz anbieten oder vormerken, ohne dass der Kunde gefragt hat ---------


def _eigener_wunsch(h: Haushalt, benutzer, text: str, gruppe: Kundengruppe,
                    anmerkung: str = "") -> Wechselwunsch:  # fmt: skip
    if offene().filter(kundennummer=h.kundennummer).exists():
        raise WechselFehler("Zu diesem Kunden ist schon ein Wechselwunsch offen – bitte dort "
                            "entscheiden (Kunden → Wechselwünsche).")  # fmt: skip
    return Wechselwunsch.objects.create(
        kundennummer=h.kundennummer, art=Wechselwunsch.Art.TAFEL,
        bisher=gruppe_text(h.kundengruppe)[:150], wunsch=text[:300], wunsch_gruppe=gruppe,
        anmerkung=" ".join(anmerkung.split())[:300], ohne_email=not h.email.strip(),
        von=_name(benutzer),
    )  # fmt: skip


@transaction.atomic
def von_uns_anbieten(h: Haushalt, benutzer, gruppe: Kundengruppe, ab: dt.date | None,
                     zusatz: str, link_bauen) -> Wechselwunsch:  # fmt: skip
    """Die Tafel bietet von sich aus einen freien Platz an: legt den Vorgang an und schickt die
    Mail. Scheitert etwas, bleibt nichts zurück."""
    angebot_pruefen(h, gruppe, ab)
    wunsch = _eigener_wunsch(h, benutzer, f"Angebot der Tafel: {gruppe_text(gruppe)}", gruppe)
    return anbieten(wunsch, benutzer, gruppe, ab, zusatz, link_bauen)


@transaction.atomic
def vormerken(h: Haushalt, benutzer, gruppe: Kundengruppe, anmerkung: str = "") -> Wechselwunsch:
    """Die Tafel merkt den Kunden für eine (volle) Kundengruppe vor: Der Vorgang steht bei den
    Wechselwünschen und lässt sich anbieten oder genehmigen, sobald dort Platz ist. Der Kunde
    erfährt davon nichts."""
    if not gruppe.aktiv:
        raise WechselFehler("Diese Kundengruppe gibt es nicht mehr.")
    if h.kundengruppe_id == gruppe.pk:
        raise WechselFehler("In dieser Kundengruppe ist der Kunde schon.")
    wunsch = _eigener_wunsch(h, benutzer, f"Von der Tafel vorgemerkt: {gruppe_text(gruppe)}",
                             gruppe, anmerkung)  # fmt: skip
    Notiz.objects.create(
        zweck=Notiz.Zweck.WECHSEL,
        kundennummer=h.kundennummer, benutzer=benutzer, verfasst_von=_name(benutzer)[:100],
        text=f"Vorgemerkt für {gruppe_text(gruppe)}."[:1000],
    )  # fmt: skip
    return wunsch


def gruppen_zur_wahl(h: Haushalt) -> list[dict]:
    """Alle Kundengruppen außer der eigenen und internen, mit freien Plätzen: Wo Platz ist, lässt
    er sich anbieten, sonst nur vormerken. Geordnet nach Wochentag, Uhrzeit und Ausgabestelle;
    „tage“ sind die Kürzel der Ausgabetage (für die Auswahl nach Tagen)."""
    wahl = [
        {"gruppe": e["gruppe"], "text": gruppe_text(e["gruppe"]), "frei": e["frei"],
         "voll": e["frei"] is not None and e["frei"] <= 0,
         "tage": wochentage(e["gruppe"].wochentage)}
        for e in gruppen.mit_plaetzen(h)
        if not e["eigene"] and not e["gruppe"].intern
    ]  # fmt: skip

    def rang(e):
        g = e["gruppe"]
        tag = WOCHENTAGE.index(e["tage"][0]) if e["tage"] else len(WOCHENTAGE)
        stelle = g.ausgabestelle.name.lower() if g.ausgabestelle_id else ""
        return (tag, g.uhrzeit or dt.time.max, stelle, g.name.lower())

    return sorted(_mit_schliesszeit(wahl), key=rang)


def tage_der_gruppen(wahl: list[dict]) -> list[str]:
    """Die Wochentage, an denen eine dieser Kundengruppen Ausgabe hat – in der Folge der Woche."""
    da = {t for e in wahl for t in e["tage"]}
    return [t for t in WOCHENTAGE if t in da]
