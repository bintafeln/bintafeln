"""„Dienstpläne und Touren → Mein Fahrzeug“ und das nach Fahrzeug gruppierte Fahrtenbuch (ADR 0221).
Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.core.models import TafelEinstellungen
from apps.touren import ablauf, fahrten, mein_fahrzeug, meldungen
from apps.touren.models import Fahrt, Fahrzeug, Station, Tour

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def module_an(admin):
    t = TafelEinstellungen.laden()
    t.module = ["touren", "fahrdienst"]
    t.save()


def person(django_user_model, name, rolle="Fahrer"):
    konto = django_user_model.objects.create_user(username=name.lower(), password="x")
    konto.groups.add(Group.objects.get(name=rolle))
    adresse = Adresse.objects.filter(konto=konto).first()
    return adresse or Adresse.objects.create(
        art=Adresse.Art.PERSON, vorname=name, nachname="Probe", konto=konto
    )


@pytest.fixture
def lage(django_user_model):
    tour = Tour.objects.create(name="Südtour")
    station = Station.objects.create(kennung="S-1", art="markt", name="Markt Süd",
                                     strasse="Musterweg", hausnummer="1", plz="12345",
                                     ort="Musterstadt")  # fmt: skip
    ablauf.halt_anhaengen(tour, station)
    fritz, klaus = person(django_user_model, "Fritz"), person(django_user_model, "Klaus")
    tour.personen.add(fritz)
    wagen = Fahrzeug.objects.create(name="Kühlwagen", kennzeichen="MU-ST 1")
    bus = Fahrzeug.objects.create(name="Bus", kennzeichen="MU-ST 2")
    return {"tour": tour, "fritz": fritz.konto, "klaus": klaus.konto, "wagen": wagen, "bus": bus}


def _alte_fahrt(lage, fahrzeug, tage, km=(1000, 1050), name="Nordtour"):
    datum = timezone.localdate() - dt.timedelta(days=tage)
    return Fahrt.objects.create(tour_name=name, datum=datum, fahrzeug=fahrzeug,
                                fahrzeug_name=str(fahrzeug), km_start=km[0], km_ende=km[1],
                                begonnen_am=timezone.now(), begonnen_von=lage["klaus"])  # fmt: skip


def test_fahrzeug_von_heute_sonst_letzte_eigene_fahrt(lage):
    fritz, klaus = lage["fritz"], lage["klaus"]
    assert mein_fahrzeug.fahrzeug_von(fritz) is None
    assert list(mein_fahrzeug.offene_meldungen(None)) == []
    _alte_fahrt(lage, lage["bus"], 3)
    assert mein_fahrzeug.fahrzeug_von(klaus) == lage["bus"]  # zuletzt selbst begonnen
    assert mein_fahrzeug.fahrzeug_von(fritz) is None
    fahrten.beginnen(lage["tour"], fritz, "2000", lage["wagen"].pk)
    assert mein_fahrzeug.fahrzeug_von(fritz) == lage["wagen"]
    # Klaus steht nicht auf der Tour: für ihn bleibt es der Bus
    assert mein_fahrzeug.fahrzeug_von(klaus) == lage["bus"]


def test_mitfahrer_sieht_das_fahrzeug_der_heutigen_tour(lage, django_user_model):
    beifahrer = person(django_user_model, "Berta")
    lage["tour"].personen.add(beifahrer)
    fahrten.beginnen(lage["tour"], lage["fritz"], "2000", lage["wagen"].pk)
    assert mein_fahrzeug.fahrzeug_von(beifahrer.konto) == lage["wagen"]


def test_seite_mein_fahrzeug_nur_das_eigene(client, anmelden, lage):
    fritz = lage["fritz"]
    anmelden(client, fritz)
    seite = client.get(reverse("touren:mein_fahrzeug")).content.decode()
    assert "keinem Fahrzeug unterwegs" in seite
    _alte_fahrt(lage, lage["bus"], 2, name="Busfahrt")
    fahrt = fahrten.beginnen(lage["tour"], fritz, "2000", lage["wagen"].pk)
    meldungen.melden(fahrt, fritz, "mangel", "Rücklicht links defekt")
    seite = client.get(reverse("touren:mein_fahrzeug")).content.decode()
    assert "Kühlwagen" in seite and "Rücklicht links defekt" in seite and "Südtour" in seite
    assert "Busfahrt" not in seite  # Fahrten anderer Fahrzeuge stehen nicht da
    assert "Ganzes Fahrtenbuch" not in seite
    # das Fahrtenbuch selbst bleibt der Fahrdienstleitung vorbehalten
    assert client.get(reverse("touren:fahrten")).status_code == 403


def test_beim_melden_stehen_die_offenen_meldungen(client, anmelden, lage):
    fritz = lage["fritz"]
    anmelden(client, fritz)
    fahrt = fahrten.beginnen(lage["tour"], fritz, "2000", lage["wagen"].pk)
    meldungen.melden(fahrt, fritz, "mangel", "Tür klemmt")
    seite = client.get(reverse("touren:fahren", args=[lage["tour"].pk])).content.decode()
    assert "schon gemeldet und noch offen" in seite and "Tür klemmt" in seite
    meldungen.erledigen(fahrt.meldungen.get(), fritz)
    seite = client.get(reverse("touren:fahren", args=[lage["tour"].pk])).content.decode()
    assert "Tür klemmt" not in seite


def test_fahrtenbuch_nach_fahrzeug_gruppiert(admin_client, lage):
    _alte_fahrt(lage, lage["wagen"], 1, km=(100, 150))
    _alte_fahrt(lage, lage["bus"], 2, km=(500, 520))
    _alte_fahrt(lage, lage["wagen"], 3, km=(50, 100))
    seite = admin_client.get(reverse("touren:fahrten")).content.decode()
    assert seite.count('class="fahrzeug-kopf"') == 2
    bus, wagen = seite.index("Bus (MU-ST 2) <small"), seite.index("Kühlwagen (MU-ST 1) <small")
    assert bus < wagen  # nach Name des Fahrzeugs
    assert "2 Fahrten · 100 km" in seite and "1 Fahrt · 20 km" in seite
    seite = admin_client.get(reverse("touren:mein_fahrzeug")).content.decode()
    assert "keinem Fahrzeug unterwegs" in seite
