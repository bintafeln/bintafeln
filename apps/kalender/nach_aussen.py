"""Termine aus Modulen auch im Kalender beim Anbieter (ADR 0291).

Legt die Tafel die Termine eines Moduls in einen gemeinsamen Kalender (``Kalender.mit_quellen``)
und liegt der bei einem Anbieter, schreibt bintafeln sie dorthin – als Abbild: ``Termin`` mit
``quelle``. Führend bleibt das Modul: Was anderswo an einem solchen Termin geändert oder gelöscht
wird, stellt der nächste Lauf wieder her. In bintafeln selbst zeigt die Termine weiter das Modul
(mit seinen Rechten), die Abbilder bleiben dort unsichtbar. Vergangene Termine bleiben stehen.
"""

import datetime as dt

from django.db.models import Q
from django.utils import timezone

from apps.core import module, spiegel
from apps.kalender import abgleich, termine
from apps.kalender.caldav import CalDavFehler
from apps.kalender.models import Kalender, Termin

FELDER = ("titel", "beginn", "ende", "ganztags", "ort", "beschreibung")


def _zeile(text: str) -> str:
    """Eine Zeile, wie sie vom Server auch zurückkommt – sonst schriebe jeder Lauf neu."""
    return ", ".join(teil for teil in (" ".join(z.split()) for z in (text or "").splitlines())
                     if teil)[:255]  # fmt: skip


def _felder(eintrag: dict, titel: str) -> dict:
    return {
        "titel": _zeile(eintrag["titel"]) or "(ohne Titel)",
        "beginn": eintrag["beginn"], "ende": max(eintrag["ende"], eintrag["beginn"]),
        "ganztags": bool(eintrag.get("ganztags")), "ort": _zeile(eintrag.get("ort", "")),
        "beschreibung": f"Termin aus bintafeln ({titel}). Änderungen bitte in bintafeln.",
    }  # fmt: skip


def _schreibbar(kalender: Kalender) -> bool:
    return bool(kalender.ist_caldav and kalender.schreiben and kalender.zeigen)


def _entfernen(termin: Termin) -> None:
    """Nimmt ein Abbild wieder weg – beim Anbieter und hier. Geht es dort gerade nicht, bleibt es
    für den nächsten Lauf stehen."""
    if termin.kalender.ist_caldav and termin.href:
        try:
            abgleich.loeschen_vom_server(termin)
        except CalDavFehler:
            return
    else:
        termin.delete()


def _einer(kennung: str, kalender: Kalender, modul, heute: dt.datetime, bis: dt.datetime) -> int:
    soll = {e["uid"]: e for e in modul.kalender_alle(heute.date(), bis.date()) or []
            if e.get("uid")}  # fmt: skip
    vorhanden = {t.uid: t for t in kalender.termine.filter(
        Q(quelle=kennung) | Q(uid__in=list(soll)), abweichung_von__isnull=True)}  # fmt: skip
    geschrieben = 0
    for uid, eintrag in soll.items():
        felder = _felder(eintrag, modul.titel)
        termin = vorhanden.get(uid)
        if termin is None:
            termin = Termin(kalender=kalender, uid=uid, quelle=kennung, **felder)
        elif (termin.quelle == kennung and not termin.wiederholung
              and all(getattr(termin, f) == wert for f, wert in felder.items())):  # fmt: skip
            continue
        else:  # anderswo geändert, im Modul geändert oder ohne Kennzeichen wieder abgerufen
            for feld, wert in felder.items():
                setattr(termin, feld, wert)
            termin.quelle, termin.wiederholung = kennung, ""
        try:
            abgleich.speichern(termin)
            geschrieben += 1
        except CalDavFehler:
            continue  # der nächste Lauf versucht es wieder
    for uid, termin in vorhanden.items():
        if termin.quelle == kennung and uid not in soll and termin.beginn >= heute:
            _entfernen(termin)  # im Modul gelöscht
    return geschrieben


def abgleichen() -> int:
    """Alle fünf Minuten (``Modul.regelmaessig``): bringt die Abbilder beim Anbieter auf den Stand
    der Module. Liefert, wie viele Termine geschrieben wurden. Eine Notfall-Kopie schreibt nie."""
    if spiegel.aktiv():
        return 0
    heute = timezone.make_aware(dt.datetime.combine(timezone.localdate(), dt.time()))
    bis = heute + abgleich.NACHHER
    nach_kennung = {f"m:{m.kennung}": m for m in module.alle()}
    aktiv, geschrieben = {}, 0
    for kennung, kalender in termine.modul_ziele().items():
        modul = nach_kennung.get(kennung)
        if (modul is None or not modul.kalender_alle or not module.aktiv(modul.kennung)
                or not _schreibbar(kalender)):  # fmt: skip
            continue
        aktiv[kennung] = kalender.pk
        geschrieben += _einer(kennung, kalender, modul, heute, bis)
    # Liegt die Quelle nicht mehr in diesem Kalender, gehen die kommenden Abbilder wieder weg
    for termin in (Termin.objects.exclude(quelle="").filter(beginn__gte=heute)
                   .select_related("kalender", "kalender__zugang")):  # fmt: skip
        if aktiv.get(termin.quelle) != termin.kalender_id:
            _entfernen(termin)
    return geschrieben
