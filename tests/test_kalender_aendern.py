"""Termine ändern, in einen anderen Kalender verschieben und einzeln löschen – auch Serien und
einzeln geänderte Termine einer Serie (gegen den nachgebauten CalDAV-Server aus
``test_kalender``). Alle Daten erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.kalender import abgleich, termine
from apps.kalender.models import Kalender, Termin
from tests import test_kalender as tk

KAL, _caldav_kalender, _ics = tk.KAL, tk._caldav_kalender, tk._ics
server, modul_an = tk.server, tk.modul_an  # Fixtures

pytestmark = pytest.mark.django_db


def _um(tag, stunde, monat=12):
    return timezone.make_aware(dt.datetime(2026, monat, tag, stunde))


def _formular(t, **aenderungen):
    beginn, ende = timezone.localtime(t.beginn), timezone.localtime(t.ende)
    daten = {"kalender": t.kalender_id, "titel": t.titel, "tag": f"{beginn:%Y-%m-%d}",
             "von": f"{beginn:%H:%M}", "bis": f"{ende:%H:%M}", "ort": t.ort,
             "wiederholen": ""}  # fmt: skip
    daten.update(aenderungen)
    return daten


SERIE = _ics(
    "s@test", "20261201T090000Z", "20261201T100000Z", "Frühstück",
    extra="RRULE:FREQ=WEEKLY;COUNT=4\r\nEXDATE:20261208T090000Z\r\n",
).replace(
    "END:VCALENDAR",
    "BEGIN:VEVENT\r\nUID:s@test\r\nDTSTAMP:20260101T000000Z\r\n"
    "RECURRENCE-ID:20261215T090000Z\r\nDTSTART:20261215T110000Z\r\n"
    "DTEND:20261215T120000Z\r\nSUMMARY:Frühstück später\r\nEND:VEVENT\r\nEND:VCALENDAR",
)  # fmt: skip


def _titel(admin, monat=12):
    eintraege = termine.eintraege(admin, dt.date(2026, monat, 1), dt.date(2027, 1, 1))
    return [(e.titel, f"{timezone.localtime(e.beginn):%d.%m.}") for e in eintraege
            if e.titel.startswith("Frühstück") or e.titel.startswith("Brunch")]  # fmt: skip


def test_server_ohne_stand_nach_dem_speichern(server, admin):
    """Nennt der Server (wie GMX) nach dem Speichern keinen Stand, scheiterte bisher jedes weitere
    Speichern („anderswo geändert“)."""
    echt = server.__call__

    def ohne_etag(methode, *a, **k):
        antwort = echt(methode, *a, **k)
        if methode == "PUT":
            antwort.kopf.pop("etag", None)
        return antwort

    server.__class__ = type("OhneEtag", (server.__class__,), {"__call__": staticmethod(ohne_etag)})
    k = _caldav_kalender()
    t = Termin(kalender=k, titel="Sitzung", beginn=_um(9, 15), ende=_um(9, 16))
    abgleich.speichern(t)
    assert t.etag == ""
    for titel in ("Sitzung 2", "Sitzung 3"):
        t.titel = titel
        abgleich.speichern(t)
        assert f"SUMMARY:{titel}" in server.eintraege[t.href][0]
    abgleich.loeschen_vom_server(t)
    assert not server.eintraege


def test_in_anderen_kalender_verschieben(admin_client, modul_an, server):
    lokal = Kalender.objects.create(name="Allgemein")
    k = _caldav_kalender()
    t = Termin(kalender=lokal, titel="Sitzung", ort="Saal", beginn=_um(9, 15), ende=_um(9, 16))
    abgleich.speichern(t)
    seite = admin_client.get(reverse("kalender:termin", args=[t.pk])).content.decode()
    assert f'<option value="{k.pk}"' in seite  # der Kalender ist wählbar
    # lokal → CalDAV: steht danach auf dem Server
    antwort = admin_client.post(
        reverse("kalender:termin", args=[t.pk]), _formular(t, kalender=k.pk)
    )
    assert antwort.status_code == 302
    t.refresh_from_db()
    assert t.kalender == k and t.href.startswith(KAL)
    assert "SUMMARY:Sitzung" in server.eintraege[t.href][0]
    # CalDAV → lokal: auf dem Server gelöscht
    admin_client.post(reverse("kalender:termin", args=[t.pk]), _formular(t, kalender=lokal.pk))
    t.refresh_from_db()
    assert t.kalender == lokal and not t.href and not server.eintraege


def test_serie_mit_ausnahmen_aendern_behaelt_sie(admin_client, modul_an, server, admin):
    server.anlegen("s.ics", SERIE)
    k = _caldav_kalender()
    abgleich.abrufen(k)
    serie = k.termine.get(abweichung_von__isnull=True)
    seite = admin_client.get(reverse("kalender:termin", args=[serie.pk])).content.decode()
    assert 'name="titel"' in seite  # änderbar, obwohl ausgelassene und geänderte Termine
    antwort = admin_client.post(reverse("kalender:termin", args=[serie.pk]),
                                _formular(serie, titel="Brunch", wiederholen="WEEKLY"))  # fmt: skip
    assert antwort.status_code == 302
    daten = server.eintraege[f"{KAL}s.ics"][0]
    assert "SUMMARY:Brunch" in daten and "EXDATE" in daten and "Frühstück später" in daten
    assert _titel(admin) == [("Brunch", "01.12."), ("Frühstück später", "15.12."),
                             ("Brunch", "22.12."), ("Brunch", "29.12.")]  # fmt: skip


def test_einzeln_geaenderten_termin_aendern(admin_client, modul_an, server, admin):
    server.anlegen("s.ics", SERIE)
    k = _caldav_kalender()
    abgleich.abrufen(k)
    einzeln = k.termine.get(abweichung_von__isnull=False)
    seite = admin_client.get(reverse("kalender:termin", args=[einzeln.pk])).content.decode()
    assert 'name="wiederholen"' not in seite and "einzeln geändert" in seite
    neu = _formular(einzeln, titel="Frühstück viel später", von="13:00", bis="14:00")
    admin_client.post(reverse("kalender:termin", args=[einzeln.pk]), neu)
    daten = server.eintraege[f"{KAL}s.ics"][0]
    assert "Frühstück viel später" in daten and "SUMMARY:Frühstück\r\n" in daten  # Serie bleibt
    abgleich.abrufen(k)
    assert ("Frühstück viel später", "15.12.") in _titel(admin)


def test_besondere_regel_bleibt(admin_client, modul_an, server):
    server.anlegen("m.ics", _ics("m@test", "20261208T170000Z", "20261208T180000Z", "Brunch",
                                 extra="RRULE:FREQ=MONTHLY;BYDAY=2TU\r\n"))  # fmt: skip
    k = _caldav_kalender()
    abgleich.abrufen(k)
    t = k.termine.get()
    seite = admin_client.get(reverse("kalender:termin", args=[t.pk])).content.decode()
    assert "wie bisher" in seite
    admin_client.post(reverse("kalender:termin", args=[t.pk]),
                      _formular(t, titel="Brunch neu", wiederholen="behalten"))  # fmt: skip
    t.refresh_from_db()
    assert t.titel == "Brunch neu" and t.wiederholung == "FREQ=MONTHLY;BYDAY=2TU"


def test_nur_einen_termin_der_serie_loeschen(admin_client, modul_an, server, admin):
    server.anlegen("s.ics", SERIE)
    k = _caldav_kalender()
    abgleich.abrufen(k)
    serie = k.termine.get(abweichung_von__isnull=True)
    # der Link im Kalender nennt den Tag
    links = {e.link for e in termine.eintraege(admin, dt.date(2026, 12, 1), dt.date(2027, 1, 1))}
    am = abgleich.ortszeit(_um(22, 10))  # 09:00 UTC
    assert f"{reverse('kalender:termin', args=[serie.pk])}?am={am}" in links
    seite = admin_client.get(reverse("kalender:termin", args=[serie.pk]), {"am": am})
    assert "Nur diesen Termin am 22.12.2026 löschen" in seite.content.decode()
    admin_client.post(reverse("kalender:termin_loeschen", args=[serie.pk]),
                      {"nur": "einen", "am": am})  # fmt: skip
    # und der einzeln geänderte am 15.12.
    einzeln = k.termine.get(abweichung_von__isnull=False)
    admin_client.post(reverse("kalender:termin_loeschen", args=[einzeln.pk]),
                      {"nur": "einen", "am": ""})  # fmt: skip
    daten = server.eintraege[f"{KAL}s.ics"][0]
    assert "Frühstück später" not in daten and "RECURRENCE-ID" not in daten
    assert _titel(admin) == [("Frühstück", "01.12.")]  # die Serie hat vier Termine
    abgleich.abrufen(k)  # der Server sieht es genauso
    assert _titel(admin) == [("Frühstück", "01.12.")]  # die Serie hat vier Termine


def test_einen_termin_einer_lokalen_serie_loeschen(admin_client, modul_an, admin):
    k = Kalender.objects.create(name="Allgemein")
    t = Termin.objects.create(kalender=k, uid="l@test", titel="Frühstück", beginn=_um(1, 9),
                              ende=_um(1, 10), wiederholung="FREQ=WEEKLY;COUNT=3")  # fmt: skip
    admin_client.post(reverse("kalender:termin_loeschen", args=[t.pk]),
                      {"nur": "einen", "am": abgleich.ortszeit(_um(8, 9))})  # fmt: skip
    assert _titel(admin) == [("Frühstück", "01.12."), ("Frühstück", "15.12.")]
    # ohne „nur einen“ geht die ganze Serie
    admin_client.post(reverse("kalender:termin_loeschen", args=[t.pk]))
    assert not Termin.objects.exists()


def test_nur_lesen_erklaert_warum(admin_client, modul_an, server):
    server.anlegen("a.ics", _ics("a@test", "20261207T170000Z", "20261207T180000Z"))
    k = _caldav_kalender(schreiben=False)
    abgleich.abrufen(k)
    seite = admin_client.get(reverse("kalender:termin", args=[k.termine.get().pk]))
    assert "Änderungen an den Server schicken" in seite.content.decode()
