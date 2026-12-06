"""Kalender als Datei im Kalenderformat (.ics) für Handy, Outlook usw. (ADR 0250).

Serien stehen als einzelne Termine darin; so zeigt jedes Programm dasselbe wie bintafeln.
"""

import datetime as dt
import hashlib
import secrets

from django.utils import timezone
from icalendar import Calendar, Event

from apps.kalender.models import KalenderAbo

ZURUECK = dt.timedelta(days=92)  # so viel Vergangenheit steht im Abo
VORAUS = dt.timedelta(days=400)


def datei(eintraege, name: str, basis: str = "") -> str:
    kalender = Calendar()
    kalender.add("PRODID", "-//bintafeln//Kalender//DE")
    kalender.add("VERSION", "2.0")
    kalender.add("X-WR-CALNAME", name)
    jetzt = timezone.now().astimezone(dt.UTC)
    for e in eintraege:
        ereignis = Event()
        ereignis.add("UID", e.uid or f"{e.beginn:%Y%m%dT%H%M}-{abs(hash(e.titel))}@bintafeln")
        ereignis.add("DTSTAMP", jetzt)
        ereignis.add("SUMMARY", e.titel)
        if e.ganztags:
            ereignis.add("DTSTART", timezone.localtime(e.beginn).date())
            ereignis.add("DTEND", timezone.localtime(e.ende).date())
        else:
            ereignis.add("DTSTART", e.beginn.astimezone(dt.UTC))
            ereignis.add("DTEND", e.ende.astimezone(dt.UTC))
        if e.ort:
            ereignis.add("LOCATION", e.ort)
        if e.beschreibung:
            ereignis.add("DESCRIPTION", e.beschreibung)
        ereignis.add("CATEGORIES", e.quelle)
        if basis and e.link:
            ereignis.add("URL", basis + e.link)
        kalender.add_component(ereignis)
    return kalender.to_ical().decode()


def pruefwert(schluessel: str) -> str:
    return hashlib.sha256(schluessel.encode()).hexdigest()


def abo_erzeugen(benutzer) -> str:
    """Neuer Abo-Link (der alte gilt nicht mehr). Liefert den Schlüssel – nur jetzt sichtbar."""
    schluessel = secrets.token_urlsafe(32)
    KalenderAbo.objects.update_or_create(benutzer=benutzer, defaults={
        "pruefwert": pruefwert(schluessel), "abgerufen_am": None})  # fmt: skip
    return schluessel


def abo_finden(schluessel: str) -> KalenderAbo | None:
    if not schluessel or len(schluessel) > 100:
        return None
    return (
        KalenderAbo.objects.filter(pruefwert=pruefwert(schluessel))
        .select_related("benutzer")
        .first()
    )
