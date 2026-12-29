"""Seite „Energie“ (ADR 0232): Stromzähler aus Home Assistant – Umrechnung, Verbrauch aus den
Zählerständen, Leistungsverlauf, Seite, Menü, Einrichten. Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf, energie
from apps.gebaeude.forms import EnergieForm
from apps.gebaeude.models import Energietag, GebaeudeEinstellungen, Geraet, Leistungswert
from apps.konten import rollen
from apps.statistik import diagramme

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:energie")


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def _sensor(kennung, zustand, einheit):
    return Geraet.objects.create(kennung=f"sensor.{kennung}", name=kennung, zustand=str(zustand),
                                 werte={"einheit": einheit}, art=Geraet.Art.STROM,
                                 gemeldet_am=timezone.now())  # fmt: skip


@pytest.fixture
def zaehler():
    """Erfundener Zähler: gesamt und drei Phasen, Energie und Leistung."""
    e = GebaeudeEinstellungen.laden()
    s = {
        "energie_gesamt": _sensor("zaehler_energie", "1000.0", "kWh"),
        "leistung_gesamt": _sensor("zaehler_leistung", "2400", "W"),
        "energie_l1": _sensor("zaehler_energie_l1", "400000", "Wh"),
        "energie_l2": _sensor("zaehler_energie_l2", "350.0", "kWh"),
        "energie_l3": _sensor("zaehler_energie_l3", "250.0", "kWh"),
        "leistung_l1": _sensor("zaehler_leistung_l1", "1.2", "kW"),
        "leistung_l2": _sensor("zaehler_leistung_l2", "800", "W"),
        "leistung_l3": _sensor("zaehler_leistung_l3", "400", "W"),
    }
    for feld, g in s.items():
        setattr(e, feld, g)
    e.save()
    return s


def _stand(g, wert):
    Geraet.objects.filter(pk=g.pk).update(zustand=str(wert), gemeldet_am=timezone.now())


def test_einheiten_werden_umgerechnet():
    assert energie.kwh(Geraet(zustand="1500", werte={"einheit": "Wh"})) == 1.5
    assert energie.kwh(Geraet(zustand="2", werte={"einheit": "MWh"})) == 2000
    assert energie.watt(Geraet(zustand="1,5", werte={"einheit": "kW"})) == 1500
    assert energie.watt(Geraet(zustand="unavailable", werte={"einheit": "W"})) is None
    assert energie.watt(Geraet(zustand="nan", werte={"einheit": "W"})) is None
    assert energie.kwh(Geraet(zustand="5", werte={"einheit": "°C"})) is None
    assert energie.watt(None) is None


def test_ohne_zuordnung_keine_seite_kein_menue_kein_erfassen(admin_client):
    assert not energie.eingerichtet()
    assert admin_client.get(SEITE).status_code == 404
    assert SEITE not in admin_client.get(reverse("core:start")).content.decode()
    energie.erfassen()
    assert not Leistungswert.objects.exists() and not Energietag.objects.exists()


def test_verbrauch_aus_zaehlerstaenden(zaehler):
    tag = dt.datetime(2026, 3, 10, 10, 0, tzinfo=dt.UTC)
    energie.erfassen(tag)  # erster Stand: noch kein Verbrauch
    heute = Energietag.objects.get(datum=timezone.localdate(tag))
    assert heute.gesamt == 0 and heute.stand_gesamt == 1000 and heute.stand_l1 == 400
    _stand(zaehler["energie_gesamt"], "1002.5")
    _stand(zaehler["energie_l1"], "401000")  # Wh → 1 kWh mehr
    energie.erfassen(tag + dt.timedelta(minutes=10))
    heute.refresh_from_db()
    assert heute.gesamt == pytest.approx(2.5) and heute.l1 == pytest.approx(1.0)
    # Zähler getauscht: springt zurück – kein Verbrauch, neuer Stand gilt
    _stand(zaehler["energie_gesamt"], "3")
    energie.erfassen(tag + dt.timedelta(minutes=20))
    heute.refresh_from_db()
    assert heute.gesamt == pytest.approx(2.5) and heute.stand_gesamt == 3
    # unglaubwürdiger Sprung zählt auch nicht
    _stand(zaehler["energie_gesamt"], "5000")
    energie.erfassen(tag + dt.timedelta(minutes=30))
    heute.refresh_from_db()
    assert heute.gesamt == pytest.approx(2.5)
    # nächster Tag: knüpft an den letzten Stand von gestern an
    _stand(zaehler["energie_gesamt"], "5004")
    energie.erfassen(tag + dt.timedelta(days=1))
    morgen = Energietag.objects.get(datum=timezone.localdate(tag) + dt.timedelta(days=1))
    assert morgen.gesamt == pytest.approx(4.0)


def test_leistung_hoechstens_alle_30_sekunden(zaehler):
    jetzt = timezone.now()
    energie.erfassen(jetzt)
    energie.erfassen(jetzt + dt.timedelta(seconds=10))
    assert Leistungswert.objects.count() == 1
    w = Leistungswert.objects.get()
    assert (w.gesamt, w.l1, w.l2, w.l3) == (2400, 1200, 800, 400)
    energie.erfassen(jetzt + dt.timedelta(seconds=40))
    assert Leistungswert.objects.count() == 2


def test_ohne_gesamtleistung_zaehlt_die_summe_der_phasen(zaehler):
    e = GebaeudeEinstellungen.laden()
    e.leistung_gesamt = None
    e.save()
    energie.erfassen()
    assert Leistungswert.objects.get().gesamt == 2400
    assert energie.stand().watt == 2400


def test_melden_erfasst_und_fristen_raeumen_auf(zaehler):
    ablauf.melden([{"id": "sensor.zaehler_leistung", "zustand": "3000", "einheit": "W"}])
    assert Leistungswert.objects.get().gesamt == 3000
    Leistungswert.objects.create(zeit=timezone.now() - dt.timedelta(days=9), gesamt=1)
    ablauf.fristen()
    assert Leistungswert.objects.count() == 1


def test_stand_mit_vergleichen(zaehler):
    heute = timezone.localdate()
    Energietag.objects.create(datum=heute, gesamt=12, l1=6, l2=4, l3=2)
    Energietag.objects.create(datum=heute - dt.timedelta(days=1), gesamt=20)
    s = energie.stand(heute)
    assert s.watt == 2400 and s.stand == 1000 and s.heute == 12 and s.gestern == 20
    assert [p.name for p in s.phasen] == ["L1", "L2", "L3"]
    assert [round(p.anteil) for p in s.phasen] == [50, 33, 17]
    assert s.phasen[0].heute == 6 and s.phasen[0].stand == 400
    # veraltete Leistung gilt nicht mehr als „jetzt“
    Geraet.objects.filter(kennung__startswith="sensor.zaehler_leistung").update(
        gemeldet_am=timezone.now() - dt.timedelta(hours=1))  # fmt: skip
    assert energie.stand(heute).watt is None


def test_seite_zeigt_kacheln_phasen_und_diagramme(admin_client, zaehler):
    heute = timezone.localdate()
    for i in range(5):
        Energietag.objects.create(datum=heute - dt.timedelta(days=i), gesamt=10 + i, l1=5, l2=3,
                                  l3=2 + i)  # fmt: skip
    Energietag.objects.create(datum=heute.replace(year=heute.year - 1, day=1), gesamt=300)
    energie.erfassen()
    GebaeudeEinstellungen.objects.update(letzter_kontakt=timezone.now())
    inhalt = admin_client.get(SEITE).content.decode()
    assert "Leistung jetzt" in inhalt and "2,40" in inhalt
    assert "Die drei Phasen" in inhalt and "energie-phase-2" in inhalt
    assert "Leistung über den Tag" in inhalt and inhalt.count("<svg") == 3
    assert "Verbrauch der letzten 30 Tage" in inhalt and "Verbrauch je Monat" in inhalt
    assert str(heute.year - 1) in inhalt  # Vorjahr im Monatsvergleich
    # nur die Kacheln erneuern sich (htmx)
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "Leistung jetzt" in teil and "<svg" not in teil
    # anderer Tag, ungültige Tage landen bei heute
    gestern = heute - dt.timedelta(days=1)
    seite_gestern = admin_client.get(f"{SEITE}?tag={gestern:%Y-%m-%d}").content.decode()
    assert 'aria-current="true">Gestern' in seite_gestern
    # über dem Verlauf steht der Verbrauch des gewählten Tages
    assert "Verbrauch gestern: <strong>11,0 kWh</strong>" in seite_gestern
    assert "Verbrauch heute bisher: <strong>" in inhalt
    vor = heute - dt.timedelta(days=3)
    assert "Verbrauch am " in admin_client.get(f"{SEITE}?tag={vor:%Y-%m-%d}").content.decode()
    Energietag.objects.filter(datum=gestern).delete()  # nichts erfasst: keine Zeile
    assert "Verbrauch gestern" not in admin_client.get(
        f"{SEITE}?tag={gestern:%Y-%m-%d}").content.decode()  # fmt: skip
    assert 'aria-current="true">Heute' in admin_client.get(f"{SEITE}?tag=kaputt").content.decode()
    assert (
        'aria-current="true">Heute' in admin_client.get(f"{SEITE}?tag=2000-01-01").content.decode()
    )
    # Menüeintrag nur jetzt
    assert SEITE in admin_client.get(reverse("core:start")).content.decode()


def test_verlauf_gesamt_oder_phasen_und_ohne_leere_zeit(admin_client, zaehler):
    """Die Leistung zeigt zuerst nur gesamt (in der Farbe der Tafel), auf Wunsch nur die Phasen;
    Tage und Monate vor Beginn der Erfassung bleiben weg."""
    from apps.gebaeude import views_energie

    heute = timezone.localdate()
    Energietag.objects.create(datum=heute, gesamt=10, l1=5, l2=3, l3=2)
    energie.erfassen()
    inhalt = admin_client.get(SEITE).content.decode()
    verlauf = inhalt.split('id="energie-verlauf"')[1].split("</section>")[0]
    assert "energie-verlauf-gesamt" in verlauf and "flaeche-gesamt" in verlauf
    assert "linie-0" not in verlauf and 'aria-current="true">Gesamt' in verlauf
    assert ">kW</text>" in verlauf and "Mittelwerte über je 15 Minuten" in verlauf
    assert "ansicht=phasen" in verlauf
    phasen = admin_client.get(f"{SEITE}?ansicht=phasen").content.decode()
    verlauf = phasen.split('id="energie-verlauf"')[1].split("</section>")[0]
    assert "energie-verlauf-phasen" in verlauf and "flaeche-gesamt" not in verlauf
    assert "linie-0" in verlauf and 'aria-current="true">Je Phase' in verlauf
    assert "ansicht=phasen#energie-verlauf" in verlauf  # Tageswahl behält die Ansicht
    falsch = admin_client.get(f"{SEITE}?ansicht=kaputt").content.decode()
    assert "energie-verlauf-gesamt" in falsch
    # leere Zeit davor bleibt weg, mindestens 7 Tage
    tage = views_energie._tage(heute)
    assert len(tage["zeilen"]) == 7
    monate = views_energie._monate(heute)
    assert [z[0] for z in monate["zeilen"]] == [energie.MONATE[heute.month - 1]]
    Energietag.objects.all().delete()
    assert len(views_energie._tage(heute)["zeilen"]) == 7
    assert len(views_energie._monate(heute)["zeilen"]) == 1
    assert views_energie._ab_erstem(5, lambda i: i >= 3, 1) == 3
    assert views_energie._ab_erstem(5, lambda i: i >= 3, 4) == 1


def test_verlauf_ohne_gesamt_zeigt_die_phasen():
    from apps.gebaeude import views_energie

    tag = timezone.localdate()
    anfang = timezone.make_aware(dt.datetime.combine(tag, dt.time(8, 0)))
    Leistungswert.objects.create(zeit=anfang, l1=500)
    d = views_energie._verlauf(tag, "gesamt")
    assert d["ansicht"] == "phasen" and not d["mit_phasen"] and "linie-0" in d["svg"]
    # ein Tag ohne Werte behält die gewählte Ansicht
    gestern = tag - dt.timedelta(days=1)
    assert views_energie._verlauf(gestern, "gesamt")["ansicht"] == "gesamt"
    assert views_energie._verlauf(gestern, "phasen")["ansicht"] == "phasen"


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, recht_geben, zaehler):
    b = benutzer_mit_rolle("erna", rollen.AUSGABESTELLE)
    anmelden(client, b)
    assert client.get(SEITE).status_code == 403
    recht_geben(rollen.AUSGABESTELLE, "gebaeude.sehen")
    assert client.get(SEITE).status_code == 200


def test_einrichten_nur_passende_sensoren_und_keine_doppelten(admin_client, zaehler):
    _sensor("temperatur", "21", "°C")
    form = EnergieForm(instance=GebaeudeEinstellungen.laden())
    energie_wahl = {g.kennung for g in form.fields["energie_gesamt"].queryset}
    leistung_wahl = {g.kennung for g in form.fields["leistung_l2"].queryset}
    assert (
        "sensor.zaehler_energie_l3" in energie_wahl
        and "sensor.zaehler_leistung" not in energie_wahl
    )
    assert (
        "sensor.zaehler_leistung_l1" in leistung_wahl and "sensor.temperatur" not in leistung_wahl
    )
    daten = {"energie": "1"}
    for feld in EnergieForm.Meta.fields:
        daten[f"energie-{feld}"] = ""
    daten["energie-energie_gesamt"] = zaehler["energie_gesamt"].pk
    daten["energie-energie_l1"] = zaehler["energie_gesamt"].pk  # doppelt
    antwort = admin_client.post(reverse("gebaeude:einrichten"), daten)
    assert "Jeder Sensor kann nur einen Wert haben." in antwort.content.decode()
    daten["energie-energie_l1"] = ""
    antwort = admin_client.post(reverse("gebaeude:einrichten"), daten)
    assert antwort.status_code == 302 and antwort.url.endswith("#energie")
    e = GebaeudeEinstellungen.laden()
    assert e.energie_gesamt == zaehler["energie_gesamt"] and e.leistung_gesamt is None
    assert energie.eingerichtet()


def test_letzte_tage_und_monate(zaehler):
    heute = dt.date(2026, 3, 15)
    Energietag.objects.create(datum=heute, gesamt=10, l1=4, l2=3, l3=2)  # 1 kWh ohne Phase
    Energietag.objects.create(datum=dt.date(2025, 3, 1), gesamt=50)
    tage, reihen = energie.letzte_tage(heute)
    assert len(tage) == 30 and tage[-1] == heute
    assert [r.name for r in reihen] == ["L1", "L2", "L3", "übrige"]
    assert reihen[3].werte[-1] == pytest.approx(1.0)
    monate = energie.monate(2026)
    assert [r.name for r in monate] == ["2025", "2026"] and monate[0].gestrichelt
    assert monate[1].werte[2] == 10 and monate[0].werte[2] == 50
    # ohne Phasen nur gesamt
    Energietag.objects.all().delete()
    Energietag.objects.create(datum=heute, gesamt=7)
    assert [r.name for r in energie.letzte_tage(heute)[1]] == ["Gesamt"]
    assert [r.name for r in energie.monate(2026)] == ["2026"]


def test_tagesverlauf_mittelt_und_laesst_luecken(zaehler):
    tag = timezone.localdate()
    anfang = timezone.make_aware(dt.datetime.combine(tag, dt.time(8, 0)))
    Leistungswert.objects.create(zeit=anfang, gesamt=1000, l1=500)
    Leistungswert.objects.create(zeit=anfang + dt.timedelta(minutes=2), gesamt=3000, l1=700)
    zeiten, reihen = energie.tagesverlauf(tag)
    assert len(zeiten) == 24 * 60 // energie.RASTER_MINUTEN
    gesamt = next(r for r in reihen if r.name == "Gesamt")
    i = 8 * 60 // energie.RASTER_MINUTEN
    assert gesamt.werte[i] == 2000 and gesamt.werte[i + 1] is None
    assert [r.name for r in reihen] == ["Gesamt", "L1"]


def test_diagramme_verlauf_und_gestapelt():
    R = energie.Reihe
    svg = diagramme.verlauf(["00:00", "00:05", "00:10", "00:15"],
                            [R("Gesamt", [1.0, None, 2.0, 2.5], "gesamt"),
                             R("L1", [0.5, 0.5, None, 1.0], 0)], "Test", " kW")  # fmt: skip
    assert "flaeche-gesamt" in svg and svg.count('class="linie linie-0"') == 2  # Lücke teilt
    assert "00:05 Uhr – L1: 0,5 kW" in svg
    assert diagramme.verlauf([], [], "leer") == ""
    assert diagramme.verlauf(["00:00"], [R("Gesamt", [None], "gesamt")], "leer") == ""
    zwei = [R("L1", [2.0, 0], 0), R("L2", [1.0, 3.0], 1)]
    svg = diagramme.saeulen_gestapelt(["1.3.", "2.3."], zwei,
                                      "Test", " kWh")  # fmt: skip
    assert "1.3., L1: 2,0 kWh (zusammen 3,0 kWh)" in svg
    assert "2.3., L2: 3,0 kWh" in svg and "2.3., L1" not in svg
    assert diagramme.saeulen_gestapelt([], [], "leer") == ""


def test_vorjahr_nur_wenn_es_ab_januar_erfasst_ist(zaehler):
    heute = dt.date(2026, 6, 15)
    Energietag.objects.create(datum=heute, gesamt=40)
    Energietag.objects.create(datum=dt.date(2025, 5, 1), gesamt=10)  # Vorjahr erst ab Mai
    assert energie.stand(heute).vorjahr_bis_heute is None
    Energietag.objects.create(datum=dt.date(2025, 1, 1), gesamt=20)
    assert energie.stand(heute).vorjahr_bis_heute == 30


def test_vergleich_mit_dem_vorjahr():
    from apps.gebaeude.views_energie import _vergleich

    assert _vergleich(112, 100) == {"text": "+12 %", "art": "mehr"}
    assert _vergleich(95, 100) == {"text": "−5 %", "art": "weniger"}
    assert _vergleich(100.2, 100) == {"text": "±0 %", "art": "gleich"}
    assert _vergleich(10, None) is None and _vergleich(10, 0) is None
