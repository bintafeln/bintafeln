"""Erinnerung an den TÜV der Fahrzeuge (ADR 0160 Nachtrag).

Zwei Monate und noch einmal einen Monat vor dem „Nächsten TÜV“ bekommt die Fahrdienstleitung eine
Mail (Benachrichtigung ``touren_tuev``), und das Fahrzeug steht auf ihrer Startseite – bis jemand
bestätigt, dass ein TÜV-Termin vereinbart ist. Ein neuer „Nächster TÜV“ beginnt von vorn.
"""

import calendar
import datetime as dt

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from apps.core import benachrichtigung
from apps.touren.models import Fahrzeug

ART = "touren_tuev"
VORLAUF = (2, 1)  # Monate vor dem TÜV: erste und zweite Erinnerung


def monate_vorher(tag: dt.date, monate: int) -> dt.date:
    """Derselbe Tag ``monate`` Monate früher (am Monatsende der letzte Tag)."""
    zahl = tag.year * 12 + tag.month - 1 - monate
    jahr, monat = divmod(zahl, 12)
    monat += 1
    return dt.date(jahr, monat, min(tag.day, calendar.monthrange(jahr, monat)[1]))


def stufe(f: Fahrzeug, heute: dt.date) -> int:
    """0: noch nicht dran; 1: ab zwei Monaten vorher; 2: ab einem Monat vorher (oder vorbei)."""
    if not f.tuev_bis:
        return 0
    return sum(heute >= monate_vorher(f.tuev_bis, m) for m in VORLAUF)


def offene(heute: dt.date | None = None) -> list[Fahrzeug]:
    """Aktive Fahrzeuge, deren TÜV in zwei Monaten oder früher fällig ist und für die noch kein
    Termin bestätigt ist – der früheste zuerst."""
    heute = heute or timezone.localdate()
    grenze = monate_vorher(heute, -VORLAUF[0])  # heute + 2 Monate
    wagen = Fahrzeug.objects.filter(aktiv=True, tuev_bis__isnull=False, tuev_bis__lte=grenze)
    return sorted((f for f in wagen if not f.tuev_vereinbart), key=lambda f: f.tuev_bis)


def _name(benutzer) -> str:
    return (benutzer.get_full_name() or benutzer.get_username())[:150]


def bestaetigen(f: Fahrzeug, benutzer, termin: dt.date | None = None) -> None:
    """„TÜV-Termin ist vereinbart“: Das Fahrzeug fällt aus der Erinnerung."""
    f.tuev_bestaetigt_fuer, f.tuev_bestaetigt_am = f.tuev_bis, timezone.now()
    f.tuev_bestaetigt_von, f.tuev_termin = _name(benutzer), termin
    f.save(update_fields=["tuev_bestaetigt_fuer", "tuev_bestaetigt_am", "tuev_bestaetigt_von",
                          "tuev_termin"])  # fmt: skip


def zuruecknehmen(f: Fahrzeug) -> None:
    """Bestätigung zurücknehmen (z. B. Termin geplatzt): Das Fahrzeug steht wieder in der
    Erinnerung; die Mails kommen weiter zu ihrer Zeit."""
    f.tuev_bestaetigt_fuer, f.tuev_bestaetigt_am, f.tuev_bestaetigt_von = None, None, ""
    f.tuev_termin = None
    f.save(update_fields=["tuev_bestaetigt_fuer", "tuev_bestaetigt_am", "tuev_bestaetigt_von",
                          "tuev_termin"])  # fmt: skip


def offen(schluessel: str) -> bool:
    """Für gesammelte Mails: noch kein Termin bestätigt?"""
    f = Fahrzeug.objects.filter(pk=int(schluessel) if str(schluessel).isdigit() else 0).first()
    return f is not None and f.aktiv and not f.tuev_vereinbart


def erinnern(heute: dt.date | None = None) -> int:
    """Läuft regelmäßig: schickt je Fahrzeug die fällige Erinnerung (je Stufe einmal). Kommt man
    erst innerhalb des letzten Monats dazu, geht nur die zweite. Liefert die Zahl der Mails."""
    heute = heute or timezone.localdate()
    gesendet = 0
    for f in offene(heute):
        if f.tuev_erinnert_fuer != f.tuev_bis:
            f.tuev_erinnert_fuer, f.tuev_erinnert_stufe = f.tuev_bis, 0
        jetzt = stufe(f, heute)
        if jetzt <= f.tuev_erinnert_stufe:
            continue
        an = benachrichtigung.empfaenger(ART)
        vorbei = f.tuev_bis < heute
        betreff = (f"TÜV abgelaufen: {f}" if vorbei
                   else f"TÜV fällig am {f.tuev_bis:%d.%m.%Y}: {f}")  # fmt: skip
        link = reverse("touren:fahrzeug", args=[f.pk])
        if settings.DOMAIN:  # ohne Domain (Entwicklung) bleibt nur der Pfad
            link = f"https://{settings.DOMAIN}{link}"
        text = ("Guten Tag,\n\n"
                + (f"der TÜV von {f} war am {f.tuev_bis:%d.%m.%Y} fällig."
                   if vorbei else f"der TÜV von {f} ist am {f.tuev_bis:%d.%m.%Y} fällig.")
                + "\nBitte einen Termin vereinbaren und in bintafeln bestätigen (Fahrzeug öffnen, "
                "„TÜV-Termin ist vereinbart“). Bis dahin kommt diese Erinnerung "
                + ("noch einmal einen Monat vorher." if jetzt == 1 else "nicht mehr per Mail, "
                   "das Fahrzeug steht aber auf der Startseite.")
                + f"\n\nFahrzeug: {link}\n")  # fmt: skip
        benachrichtigung.melden(ART, an, betreff, text, schluessel=f.pk)
        f.tuev_erinnert_stufe = jetzt
        f.save(update_fields=["tuev_erinnert_fuer", "tuev_erinnert_stufe"])
        gesendet += 1
    return gesendet
