"""Gästeliste einer Einladung (ADR 0298): wer eingeladen ist und wer geantwortet hat.

Gäste kommen aus denselben Gruppen wie beim Serienbrief, einzeln aus dem Adressbuch oder von Hand.
Jeder Gast hat seinen eigenen, unterschriebenen Link; was dahinter geantwortet wird, steht hier."""

import re

from django.core import signing
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.einladungen.models import Einladung, Gast

RECHT = "einladungen.verwalten"
RECHT_KUNDEN = "serienbriefe.kunden"  # Kunden als Gäste wählen: wie beim Serienbrief
UEBER_LINK = "über den Link in der Mail"
_SALZ = "einladung-antwort"
_WERTE = ("anrede", "anrede_du", "vorname", "nachname")
A = Gast.Antwort


class AntwortFehler(Exception):
    pass


def wahl(mit_kunden: bool) -> list[tuple[str, str]]:
    """Die Gruppen zum Anhaken – wie beim Serienbrief, ohne „Ohne Empfänger“."""
    from apps.serienbriefe import empfaenger as emp

    return [(k, name) for k, name in emp.wahl(mit_kunden) if k != emp.OHNE]


@transaction.atomic
def _eintragen(e: Einladung, neue: list[Gast]) -> int:
    """Trägt ein, wer noch nicht auf der Liste steht: dieselbe Adresse, derselbe Kunde oder
    derselbe Name mit derselben E-Mail-Adresse steht nur einmal darin. Zwei Personen mit
    gemeinsamer E-Mail-Adresse bleiben zwei Gäste – jede antwortet für sich."""
    Einladung.objects.select_for_update().get(pk=e.pk)
    adressen, kunden, namen = set(), set(), set()

    def merken(g):
        if g.adresse_id:
            adressen.add(g.adresse_id)
        if g.kundennummer:
            kunden.add(g.kundennummer)
        namen.add((g.email.strip().lower(), g.name.strip().lower()))

    for g in e.gaeste.all():
        merken(g)
    zahl = 0
    for g in neue:
        if (
            g.adresse_id in adressen
            or g.kundennummer in kunden
            or (g.email.strip().lower(), g.name.strip().lower()) in namen
        ):
            continue
        g.einladung = e
        g.save()
        merken(g)
        zahl += 1
    return zahl


def aus_auswahl(e: Einladung, gruppen: list[str], d: dict, benutzer) -> int:
    """Gäste aus Gruppen, Adresskategorien und einzeln gewählten Adressen."""
    from apps.serienbriefe import empfaenger as emp

    neue = []
    for x in emp.zusammen(gruppen, {**d, "versandart": "email"}, benutzer):
        art, _, nummer = x.schluessel.partition(":")
        neue.append(Gast(
            adresse_id=int(nummer) if art == "a" else None,
            kundennummer=nummer if art == "k" else "",
            name=x.name[:200], email=x.email or "",
            werte={k: str(x.werte.get(k) or "") for k in _WERTE},
        ))  # fmt: skip
    return _eintragen(e, neue)


_MAIL = re.compile(r"[^\s<>;,]+@[^\s<>;,]+")


def zeilen_lesen(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Von Hand eingetragene Gäste, je Zeile einer: „Name; E-Mail“, „Name <E-Mail>“, nur die
    E-Mail-Adresse oder nur der Name (wer keine E-Mail hat). Liefert (Gäste, unlesbare Zeilen)."""
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    gaeste, falsch = [], []
    for zeile in (text or "").splitlines():
        zeile = zeile.strip()
        if not zeile:
            continue
        treffer = _MAIL.search(zeile)
        email = treffer.group(0).lower() if treffer else ""
        name = _MAIL.sub("", zeile, count=1) if treffer else zeile
        name = " ".join(name.strip(" \t;,<>\"'").split())
        try:
            if email:
                validate_email(email)
            elif "@" in zeile:
                raise ValidationError("unvollständig")
        except ValidationError:
            falsch.append(zeile)
            continue
        if len(email) > 254 or not (name or email):
            falsch.append(zeile)
            continue
        gaeste.append(((name or email)[:200], email))
    return gaeste, falsch


def von_hand(e: Einladung, personen: list[tuple[str, str]]) -> int:
    neue = []
    for name, email in personen:
        gruss = "Guten Tag," if name == email else f"Guten Tag {name},"
        hallo = "Hallo," if name == email else f"Hallo {name},"
        neue.append(Gast(name=name, email=email,
                         werte={"anrede": gruss, "anrede_du": hallo,
                                "vorname": "", "nachname": ""}))  # fmt: skip
    return _eintragen(e, neue)


def zahlen(e: Einladung) -> dict[str, int]:
    """Alle Zahlen zu einer Einladung; nach der Löschfrist die festgehaltenen."""
    leer = {"gesamt": 0, "ja": 0, "nein": 0, "offen": 0, "personen": 0, "ohne_mail": 0,
            "neu": 0, "eingeladen": 0, "wartet": 0, "fehler": 0, "erinnerbar": 0}  # fmt: skip
    if e.ergebnis is not None:
        return leer | e.ergebnis
    g = e.gaeste.all()
    ja = g.filter(antwort=A.JA)
    n_ja, offen = ja.count(), g.filter(antwort=A.OFFEN)
    return {
        "gesamt": g.count(), "ja": n_ja, "nein": g.filter(antwort=A.NEIN).count(),
        "offen": offen.count(),
        "personen": n_ja + (ja.aggregate(s=Sum("begleitung"))["s"] or 0),
        "ohne_mail": g.filter(email="").count(),
        "neu": nicht_eingeladen(e).count(),
        "eingeladen": g.filter(eingeladen_am__isnull=False).count(),
        "wartet": g.exclude(mail=Gast.Mail.KEINE).count(),
        "fehler": g.exclude(fehler="").count(),
        "erinnerbar": erinnerbar(e).count(),
    }  # fmt: skip


def nicht_eingeladen(e: Einladung):
    """Wer die Einladung noch bekommen kann: mit E-Mail-Adresse, noch keine Mail, noch keine
    Antwort."""
    return e.gaeste.filter(
        antwort=A.OFFEN, eingeladen_am__isnull=True, mail=Gast.Mail.KEINE
    ).exclude(email="")


def erinnerbar(e: Einladung):
    return e.gaeste.filter(
        antwort=A.OFFEN, eingeladen_am__isnull=False, mail=Gast.Mail.KEINE
    ).exclude(email="")


# --- Antworten ---------------------------------------------------------------------------------


def marke(g: Gast) -> str:
    """Der Teil des Links, an dem der Gast erkannt wird: unterschrieben, nichts wird dafür
    gespeichert. Ohne Zeitstempel – Einladung und Erinnerung tragen denselben Link."""
    return signing.Signer(salt=_SALZ).sign(g.pk)


def aus_marke(wert: str) -> Gast | None:
    try:
        pk = int(signing.Signer(salt=_SALZ).unsign(wert))
    except signing.BadSignature:
        return None
    return Gast.objects.select_related("einladung").filter(pk=pk).first()


def antworten(g: Gast, antwort: str, begleitung: int = 0, nachricht: str = "") -> None:
    """Die Antwort des Gastes über seinen Link; bis zum letzten Tag beliebig oft änderbar."""
    if not g.einladung.antwort_offen:
        raise AntwortFehler("Die Frist für die Antwort ist abgelaufen.")
    if antwort not in (A.JA, A.NEIN):
        raise AntwortFehler("Bitte „Ich komme“ oder „Ich komme nicht“ wählen.")
    setzen(g, antwort, begleitung, nachricht, UEBER_LINK, g.einladung.begleitung_max)


def setzen(g: Gast, antwort: str, begleitung: int, nachricht: str, durch: str,
           hoechstens: int | None = None) -> None:  # fmt: skip
    """Hält eine Antwort fest, auch von Hand (Anruf, persönlich). Ohne Antwort und bei einer
    Absage gibt es keine Begleitung."""
    begleitung = max(0, int(begleitung or 0)) if antwort == A.JA else 0
    if hoechstens is not None:
        begleitung = min(begleitung, hoechstens)
    g.antwort, g.begleitung = antwort, begleitung
    g.nachricht = " ".join((nachricht or "").split())[:500]
    g.geantwortet_am = timezone.now() if antwort else None
    g.geantwortet_durch = durch[:150] if antwort else ""
    # nur die Antwort schreiben: der Versand kann dieselbe Zeile gerade als gesendet vermerken
    g.save(update_fields=["antwort", "begleitung", "nachricht", "geantwortet_am",
                          "geantwortet_durch"])  # fmt: skip


def fristen_anwenden(heute=None) -> int:
    """Löscht Gästelisten nach der Frist der Einladung; die Zahlen bleiben."""
    import datetime as dt

    heute = heute or timezone.localdate()
    weg = 0
    for e in Einladung.objects.filter(ergebnis__isnull=True, datum__lt=heute):
        if e.datum + dt.timedelta(days=e.loeschen_nach_tagen) >= heute:
            continue
        z = zahlen(e)
        with transaction.atomic():
            e.ergebnis = {k: z[k] for k in ("gesamt", "ja", "nein", "offen", "personen",
                                            "eingeladen")}  # fmt: skip
            e.stand = e.Stand.FERTIG if not e.entwurf else e.stand
            e.save(update_fields=["ergebnis", "stand"])
            weg += e.gaeste.all().delete()[0]
    return weg
