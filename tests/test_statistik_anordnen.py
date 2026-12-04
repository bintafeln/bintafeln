"""Kacheln und Abschnitte der Statistikseiten je Person anordnen (ADR 0225)."""

import pytest
from django.urls import reverse

from apps.core import anordnung
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db


def _abschnitte(*ids):
    return [{"id": i} for i in ids]


def test_ordnen_ohne_und_mit_eigener_wahl(admin):
    liste = _abschnitte("a", "b", "c", "d")
    assert anordnung.ordnen(admin, "statistik", liste) == liste
    anordnung.speichern(admin, "statistik", ["c", "a"])
    # „b“ und „d“ hat die Person nicht einsortiert: sie folgen „a“ bzw. „c“ wie üblich
    assert [e["id"] for e in anordnung.ordnen(admin, "statistik", liste)] == ["c", "d", "a", "b"]
    # Ein neuer Abschnitt vorn bleibt vorn, verschwundene stören nicht
    neu = _abschnitte("neu", "a", "c")
    assert [e["id"] for e in anordnung.ordnen(admin, "statistik", neu)] == ["neu", "c", "a"]
    anordnung.speichern(admin, "statistik", None)
    assert not anordnung.eigene(admin, "statistik")


def test_speichern_nimmt_nur_saubere_kennungen(admin):
    anordnung.speichern(admin, "statistik", ["a", "a", "<b>", "c-1"])
    assert anordnung.folge(admin, "statistik") == ["a", "c-1"]


def test_ansicht_speichern_und_zuruecksetzen(client, admin, anmelden, benutzer_mit_rolle):
    adresse = reverse("core:anordnung", args=["statistik"])
    anmelden(client, admin)
    assert client.get(adresse).status_code == 405
    assert client.post(adresse, {"id": ["b", "a"]}).status_code == 204
    admin.refresh_from_db()
    assert anordnung.folge(admin, "statistik") == ["b", "a"]
    client.post(reverse("core:anordnung", args=["statistik.kacheln"]), {"id": ["x"]})
    antwort = client.post(adresse, {"zuruecksetzen": "1", "auch": "statistik.kacheln",
                                    "weiter": "/statistik/?zeitraum=jahr"})  # fmt: skip
    assert antwort.status_code == 302 and antwort["Location"] == "/statistik/?zeitraum=jahr"
    admin.refresh_from_db()
    assert not anordnung.eigene(admin, "statistik")
    assert not anordnung.eigene(admin, "statistik.kacheln")
    # Fremde Adresse als Ziel: zurück zur Startseite
    antwort = client.post(adresse, {"zuruecksetzen": "1", "weiter": "https://example.org/"})
    assert antwort["Location"] == "/"
    assert client.post(reverse("core:anordnung", args=["gibt.es_nicht"])).status_code == 404


def test_gilt_nur_fuer_die_eigene_person(client, admin, anmelden, benutzer_mit_rolle):
    andere = benutzer_mit_rolle("andere", "Büro")
    anmelden(client, andere)
    client.post(reverse("core:anordnung", args=["statistik"]), {"id": ["b", "a"]})
    admin.refresh_from_db()
    andere.refresh_from_db()
    assert anordnung.folge(andere, "statistik") == ["b", "a"]
    assert not anordnung.eigene(admin, "statistik")


def test_statistikseite_in_eigener_reihenfolge(client, admin, anmelden):
    anmelden(client, admin)
    seite = client.get(reverse("statistik:uebersicht")).content.decode()
    assert 'data-anordnen="/anordnung/statistik/"' in seite
    assert "Anordnung zurücksetzen" not in seite
    ids = [t.split('"')[0] for t in seite.split('class="karte statistik-abschnitt" id="')[1:]]
    assert len(ids) >= 2
    anordnung.speichern(admin, "statistik", [ids[1], ids[0], *ids[2:]])
    anordnung.speichern(admin, "statistik.kacheln", ["haushalte", "abholungen"])
    seite = client.get(reverse("statistik:uebersicht")).content.decode()
    neu = [t.split('"')[0] for t in seite.split('class="karte statistik-abschnitt" id="')[1:]]
    assert neu[:2] == [ids[1], ids[0]]
    assert seite.index('data-anordnen-id="haushalte"') < seite.index(
        'data-anordnen-id="abholungen"'
    )
    assert "Anordnung zurücksetzen" in seite
    # Der Sprung zu einem Abschnitt folgt der Anordnung
    assert seite.index(f'<option value="{ids[1]}"') < seite.index(f'<option value="{ids[0]}"')


def test_spenden_und_touren(client, admin, anmelden):
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()
    anmelden(client, admin)
    anordnung.speichern(admin, "spenden.kacheln", ["schnitt", "summe", "anzahl", "spender"])
    seite = client.get(reverse("spenden:entwicklung")).content.decode()
    assert 'data-anordnen="/anordnung/spenden.entwicklung/"' in seite
    assert seite.index('data-anordnen-id="schnitt"') < seite.index('data-anordnen-id="summe"')
    assert "Anordnung zurücksetzen" in seite
    anordnung.speichern(admin, "touren.kacheln", ["km", "menge", "scheine", "fahrten"])
    seite = client.get(reverse("touren:statistik")).content.decode()
    assert 'data-anordnen="/anordnung/touren.statistik/"' in seite
    assert seite.index('data-anordnen-id="km"') < seite.index('data-anordnen-id="menge"')
