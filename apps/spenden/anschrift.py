"""Spender ohne vollständige Anschrift per E-Mail um ihre Adresse bitten (ADR 0278).

Ohne Straße, PLZ und Ort darf keine Zuwendungsbestätigung ausgestellt werden (ADR 0265). Wer im
Jahr offene Geldspenden und keine vollständige Anschrift hat, steht in ``betroffene()``. Die Mail
kommt aus der Serienbrief-Vorlage mit der Verwendung „Bitte um die Anschrift“; gesendet wird nur
nach der Vorschau und nur an Angehakte. Jede Bitte wird als ``AnschriftAnfrage`` vermerkt. Die
Antwort kommt als gewöhnliche Mail – die Anschrift trägt die Tafel selbst im Adressbuch ein.
"""

import re

from django.utils import timezone

from apps.core import mail
from apps.spenden import bestaetigung as bst
from apps.spenden.models import AnschriftAnfrage, Spende

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def vorlage():
    """Die Vorlage für die Bitte; None, solange keine dafür gekennzeichnet ist."""
    from apps.serienbriefe.models import ANSCHRIFT, Vorlage

    return Vorlage.objects.filter(verwendung=ANSCHRIFT).first()


def email_im_zweck(adresse, jahr: int) -> str:
    """E-Mail-Adresse, die bei einer Geldspende des Jahres im Zweck steht (Spender schreiben sie
    oft in den Verwendungszweck). Nur ein Vorschlag zum Prüfen; mehrere verschiedene = keiner."""
    gefunden = set()
    for zweck in adresse.spenden.filter(art=Spende.Art.GELD, datum__year=jahr).exclude(
            zweck="").values_list("zweck", flat=True):  # fmt: skip
        gefunden |= {t.lower().rstrip(".") for t in EMAIL.findall(zweck)}
    return gefunden.pop() if len(gefunden) == 1 else ""


def emails_im_zweck(adresse_ids, jahr: int) -> dict:
    """Wie ``email_im_zweck()`` für viele Adressen in einer Abfrage: {Adresse-Nr.: E-Mail}."""
    gefunden = {}
    for pk, zweck in Spende.objects.filter(
            adresse_id__in=list(adresse_ids), art=Spende.Art.GELD, datum__year=jahr,
            zweck__contains="@").values_list("adresse_id", "zweck"):  # fmt: skip
        gefunden.setdefault(pk, set()).update(t.lower().rstrip(".") for t in EMAIL.findall(zweck))
    return {pk: next(iter(m)) for pk, m in gefunden.items() if len(m) == 1}


def erreichbare(zeilen: list[dict]) -> list[dict]:
    """Die Betroffenen, die sich per E-Mail fragen lassen: mit E-Mail-Adresse beim Spender oder
    mit einer im Verwendungszweck (die erst zu übernehmen ist). Alle anderen kann die Tafel auf
    diesem Weg nicht erreichen – sie stehen weder in der Liste noch in der Zahl am Knopf."""
    return [z for z in zeilen if z["adresse"].email or z["vorschlag"]]


def betroffene(jahr: int) -> list[dict]:
    """Spender mit offenen Geldspenden im Jahr, denen die vollständige Anschrift fehlt – je Zeile
    wie in ``bestaetigung.spenderuebersicht()``, dazu ``erfragt`` (letzte Bitte) und ``vorschlag``
    (E-Mail-Adresse aus dem Zweck, wenn beim Spender keine steht)."""
    zeilen = [z for z in bst.spenderuebersicht(jahr)
              if z["offen"] and not z["adresse"].anschrift_vollstaendig]  # fmt: skip
    letzte = {}
    for f in AnschriftAnfrage.objects.filter(
            adresse_id__in=[z["adresse"].pk for z in zeilen]).order_by("am"):  # fmt: skip
        letzte[f.adresse_id] = f
    im_zweck = emails_im_zweck([z["adresse"].pk for z in zeilen if not z["adresse"].email], jahr)
    for z in zeilen:
        a = z["adresse"]
        z["erfragt"] = letzte.get(a.pk)
        z["vorschlag"] = "" if a.email else im_zweck.get(a.pk, "")
    return zeilen


def eingrenzen(zeilen: list[dict], nur: str = "", q: str = "") -> list[dict]:
    """Die Betroffenen einer Person (``nur`` = Nummer der Adresse) oder die zur Suche passenden –
    jedes Wort der Suche muss in Name, Ort oder E-Mail-Adresse vorkommen."""
    if nur:
        return [z for z in zeilen if str(z["adresse"].pk) == str(nur)]
    worte = q.casefold().split()
    if not worte:
        return zeilen

    def text(z):
        a = z["adresse"]
        return " ".join([a.name, a.ort or "", a.email or "", z["vorschlag"]]).casefold()

    return [z for z in zeilen if all(w in text(z) for w in worte)]


def _nachname(a) -> str:
    return (a.nachname or a.organisation or a.name or "").casefold()


# Sortierbare Spalten der Liste (Schlüssel wie in ?sort=…, mit „-“ absteigend)
SORTIERUNG = {
    "name": lambda z: (_nachname(z["adresse"]), (z["adresse"].vorname or "").casefold()),
    "vorname": lambda z: ((z["adresse"].vorname or "").casefold(), _nachname(z["adresse"])),
    "anzahl": lambda z: (z["offen"], _nachname(z["adresse"])),
    "summe": lambda z: (z["offen_summe"], _nachname(z["adresse"])),
}


def sortieren(zeilen: list[dict], sort: str) -> tuple[list[dict], str]:
    """Die Zeilen in der gewählten Reihenfolge und der tatsächlich verwendete Sortierwert."""
    schluessel = sort.lstrip("-")
    if schluessel not in SORTIERUNG:
        sort = schluessel = "name"
    return sorted(zeilen, key=SORTIERUNG[schluessel], reverse=sort.startswith("-")), sort


def gewaehlte(jahr: int, wahl) -> list[dict]:
    """Die angehakten Betroffenen, die eine E-Mail-Adresse haben – nur sie lassen sich fragen."""
    wahl = {str(w) for w in wahl}
    return [z for z in betroffene(jahr) if str(z["adresse"].pk) in wahl and z["adresse"].email]


def email_uebernehmen(adresse, jahr: int, wer: str) -> str:
    """Trägt die E-Mail-Adresse aus dem Zweck beim Spender ein – nur wenn dort keine steht und
    nur genau die vorgeschlagene. Die Einwilligung für Post per E-Mail setzt das nicht."""
    email = "" if adresse.email else email_im_zweck(adresse, jahr)
    if email:
        adresse.email = email
        adresse.geaendert_am, adresse.geaendert_von = timezone.now(), wer[:150]
        adresse.save()
    return email


def entwurf(adresse, jahr: int) -> tuple[str, str, str, list] | None:
    """(Betreff, Klartext, HTML, Bilder) der Bitte an diese Adresse; None ohne Vorlage."""
    from apps.serienbriefe import empfaenger as emp
    from apps.serienbriefe import gestaltung

    v = vorlage()
    if v is None:
        return None
    return gestaltung.mail(v, emp.aus_adresse(adresse, jahr), emp.allgemein(jahr))


def senden(zeilen: list[dict], jahr: int, benutzer) -> tuple[list, list]:
    """Schickt die Bitte an jede Adresse der Zeilen und vermerkt sie. Liefert (gefragte Adressen,
    [(Adresse, Fehlertext)]); ein Fehler bei einer Adresse hält die übrigen nicht auf."""
    von = (benutzer.get_full_name() or benutzer.get_username())[:150]
    gefragt, fehler = [], []
    for z in zeilen:
        a = z["adresse"]
        inhalt = entwurf(a, jahr)
        if inhalt is None or not a.email:
            continue
        betreff, text, html, bilder = inhalt
        try:
            mail.senden(betreff, text, [a.email], html=html, bilder=bilder, art="spenden")
        except mail.MailFehler as e:
            fehler.append((a, str(e)))
            continue
        AnschriftAnfrage.objects.create(adresse=a, an=a.email, von=von)
        gefragt.append(a)
    if gefragt:
        _versand_vermerken(gefragt, jahr, benutzer)
    return gefragt, fehler


def _versand_vermerken(gefragt: list, jahr: int, benutzer) -> None:
    """Die Anfragen stehen als ein Versand in der Liste „Versände“ der Serienbriefe – mit der
    Vorlage, wie sie hinausging, und in der Auskunft der Empfänger."""
    from apps.serienbriefe import empfaenger as emp
    from apps.serienbriefe import versand
    from apps.serienbriefe.models import Versand

    versand.festhalten(
        vorlage(), art=Versand.Art.EMAIL, von=benutzer.get_username(),
        auswahl=f"Bitte um die Anschrift · Spender {jahr}",
        empfaenger=[emp.aus_adresse(a, jahr) for a in gefragt], mail_art="spenden",
    )  # fmt: skip
