"""Modul Touren: was eine Tour am Tag geschafft hat – Seite nach dem Beenden der Fahrt.
Alle Daten sind erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.touren import ablauf, tourbilanz
from apps.touren.models import Fahrt, Fahrzeug, Station, Tour, Warengruppe
from tests.test_touren_fahrten import person
from tests.test_touren_statistik import schein

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def module_an(admin):
    t = TafelEinstellungen.laden()
    t.module = ["touren", "fahrdienst"]
    t.save()


@pytest.fixture
def lage(django_user_model):
    """Eine Tour mit einer Station und Fritz; Klaus ist nicht eingetragen."""
    tour = Tour.objects.create(name="Südtour")
    station = Station.objects.create(kennung="S-1", art="markt", name="Markt Süd",
                                     strasse="Musterweg", hausnummer="1", plz="12345",
                                     ort="Musterstadt", lieferschein=True)  # fmt: skip
    ablauf.halt_anhaengen(tour, station)
    fritz, klaus = person(django_user_model, "Fritz"), person(django_user_model, "Klaus")
    tour.personen.add(fritz)
    wagen = Fahrzeug.objects.create(name="Kühlwagen", kennzeichen="MU-ST 1")
    return {"tour": tour, "fritz": fritz.konto, "klaus": klaus.konto, "wagen": wagen}


def _fahrt(lage, tag, km=42):
    beginn = timezone.make_aware(dt.datetime.combine(tag, dt.time(8, 0)))
    return Fahrt.objects.create(
        tour=lage["tour"], tour_name=lage["tour"].name, datum=tag, fahrzeug=lage["wagen"],
        fahrzeug_name=str(lage["wagen"]), km_start=5000, km_ende=5000 + km, begonnen_am=beginn,
        beendet_am=beginn + dt.timedelta(hours=2, minutes=5), beendet_von_name="fritz")  # fmt: skip


def test_bilanz_zaehlt_nur_diese_tour_an_diesem_tag(admin, lage):
    Warengruppe.objects.filter(name="Backwaren").update(kiste_kg=Decimal("4"))
    heute = timezone.localdate()
    markt = lage["tour"].halte.get().station
    schein(admin, markt, lage["tour"], heute, ("Obst/Gemüse", Decimal("5"), "kisten"),
           ("Backwaren", Decimal("10"), "kisten"),
           ("Obst/Gemüse", Decimal("2"), "paletten"))  # fmt: skip
    # anderer Tag zählt nicht mit
    schein(admin, markt, lage["tour"], heute - dt.timedelta(days=1),
           ("Obst/Gemüse", Decimal("99"), "kisten"))  # fmt: skip
    b = tourbilanz.bilanz(_fahrt(lage, heute))
    assert (b["km"], b["dauer"], b["scheine"], b["abgaben"]) == (42, "2 Std. 05 Min.", 1, 0)
    assert (b["kisten"], b["paletten"], b["kartons"]) == ("15", "2", "")
    # 5 × 10 kg + 10 × 4 kg; Paletten ohne eingetragenes Gewicht fehlen in den kg
    assert b["kg"] == "90" and b["ohne_gewicht"]
    assert [g["name"] for g in b["gruppen"]] == ["Obst/Gemüse", "Backwaren"]
    assert b["gruppen"][0]["mengen"] == "5 Kisten, 2 Paletten"
    assert b["stationen"]["erledigt"] == 1 and b["stationen"]["gesamt"] == 1


def test_nach_dem_beenden_kommt_die_bilanz(client, anmelden, lage):
    anmelden(client, lage["fritz"])
    tour = lage["tour"]
    client.post(reverse("touren:fahrt_beginnen", args=[tour.pk]),
                {"fahrzeug": lage["wagen"].pk, "km_start": "5000"})  # fmt: skip
    fahrt = Fahrt.objects.get()
    antwort = client.post(reverse("touren:fahrt_beenden", args=[fahrt.pk]), {"km_ende": "5042"})
    assert antwort.url == reverse("touren:fahrt_bilanz", args=[fahrt.pk])
    seite = client.get(antwort.url).content.decode()
    assert "Geschafft!" in seite and "42 km" in seite and "0 von 1" in seite
    # wer nicht auf der Tour ist und kein Fahrtenbuch führt, sieht sie nicht
    client.logout()
    anmelden(client, lage["klaus"])
    assert client.get(antwort.url).status_code == 403
