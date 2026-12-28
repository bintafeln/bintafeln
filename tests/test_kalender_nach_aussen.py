"""Termine aus Modulen auch im Kalender beim Anbieter (ADR 0291), gegen den nachgebauten Server."""

import datetime as dt

import pytest
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.kalender import abgleich, nach_aussen, termine
from apps.kalender.models import Kalender, Termin
from apps.warteliste.models import Termin as WTermin
from tests.test_kalender import _caldav_kalender, server  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def an(admin):
    t = TafelEinstellungen.laden()
    t.module = ["kalender", "warteliste"]
    t.save()


def _morgen(tage=1):
    return timezone.localdate() + dt.timedelta(days=tage)


def _kalender(**mehr) -> Kalender:
    k = _caldav_kalender(**mehr)
    k.mit_quellen = ["m:warteliste"]
    k.save()
    return k


def test_termine_stehen_beim_anbieter(server, an, admin):  # noqa: F811
    k = _kalender()
    w = WTermin.objects.create(datum=_morgen(), von=dt.time(10), bis=dt.time(11, 30),
                               ort="Saal\nMusterweg 1", anmerkung="Bescheide mitbringen")  # fmt: skip  # noqa: E501
    WTermin.objects.create(datum=_morgen(-3), von=dt.time(10))  # vergangen: bleibt draußen
    assert nach_aussen.abgleichen() == 1
    ((daten, _),) = server.eintraege.values()
    assert "SUMMARY:Neuanmeldung – Bescheide mitbringen" in daten
    assert f"UID:warteliste-{w.pk}@bintafeln" in daten and "Saal" in daten
    abbild = k.termine.get()
    assert abbild.quelle == "m:warteliste" and abbild.href
    # Nichts geändert: der nächste Lauf schreibt nichts, auch nach einem Abruf vom Server
    abgleich.abrufen(k)
    assert k.termine.get().quelle == "m:warteliste"
    davor = len(server.anfragen)
    assert nach_aussen.abgleichen() == 0 and len(server.anfragen) == davor
    # Im Kalender von bintafeln steht der Termin einmal – vom Modul, mit Link zur Warteliste
    zeilen = termine.eintraege(admin, _morgen(), _morgen(2))
    assert [e.titel for e in zeilen] == ["Neuanmeldung – Bescheide mitbringen"]
    assert zeilen[0].link and zeilen[0].kennung == f"k{k.pk}"


def test_die_warteliste_fuehrt(server, an):  # noqa: F811
    k = _kalender()
    w = WTermin.objects.create(datum=_morgen(), von=dt.time(10))
    nach_aussen.abgleichen()
    # in der Warteliste verschoben: der Kalender folgt
    w.von = dt.time(14)
    w.save()
    assert nach_aussen.abgleichen() == 1
    ((daten, _),) = server.eintraege.values()
    assert "T13" in daten or "T12" in daten or "T14" in daten  # 14 Uhr Ortszeit (in UTC)
    assert timezone.localtime(k.termine.get().beginn).hour == 14
    # anderswo geändert: wird wiederhergestellt
    adresse = next(iter(server.eintraege))
    server.eintraege[adresse] = (daten.replace("SUMMARY:Neuanmeldung", "SUMMARY:Anderes"), '"x"')
    abgleich.abrufen(k)
    assert k.termine.get().titel == "Anderes"
    assert nach_aussen.abgleichen() == 1
    assert "SUMMARY:Neuanmeldung" in server.eintraege[adresse][0]
    # anderswo gelöscht: kommt wieder
    server.eintraege.clear()
    abgleich.abrufen(k)
    assert not k.termine.exists()
    assert nach_aussen.abgleichen() == 1 and len(server.eintraege) == 1
    # in der Warteliste gelöscht: geht auch beim Anbieter weg
    w.delete()
    nach_aussen.abgleichen()
    assert not server.eintraege and not k.termine.exists()


def test_ohne_kennzeichen_wieder_erkannt(server, an):  # noqa: F811
    """Wurde der Kalender zwischendurch ausgeblendet, kennt bintafeln das Abbild nur noch an der
    UID – es wird nicht doppelt angelegt."""
    k = _kalender()
    WTermin.objects.create(datum=_morgen(), von=dt.time(10))
    nach_aussen.abgleichen()
    k.termine.all().delete()
    abgleich.abrufen(k)
    assert k.termine.get().quelle == ""
    nach_aussen.abgleichen()
    assert len(server.eintraege) == 1 and k.termine.get().quelle == "m:warteliste"


def test_haekchen_heraus_nimmt_kommende_weg(server, an):  # noqa: F811
    k = _kalender()
    WTermin.objects.create(datum=_morgen(), von=dt.time(10))
    nach_aussen.abgleichen()
    # ein früher geschriebener, inzwischen vergangener Termin bleibt stehen
    Termin.objects.create(kalender=k, quelle="m:warteliste", uid="alt@bintafeln", titel="Alt",
                          beginn=timezone.now() - dt.timedelta(days=5),
                          ende=timezone.now() - dt.timedelta(days=5))  # fmt: skip
    termine.modul_zuordnen(k, [])
    assert nach_aussen.abgleichen() == 0
    assert not server.eintraege
    assert [t.uid for t in k.termine.all()] == ["alt@bintafeln"]


def test_schreibt_nur_wo_es_darf(server, an, monkeypatch):  # noqa: F811
    WTermin.objects.create(datum=_morgen(), von=dt.time(10))
    # Kalender nur in bintafeln: nichts zu schreiben
    eigen = Kalender.objects.create(name="Allgemein", farbe="2", mit_quellen=["m:warteliste"])
    assert nach_aussen.abgleichen() == 0 and not Termin.objects.exists()
    eigen.delete()
    # „Nur lesen“ beim Anbieter: nie schreiben
    k = _kalender(schreiben=False)
    assert nach_aussen.abgleichen() == 0 and not server.anfragen
    # Notfall-Kopie bleibt still
    Kalender.objects.filter(pk=k.pk).update(schreiben=True)
    monkeypatch.setattr("apps.core.spiegel.aktiv", lambda: True)
    assert nach_aussen.abgleichen() == 0 and not server.anfragen
    # Modul ausgeschaltet
    monkeypatch.setattr("apps.core.spiegel.aktiv", lambda: False)
    t = TafelEinstellungen.laden()
    t.module = ["kalender"]
    t.save()
    assert nach_aussen.abgleichen() == 0 and not server.anfragen


def test_fehler_beim_anbieter_haelt_nichts_auf(server, an):  # noqa: F811
    from apps.core import geheimnis

    k = _kalender()
    WTermin.objects.create(datum=_morgen(), von=dt.time(10))
    k.zugang.passwort = geheimnis.verschluesseln("falsch")
    k.zugang.save()
    assert nach_aussen.abgleichen() == 0 and not Termin.objects.exists()
    k.zugang.passwort = geheimnis.verschluesseln("geheim")
    k.zugang.save()
    assert nach_aussen.abgleichen() == 1
