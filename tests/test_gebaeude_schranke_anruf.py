"""Öffnungen der Schranke per Anruf in „Letzte Öffnungen“ (ADR 0257). Alle Namen und Nummern sind
erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import Auftrag, GebaeudeEinstellungen, Geraet

pytestmark = pytest.mark.django_db
TASTE = "button.muster_tor"


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


@pytest.fixture
def schranke():
    zuletzt = (timezone.now() - dt.timedelta(days=1)).isoformat()
    return Geraet.objects.create(kennung=TASTE, name="Hoftor Muster", art=Geraet.Art.TASTE,
                                 anzeigen=True, schaltbar=True, zustand=zuletzt,
                                 schalterseite=Geraet.Schalterseite.SCHRANKE)  # fmt: skip


def _druecken(vor=dt.timedelta(seconds=20), **mehr):
    zeit = timezone.now() - vor
    zeilen = [{"id": TASTE, "zustand": zeit.isoformat()}]
    zeilen += [{"id": k, **v} for k, v in mehr.items()]
    ablauf.melden(zeilen)
    return zeit


def _anrufe():
    return list(Auftrag.objects.filter(anruf=True))


def test_anruf_ohne_sensor(schranke):
    zeit = _druecken()
    (a,) = _anrufe()
    assert a.von == "per Anruf oder in Home Assistant"
    assert a.abgeholt_am == zeit and a.angelegt_am == zeit
    # Nie an Home Assistant zurück, auch beim nächsten Melden nicht doppelt
    assert ablauf.melden([{"id": TASTE, "zustand": zeit.isoformat()}]) == []
    assert len(_anrufe()) == 1
    # Die Seite zeigt die Schranke als geöffnet und die Öffnung in der Liste
    assert [g.schranke for b in ablauf.schranke() for g in b.geraete] == ["offen"]


def test_eigener_auftrag_ist_kein_anruf(schranke):
    ablauf.schalten(schranke, "druecken", "Erika Muster")
    ablauf.melden([])  # holt den Auftrag ab
    _druecken(vor=dt.timedelta(seconds=1))
    assert _anrufe() == []


def test_alte_zeit_und_unerreichbar_zaehlen_nicht(schranke):
    _druecken(vor=dt.timedelta(hours=1))
    assert _anrufe() == []
    ablauf.melden([{"id": TASTE, "zustand": "unavailable"}])
    _druecken()
    assert _anrufe() == []
    # andere Tasten (nicht auf der Seite Schranke) zählen nicht
    schranke.schalterseite = ""
    schranke.save()
    _druecken(vor=dt.timedelta(seconds=5))
    assert _anrufe() == []


def test_name_aus_der_liste_der_tuerfreigabe(schranke):
    liste = Geraet.objects.create(kennung="select.muster_nummern", name="Nummern")
    anrufer = Geraet.objects.create(kennung="sensor.muster_anrufer", name="Anrufer")
    e = GebaeudeEinstellungen.laden()
    e.tuer_liste, e.tuer_anrufer = liste, anrufer
    e.save()
    optionen = ["+49 201 5550123 - Max Probe", "0201 5550199 - Clara Muster"]
    _druecken(**{"select.muster_nummern": {"zustand": "", "optionen": optionen},
                 "sensor.muster_anrufer": {"zustand": "+492015550123"}})  # fmt: skip
    assert _anrufe()[0].von == "Max Probe (Anruf)"
    _druecken(vor=dt.timedelta(seconds=10),
              **{"sensor.muster_anrufer": {"zustand": "02015550777"}})  # fmt: skip
    assert _anrufe()[0].von == "…0777 (Anruf)"
    _druecken(vor=dt.timedelta(seconds=5), **{"sensor.muster_anrufer": {"zustand": "Hausmeister"}})
    assert _anrufe()[0].von == "Hausmeister (Anruf)"


def test_seite_zeigt_anruf(admin_client, schranke):
    _druecken()
    seite = admin_client.get(reverse("gebaeude:schranke")).content.decode()
    assert "per Anruf oder in Home Assistant" in seite and "(Anruf)" in seite


def test_zeit_lesen():
    assert ablauf._zeit("unknown") is None
    assert ablauf._zeit("2026-12-05T12:15:20") is None  # ohne Zeitzone
    assert ablauf._zeit("2026-13-45T12:15:20+00:00") is None
    assert ablauf._zeit("2026-12-05T12:15:20+00:00") is not None
