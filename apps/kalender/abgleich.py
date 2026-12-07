"""Abgleich mit dem CalDAV-Server (ADR 0250): abrufen, speichern, löschen.

Termine eines CalDAV-Kalenders sind ein Abbild des Servers. Was in bintafeln eingetragen wird,
geht zuerst an den Server; erst wenn der es angenommen hat, steht es hier. So gibt es nie zwei
verschiedene Stände.
"""

import contextlib
import datetime as dt
import uuid
from urllib.parse import urljoin

from django.db import transaction
from django.utils import timezone
from icalendar import Calendar, Event, vRecur

from apps.core import geheimnis
from apps.kalender import caldav
from apps.kalender.caldav import CalDavFehler
from apps.kalender.models import NICHT_GEFUNDEN, Kalender, Termin, Zugang

VORHER = dt.timedelta(days=365)  # so weit zurück und voraus hält bintafeln die Termine
NACHHER = dt.timedelta(days=730)
ABSTAND = dt.timedelta(minutes=15)  # so oft holt der regelmäßige Abruf neu
FELDER = ("titel", "beginn", "ende", "ganztags", "ort", "beschreibung", "wiederholung",
          "ausnahmen", "href", "etag", "roh")  # fmt: skip


def _anmeldung(zugang: Zugang) -> tuple[str, str]:
    return zugang.benutzer, geheimnis.entschluesseln(zugang.passwort) or ""


def _zugang(kalender: Kalender):
    return _anmeldung(kalender.zugang)


def kalender_finden(zugang: Zugang, passwort: str | None = None) -> list[Kalender]:
    """Fragt den Server nach allen Kalendern des Zugangs. Neue kommen dazu und werden gleich
    gezeigt (Farbe: die nächste freie); bekannte behalten Name, Farbe und Rollen. Liefert die
    neuen. Kalender, die es auf dem Server nicht (mehr) gibt – auch einer aus der ersten
    Einrichtung mit der Adresse des Kontos statt eines Kalenders –, werden abgeschaltet und lassen
    sich entfernen (``Kalender.verschwunden``)."""
    from apps.kalender.models import FARBEN

    benutzer, gespeichert = _anmeldung(zugang)
    jetzt = timezone.now()
    try:
        gefunden = caldav.kalender_suchen(zugang.server, benutzer, passwort or gespeichert)
    except CalDavFehler as fehler:
        Zugang.objects.filter(pk=zugang.pk).update(gesucht_am=jetzt, fehler=str(fehler))
        zugang.gesucht_am, zugang.fehler = jetzt, str(fehler)
        raise
    vorhanden = {k.caldav_adresse: k for k in zugang.kalender.all()}
    benutzt = [k.farbe for k in Kalender.objects.all()]
    neu = []
    for g in gefunden:
        if g.adresse in vorhanden:
            k = vorhanden.pop(g.adresse)
            if k.abruf_fehler == NICHT_GEFUNDEN:
                Kalender.objects.filter(pk=k.pk).update(abruf_fehler="")
            continue
        farbe = min((f for f, _ in FARBEN), key=lambda f: (benutzt.count(f), f))
        benutzt.append(farbe)
        neu.append(Kalender.objects.create(zugang=zugang, caldav_adresse=g.adresse,
                                           name=g.name[:100], farbe=farbe))  # fmt: skip
    for k in vorhanden.values():
        k.termine.all().delete()  # Abbild eines Kalenders, den es dort nicht gibt
        Kalender.objects.filter(pk=k.pk).update(abruf_fehler=NICHT_GEFUNDEN, zeigen=False,
                                                abgerufen_am=None)  # fmt: skip
    Zugang.objects.filter(pk=zugang.pk).update(gesucht_am=jetzt, fehler="")
    zugang.gesucht_am, zugang.fehler = jetzt, ""
    return neu


def zeit(wert) -> tuple[dt.datetime, bool]:
    """Zeitpunkt aus dem Kalenderformat: (Zeit mit Zeitzone, ganztägig?). Ein Tag ohne Uhrzeit
    beginnt um Mitternacht, eine Uhrzeit ohne Zeitzone gilt als örtliche Zeit."""
    if isinstance(wert, dt.datetime):
        if timezone.is_naive(wert):
            wert = timezone.make_aware(wert)
        return wert, False
    return timezone.make_aware(dt.datetime.combine(wert, dt.time())), True


def ortszeit(wert: dt.datetime) -> str:
    """Schlüssel für Ausnahmen und Abweichungen: örtliche Zeit auf die Minute."""
    return timezone.localtime(wert).strftime("%Y-%m-%dT%H:%M")


def lesen(daten: str) -> list[dict]:
    """Alle Termine (VEVENT) eines Eintrags als Felder für ``Termin``."""
    try:
        kalender = Calendar.from_ical(daten)
    except ValueError as fehler:
        raise CalDavFehler("Ein Termin auf dem Server ist nicht lesbar.") from fehler
    ergebnis = []
    for ereignis in kalender.walk("VEVENT"):
        if not ereignis.get("DTSTART"):
            continue
        beginn, ganztags = zeit(ereignis.decoded("DTSTART"))
        if ereignis.get("DTEND"):
            ende, _ = zeit(ereignis.decoded("DTEND"))
        elif ereignis.get("DURATION"):
            ende = beginn + ereignis.decoded("DURATION")
        else:
            ende = beginn + (dt.timedelta(days=1) if ganztags else dt.timedelta())
        regel = ereignis.get("RRULE")
        ausnahmen, ex = [], ereignis.get("EXDATE")
        for teil in ex if isinstance(ex, list) else ([ex] if ex else []):
            ausnahmen += [ortszeit(zeit(d.dt)[0]) for d in teil.dts]
        abweichung = ereignis.get("RECURRENCE-ID")
        ergebnis.append({
            "uid": str(ereignis.get("UID", "")) or uuid.uuid4().hex,
            "titel": str(ereignis.get("SUMMARY", "")).strip()[:255] or "(ohne Titel)",
            "beginn": beginn, "ende": max(ende, beginn), "ganztags": ganztags,
            "ort": str(ereignis.get("LOCATION", "")).strip()[:255],
            "beschreibung": str(ereignis.get("DESCRIPTION", "")).strip(),
            "wiederholung": regel.to_ical().decode()[:500] if regel else "",
            "ausnahmen": ausnahmen,
            "abweichung_von": zeit(abweichung.dt)[0] if abweichung else None,
        })  # fmt: skip
    return ergebnis


def faellig() -> list[Kalender]:
    grenze = timezone.now() - ABSTAND
    return [k for k in Kalender.objects.filter(zeigen=True, zugang__isnull=False)
            .exclude(caldav_adresse="").select_related("zugang")
            if not k.abgerufen_am or k.abgerufen_am < grenze]  # fmt: skip


def abrufen(kalender: Kalender) -> int:
    """Holt die Termine vom Server und gleicht ab. Liefert die Zahl der Termine; Fehler stehen
    danach am Kalender (``abruf_fehler``) und werden auch geworfen."""
    jetzt = timezone.now()
    von, bis = jetzt - VORHER, jetzt + NACHHER
    try:
        eintraege = caldav.termine_holen(kalender.caldav_adresse, *_zugang(kalender), von, bis)
        neu = {}
        for e in eintraege:
            for felder in lesen(e.daten):
                if (
                    not felder["wiederholung"]
                    and not felder["abweichung_von"]
                    and (felder["ende"] < von or felder["beginn"] > bis)
                ):
                    continue  # außerhalb des Zeitraums (holt der Ausweg alle Einträge)
                felder.update(href=e.href, etag=e.etag, roh=e.daten)
                neu[(felder["uid"], felder["abweichung_von"])] = felder
    except CalDavFehler as fehler:
        Kalender.objects.filter(pk=kalender.pk).update(abgerufen_am=jetzt,
                                                       abruf_fehler=str(fehler))  # fmt: skip
        kalender.abgerufen_am, kalender.abruf_fehler = jetzt, str(fehler)
        raise
    with transaction.atomic():
        vorhanden = {(t.uid, t.abweichung_von): t for t in kalender.termine.all()}
        for schluessel, felder in neu.items():
            termin = vorhanden.pop(schluessel, None)
            if termin is None:
                Termin.objects.create(kalender=kalender, **felder)
            elif any(getattr(termin, f) != felder[f] for f in FELDER):
                for f in FELDER:
                    setattr(termin, f, felder[f])
                termin.save()
        Termin.objects.filter(pk__in=[t.pk for t in vorhanden.values()]).delete()  # Abbild
        Kalender.objects.filter(pk=kalender.pk).update(abgerufen_am=jetzt, abruf_fehler="")
    kalender.abgerufen_am, kalender.abruf_fehler = jetzt, ""
    return len(neu)


def regelmaessig() -> None:
    """Alle fünf Minuten (``Modul.regelmaessig``): fällige Kalender neu holen."""
    for kalender in faellig():
        with contextlib.suppress(CalDavFehler):  # steht am Kalender und auf der Seite
            abrufen(kalender)


def _wert(termin: Termin, feld: str):
    """Beginn/Ende fürs Kalenderformat: ganztägig als Tag, sonst in UTC."""
    zeitpunkt = getattr(termin, feld)
    if termin.ganztags:
        return timezone.localtime(zeitpunkt).date()
    return zeitpunkt.astimezone(dt.UTC)


def _ereignis_setzen(ereignis, termin: Termin) -> None:
    for name in (
        "SUMMARY",
        "DTSTART",
        "DTEND",
        "DURATION",
        "LOCATION",
        "DESCRIPTION",
        "RRULE",
        "DTSTAMP",
        "LAST-MODIFIED",
    ):
        ereignis.pop(name, None)
    ereignis.add("SUMMARY", termin.titel)
    ereignis.add("DTSTART", _wert(termin, "beginn"))
    ereignis.add("DTEND", _wert(termin, "ende"))
    if termin.ort:
        ereignis.add("LOCATION", termin.ort)
    if termin.beschreibung:
        ereignis.add("DESCRIPTION", termin.beschreibung)
    if termin.wiederholung:
        ereignis.add("RRULE", vRecur.from_ical(termin.wiederholung))
    jetzt = timezone.now().astimezone(dt.UTC)
    ereignis.add("DTSTAMP", jetzt)
    ereignis.add("LAST-MODIFIED", jetzt)
    ereignis["SEQUENCE"] = int(ereignis.get("SEQUENCE", 0)) + 1


def ics(termin: Termin) -> str:
    """Der Eintrag für den Server. Ein schon vorhandener wird nur in den Feldern geändert, die
    bintafeln kennt – Erinnerungen, Teilnehmer usw. bleiben."""
    if termin.roh:
        kalender = Calendar.from_ical(termin.roh)
        for ereignis in kalender.walk("VEVENT"):
            if str(ereignis.get("UID")) == termin.uid and not ereignis.get("RECURRENCE-ID"):
                _ereignis_setzen(ereignis, termin)
                return kalender.to_ical().decode()
    kalender = Calendar()
    kalender.add("PRODID", "-//bintafeln//Kalender//DE")
    kalender.add("VERSION", "2.0")
    ereignis = Event()
    ereignis.add("UID", termin.uid)
    _ereignis_setzen(ereignis, termin)
    kalender.add_component(ereignis)
    return kalender.to_ical().decode()


def speichern(termin: Termin) -> None:
    """Speichert einen Termin; bei einem CalDAV-Kalender zuerst auf dem Server."""
    kalender = termin.kalender
    if not termin.uid:
        termin.uid = f"{uuid.uuid4()}@bintafeln"
    if not kalender.ist_caldav:
        termin.save()
        return
    if not kalender.schreiben:
        raise CalDavFehler("In diesen Kalender darf bintafeln nichts schreiben.")
    daten = ics(termin)
    href = termin.href or urljoin(kalender.caldav_adresse.rstrip("/") + "/",
                                  f"{uuid.uuid4().hex}.ics")  # fmt: skip
    etag = caldav.speichern(href, *_zugang(kalender), daten, termin.etag if termin.href else "")
    termin.href, termin.etag, termin.roh = href, etag, daten
    termin.save()


def loeschen_vom_server(termin: Termin) -> None:
    """Löscht den Eintrag auf dem Server und hier (samt einzeln geänderter Termine der Serie,
    sie stehen im selben Eintrag)."""
    kalender = termin.kalender
    if not kalender.schreiben:
        raise CalDavFehler("In diesen Kalender darf bintafeln nichts schreiben.")
    caldav.loeschen(termin.href, *_zugang(kalender), termin.etag)
    kalender.termine.filter(href=termin.href).delete()  # Abbild des Servers, kein Papierkorb
