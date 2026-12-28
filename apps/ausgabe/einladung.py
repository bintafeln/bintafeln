"""Einladung an viele Kunden per E-Mail (ADR 0280): Kommt kurz vor Feiertagen eine große
Lieferung, dürfen die Kunden an einem Tag außer der Reihe kommen.

Der Text ist fest und kurz (``einladung_texte/<code>.json``, immer Deutsch, darunter die Sprache
zur Staatsangehörigkeit – wie beim Wechselangebot); die Tafel trägt nur ein, was es gibt, wann
und wo. Wer die Mail bekommt, steht nur hier (``kandidaten()``): nie Gesperrte, nie Verstorbene,
nie wer sich abgemeldet hat. Verschickt wird einzeln und in Portionen (``portion_senden()``,
alle fünf Minuten über ``benachrichtigungen_senden``)."""

import datetime as dt
import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from django.db import transaction
from django.db.models import Q
from django.template.defaultfilters import linebreaks
from django.utils import timezone
from django.utils.html import escape

from apps.ausgabe.models import (
    Einladung,
    EinladungAbmeldung,
    EinladungEmpfaenger,
    EinladungFassung,
)
from apps.core import mail, spiegel
from apps.kunden.models import Haushalt, Sperre

RECHT = "ausgabe.einladen"
TEXTE = Path(__file__).resolve().parent / "einladung_texte"
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
# So viele Fehlschläge hintereinander: Der Versand hält an (falsches Passwort, Grenze erreicht)
FEHLER_HINTEREINANDER = 3
# Empfänger (Kundennummer, E-Mail-Adresse) so viele Tage nach dem Tag der Ausgabe löschen
EMPFAENGER_TAGE = 30
# Entwürfe, die niemand abschickt
ENTWURF_STUNDEN = 24

AKTIV = "aktiv"
UNBEKANNT = "unbekannt"
JAHRE = 4  # frühere Kunden: dieses Jahr und die drei davor


def gruppen(heute: dt.date | None = None) -> list[tuple[str, str]]:
    """[(Schlüssel, Bezeichnung)] der Gruppen, die sich anhaken lassen."""
    jahr = (heute or timezone.localdate()).year
    namen = ["in diesem Jahr", "im letzten Jahr", "vor zwei Jahren", "vor drei Jahren"]
    return [
        (AKTIV, "Aktive Kunden (gültiger Ausweis, in einer Kundengruppe)"),
        *[(f"j{jahr - n}", f"Frühere Kunden: Ausweis {namen[n]} abgelaufen ({jahr - n})")
          for n in range(JAHRE)],
        (UNBEKANNT, "Frühere Kunden: Ablauf des Ausweises unbekannt"),
    ]  # fmt: skip


@cache
def texte(code: str) -> dict[str, str]:
    deutsch = json.loads((TEXTE / "de.json").read_text(encoding="utf-8"))
    datei = TEXTE / f"{code}.json"
    if code == "de" or not datei.is_file():
        return deutsch
    return {**deutsch, **json.loads(datei.read_text(encoding="utf-8"))}


@dataclass
class Kandidat:
    kundennummer: str
    name: str
    email: str
    gruppe: str
    sprache: str  # zweite Sprache der Mail, leer = nur Deutsch


def _gruppe(h: Haushalt, heute: dt.date) -> str | None:
    """In welche Gruppe der Haushalt fällt; ``None`` = wird nie eingeladen."""
    bis = h.ausweis_gueltig_bis
    if h.status == Haushalt.Status.AKTIV and h.kundengruppe_id and bis and bis >= heute:
        return AKTIV
    if bis is None:
        return UNBEKANNT
    # ein noch gültiger Ausweis ohne Kundengruppe zählt zu „in diesem Jahr“
    jahr = min(bis.year, heute.year)
    return f"j{jahr}" if jahr > heute.year - JAHRE else None


def kandidaten(heute: dt.date | None = None, stellen=None) -> list[Kandidat]:
    """Alle Haushalte mit E-Mail-Adresse, die eingeladen werden dürfen, mit ihrer Gruppe.
    ``stellen``: aktive Kunden nur von diesen Ausgabestellen (leer = alle). Nie Gesperrte oder
    Verstorbene, nie wer sich abgemeldet hat; jede E-Mail-Adresse nur einmal."""
    from apps.kunden import wechsel

    heute = heute or timezone.localdate()
    gesperrt = set(
        Sperre.objects.filter(Q(bis__isnull=True) | Q(bis__gte=heute), von__lte=heute)
        .values_list("haushalt_id", flat=True)
    )  # fmt: skip
    abgemeldet = set(EinladungAbmeldung.objects.values_list("kundennummer", flat=True))
    haushalte = (
        Haushalt.objects.exclude(email="")
        .exclude(status__in=[Haushalt.Status.GESPERRT, Haushalt.Status.VERSTORBEN])
        .select_related("kundengruppe")
        .prefetch_related("personen")
        .order_by("kundennummer")
    )
    stellen = {s.pk for s in stellen or []}
    ergebnis, adressen = [], set()
    for h in haushalte:
        if h.pk in gesperrt or h.kundennummer in abgemeldet:
            continue
        gruppe = _gruppe(h, heute)
        if gruppe is None:
            continue
        if gruppe == AKTIV and stellen and h.kundengruppe.ausgabestelle_id not in stellen:
            continue
        adresse = h.email.strip().lower()
        if not adresse or adresse in adressen:
            continue
        adressen.add(adresse)
        hp = next((p for p in h.personen.all() if p.ist_hauptperson), None)
        zweite = wechsel.zweitsprache_von(hp)
        ergebnis.append(Kandidat(
            h.kundennummer, f"{hp.nachname}, {hp.vorname}".strip(", ") if hp else "",
            h.email.strip(), gruppe, zweite.code if zweite else "",
        ))  # fmt: skip
    return ergebnis


def anzahlen(heute: dt.date | None = None, stellen=None) -> dict[str, int]:
    zahl = dict.fromkeys((k for k, _ in gruppen(heute)), 0)
    for k in kandidaten(heute, stellen):
        zahl[k.gruppe] += 1
    return zahl


def ort_text(stelle) -> str:
    """Name und Anschrift der Ausgabestelle, wie sie in der Mail stehen."""
    if stelle is None:
        return ""
    anschrift = ", ".join(t for t in (stelle.strasse, f"{stelle.plz} {stelle.ort}".strip()) if t)
    return f"{stelle.name}, {anschrift}" if anschrift else stelle.name


@transaction.atomic
def entwurf(e: Einladung, benutzer, gewaehlt: list[str], stellen=None,
            heute: dt.date | None = None) -> Einladung:  # fmt: skip
    """Speichert die Einladung als Entwurf mit allen Empfängern der angehakten Gruppen."""
    namen = dict(gruppen(heute))
    gewaehlt = [g for g in gewaehlt if g in namen]
    e.stand = Einladung.Stand.ENTWURF
    e.ort = ort_text(e.ausgabestelle)
    e.erstellt_von = benutzer.get_full_name() or benutzer.get_username()
    teile = [namen[g].split(" (")[0] for g in gewaehlt]
    if stellen and AKTIV in gewaehlt:
        teile.append("aktive nur von: " + ", ".join(s.name for s in stellen))
    e.auswahl = "; ".join(teile)[:300]
    e.save()
    EinladungEmpfaenger.objects.bulk_create(
        EinladungEmpfaenger(einladung=e, kundennummer=k.kundennummer, name=k.name[:200],
                            email=k.email, gruppe=k.gruppe, sprache=k.sprache)
        for k in kandidaten(heute, stellen) if k.gruppe in gewaehlt
    )  # fmt: skip
    return e


def _tag(e: Einladung, deutsch: bool) -> str:
    datum = f"{e.datum:%d.%m.%Y}"
    return f"{WOCHENTAGE[e.datum.weekday()]}, {datum}" if deutsch else datum


# --- Eigener Text und gespeicherte Fassungen (ADR 0280, Nachtrag) ---------------------------

PLATZHALTER = ["{datum}", "{uhrzeit}", "{produkt}", "{ort}"]
TEXT_HOECHSTENS = 3000
ZWECK = "ihre Einladung an Kunden zu einer zusätzlichen Lebensmittelausgabe per E-Mail"
_KLAMMER = re.compile(r"\{[^{}\n]*\}")


def _mitte(e: Einladung, code: str) -> list[str]:
    """Die festen Sätze zwischen Gruß und Schluss, noch mit Platzhaltern."""
    t = texte(code)
    return [
        t["einladung"],
        t["ort"] if e.ort else "",
        t["reihe"] + " " + t["vorrat"],
        t["ausweis"] if e.mit_ausweis else "",
    ]


def standard_text(e: Einladung) -> str:
    """Der deutsche Text, wie ihn bintafeln ohne eigene Änderung schreibt (Anfang zum Ändern)."""
    return "\n\n".join(a for a in [*_mitte(e, "de"), e.zusatz.strip()] if a)


def aktueller_text(e: Einladung) -> str:
    return e.eigener_text or standard_text(e)


def text_pruefen(text: str) -> str:
    """Bereinigter Text; ``ValueError`` mit verständlicher Meldung, wenn er so nicht geht."""
    text = "\n".join(z.rstrip() for z in text.replace("\r\n", "\n").strip().split("\n"))
    if not text:
        raise ValueError("Der Text ist leer.")
    if len(text) > TEXT_HOECHSTENS:
        raise ValueError(f"Der Text ist zu lang (höchstens {TEXT_HOECHSTENS} Zeichen).")
    fremd = sorted({k for k in _KLAMMER.findall(text) if k not in PLATZHALTER})
    if fremd:
        raise ValueError(
            f"Unbekannter Platzhalter {', '.join(fremd)}. Möglich sind: {', '.join(PLATZHALTER)}."
        )
    return text


def _nur_entwurf(e: Einladung) -> None:
    if e.stand != Einladung.Stand.ENTWURF:
        raise ValueError("Diese Einladung ist schon abgeschickt; der Text lässt sich nicht ändern.")


def text_setzen(e: Einladung, text: str) -> bool:
    """Eigener Text für diesen Entwurf. Entspricht er den festen Sätzen, bleibt es bei ihnen (und
    bei deren Übersetzungen). Ein geänderter Text verliert seine Übersetzungen – sie passten
    nicht mehr. Liefert, ob jetzt ein eigener Text gilt."""
    _nur_entwurf(e)
    text = text_pruefen(text)
    if text == standard_text(e):
        text = ""
    if text != e.eigener_text:
        e.eigener_text, e.uebersetzungen = text, {}
        e.save(update_fields=["eigener_text", "uebersetzungen"])
    return bool(text)


def text_zuruecksetzen(e: Einladung) -> None:
    _nur_entwurf(e)
    e.eigener_text, e.uebersetzungen = "", {}
    e.save(update_fields=["eigener_text", "uebersetzungen"])


def _passend(uebersetzungen, text: str) -> dict[str, str]:
    """Nur Übersetzungen mit denselben Platzhaltern wie der deutsche Text."""
    soll = set(_KLAMMER.findall(text))
    return {
        str(code): str(u)
        for code, u in (uebersetzungen or {}).items()
        if isinstance(u, str) and u.strip() and set(_KLAMMER.findall(u)) == soll
    }


def fassungen():
    return EinladungFassung.objects.all()


def fassung_speichern(e: Einladung, name: str, benutzer) -> EinladungFassung:
    """Legt den Text dieses Entwurfs unter ``name`` ab; eine Fassung gleichen Namens wird
    überschrieben."""
    name = " ".join(name.split())[:80]
    if not name:
        raise ValueError("Bitte einen Namen für die Fassung eintragen.")
    f = EinladungFassung.objects.filter(name__iexact=name).first() or EinladungFassung(name=name)
    f.text = aktueller_text(e)
    f.uebersetzungen = _passend(e.uebersetzungen, f.text) if e.eigener_text else {}
    f.geaendert_von = benutzer.get_full_name() or benutzer.get_username()
    f.save()
    return f


def fassung_laden(e: Einladung, f: EinladungFassung) -> None:
    """Übernimmt Text und Übersetzungen einer Fassung in diesen Entwurf."""
    _nur_entwurf(e)
    text = text_pruefen(f.text)
    e.eigener_text = "" if text == standard_text(e) else text
    e.uebersetzungen = _passend(f.uebersetzungen, text) if e.eigener_text else {}
    e.save(update_fields=["eigener_text", "uebersetzungen"])


def fassung_loeschen(f: EinladungFassung, benutzer) -> None:
    from apps.core import papierkorb

    papierkorb.loeschen(benutzer, "Fassung des Einladungstexts", f.name, f, recht=RECHT)


def sprachen_der_empfaenger(e: Einladung) -> list[str]:
    """Zweite Sprachen, in denen diese Einladung hinausgeht."""
    return sorted(set(e.empfaenger.exclude(sprache="").values_list("sprache", flat=True)))


def uebersetzen(e: Einladung, code: str) -> bool:
    """Übersetzt den eigenen Text mit KI (ADR 0082) in die Sprache ``code`` und merkt ihn am
    Entwurf. Nur der Text der Tafel verlässt den Server, nie Angaben zu Kunden. Liefert, ob eine
    vollständige Übersetzung (mit allen Platzhaltern) ankam."""
    from apps.antraege import uebersetzen as ki

    _nur_entwurf(e)
    if spiegel.aktiv():
        raise ki.UebersetzungsFehler(spiegel.STILL)
    if not e.eigener_text or code == "de":
        return False
    neu = ki.uebersetzen({"text": e.eigener_text}, code, zweck=ZWECK).get("text", "")
    e.refresh_from_db(fields=["uebersetzungen", "eigener_text"])
    if not _passend({code: neu}, e.eigener_text):
        return False
    e.uebersetzungen = {**e.uebersetzungen, code: neu}
    e.save(update_fields=["uebersetzungen"])
    return True


def _einsetzen(text: str, e: Einladung, deutsch: bool) -> str:
    werte = {"{datum}": _tag(e, deutsch), "{uhrzeit}": f"{e.uhrzeit:%H:%M}",
             "{produkt}": e.produkt, "{ort}": e.ort}  # fmt: skip
    return _KLAMMER.sub(lambda m: werte.get(m.group(0), m.group(0)), text)


def betreff(e: Einladung) -> str:
    from apps.core.models import TafelEinstellungen

    tafel = TafelEinstellungen.laden().name
    text = f"Zusätzliche Ausgabe am {e.datum:%d.%m.%Y}: {e.produkt}"
    return f"{text} – {tafel}" if tafel else text


def mail_texte(e: Einladung, sprache: str = "") -> tuple[str, str]:
    """Text- und HTML-Fassung (Inhalt für ``mail.gestaltet()``): immer Deutsch, darunter – wenn
    angegeben – dasselbe in der zweiten Sprache. Produkt und Ort bleiben, wie sie eingetragen
    sind; der eigene Satz der Tafel steht nur im deutschen Teil. Mit eigenem Text (``eigener_text``)
    steht er statt der festen Sätze; in der zweiten Sprache seine Übersetzung, und wo es keine
    gibt, die festen Sätze dieser Sprache."""
    from apps.antraege import sprachen
    from apps.core.models import TafelEinstellungen
    from apps.kunden import wechsel

    tafel = TafelEinstellungen.laden().name
    zweite = sprachen.sprache(sprache) if sprache and sprache != "de" else None
    teile_text, teile_html = [], []
    passend = _passend(e.uebersetzungen, e.eigener_text) if e.eigener_text else {}
    for s in [None, zweite] if zweite else [None]:
        code = s.code if s else "de"
        t, gruss = texte(code), wechsel.texte(code)
        eigener = e.eigener_text if s is None else passend.get(code, "")
        if not e.eigener_text:
            mitte = [*_mitte(e, code), e.zusatz.strip() if s is None else ""]
        elif eigener:
            mitte = [eigener]
        else:
            mitte = _mitte(e, code)
        absaetze = [
            gruss["gruss"],
            *[_einsetzen(a, e, s is None) for a in mitte],
            gruss["gruss_ende"] + (f"\n{tafel}" if tafel else ""),
            t["abbestellen"],
        ]  # fmt: skip
        text = "\n\n".join(a for a in absaetze if a)
        teile_text.append(text)
        richtung = ' dir="rtl"' if s and s.rtl else ""
        teile_html.append(
            f'<div lang="{escape(code)}"{richtung}>{linebreaks(text, autoescape=True)}</div>'
        )
    return ("\n\n" + "–" * 20 + "\n\n").join(teile_text), "<hr>".join(teile_html)


def portion(e: Einladung) -> int:
    """So viele Mails je Lauf (alle fünf Minuten), damit es je Stunde nicht mehr werden."""
    return max(e.je_stunde // 12, 1)


def zahlen(e: Einladung) -> dict[str, int]:
    """Anzahl der Empfänger je Stand (im Entwurf nur die angehakten)."""
    alle = e.empfaenger.filter(an=True)
    S = EinladungEmpfaenger.Stand
    return {
        "gesamt": alle.count(),
        "gesendet": alle.filter(stand=S.GESENDET).count(),
        "fehler": alle.filter(stand=S.FEHLER).count(),
        "offen": alle.filter(stand=S.OFFEN).count(),
    }


def dauer_stunden(e: Einladung, anzahl: int) -> int:
    """Wie viele Stunden der Versand bei dieser Zahl ungefähr dauert (aufgerundet)."""
    return -(-anzahl // max(e.je_stunde, 1))


def starten(e: Einladung, angehakt) -> int:
    """Aus dem Entwurf wird ein Versand an die angehakten Empfänger; die erste Portion geht
    gleich hinaus. Liefert, wie viele Mails jetzt gesendet wurden."""
    if e.stand != Einladung.Stand.ENTWURF:
        raise ValueError("Diese Einladung ist schon abgeschickt.")
    if spiegel.aktiv():
        raise ValueError(spiegel.STILL)
    with transaction.atomic():
        e.empfaenger.exclude(pk__in=angehakt).update(an=False)
        e.empfaenger.filter(pk__in=angehakt).update(an=True)
        if not e.empfaenger.filter(an=True).exists():
            raise ValueError("Es ist niemand angehakt.")
        e.stand, e.gesendet_ab, e.hinweis = Einladung.Stand.LAEUFT, timezone.now(), ""
        e.save()
    return portion_senden(e)


def portion_senden(e: Einladung) -> int:
    """Schickt die nächste Portion. Schlägt es mehrmals hintereinander fehl, hält der Versand
    an – der Grund steht an der Einladung; nach dem Tag der Ausgabe wird nichts mehr gesendet."""
    S = EinladungEmpfaenger.Stand
    if e.stand != Einladung.Stand.LAEUFT:
        return 0
    offene = e.empfaenger.filter(an=True, stand=S.OFFEN)
    if e.datum < timezone.localdate():
        offene.update(stand=S.FEHLER, fehler="nicht mehr gesendet: Der Tag der Ausgabe ist vorbei")
        e.stand = Einladung.Stand.FERTIG
        e.save(update_fields=["stand"])
        return 0
    titel = betreff(e)
    gesendet = hintereinander = 0
    fertige = {}  # je Sprache einmal bauen
    for emp in list(offene.order_by("pk")[: portion(e)]):
        if emp.sprache not in fertige:
            text, inhalt = mail_texte(e, emp.sprache)
            fertige[emp.sprache] = (text, *mail.gestaltet(inhalt, titel))
        text, html, bilder = fertige[emp.sprache]
        try:
            mail.senden(titel, text, [emp.email], html=html, bilder=bilder, art="einladung")
        except mail.MailFehler as fehler:
            emp.stand, emp.fehler = S.FEHLER, str(fehler)[:300]
            emp.save(update_fields=["stand", "fehler"])
            hintereinander += 1
            if hintereinander >= FEHLER_HINTEREINANDER:
                e.stand = Einladung.Stand.ANGEHALTEN
                e.hinweis = f"Angehalten nach {hintereinander} Fehlern: {fehler}"[:300]
                e.save(update_fields=["stand", "hinweis"])
                _in_versaende(e, titel, gesendet)
                return gesendet
            continue
        hintereinander = 0
        emp.stand, emp.gesendet_am, emp.fehler = S.GESENDET, timezone.now(), ""
        emp.save(update_fields=["stand", "gesendet_am", "fehler"])
        gesendet += 1
    if not e.empfaenger.filter(an=True, stand=S.OFFEN).exists():
        e.stand = Einladung.Stand.FERTIG
        e.save(update_fields=["stand"])
    _in_versaende(e, titel, gesendet)
    return gesendet


def _in_versaende(e: Einladung, titel: str, gesendet: int) -> None:
    """Die Einladung steht als eine Zeile in der Liste „Versände“ der Serienbriefe und wächst mit
    jeder Portion – nur die Anzahl, nie wer: Die Empfänger werden nach der Frist gelöscht."""
    from apps.serienbriefe import versand
    from apps.serienbriefe.models import Versand

    if gesendet:
        versand.eintragen(
            art=Versand.Art.EMAIL, von=e.erstellt_von, name="Einladung an Kunden", betreff=titel,
            auswahl=f"Kunden einladen · {e.auswahl}" if e.auswahl else "Kunden einladen",
            mail_art="einladung", kennung=f"einladung:{e.pk}", anzahl=gesendet,
        )  # fmt: skip


def faellige_senden() -> int:
    """Für den Befehl ``benachrichtigungen_senden`` (alle fünf Minuten): je laufender Einladung
    die nächste Portion."""
    return sum(portion_senden(e) for e in Einladung.objects.filter(stand=Einladung.Stand.LAEUFT))


def anhalten(e: Einladung) -> None:
    if e.stand == Einladung.Stand.LAEUFT:
        e.stand, e.hinweis = Einladung.Stand.ANGEHALTEN, "Von Hand angehalten."
        e.save(update_fields=["stand", "hinweis"])


def fortsetzen(e: Einladung, fehler_erneut: bool = False) -> None:
    """Weiter verschicken; ``fehler_erneut``: fehlgeschlagene noch einmal versuchen."""
    S = EinladungEmpfaenger.Stand
    if e.stand not in (Einladung.Stand.ANGEHALTEN, Einladung.Stand.FERTIG):
        return
    if fehler_erneut:
        e.empfaenger.filter(an=True, stand=S.FEHLER).update(stand=S.OFFEN, fehler="")
    if e.empfaenger.filter(an=True, stand=S.OFFEN).exists():
        e.stand, e.hinweis = Einladung.Stand.LAEUFT, ""
        e.save(update_fields=["stand", "hinweis"])


def verwerfen(e: Einladung) -> None:
    """Ein Entwurf, der nicht abgeschickt wird: bleibt als „verworfen“ stehen, die Empfänger
    räumt ``fristen_anwenden()`` weg."""
    if e.stand == Einladung.Stand.ENTWURF:
        e.stand = Einladung.Stand.VERWORFEN
        e.save(update_fields=["stand"])


def fristen_anwenden(jetzt=None) -> int:
    """Löscht die Empfänger verworfener und liegen gebliebener Entwürfe und – einige Wochen nach
    dem Tag der Ausgabe – die aller anderen Einladungen. Die Einladung selbst (was, wann, wie
    viele) bleibt stehen; die Zahlen dafür werden vorher festgehalten."""
    jetzt = jetzt or timezone.now()
    alt = Einladung.objects.filter(
        stand=Einladung.Stand.ENTWURF, erstellt_am__lt=jetzt - dt.timedelta(hours=ENTWURF_STUNDEN)
    )
    alt.update(stand=Einladung.Stand.VERWORFEN)
    grenze = timezone.localtime(jetzt).date() - dt.timedelta(days=EMPFAENGER_TAGE)
    weg = EinladungEmpfaenger.objects.filter(
        Q(einladung__stand=Einladung.Stand.VERWORFEN) | Q(einladung__datum__lt=grenze)
    )
    for e in Einladung.objects.filter(datum__lt=grenze, anzahl_gesendet__isnull=True):
        z = zahlen(e)
        e.anzahl_gesendet, e.anzahl_fehler = z["gesendet"], z["fehler"]
        e.save(update_fields=["anzahl_gesendet", "anzahl_fehler"])
    return weg.delete()[0]


def abgemeldet(kundennummer: str) -> bool:
    return EinladungAbmeldung.objects.filter(kundennummer=kundennummer).exists()


def abmelden(kundennummer: str, benutzer, weg: bool = True) -> None:
    """Trägt ein (oder nimmt zurück), dass der Kunde keine Einladungen möchte."""
    if weg:
        EinladungAbmeldung.objects.get_or_create(
            kundennummer=kundennummer,
            defaults={"eingetragen_von": benutzer.get_full_name() or benutzer.get_username()},
        )
    else:
        for a in EinladungAbmeldung.objects.filter(kundennummer=kundennummer):
            a.delete()
