"""Kachel „Ausgabe heute“ auf der Startseite (ADR 0279)."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe import heute as ausgabe_heute
from apps.ausgabe.models import Schliesszeit
from apps.kunden.models import Abholung, Ausgabestelle, Haushalt, Kundengruppe, Person

pytestmark = pytest.mark.django_db

MITTWOCH = dt.date(2026, 11, 11)


@pytest.fixture
def heute(monkeypatch):
    """Mittwoch, 11.11.2026."""
    monkeypatch.setattr("django.utils.timezone.localdate", lambda *a: MITTWOCH)
    return MITTWOCH


def _stelle(name, tage="Mi", anzahl=4, start=700):
    stelle = Ausgabestelle.objects.create(name=name)
    g = Kundengruppe.objects.create(name=f"Gruppe {name}", ausgabestelle=stelle, wochentage=tage)
    for n in range(anzahl):
        h = Haushalt.objects.create(kundennummer=f"{start + n}", kundengruppe=g)
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Eva", nachname="Muster",
                              geburtsdatum=dt.date(1980, 1, 1))  # fmt: skip
    return stelle


def _abholen(stelle, nummer, vor_minuten=0):
    return Abholung.objects.create(
        haushalt=Haushalt.objects.get(kundennummer=str(nummer)),
        datum=MITTWOCH,
        ausgabestelle=stelle,
        erfasst_am=timezone.now() - dt.timedelta(minutes=vor_minuten),
    )


def test_alle_ausgabestellen_des_tages_mit_stand(heute):
    mitte = _stelle("Mitte")
    nord = _stelle("Nord", start=800)
    _stelle("Süd", tage="Do", start=900)  # heute keine Ausgabe
    Person.objects.create(haushalt=Haushalt.objects.get(kundennummer="700"), vorname="Tim",
                          nachname="Muster", geburtsdatum=dt.date(2020, 5, 1))  # fmt: skip
    _abholen(mitte, 700)
    _abholen(mitte, 701)
    karten = ausgabe_heute.karten()
    assert [k.stelle for k in karten] == [mitte, nord]
    m, n = karten
    assert (m.fortschritt.abgeholt, m.fortschritt.erwartet, m.prozent) == (2, 4, 50)
    assert (m.erwachsene, m.kinder, m.personen) == (2, 1, 3)
    assert m.stand == "laeuft" and not m.still and m.letzte_uhrzeit
    assert n.stand == "offen" and n.stand_text == "noch nicht begonnen" and n.personen == 0
    for nummer in (702, 703):
        _abholen(mitte, nummer)
    assert ausgabe_heute.karten()[0].stand == "fertig"


def test_lange_niemand_mehr_wird_markiert(heute):
    mitte = _stelle("Mitte")
    _abholen(mitte, 700, vor_minuten=ausgabe_heute.STILL_MINUTEN + 5)
    assert ausgabe_heute.karten()[0].still
    _abholen(mitte, 701)
    assert not ausgabe_heute.karten()[0].still


def test_nach_einer_stunde_ohne_eingabe_beendet(heute):
    """Fehlen noch Haushalte, ist aber seit einer Stunde niemand mehr eingetragen: beendet."""
    mitte = _stelle("Mitte")
    _abholen(mitte, 700, vor_minuten=ausgabe_heute.BEENDET_MINUTEN - 5)
    karte = ausgabe_heute.karten()[0]
    assert karte.stand == "laeuft" and karte.still
    Abholung.objects.all().delete()
    _abholen(mitte, 700, vor_minuten=ausgabe_heute.BEENDET_MINUTEN + 5)
    karte = ausgabe_heute.karten()[0]
    assert karte.stand == "beendet" and karte.stand_text == "beendet" and not karte.still
    _abholen(mitte, 701)  # es geht doch weiter
    assert ausgabe_heute.karten()[0].stand == "laeuft"


def test_schliesszeit_heute(heute):
    mitte = _stelle("Mitte")
    Schliesszeit.objects.create(ausgabestelle=mitte, von=MITTWOCH, bis=MITTWOCH)
    k = ausgabe_heute.karten()[0]
    assert k.geschlossen and k.stand_text == "heute geschlossen"


def test_startseite_zeigt_die_kachel_nur_mit_recht(
    heute, client, anmelden, recht_geben, benutzer_mit_rolle
):
    from apps.konten.rollen import BUERO

    mitte = _stelle("Mitte")
    _abholen(mitte, 700)
    anmelden(client, benutzer_mit_rolle("buero", BUERO))
    assert "Ausgabe heute" not in client.get(reverse("core:start")).content.decode()
    assert client.get(reverse("ausgabe:heute")).status_code == 403
    recht_geben(BUERO, "ausgabe.uebersicht")
    seite = client.get(reverse("core:start")).content.decode()
    assert "Ausgabe heute" in seite and "Mitte" in seite
    assert "<strong>1</strong> von 4 Haushalten" in seite
    kachel = client.get(reverse("ausgabe:heute"))
    assert kachel.status_code == 200 and 'id="ausgabe-heute"' in kachel.content.decode()


def test_ohne_ausgabetag_keine_kachel(heute, admin_client):
    _stelle("Süd", tage="Do")
    assert ausgabe_heute.karten() == []
    assert "Ausgabe heute" not in admin_client.get(reverse("core:start")).content.decode()
