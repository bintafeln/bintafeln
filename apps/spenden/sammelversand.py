"""Bescheinigungen für viele Spender verschicken – ein geführter Ablauf (ADR 0284).

Die Übersicht eines Jahres sortiert jeden Spender, dem noch eine Zuwendungsbestätigung zusteht,
in eine von drei Gruppen: per E-Mail, per Post oder „geht noch nicht“ (Anschrift fehlt). Was je
Spender geschieht – ausstellen, Mail mit Anhang oder Brief zum Drucken, Vermerk –, steht in
``apps/spenden/versand.py``; hier wird nur ausgewählt, in Portionen abgearbeitet und gemerkt,
was geklappt hat. Eine Zeile steht für eine künftige oder eine schon ausgestellte, aber noch
nicht verschickte Bestätigung; ihr Schlüssel ist die erste Spende darauf."""

import time
import uuid
from dataclasses import dataclass
from decimal import Decimal

from apps.adressen.models import Adresse
from apps.core import mail
from apps.serienbriefe.models import SPENDENDANK, SPENDENDANK_MAIL, Vorlage
from apps.spenden import bestaetigung as bst
from apps.spenden import versand
from apps.spenden.models import Spende, Zuwendungsbestaetigung

EMAIL, BRIEF, FEHLT = versand.EMAIL, versand.BRIEF, "fehlt"
WEGE = (EMAIL, BRIEF)
# Eine Anfrage arbeitet höchstens so lange; dann lädt die Seite von selbst die nächste Portion.
PORTION_SEKUNDEN = 6
# So viele Briefe stehen höchstens in einem PDF zum Drucken.
BRIEFE_JE_PDF = 100


@dataclass
class Zeile:
    spende: Spende  # Schlüssel der Zeile: die erste Spende auf der Bestätigung
    adresse: Adresse
    anzahl: int
    summe: Decimal
    weg: str
    nummer: int | None = None  # schon ausgestellt, aber noch nicht verschickt

    @property
    def pk(self) -> int:
        return self.spende.pk


def _weg(adresse, mail_geht: bool) -> str:
    if not adresse.anschrift_vollstaendig:
        return FEHLT
    return EMAIL if adresse.email and mail_geht else BRIEF


def zeilen(jahr: int) -> list[Zeile]:
    """Alle Spender des Jahres, denen noch eine Bestätigung zu schicken ist: offene Geldspenden
    (``bst.offene_geldspenden()`` – also nie schon anderswo Verschicktes und nie „keine
    Bescheinigung gewünscht“) und ausgestellte, aber noch nicht verschickte Bestätigungen."""
    mail_geht = mail.eingerichtet()
    erg = []
    ids = (Spende.objects.filter(art=Spende.Art.GELD, datum__year=jahr, betrag__gt=0)
           .values_list("adresse_id", flat=True).distinct())  # fmt: skip
    for a in Adresse.objects.filter(pk__in=list(ids)):
        offen = list(bst.offene_geldspenden(a, jahr).order_by("datum", "pk"))
        if offen:
            summe = sum((s.betrag or 0 for s in offen), Decimal())
            erg.append(Zeile(offen[0], a, len(offen), summe, _weg(a, mail_geht)))
    fertig = (Zuwendungsbestaetigung.objects
              .filter(storniert_am__isnull=True, versandt_am__isnull=True,
                      spenden__datum__year=jahr, spenden__art=Spende.Art.GELD)
              .select_related("adresse").distinct())  # fmt: skip
    for b in fertig:
        spenden = list(b.spenden.order_by("datum", "pk"))
        weg = EMAIL if b.adresse.email and mail_geht else BRIEF  # ausgestellt = Anschrift war da
        erg.append(Zeile(spenden[0], b.adresse, len(spenden), b.betrag, weg, b.nummer))
    return sorted(erg, key=lambda z: ((z.adresse.nachname or z.adresse.organisation
                                       or z.adresse.name or "").casefold(),
                                      (z.adresse.vorname or "").casefold(), z.pk))  # fmt: skip


def gruppen(jahr: int) -> dict[str, list[Zeile]]:
    erg = {EMAIL: [], BRIEF: [], FEHLT: []}
    for z in zeilen(jahr):
        erg[z.weg].append(z)
    return erg


def standard_vorlage(weg: str):
    """Der Dankesbrief dieses Wegs: für E-Mails die Vorlage „Dank für eine Geldspende per
    E-Mail“, sonst – und wenn es die nicht gibt – die für den Brief."""
    if weg == EMAIL:
        eigene = Vorlage.objects.filter(verwendung=SPENDENDANK_MAIL).first()
        if eigene is not None:
            return eigene
    return Vorlage.objects.filter(verwendung=SPENDENDANK).first()


def plan(spende_pk: int) -> versand.Plan | None:
    spende = Spende.objects.select_related("adresse", "bestaetigung").filter(pk=spende_pk).first()
    return versand.planen(spende) if spende is not None else None


def vorschau(spende_pk: int, weg: str, vorlage, benutzer) -> dict | None:
    """Genau das, was dieser Spender bekäme – nichts wird ausgestellt (``versand.vorschau()``)."""
    p = plan(spende_pk)
    if p is None or (p.hindernis and p.bestaetigung is None):
        return None
    return versand.vorschau(p, weg, vorlage, benutzer) | {"plan": p}


def ausfuehren(spende_pk: int, weg: str, vorlage, benutzer,
               kennung: str = "") -> Zuwendungsbestaetigung:  # fmt: skip
    """Für einen Spender: ausstellen (wenn nötig) und per E-Mail senden bzw. als Brief vermerken.
    ``VersandFehler``, wenn es nicht geht – auch, wenn inzwischen schon verschickt wurde."""
    p = plan(spende_pk)
    if p is None:
        raise versand.VersandFehler("Die Spende gibt es nicht mehr.")
    if p.bestaetigung is not None and p.bestaetigung.versandt_am:
        raise versand.VersandFehler("Die Bestätigung ist inzwischen schon verschickt.")
    if p.bestaetigung is not None and p.bestaetigung.storniert_am:
        raise versand.VersandFehler("Die Bestätigung ist storniert.")
    if weg == EMAIL:
        return versand.senden(p, vorlage, benutzer, kennung=kennung)
    return versand.drucken(p, vorlage, benutzer, kennung=kennung)


def neuer_lauf(jahr: int, weg: str, spenden: list[int], vorlage) -> dict:
    """Der Stand eines Laufs, wie er in der Sitzung liegt (nur Nummern, keine Personendaten)."""
    return {"jahr": jahr, "weg": weg, "vorlage": vorlage.pk if vorlage else None,
            "offen": list(spenden), "gesamt": len(spenden), "fertig": [], "fehler": [],
            "kennung": f"bescheinigungen:{uuid.uuid4().hex}"}  # fmt: skip


def portion(lauf: dict, benutzer) -> dict:
    """Arbeitet den Lauf weiter ab, bis die Zeit um oder nichts mehr offen ist – mindestens aber
    einen Spender je Aufruf. Ein Fehler bei
    einem Spender hält die anderen nicht auf; er steht danach mit dem Grund im Ergebnis. Lässt
    sich eine Mail nicht senden, hält der Lauf an (``lauf["angehalten"]``) – ist der Mailserver
    nicht erreichbar, scheiterte sonst jede weitere genauso. Scheitert dieselbe Mail beim nächsten
    Versuch wieder, liegt es an ihr: Sie kommt zu den Fehlern, und es geht weiter."""
    vorlage = Vorlage.objects.filter(pk=lauf["vorlage"]).first() if lauf["vorlage"] else None
    ende = time.monotonic() + PORTION_SEKUNDEN
    lauf.pop("angehalten", None)
    erster = True
    while lauf["offen"] and (erster or time.monotonic() < ende):
        erster = False
        pk = lauf["offen"][0]
        try:
            b = ausfuehren(pk, lauf["weg"], vorlage, benutzer, lauf.get("kennung", ""))
            lauf["fertig"].append(b.nummer)
        except versand.VersandFehler as grund:
            lauf["fehler"].append([pk, str(grund)])
        except mail.MailFehler as grund:
            if lauf.get("versuch") != pk:
                lauf["versuch"] = pk
                lauf["angehalten"] = str(grund)
                return lauf  # bleibt offen: Die Bestätigung ist ausgestellt, nicht verschickt
            lauf["fehler"].append([pk, f"E-Mail ließ sich nicht senden: {grund} Die Bestätigung "
                                       "ist ausgestellt, aber nicht verschickt."])  # fmt: skip
        lauf["offen"].pop(0)
    return lauf


def teile(lauf: dict) -> list[int]:
    """Nummern 1…n der PDFs zum Drucken (je ``BRIEFE_JE_PDF`` Briefe)."""
    return list(range(1, (len(lauf["fertig"]) + BRIEFE_JE_PDF - 1) // BRIEFE_JE_PDF + 1))


def briefe_pdf(lauf: dict, teil: int) -> bytes | None:
    """Dankesbrief und Bestätigung jedes Spenders hintereinander, ein Teil des Laufs."""
    nummern = lauf["fertig"][(teil - 1) * BRIEFE_JE_PDF : teil * BRIEFE_JE_PDF]
    if teil < 1 or not nummern:
        return None
    vorlage = Vorlage.objects.filter(pk=lauf["vorlage"]).first() if lauf["vorlage"] else None
    nach_nummer = Zuwendungsbestaetigung.objects.in_bulk(nummern, field_name="nummer")
    return versand.zusammen([versand.brief_pdf(nach_nummer[n], vorlage)
                             for n in nummern if n in nach_nummer])  # fmt: skip
