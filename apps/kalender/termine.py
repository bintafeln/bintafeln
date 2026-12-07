"""Was jemand im Kalender sieht und eintragen darf, und die Termine eines Zeitraums (ADR 0250).

Zu den Kalendern kommen Termine aus bintafeln selbst: die Schließzeiten der Ausgabestellen und,
was Module über ``Modul.kalender`` anbieten (z. B. die Termine der Warteliste).
"""

import datetime as dt
from dataclasses import dataclass

from dateutil.rrule import rrulestr
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.kalender.abgleich import ortszeit
from apps.kalender.models import Kalender, Termin
from apps.konten import rollen

SCHLIESSZEITEN = "schliesszeiten"
HOECHSTENS = 1000  # Vorkommen einer Serie in einem Zeitraum


def verwaltet(benutzer) -> bool:
    return rollen.hat_recht(benutzer, "kalender.verwalten")


def sichtbare(benutzer):
    """Kalender, die die Person sieht: über ihre Rollen; Kalender ohne Rollen sehen alle mit
    dem Recht. Wer Kalender einrichtet, sieht alle."""
    gezeigt = Kalender.objects.filter(zeigen=True)  # Kalender eines Zugangs, die gewählt sind
    if verwaltet(benutzer):
        return gezeigt
    if not rollen.hat_recht(benutzer, "kalender.sehen"):
        return Kalender.objects.none()
    return gezeigt.filter(Q(sehen__isnull=True) | Q(sehen__in=benutzer.groups.all())).distinct()


def darf_eintragen(benutzer, kalender: Kalender) -> bool:
    if kalender.nur_lesen:
        return False
    if verwaltet(benutzer):
        return True
    return (sichtbare(benutzer).filter(pk=kalender.pk).exists()
            and kalender.eintragen.filter(pk__in=benutzer.groups.all()).exists())  # fmt: skip


def eintragbare(benutzer) -> list[Kalender]:
    return [k for k in sichtbare(benutzer) if darf_eintragen(benutzer, k)]


# Wiederholungen, die sich in bintafeln einstellen lassen; andere nur im Kalenderprogramm
WIEDERHOLUNGEN = [("", "keine"), ("DAILY", "täglich"), ("WEEKLY", "wöchentlich"),
                  ("MONTHLY", "monatlich"), ("YEARLY", "jährlich")]  # fmt: skip


def einfache_wiederholung(regel: str) -> tuple[str, dt.date | None] | None:
    """(Art, bis) einer einfachen Regel, sonst None (z. B. „jeden 2. Dienstag“)."""
    if not regel:
        return "", None
    teile = dict(t.split("=", 1) for t in regel.split(";") if "=" in t)
    art = teile.pop("FREQ", "")
    bis = teile.pop("UNTIL", None)
    if teile or art not in dict(WIEDERHOLUNGEN):
        return None
    if bis:
        try:
            bis = dt.datetime.strptime(bis[:8], "%Y%m%d").date()
        except ValueError:
            return None
    return art, bis


def regel(art: str, bis: dt.date | None, ganztags: bool) -> str:
    if not art:
        return ""
    if not bis:
        return f"FREQ={art}"
    if ganztags:
        return f"FREQ={art};UNTIL={bis:%Y%m%d}"
    ende = timezone.make_aware(dt.datetime.combine(bis, dt.time(23, 59, 59)))
    return f"FREQ={art};UNTIL={ende.astimezone(dt.UTC):%Y%m%dT%H%M%SZ}"


def aenderbar(termin: Termin) -> bool:
    """In bintafeln änderbar: keine einzeln geänderten Termine einer Serie, keine
    ausgelassenen Tage und nur einfache Wiederholungen – alles andere im Kalenderprogramm."""
    if termin.abweichung_von or termin.ausnahmen:
        return False
    if termin.kalender.termine.filter(uid=termin.uid, abweichung_von__isnull=False).exists():
        return False
    return einfache_wiederholung(termin.wiederholung) is not None


@dataclass
class Eintrag:
    titel: str
    beginn: dt.datetime
    ende: dt.datetime
    ganztags: bool
    quelle: str  # Name des Kalenders oder der Quelle
    farbe: str  # 0…7 oder "grau"
    ort: str = ""
    beschreibung: str = ""
    link: str = ""
    uid: str = ""
    serie: bool = False
    # Adresse zum Verschieben auf einen anderen Tag (Ziehen im Kalender); leer = nicht verschiebbar
    verschieben: str = ""

    @property
    def tage(self) -> list[dt.date]:
        """Die Tage, an denen der Termin im Kalender steht."""
        erster = timezone.localtime(self.beginn).date()
        letzter = timezone.localtime(self.ende).date()
        if self.ganztags or (self.ende > self.beginn
                             and timezone.localtime(self.ende).time() == dt.time()):  # fmt: skip
            letzter -= dt.timedelta(days=1)
        return [erster + dt.timedelta(days=i) for i in range(max((letzter - erster).days, 0) + 1)]


def _vorkommen(termin: Termin, von: dt.datetime, bis: dt.datetime, ersetzt: set[str]):
    """Beginn jedes Vorkommens im Zeitraum (örtliche Zeit, mit Zeitzone)."""
    dauer = termin.ende - termin.beginn
    if not termin.wiederholung:
        if termin.beginn < bis and termin.ende + (dt.timedelta(seconds=1) if not dauer
                                                   else dt.timedelta()) > von:  # fmt: skip
            yield termin.beginn
        return
    start = timezone.localtime(termin.beginn).replace(tzinfo=None)
    try:
        r = rrulestr(f"RRULE:{termin.wiederholung}", dtstart=start, ignoretz=True)
    except (ValueError, TypeError):
        yield termin.beginn
        return
    unten = timezone.localtime(von).replace(tzinfo=None) - dauer
    oben = timezone.localtime(bis).replace(tzinfo=None)
    aus = set(termin.ausnahmen) | ersetzt
    for n, zeitpunkt in enumerate(r.xafter(unten, inc=True)):
        if zeitpunkt >= oben or n >= HOECHSTENS:
            break
        beginn = timezone.make_aware(zeitpunkt)
        if ortszeit(beginn) not in aus:
            yield beginn


def _aus_kalendern(benutzer, von, bis, aus: set[str]) -> list[Eintrag]:
    kalender = [k for k in sichtbare(benutzer) if f"k{k.pk}" not in aus]
    termine = (
        Termin.objects.filter(kalender__in=kalender)
        .filter(
            Q(wiederholung="", beginn__lt=bis, ende__gte=von)
            | (~Q(wiederholung="") & Q(beginn__lt=bis))
        )
        .select_related("kalender")
    )
    ersetzt = {}
    for t in termine:
        if t.abweichung_von:
            ersetzt.setdefault((t.kalender_id, t.uid), set()).add(ortszeit(t.abweichung_von))
    # verschieben lassen sich nur einzelne Termine (keine Serie) in Kalendern, in die man einträgt
    beschreibbar = {k.pk for k in kalender if darf_eintragen(benutzer, k)}
    ergebnis = []
    for t in termine:
        dauer = t.ende - t.beginn
        verschiebbar = (t.kalender_id in beschreibbar and not t.wiederholung
                        and not t.abweichung_von and aenderbar(t))  # fmt: skip
        frei = ersetzt.get((t.kalender_id, t.uid), set()) if not t.abweichung_von else set()
        for beginn in _vorkommen(t, von, bis, frei):
            ergebnis.append(Eintrag(
                titel=t.titel, beginn=beginn, ende=beginn + dauer, ganztags=t.ganztags,
                quelle=t.kalender.name, farbe=t.kalender.farbe, ort=t.ort,
                beschreibung=t.beschreibung, link=reverse("kalender:termin", args=[t.pk]),
                uid=f"{t.uid}-{beginn:%Y%m%dT%H%M}" if t.wiederholung else t.uid,
                serie=bool(t.wiederholung or t.abweichung_von),
                verschieben=reverse("kalender:termin_verschieben", args=[t.pk])
                if verschiebbar else "",
            ))  # fmt: skip
    return ergebnis


def _tag(tag: dt.date) -> dt.datetime:
    return timezone.make_aware(dt.datetime.combine(tag, dt.time()))


def _schliesszeiten(von, bis) -> list[Eintrag]:
    from apps.ausgabe.models import Schliesszeit

    zeiten = Schliesszeit.objects.filter(
        von__lte=timezone.localtime(bis).date(), bis__gte=timezone.localtime(von).date(),
        ausgabestelle__aktiv=True).select_related("ausgabestelle")  # fmt: skip
    return [Eintrag(
        titel=f"{z.ausgabestelle} geschlossen" + (f" ({z.bezeichnung})" if z.bezeichnung else ""),
        beginn=_tag(z.von), ende=_tag(z.bis + dt.timedelta(days=1)), ganztags=True,
        quelle="Schließzeiten", farbe="grau", uid=f"schliesszeit-{z.pk}@bintafeln",
    ) for z in zeiten]  # fmt: skip


def quellen(benutzer) -> list[tuple[str, str, str]]:
    """(Kennung, Name, Farbe) aller Kalender und Quellen, die die Person ein- und ausblenden
    kann."""
    from apps.core import module

    liste = [(f"k{k.pk}", k.name, k.farbe) for k in sichtbare(benutzer)]
    liste.append((SCHLIESSZEITEN, "Schließzeiten der Ausgabestellen", "grau"))
    for m in module.alle():
        if m.kalender and module.aktiv(m.kennung) and m.kalender(benutzer, None, None) is not None:
            liste.append((f"m:{m.kennung}", f"{m.titel}", "grau"))
    return liste


def eintraege(benutzer, von: dt.date, bis: dt.date, aus=frozenset()) -> list[Eintrag]:
    """Alle Termine vom Tag ``von`` bis vor dem Tag ``bis``, nach Beginn sortiert. ``aus``:
    ausgeblendete Kennungen aus ``quellen()``."""
    from apps.core import module

    anfang, schluss = _tag(von), _tag(bis)
    liste = _aus_kalendern(benutzer, anfang, schluss, set(aus))
    if SCHLIESSZEITEN not in aus:
        liste += _schliesszeiten(anfang, schluss)
    for m in module.alle():
        if not m.kalender or f"m:{m.kennung}" in aus or not module.aktiv(m.kennung):
            continue
        for e in m.kalender(benutzer, von, bis) or []:
            liste.append(Eintrag(quelle=m.titel, farbe="grau", **e))
    return sorted(liste, key=lambda e: (not e.ganztags, e.beginn, e.titel))
