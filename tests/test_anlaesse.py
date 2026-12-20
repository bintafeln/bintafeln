"""Überraschungen an Festtagen (ADR 0079, 0260)."""

import datetime as dt
import random

import pytest
from django.urls import reverse

from apps.core.anlaesse import anlass, erster_advent, fuer_seite, schmuck, szene
from apps.konten.models import AnmeldeEinstellungen

ANMELDEN = reverse("konten:anmelden")


@pytest.mark.parametrize(
    ("tag", "erwartet"),
    [
        (dt.date(2026, 10, 23), None),
        (dt.date(2026, 10, 24), "halloween"),
        (dt.date(2026, 10, 31), "halloween"),
        (dt.date(2026, 11, 1), None),
        (dt.date(2026, 12, 5), "nikolaus"),
        (dt.date(2026, 12, 6), "nikolaus"),
        (dt.date(2026, 12, 7), "nikolaus"),
        (dt.date(2026, 12, 8), None),
        (dt.date(2026, 12, 19), None),
        (dt.date(2026, 12, 20), "weihnachten"),
        (dt.date(2026, 12, 26), "weihnachten"),
        (dt.date(2026, 12, 27), None),
        # Ostern 2027 ist am 28. März: Palmsonntag 21.3. bis Ostermontag 29.3.
        (dt.date(2027, 3, 20), None),
        (dt.date(2027, 3, 21), "ostern"),
        (dt.date(2027, 3, 29), "ostern"),
        (dt.date(2027, 3, 30), None),
        # Karneval 2027: Weiberfastnacht 4.2. bis Veilchendienstag 9.2.
        (dt.date(2027, 2, 3), None),
        (dt.date(2027, 2, 4), "karneval"),
        (dt.date(2027, 2, 9), "karneval"),
        (dt.date(2027, 2, 10), None),
    ],
)
def test_anlass_je_tag(tag, erwartet):
    assert anlass(tag) == erwartet


def test_szene_mit_punkt_statt_komma():
    """Die Werte landen in CSS; ein deutsches Komma würde die Animation unsichtbar machen."""
    for name in ("halloween", "karneval", "ostern", "nikolaus"):
        for teil in szene(name).values():
            for f in teil:
                assert all("," not in str(v) for v in f.values())


@pytest.fixture
def heute(monkeypatch):
    def setzen(tag):
        monkeypatch.setattr("django.utils.timezone.localdate", lambda *a, **k: tag)

    return setzen


def test_anmeldeseite_an_halloween(client, admin, heute):
    heute(dt.date(2026, 10, 31))
    inhalt = client.get(ANMELDEN).content.decode()
    assert "anlass-halloween" in inhalt and "anlass-fledermaus" in inhalt
    assert 'aria-hidden="true"' in inhalt
    heute(dt.date(2026, 11, 2))
    assert "anlass-" not in client.get(ANMELDEN).content.decode()


def test_abschaltbar_und_vorschau(client, admin, heute):
    heute(dt.date(2026, 12, 24))
    e = AnmeldeEinstellungen.laden()
    e.ueberraschungen = False
    e.save()
    assert "anlass-" not in client.get(ANMELDEN).content.decode()
    # Vorschau zum Ausprobieren, unabhängig von Tag und Einstellung; Unbekanntes wird ignoriert
    assert "anlass-ostern" in client.get(ANMELDEN + "?anlass=ostern").content.decode()
    assert "anlass-" not in client.get(ANMELDEN + "?anlass=<script>").content.decode()


@pytest.mark.parametrize(
    ("jahr", "erwartet"),
    [(2026, dt.date(2026, 11, 29)), (2023, dt.date(2023, 12, 3)), (2028, dt.date(2028, 12, 3)),
     (2027, dt.date(2027, 11, 28))],
)  # fmt: skip
def test_erster_advent(jahr, erwartet):
    assert erster_advent(jahr) == erwartet


@pytest.mark.parametrize(
    ("tag", "erwartet"),
    [
        (dt.date(2026, 11, 28), None),
        (dt.date(2026, 11, 29), "advent"),
        (dt.date(2026, 12, 24), "advent"),
        (dt.date(2026, 12, 25), None),
        # Ostern 2027 ist am 28. März: eine Woche davor bis eine Woche danach
        (dt.date(2027, 3, 20), None),
        (dt.date(2027, 3, 21), "ostern"),
        (dt.date(2027, 4, 4), "ostern"),
        (dt.date(2027, 4, 5), None),
    ],
)
def test_schmuck_je_tag(tag, erwartet):
    assert schmuck(tag) == erwartet


class _Wurf(random.Random):
    def __init__(self, wert):
        super().__init__()
        self.wert = wert

    def random(self):
        return self.wert


def test_schmuck_nur_auf_manchen_seiten(rf, db, heute, monkeypatch):
    monkeypatch.setattr("apps.core.anlaesse.SCHMUCK_ANTEIL", 0.25)
    heute(dt.date(2026, 12, 7))
    anfrage = rf.get("/")
    assert fuer_seite(anfrage, _Wurf(0.1)) == {
        "schmuck": "advent",
        "schmuck_bild": "Weihnachtsgesteck mit Kerze",
        "schmuck_gruss": "Schöne Weihnachtszeit",
    }
    assert fuer_seite(anfrage, _Wurf(0.9)) == {}
    # abschaltbar wie die Überraschungen auf der Anmeldeseite
    e = AnmeldeEinstellungen.laden()
    e.ueberraschungen = False
    e.save()
    assert fuer_seite(anfrage, _Wurf(0.1)) == {}
    # außerhalb der Zeit nie, zur Vorschau immer
    heute(dt.date(2026, 7, 1))
    assert fuer_seite(anfrage, _Wurf(0.0)) == {}
    assert fuer_seite(rf.get("/?schmuck=ostern"))["schmuck_gruss"] == "Schöne Ostertage"
    assert fuer_seite(rf.get("/?schmuck=<script>"), _Wurf(0.0)) == {}


def test_schmuck_haeufigkeit_einstellbar(rf, db, heute, monkeypatch):
    """Wie oft der Schmuck kommt, stellt die Tafel ein (Vorgabe 25 %)."""
    monkeypatch.setattr("apps.core.anlaesse.SCHMUCK_ANTEIL", None)
    heute(dt.date(2026, 12, 7))
    anfrage = rf.get("/")
    assert fuer_seite(anfrage, _Wurf(0.2)) != {}  # 25 %: Wurf 0,2 trifft
    e = AnmeldeEinstellungen.laden()
    e.schmuck_prozent = 10
    e.save()
    assert fuer_seite(anfrage, _Wurf(0.2)) == {}
    assert fuer_seite(anfrage, _Wurf(0.05)) != {}
    e.schmuck_prozent = 100
    e.save()
    assert fuer_seite(anfrage, _Wurf(0.99)) != {}


def test_schmuck_haeufigkeit_im_formular(admin_client):
    from django.urls import reverse

    seite = reverse("konten:anmelde_einstellungen")
    assert "Festtags-Schmuck auf etwa" in admin_client.get(seite).content.decode()
    daten = {"vertrauen_tage": 30, "fehlversuche": 5, "sperre_minuten": 15,
             "ueberraschungen": "on", "schmuck_prozent": 10, "protokoll_tage": 90}  # fmt: skip
    admin_client.post(seite, daten)
    assert AnmeldeEinstellungen.laden().schmuck_prozent == 10
    antwort = admin_client.post(seite, daten | {"schmuck_prozent": 0})
    assert antwort.status_code == 200 and AnmeldeEinstellungen.laden().schmuck_prozent == 10


def test_schmuck_auf_der_seite(client, admin, anmelden, heute):
    anmelden(client, admin)
    heute(dt.date(2026, 7, 1))
    inhalt = client.get("/?schmuck=advent").content.decode()
    assert 'class="schmuck schmuck-advent"' in inhalt and "Schöne Weihnachtszeit" in inhalt
    assert 'class="schmuck ' not in client.get("/").content.decode()
    # nicht auf der Anmeldeseite (dort gibt es die großen Überraschungen)
    client.logout()
    assert 'class="schmuck ' not in client.get(ANMELDEN + "?schmuck=advent").content.decode()


def test_ueberraschung_auf_der_ersten_seite_nach_der_anmeldung(
    client, admin, anmelden, heute, monkeypatch
):
    """Auf der Anmeldeseite sieht sie kaum jemand – sie kommt einmal je Tag und Gerät wieder."""
    monkeypatch.setattr("apps.core.anlaesse.NACH_ANMELDUNG", True)
    anmelden(client, admin)
    heute(dt.date(2026, 12, 22))
    assert "anlass-weihnachten" in client.get("/").content.decode()
    # am selben Tag auf diesem Gerät nur einmal, auch auf anderen Seiten
    assert "anlass-" not in client.get("/").content.decode()
    assert "anlass-" not in client.get("/konto/").content.decode()
    # nachgeladene Teile einer Seite verbrauchen sie nicht
    heute(dt.date(2026, 12, 23))
    client.get("/", headers={"HX-Request": "true"})
    assert "anlass-weihnachten" in client.get("/").content.decode()
    # kein Festtag: nichts; Vorschau geht immer und merkt nichts
    heute(dt.date(2026, 7, 1))
    assert "anlass-" not in client.get("/").content.decode()
    assert "anlass-ostern" in client.get("/?anlass=ostern").content.decode()
    assert "anlass-ostern" in client.get("/?anlass=ostern").content.decode()
    # abgeschaltet: nichts, und der Tag bleibt für später frei
    heute(dt.date(2026, 12, 24))
    e = AnmeldeEinstellungen.laden()
    e.ueberraschungen = False
    e.save()
    assert "anlass-" not in client.get("/").content.decode()
    e.ueberraschungen = True
    e.save()
    assert "anlass-weihnachten" in client.get("/").content.decode()
