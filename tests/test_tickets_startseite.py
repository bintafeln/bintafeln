"""Offene Tickets auf der Startseite (ADR 0087, Nachtrag), nur erfundene Daten."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.tickets import ablauf, modul
from apps.tickets.models import Kategorie, Ticket

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["tickets"]
    t.save()


@pytest.fixture
def leute(benutzer_mit_rolle):
    melder = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    technik = benutzer_mit_rolle("theo", rollen.AUSGABESTELLE)
    fremd = benutzer_mit_rolle("frieda", rollen.AUSGABESTELLE)
    buero = benutzer_mit_rolle("berta", rollen.BUERO)
    k = Kategorie.objects.create(name="Technik und Geräte")
    k.personen.add(technik)
    andere = Kategorie.objects.create(name="Lager")
    andere.rollen.add(Group.objects.get(name=rollen.BUERO))
    return melder, technik, fremd, buero, k, andere


def _ticket(kategorie, von, titel, status=Ticket.Status.OFFEN, zustaendig=None):
    return Ticket.objects.create(
        kategorie=kategorie,
        erstellt_von=von,
        titel=titel,
        beschreibung="Erfunden.",
        status=status,
        zustaendig=zustaendig,
    )


def test_offene_fuer_nach_kategorie_und_recht(leute):
    melder, technik, fremd, buero, k, andere = leute
    kuehl = _ticket(k, melder, "Kühlschrank brummt")
    arbeit = _ticket(k, melder, "Waage spinnt", Ticket.Status.IN_ARBEIT, technik)
    _ticket(k, melder, "Licht repariert", Ticket.Status.ERLEDIGT)
    regal = _ticket(andere, melder, "Regal wackelt")
    eigenes = _ticket(k, technik, "Selbst gemeldet")

    # Zuständig für „Technik“: neue vor denen in Arbeit, Erledigtes und selbst Gemeldetes fehlen
    assert list(ablauf.offene_fuer(technik)) == [kuehl, arbeit]
    assert eigenes not in ablauf.offene_fuer(technik)
    # mit dem Recht „Alle Tickets“ (Büro) alle offenen
    assert set(ablauf.offene_fuer(buero)) == {kuehl, arbeit, regal, eigenes}
    # ohne Zuständigkeit nichts
    assert not ablauf.offene_fuer(fremd).exists()
    assert not ablauf.offene_fuer(melder).exists()


def test_startseite_zeigt_anzahl_und_tickets(client, anmelden, leute):
    melder, technik, fremd, *_ = leute
    k = leute[4]
    _ticket(k, melder, "Kühlschrank brummt")
    _ticket(k, melder, "Waage spinnt", Ticket.Status.IN_ARBEIT, technik)

    anmelden(client, technik)
    inhalt = client.get(reverse("core:start")).content.decode()
    assert "tickets-offen" in inhalt and "2 offen" in inhalt
    assert "Kühlschrank brummt" in inhalt and "Waage spinnt" in inhalt
    assert "bei Ihnen" in inhalt  # die Waage hat Theo übernommen

    anmelden(client, fremd)
    assert "tickets-offen" not in client.get(reverse("core:start")).content.decode()


def test_startseite_kuerzt_lange_liste(client, anmelden, leute):
    melder, technik, *_ = leute
    k = leute[4]
    for i in range(modul.ZEIGEN + 2):
        _ticket(k, melder, f"Erfundene Meldung {i}")
    anmelden(client, technik)
    inhalt = client.get(reverse("core:start")).content.decode()
    assert f"{modul.ZEIGEN + 2} offen" in inhalt
    assert inhalt.count('class="ticket-status') == modul.ZEIGEN
    assert f"Alle {modul.ZEIGEN + 2} offenen Tickets" in inhalt
