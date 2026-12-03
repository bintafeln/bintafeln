"""Fahrerplan: einen Ersatz gleich für mehrere Wochen eintragen. Alle Namen sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core.models import TafelEinstellungen
from apps.fahrdienst import plan
from apps.fahrdienst.models import Besetzung, Ersatz, Springer, Tour
from apps.konten import rollen

pytestmark = pytest.mark.django_db
MITTWOCH = dt.date(2026, 11, 11)


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    t = TafelEinstellungen.laden()
    t.module = ["fahrdienst"]
    t.bundesland = "NW"
    t.save()
    monkeypatch.setattr("django.utils.timezone.localdate", lambda *args: MITTWOCH)


@pytest.fixture
def team(benutzer_mit_rolle):
    def person(vorname, nachname):
        b = benutzer_mit_rolle(vorname.lower(), rollen.FAHRER)
        return Adresse.objects.create(art=Adresse.Art.PERSON, vorname=vorname,
                                      nachname=nachname, konto=b)  # fmt: skip

    kai, uwe = person("Kai", "Nordmann"), person("Uwe", "Anders")
    ole, tim = person("Ole", "Hansen"), person("Tim", "Weber")
    steele = Tour.objects.create(name="Steele", plaetze=2)
    for tag in ("Mo", "Mi"):
        Besetzung.objects.create(tour=steele, wochentag=tag, platz=1, person=kai)
    Besetzung.objects.create(tour=steele, wochentag="Fr", platz=1, person=uwe)
    Springer.objects.create(person=ole)
    Springer.objects.create(person=tim)
    return kai, ole, tim, steele


def _tage(person):
    return [f"{e.datum:%d.%m.}" for e in Ersatz.objects.filter(person=person).order_by("datum")]


def test_ersatz_fuer_drei_wochen(team, admin_client):
    """Kai fährt Mo und Mi und ist drei Wochen krank: Ole springt an allen seinen Tagen ein."""
    kai, ole, _tim, steele = team
    plan.ausfall_melden(kai, MITTWOCH, MITTWOCH + dt.timedelta(days=20), "krank", "", "chefin")
    url = reverse("fahrdienst:platz", args=["2026-11-11", steele.pk, 1])
    seite = admin_client.get(url).content.decode()
    assert "Für wie lange?" in seite and "3 Wochen" in seite
    antwort = admin_client.post(url, {"benutzer": ole.pk, "dauer": "21"}, follow=True)
    # Mo und Mi in drei Wochen ab dem 11.11.; der Freitag gehört Uwe und bleibt, wie er ist
    assert _tage(ole) == ["11.11.", "16.11.", "18.11.", "23.11.", "25.11.", "30.11."]
    assert "Ole Hansen springt ein am 11.11., 16.11." in antwort.content.decode()
    assert all(plan.platz(e.datum, steele, 1).status == plan.ERSETZT for e in Ersatz.objects.all())


def test_tage_die_nicht_gehen_bleiben_aus_und_werden_genannt(team, admin_client):
    kai, ole, tim, steele = team
    Ersatz.objects.create(datum=dt.date(2026, 11, 16), tour=steele, platz=1, person=tim)
    plan.ausfall_melden(ole, dt.date(2026, 11, 18), None, "urlaub", "", "ole")
    url = reverse("fahrdienst:platz", args=["2026-11-11", steele.pk, 1])
    antwort = admin_client.post(url, {"benutzer": ole.pk, "dauer": "14"}, follow=True)
    assert _tage(ole) == ["11.11.", "23.11."]
    assert _tage(tim) == ["16.11."]  # nichts überschrieben
    text = antwort.content.decode()
    assert "16.11. (dort ist schon ein Ersatz eingetragen)" in text
    assert "18.11. (Ausfall gemeldet oder schon eingeteilt)" in text


def test_ohne_dauer_wie_bisher_nur_der_eine_tag(team, admin_client):
    _kai, ole, _tim, steele = team
    url = reverse("fahrdienst:platz", args=["2026-11-11", steele.pk, 1])
    admin_client.post(url, {"benutzer": ole.pk})
    admin_client.post(url, {"benutzer": ole.pk, "dauer": "unsinn"})
    assert _tage(ole) == ["11.11."]


def test_freier_platz_nur_derselbe_wochentag(team):
    """Auf einem Platz ohne feste Besetzung gilt der Ersatz an demselben Wochentag."""
    _kai, ole, _tim, steele = team
    da, nicht = plan.ersatz_fuer_wochen(MITTWOCH, steele, 2, ole, "chefin", 14)
    assert [f"{d:%d.%m.}" for d in da] == ["11.11.", "18.11."] and nicht == []
