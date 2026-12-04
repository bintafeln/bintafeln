# ruff: noqa: F811 (Fixtures aus test_fahrdienst)
"""Touren bei einer Schließzeit der Ausgabestelle (ADR 0234). Alle Namen sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.ausgabe.models import Ausgabestelle, Schliesszeit
from apps.core.models import TafelEinstellungen
from apps.fahrdienst.models import Streichung
from apps.touren import ablauf, schliessung
from apps.touren.models import SchliessTour, Station, Tour
from tests.test_fahrdienst import MITTWOCH, heute_ist_mittwoch, team  # noqa: F401
from tests.test_tour_streichung import MONTAG, gesendet, um  # noqa: F401
from tests.test_touren_zusatz import station

pytestmark = pytest.mark.django_db


@pytest.fixture
def lage(team, heute_ist_mittwoch):
    t = TafelEinstellungen.laden()
    t.module = ["touren", "fahrdienst"]
    t.bundesland = "NW"
    t.save()
    p, mitte, _ = team
    stelle = Ausgabestelle.objects.create(name="Zentrale", strasse="Musterweg 1", plz="12345",
                                          ort="Musterstadt")  # fmt: skip
    halt = Station.objects.get(ausgabestelle=stelle)
    aus_plan = Tour.objects.create(name="Mitte", fahrdienst_tour=mitte)
    nord = Tour.objects.create(name="Nordtour", fahrtage="Mo", fahrer=p["eva"])
    for tour in (aus_plan, nord):
        ablauf.halt_anhaengen(tour, station(1 if tour == nord else 2))
        ablauf.halt_anhaengen(tour, halt)
    Tour.objects.create(name="Ohne Zentrale", fahrtage="Mo")
    zu = Schliesszeit.objects.create(ausgabestelle=stelle, bezeichnung="Sommerpause", von=MONTAG,
                                     bis=MONTAG + dt.timedelta(days=2))  # fmt: skip
    return {"p": p, "zu": zu, "plan": aus_plan, "nord": nord, "halt": halt, "mitte": mitte}


def namen(tour, tag):
    return [h.station.name for h in ablauf.halte(tour, tag)]


def test_betroffene_touren_vorgeschlagen(lage):
    zeilen = schliessung.betroffene(lage["zu"])
    assert [(z["tour"].name, z["wahl"], z["fahrerplan"]) for z in zeilen] == [
        ("Mitte", "ganz", True), ("Nordtour", "ganz", False)]  # fmt: skip
    assert [len(z["tage"]) for z in zeilen] == [3, 1]
    assert schliessung.grund(lage["zu"]) == "Zentrale geschlossen (Sommerpause)"
    # eine Ausgabestelle ohne Station betrifft keine Tour
    Station.objects.filter(pk=lage["halt"].pk).update(ausgabestelle=None)
    assert schliessung.betroffene(lage["zu"]) == []


def test_uebernehmen_streicht_und_laesst_halt_weg(lage, admin_client):
    zu, aus_plan, nord = lage["zu"], lage["plan"], lage["nord"]
    seite = reverse("kunden:listeneintrag", args=["schliesszeiten", zu.pk])
    inhalt = admin_client.get(seite).content.decode()
    assert "Touren in dieser Zeit" in inhalt and "noch nicht übernommen" in inhalt
    antwort = admin_client.post(reverse("touren:schliessung", args=[zu.pk]), {
        f"tour-{aus_plan.pk}": "ganz", f"tour-{nord.pk}": "halt"})  # fmt: skip
    assert antwort.url == seite + "#touren-schliessung"
    # Tour aus dem Fahrerplan: an jedem der drei Tage dort gestrichen
    assert Streichung.objects.filter(schliesszeit=zu).count() == 3
    assert schliessung.gestrichen(aus_plan, MONTAG) == "Zentrale geschlossen (Sommerpause)"
    assert schliessung.gestrichen(nord, MONTAG) == ""
    # Nordtour fährt, nur ohne die Zentrale
    assert schliessung.entfallend(nord, MONTAG) == {
        lage["halt"].pk: "Zentrale geschlossen (Sommerpause)"
    }
    assert namen(nord, MONTAG) == ["Markt 1"]
    assert namen(nord, MONTAG + dt.timedelta(days=7)) == ["Markt 1", "Zentrale"]
    # Touren am Tag und die Tour selbst zeigen es
    tag = f"?tag={MONTAG:%Y-%m-%d}"
    assert "Tour gestrichen" in admin_client.get(reverse("touren:heute") + tag).content.decode()
    fahren = admin_client.get(reverse("touren:fahren", args=[aus_plan.pk]) + tag)
    assert "Tour gestrichen" in fahren.content.decode()
    assert "Tour gestrichen" not in admin_client.get(
        reverse("touren:fahren", args=[nord.pk]) + tag).content.decode()  # fmt: skip
    # die Schließzeit wird kürzer: die anderen Tage fahren wieder
    zu.bis = MONTAG
    zu.save()
    assert list(Streichung.objects.values_list("datum", flat=True)) == [MONTAG]
    # doch normal fahren: alles wieder frei, die Wahl bleibt gespeichert
    admin_client.post(reverse("touren:schliessung", args=[zu.pk]), {
        f"tour-{aus_plan.pk}": "faehrt", f"tour-{nord.pk}": "faehrt"})  # fmt: skip
    assert not Streichung.objects.exists()
    assert set(SchliessTour.objects.values_list("art", flat=True)) == {"faehrt"}
    assert namen(nord, MONTAG) == ["Markt 1", "Zentrale"]
    assert "noch nicht übernommen" not in admin_client.get(seite).content.decode()


def test_von_hand_gestrichen_bleibt(lage):
    from apps.fahrdienst import streichung

    streichung.streichen(lage["mitte"], MONTAG, "Feiertag", "bernd")
    schliessung.speichern(lage["zu"], {lage["plan"].pk: "ganz"})
    assert Streichung.objects.get(datum=MONTAG).grund == "Feiertag"
    schliessung.speichern(lage["zu"], {})
    assert Streichung.objects.filter(datum=MONTAG).exists()  # nicht von der Schließzeit


def test_nachricht_fuer_entfallenden_halt(lage, gesendet):
    schliessung.speichern(lage["zu"], {lage["plan"].pk: "ganz", lage["nord"].pk: "halt"})
    assert schliessung.benachrichtigen(um(MITTWOCH, 22)) == 0
    assert schliessung.benachrichtigen(um(MITTWOCH, 10)) == 1
    # nur die Nordtour (die Tour aus dem Fahrerplan meldet der Fahrdienst)
    text = ("Achtung: Nordtour: Halt „Zentrale“ entfällt am Mo 16.11. – Zentrale geschlossen "
            "(Sommerpause).")  # fmt: skip
    link = reverse("touren:heute") + "?tag=2026-11-16"
    assert gesendet == [(["eva"], "Halt entfällt", text, link)]
    assert schliessung.benachrichtigen(um(MITTWOCH, 11)) == 0
    gesendet.clear()
    assert schliessung.benachrichtigen(um(MONTAG - dt.timedelta(days=1), 9)) == 1
    assert gesendet[0][1] == "Morgen: Halt entfällt"


def test_nur_wer_plant(lage, client, anmelden):
    anmelden(client, lage["p"]["max"].konto)
    antwort = client.post(reverse("touren:schliessung", args=[lage["zu"].pk]), {})
    assert antwort.status_code == 403
    assert not SchliessTour.objects.exists()
