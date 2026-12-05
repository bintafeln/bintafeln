"""Länge und Fahrzeit der Route in der Tourenplanung (ADR 0245): einmal bei Google berechnet,
gemerkt und erst bei einer anderen Adressfolge neu gerechnet."""

import datetime as dt
import urllib.error

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import geheimnis
from apps.core.models import TafelEinstellungen
from apps.touren import ablauf, strecke
from apps.touren.forms import EinstellungenForm
from apps.touren.models import Station, Strecke, Tour, TourenEinstellungen

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def module_an():
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()


@pytest.fixture
def google(monkeypatch):
    """Ersetzt Google: jede Anfrage zählt 1 km je Abschnitt und 90 s je Adresse."""
    anfragen = []

    def antwort(daten, schluessel):
        anfragen.append((daten, schluessel))
        adressen = 2 + len(daten["intermediates"])
        return {"routes": [{"distanceMeters": 1000 * (adressen - 1),
                            "duration": f"{90 * adressen}s"}]}  # fmt: skip

    monkeypatch.setattr(strecke, "_anfrage", antwort)
    return anfragen


def _einstellen(**werte):
    e = TourenEinstellungen.laden()
    e.zentrale = "Zentralweg 1, 12345 Musterstadt"
    e.karten_schluessel_verschluesselt = geheimnis.verschluesseln("muster-schluessel")
    for name, wert in werte.items():
        setattr(e, name, wert)
    e.save()
    return e


def station(nr):
    return Station.objects.create(kennung=f"M-{nr}", art="markt", name=f"Markt {nr}",
                                  strasse="Musterweg", hausnummer=str(nr), plz="12345",
                                  ort="Musterstadt")  # fmt: skip


@pytest.fixture
def buero(client, admin, benutzer_mit_rolle, anmelden):
    return anmelden(client, benutzer_mit_rolle("bernd", "Büro"))


def test_einmal_rechnen_und_merken(google):
    folge = strecke.kette(["A", "B"], "Z")
    assert folge == ["Z", "A", "B", "Z"]
    assert strecke.gemerkt(folge) is None
    e = strecke.berechnen(folge, "s")
    assert (e.meter, e.sekunden, e.km, e.fahrzeit) == (3000, 360, "3,0", "6 Min.")
    assert len(google) == 1 and google[0][1] == "s"
    assert google[0][0]["intermediates"] == [{"address": "A"}, {"address": "B"}]
    # noch einmal: aus dem Gedächtnis, Google wird nicht gefragt
    assert strecke.berechnen(folge, "s").meter == 3000 and len(google) == 1
    # andere Reihenfolge = andere Strecke
    strecke.berechnen(strecke.kette(["B", "A"], "Z"), "s")
    assert len(google) == 2 and Strecke.objects.count() == 2


def test_lange_tour_in_abschnitten(google):
    folge = strecke.kette([f"S{i}" for i in range(40)], "Z")  # 42 Adressen
    e = strecke.berechnen(folge, "s")
    assert len(google) == 2  # höchstens 25 Zwischenziele je Anfrage
    assert google[0][0]["destination"] == google[1][0]["origin"]  # nahtlos
    assert e.meter == 41000


def test_fahrzeit_in_stunden():
    assert strecke.Ergebnis(0, 3600).fahrzeit == "1 Std."
    assert strecke.Ergebnis(0, 4500).fahrzeit == "1 Std. 15 Min."


def test_fehler_verstaendlich(monkeypatch):
    with pytest.raises(strecke.StreckeFehler, match="kein Google-Schlüssel"):
        strecke.berechnen(["A", "B"], "")
    with pytest.raises(strecke.StreckeFehler, match="mindestens zwei"):
        strecke.berechnen(["A"], "s")

    def abgelehnt(anfrage, timeout):
        raise urllib.error.HTTPError(strecke.ADRESSE, 403, "verboten", {}, None)

    monkeypatch.setattr(strecke, "urlopen", abgelehnt)
    with pytest.raises(strecke.StreckeFehler, match="Routes API"):
        strecke.berechnen(["A", "B"], "s")

    def kaputt(anfrage, timeout):
        raise urllib.error.HTTPError(strecke.ADRESSE, 500, "kaputt", {}, None)

    monkeypatch.setattr(strecke, "urlopen", kaputt)
    with pytest.raises(strecke.StreckeFehler, match="Fehler 500"):
        strecke.berechnen(["A", "B"], "s")

    def weg(anfrage, timeout):
        raise OSError

    monkeypatch.setattr(strecke, "urlopen", weg)
    with pytest.raises(strecke.StreckeFehler, match="nicht erreichbar"):
        strecke.berechnen(["A", "B"], "s")
    monkeypatch.setattr(strecke, "_anfrage", lambda daten, schluessel: {"routes": []})
    with pytest.raises(strecke.StreckeFehler, match="keine Route"):
        strecke.berechnen(["A", "B"], "s")
    assert not Strecke.objects.exists()  # Fehler werden nicht gemerkt


def test_anfrage_an_google(monkeypatch):
    gesehen = {}

    class Antwort:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"routes": [{"distanceMeters": 1500, "duration": "120s"}]}'

    def oeffnen(anfrage, timeout):
        gesehen["kopf"] = dict(anfrage.header_items())
        gesehen["adresse"] = anfrage.full_url
        return Antwort()

    monkeypatch.setattr(strecke, "urlopen", oeffnen)
    assert strecke.berechnen(["A", "B"], "geheim").meter == 1500
    assert gesehen["adresse"] == strecke.ADRESSE
    assert gesehen["kopf"]["X-goog-api-key"] == "geheim"


def test_eigener_schluessel_fuer_die_entfernung():
    e = _einstellen()
    assert e.strecken_schluessel == "muster-schluessel"  # sonst der für die Karte
    form = EinstellungenForm({"versand": "aus", "aufbewahrung_jahre": 10,
                              "strecken_schluessel": "eigener"}, instance=e)  # fmt: skip
    assert form.is_valid(), form.errors
    form.save()
    e = TourenEinstellungen.laden()
    assert (
        e.strecken_schluessel == "eigener" and "eigener" not in e.strecken_schluessel_verschluesselt
    )
    form = EinstellungenForm({"versand": "aus", "aufbewahrung_jahre": 10,
                              "strecken_schluessel_loeschen": "on"}, instance=e)  # fmt: skip
    assert "Ein Schlüssel ist gespeichert" in form.fields["strecken_schluessel"].help_text
    assert form.is_valid(), form.errors
    form.save()
    assert TourenEinstellungen.laden().strecken_schluessel == "muster-schluessel"


def test_planung_zeigt_km_und_rechnet_nur_einmal(buero, google):
    _einstellen()
    t = Tour.objects.create(name="Nordtour")
    for nr in (1, 2):
        ablauf.halt_anhaengen(t, station(nr))
    seite = buero.get(reverse("touren:tour", args=[t.pk])).content.decode()
    assert "Strecke wird berechnet" in seite and not google
    adresse = (
        reverse("touren:strecke")
        + "?"
        + "&".join(f"stationen={h.station_id}" for h in t.halte.all())
    )
    assert adresse.replace("&", "&amp;") in seite
    teil = buero.get(adresse).content.decode()
    assert "3,0 km" in teil and len(google) == 1
    # danach steht die Strecke gleich da – ohne neue Anfrage
    seite = buero.get(reverse("touren:tour", args=[t.pk])).content.decode()
    assert "3,0 km" in seite and "Strecke wird berechnet" not in seite and len(google) == 1
    # eine weitere Station ändert die Folge: neu berechnen
    ablauf.halt_anhaengen(t, station(3))
    assert (
        "Strecke wird berechnet" in buero.get(reverse("touren:tour", args=[t.pk])).content.decode()
    )


def test_ohne_schluessel_keine_berechnung(buero, google):
    _einstellen(karten_schluessel_verschluesselt="")
    t = Tour.objects.create(name="Nordtour")
    ablauf.halt_anhaengen(t, station(1))
    seite = buero.get(reverse("touren:tour", args=[t.pk])).content.decode()
    assert "So wird gefahren" in seite and "Strecke" not in seite.split("So wird gefahren")[1][:600]
    teil = buero.get(reverse("touren:strecke"), {"stationen": [t.halte.get().station_id]})
    assert (
        "kein Google-Schlüssel" in teil.content.decode()
        and "Erneut versuchen" in teil.content.decode()
    )
    assert not google


def test_nur_mit_recht_planen(client, admin, benutzer_mit_rolle, anmelden):
    anmelden(client, benutzer_mit_rolle("fritz", "Fahrer"))
    assert client.get(reverse("touren:strecke")).status_code == 403


def test_vergessen_nach_langer_zeit(google):
    strecke.berechnen(["A", "B"], "s")
    s = Strecke.objects.get()
    assert strecke.fristen_anwenden() == 0
    Strecke.objects.filter(pk=s.pk).update(benutzt_am=timezone.now() - dt.timedelta(days=200))
    strecke.gemerkt(["A", "B"])  # wer sie braucht, hält sie frisch
    assert strecke.fristen_anwenden() == 0
    Strecke.objects.filter(pk=s.pk).update(benutzt_am=timezone.now() - dt.timedelta(days=200))
    assert strecke.fristen_anwenden() == 1
