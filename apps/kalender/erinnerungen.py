"""Erinnerungen an Termine (ADR 0253).

Ein Termin mit ``erinnern`` meldet sich die eingestellte Zeit vor jedem Vorkommen bei allen, für
die sein Kalender freigegeben ist (privat: nur bei der Besitzerin): als Eule in der Kopfzeile und
als Push-Nachricht – beides schaltet jede Person auf „Mein Konto“ ab (``KalenderWunsch``). Ist am
Kalender „Erinnerungen auch per Mail“ angekreuzt, kommt dazu eine Mail über die Benachrichtigung
``kalender_erinnerung``; wie oft, wählt jede Person selbst, auch „nie“. Einsätze aus Fahrdienst
und Dienstplan erinnern nie.

``senden()`` läuft alle fünf Minuten (``Modul.regelmaessig``). Jede ``Erinnerung`` entsteht
einmal je Person und Vorkommen – so kommt nichts doppelt; nach einer Woche wird sie gelöscht.
"""

import datetime as dt

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.kalender import termine
from apps.kalender.abgleich import ortszeit
from apps.kalender.models import Erinnerung, KalenderWunsch, Termin

ART = "kalender_erinnerung"
AUFBEWAHREN = dt.timedelta(days=7)
EULE_NACH_BEGINN = dt.timedelta(hours=12)  # so lange zeigt die Eule einen begonnenen Termin
WEITESTE = dt.timedelta(days=8)
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]  # längster Vorlauf (eine Woche) mit Spielraum


def wuenscht(benutzer) -> bool:
    """Eule und Push zu Terminen: an, solange die Person es nicht abgeschaltet hat."""
    wunsch = KalenderWunsch.objects.filter(benutzer=benutzer).first()
    return wunsch is None or wunsch.erinnern


def wunsch_setzen(benutzer, an: bool) -> None:
    KalenderWunsch.objects.update_or_create(benutzer=benutzer, defaults={"erinnern": an})


def empfaenger(kalender) -> list:
    """Wer an Termine dieses Kalenders erinnert wird: wer ihn über eine Freigabe sieht – nicht
    jeder, der Kalender einrichtet."""
    if kalender.besitzer_id:
        b = kalender.besitzer
        return [b] if b.is_active and termine.hat_kalender(b) else []
    konten = get_user_model().objects.filter(is_active=True).prefetch_related("groups")
    return [b for b in konten if termine.freigegeben(b, kalender)]


def faellige(jetzt: dt.datetime) -> list[tuple[Termin, dt.datetime]]:
    """(Termin, Beginn des Vorkommens) aller Erinnerungen, die jetzt fällig sind: der Vorlauf hat
    begonnen, der Termin noch nicht."""
    kandidaten = Termin.objects.filter(erinnern__isnull=False, kalender__zeigen=True).filter(
        Q(wiederholung="", beginn__gt=jetzt, beginn__lte=jetzt + WEITESTE)
        | (~Q(wiederholung="") & Q(beginn__lte=jetzt + WEITESTE))
    ).select_related("kalender", "kalender__besitzer")  # fmt: skip
    ersetzt: dict = {}
    for t in Termin.objects.filter(abweichung_von__isnull=False,
                                   kalender__in={k.kalender_id for k in kandidaten}):  # fmt: skip
        ersetzt.setdefault((t.kalender_id, t.uid), set()).add(ortszeit(t.abweichung_von))
    ergebnis = []
    for t in kandidaten:
        vorlauf = dt.timedelta(minutes=t.erinnern)
        frei = ersetzt.get((t.kalender_id, t.uid), set()) if not t.abweichung_von else set()
        for beginn in termine._vorkommen(t, jetzt, jetzt + vorlauf, frei):
            if beginn - vorlauf <= jetzt < beginn:
                ergebnis.append((t, beginn))
    return ergebnis


def wann(beginn: dt.datetime, ganztags: bool, jetzt: dt.datetime) -> str:
    """„heute 18:00“, „morgen“, „Di 12.12. 18:00“."""
    tag = timezone.localtime(beginn).date()
    heute = timezone.localtime(jetzt).date()
    if tag == heute:
        text = "heute"
    elif tag == heute + dt.timedelta(days=1):
        text = "morgen"
    else:
        text = f"{TAGE[tag.weekday()]} {tag:%d.%m.}"
    return text if ganztags else f"{text} {timezone.localtime(beginn):%H:%M}"


def senden(jetzt=None) -> int:
    """Fällige Erinnerungen anlegen, als Push und – wo am Kalender gewählt – als Mail schicken.
    Ergebnis: Zahl der neuen Erinnerungen."""
    from apps.core import benachrichtigung, push

    jetzt = jetzt or timezone.now()
    neu = 0
    for t, beginn in faellige(jetzt):
        k = t.kalender
        konten = empfaenger(k)
        if not konten:
            continue
        text = f"{wann(beginn, t.ganztags, jetzt)}: {t.titel}" + (f" ({t.ort})" if t.ort else "")
        link = reverse("kalender:termin", args=[t.pk])
        for b in konten:
            _, angelegt = Erinnerung.objects.get_or_create(benutzer=b, termin=t, beginn=beginn)
            if not angelegt:
                continue
            neu += 1
            if wuenscht(b):
                push.an_benutzer(b, "Termin", text, link,
                                 kennung=f"kalender-{t.pk}-{beginn:%Y%m%d%H%M}")  # fmt: skip
            if k.mail_erinnern and not k.besitzer_id and b.email:
                benachrichtigung.melden(
                    ART, [b.email], f"Erinnerung: {t.titel}",
                    f"{text}\n\nKalender „{k.name}“"
                    + (f"\n\n{t.beschreibung}" if t.beschreibung else ""),
                    schluessel=f"{t.pk}-{beginn:%Y%m%d%H%M}",
                )  # fmt: skip
    Erinnerung.objects.filter(beginn__lt=jetzt - AUFBEWAHREN).delete()
    return neu


def offene(benutzer, jetzt=None) -> list[Erinnerung]:
    """Erinnerungen für die Eule: noch nicht gelesen, Termin nicht lange vorbei."""
    if not wuenscht(benutzer):
        return []
    jetzt = jetzt or timezone.now()
    return list(Erinnerung.objects.filter(benutzer=benutzer, gelesen=False,
                                          beginn__gte=jetzt - EULE_NACH_BEGINN)
                .select_related("termin", "termin__kalender"))  # fmt: skip


def gelesen(benutzer, pks) -> None:
    Erinnerung.objects.filter(benutzer=benutzer, pk__in=[p for p in pks if str(p).isdigit()]
                              ).update(gelesen=True)  # fmt: skip
