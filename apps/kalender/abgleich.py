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


def _ereignis(kalender, termin: Termin):
    """Der VEVENT dieses Termins im Eintrag: bei einem einzeln geänderten Termin einer Serie der mit
    passender RECURRENCE-ID, sonst der Haupttermin."""
    for ereignis in kalender.walk("VEVENT"):
        if str(ereignis.get("UID")) != termin.uid:
            continue
        rid = ereignis.get("RECURRENCE-ID")
        if termin.abweichung_von:
            if rid and zeit(rid.dt)[0] == termin.abweichung_von:
                return ereignis
        elif not rid:
            return ereignis
    return None


def ics(termin: Termin, roh: str | None = None) -> str:
    """Der Eintrag für den Server. Ein schon vorhandener wird nur in den Feldern geändert, die
    bintafeln kennt – Erinnerungen, Teilnehmer, ausgelassene und einzeln geänderte Termine einer
    Serie bleiben."""
    roh = termin.roh if roh is None else roh
    if roh:
        kalender = Calendar.from_ical(roh)
        ereignis = _ereignis(kalender, termin)
        if ereignis is not None:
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


def _schreiben(kalender: Kalender, href: str, roh: str, etag: str, bauen, neu=False,
               unveraendert=None):  # fmt: skip
    """Schreibt einen Eintrag (``bauen(roh)`` liefert den neuen Inhalt). Sieht er auf dem Server
    anders aus als zuletzt gesehen, wird der aktuelle Stand geholt und die Änderung darauf gesetzt
    – aber nur, wenn ``unveraendert(frischer_inhalt)`` bestätigt, dass dort nichts von dem geändert
    wurde, was bintafeln gerade ändert. Liefert (Inhalt, Stand)."""
    if kalender.ist_caldav and not kalender.schreiben:
        raise CalDavFehler(f"In den Kalender „{kalender.name}“ darf bintafeln nichts schreiben.")
    zugang = _zugang(kalender)
    daten = bauen(roh)
    try:
        return daten, caldav.speichern(href, *zugang, daten, etag, neu=neu)
    except caldav.Konflikt:
        if neu:
            raise
    frisch = caldav.holen(href, *zugang)
    if unveraendert and not unveraendert(frisch.daten):
        raise caldav.Konflikt("Der Termin wurde inzwischen anderswo geändert. Bitte die Seite neu "
                              "laden und noch einmal versuchen.")  # fmt: skip
    daten = bauen(frisch.daten)
    return daten, caldav.speichern(href, *zugang, daten, frisch.etag)


def _gleicher_eintrag(termin: Termin, daten: str, etag: str) -> None:
    """Alle Termine desselben Eintrags (Serie und einzeln geänderte) kennen den neuen Stand."""
    if termin.href:
        Termin.objects.filter(kalender=termin.kalender, href=termin.href).exclude(
            pk=termin.pk
        ).update(roh=daten, etag=etag)


GESEHEN = ("titel", "beginn", "ende", "ganztags", "ort", "beschreibung", "wiederholung")


def _wie_zuletzt(termin: Termin, roh: str) -> bool:
    """Steht der Termin auf dem Server noch so da, wie bintafeln ihn zuletzt gesehen hat? (Nur die
    Felder, die bintafeln kennt – eine neue Erinnerung oder ein neuer Stand allein stört nicht.)"""
    alt = Termin.objects.filter(pk=termin.pk).first() if termin.pk else None
    if alt is None:
        return False
    for felder in lesen(roh):
        if felder["uid"] == termin.uid and felder["abweichung_von"] == termin.abweichung_von:
            return all(felder[f] == getattr(alt, f) for f in GESEHEN)
    return False


def speichern(termin: Termin) -> None:
    """Speichert einen Termin; bei einem CalDAV-Kalender zuerst auf dem Server."""
    kalender = termin.kalender
    if not termin.uid:
        termin.uid = f"{uuid.uuid4()}@bintafeln"
    if not kalender.ist_caldav:
        termin.save()
        return
    neu = not termin.href
    href = termin.href or urljoin(kalender.caldav_adresse.rstrip("/") + "/",
                                  f"{uuid.uuid4().hex}.ics")  # fmt: skip
    daten, etag = _schreiben(kalender, href, termin.roh, termin.etag,
                             lambda roh: ics(termin, roh), neu=neu,
                             unveraendert=lambda roh: _wie_zuletzt(termin, roh))  # fmt: skip
    termin.href, termin.etag, termin.roh = href, etag, daten
    termin.save()
    _gleicher_eintrag(termin, daten, etag)


def loeschen_vom_server(termin: Termin) -> None:
    """Löscht den Eintrag auf dem Server und hier (samt einzeln geänderter Termine der Serie,
    sie stehen im selben Eintrag)."""
    kalender = termin.kalender
    if not kalender.schreiben:
        raise CalDavFehler("In diesen Kalender darf bintafeln nichts schreiben.")
    zugang = _zugang(kalender)
    try:
        caldav.loeschen(termin.href, *zugang, termin.etag)
    except caldav.Konflikt:
        caldav.loeschen(termin.href, *zugang)  # anderswo geändert – gelöscht wird trotzdem
    kalender.termine.filter(href=termin.href).delete()  # Abbild des Servers, kein Papierkorb


def _exdate(master, am: dt.datetime):
    """Ausnahme im selben Format wie der Beginn der Serie (Tag, Zeitzone oder UTC)."""
    start = master.decoded("DTSTART")
    if not isinstance(start, dt.datetime):
        return timezone.localtime(am).date()
    if start.tzinfo is None:
        return timezone.localtime(am).replace(tzinfo=None)
    return am.astimezone(start.tzinfo)


def einen_loeschen(termin: Termin, am: dt.datetime) -> None:
    """Nur einen Termin einer Serie löschen (``am`` = sein Beginn laut Serie): die Serie bekommt
    eine Ausnahme, ein einzeln geänderter Termin an diesem Tag fällt weg. ``termin`` ist die Serie
    oder der einzeln geänderte Termin."""
    kalender = termin.kalender
    serie = kalender.termine.filter(uid=termin.uid, abweichung_von__isnull=True).first()
    if kalender.ist_caldav:

        def bauen(roh):
            k = Calendar.from_ical(roh)
            for e in list(k.subcomponents):
                rid = e.get("RECURRENCE-ID") if e.name == "VEVENT" else None
                if rid and str(e.get("UID")) == termin.uid and zeit(rid.dt)[0] == am:
                    k.subcomponents.remove(e)
            for e in k.walk("VEVENT"):
                if str(e.get("UID")) == termin.uid and not e.get("RECURRENCE-ID"):
                    e.add("EXDATE", _exdate(e, am))
            return k.to_ical().decode()

        daten, etag = _schreiben(kalender, termin.href, termin.roh, termin.etag, bauen)
        kalender.termine.filter(href=termin.href).update(roh=daten, etag=etag)
    kalender.termine.filter(uid=termin.uid, abweichung_von=am).delete()
    if serie and ortszeit(am) not in serie.ausnahmen:
        serie.ausnahmen = [*serie.ausnahmen, ortszeit(am)]
        serie.save(update_fields=["ausnahmen", "geaendert_am"])


def umziehen(termin: Termin, alt: Kalender) -> str:
    """In einen anderen Kalender verschieben: ``termin.kalender`` ist schon der neue, ``href`` und
    ``etag`` noch die im alten. Erst im neuen anlegen, dann im alten löschen – so geht nichts
    verloren. Einzeln geänderte Termine einer Serie ziehen mit. Liefert eine Warnung, wenn der
    alte Eintrag auf dem Server nicht gelöscht werden konnte."""
    if alt.ist_caldav and not alt.schreiben:
        raise CalDavFehler(f"Aus dem Kalender „{alt.name}“ darf bintafeln nichts löschen.")
    alt_href, alt_etag = termin.href, termin.etag
    mit = list(alt.termine.filter(uid=termin.uid).exclude(pk=termin.pk))
    termin.href = termin.etag = ""
    if not termin.kalender.ist_caldav:
        termin.roh = ""
    speichern(termin)
    for t in mit:
        t.kalender, t.href, t.etag, t.roh = termin.kalender, termin.href, termin.etag, termin.roh
        t.save()
    if alt.ist_caldav and alt_href:
        try:
            try:
                caldav.loeschen(alt_href, *_zugang(alt), alt_etag)
            except caldav.Konflikt:
                caldav.loeschen(alt_href, *_zugang(alt))
        except CalDavFehler as fehler:
            return (f"Im Kalender „{alt.name}“ steht der Termin noch – dort bitte von Hand "
                    f"löschen ({fehler})")  # fmt: skip
    return ""
