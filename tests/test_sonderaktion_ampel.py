"""Sonderaktionen nur mit gültigem Ausweis und ohne rote Ampel (ADR 0235). Daten erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe import sonderaktionen
from apps.ausgabe.models import Abholung, AusgabeEinstellungen, Sonderaktion, Teilnahme
from apps.konten import rollen
from apps.kunden.models import Haushalt, Kundengruppe, Person

pytestmark = pytest.mark.django_db

HX = {"HTTP_HX_REQUEST": "true"}


def haushalt(nummer="5100", tage="Mo Di Mi Do Fr Sa So", **mehr):
    g, _ = Kundengruppe.objects.get_or_create(name=f"Gruppe {tage}", wochentage=tage)
    h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=g, **mehr)
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Probe",
                          geburtsdatum=dt.date(1980, 1, 1))  # fmt: skip
    return h


def aktion(heute):
    return Sonderaktion.objects.create(
        bezeichnung="Wintergutschein", von=heute - dt.timedelta(days=1),
        bis=heute + dt.timedelta(days=1),
    )  # fmt: skip


def _eintragen(a, h, heute):
    return sonderaktionen.eintragen(a, h, auswahl=None, erwachsene=1, kinder=0, stelle=None,
                                    von="anton", heute=heute)  # fmt: skip


@pytest.mark.parametrize(
    ("angaben", "grund"),
    [
        ({}, "kein Ablaufdatum"),
        ({"ausweis_gueltig_bis": dt.date(2026, 1, 31)}, "abgelaufen am 31.01.2026"),
        ({"ausweis_gueltig_bis": dt.date(2099, 1, 1), "status": "gesperrt"}, "roter Ampel"),
        ({"ausweis_gueltig_bis": dt.date(2099, 1, 1), "status": "beendet"}, "roter Ampel"),
    ],
)
def test_ausgeschlossen(angaben, grund):
    heute = dt.date(2026, 12, 10)
    h = haushalt(**angaben)
    a = aktion(heute)
    liste = sonderaktionen.fuer_haushalt(h, heute, 1, 0)
    assert grund in liste[0]["grund"]
    with pytest.raises(sonderaktionen.SonderaktionFehler, match=grund):
        _eintragen(a, h, heute)
    assert not Teilnahme.objects.exists()


def test_gueltiger_ausweis_darf():
    heute = dt.date(2026, 12, 10)
    h = haushalt(ausweis_gueltig_bis=heute)  # gilt heute noch (Ampel gelb: läuft bald ab)
    a = aktion(heute)
    assert sonderaktionen.ausgeschlossen(h, heute) == ""
    assert sonderaktionen.fuer_haushalt(h, heute, 1, 0)[0]["grund"] == ""
    assert _eintragen(a, h, heute).kundennummer == "5100"


def test_nicht_dran_ist_rot_und_ausgeschlossen():
    heute = dt.date(2026, 12, 10)  # ein Donnerstag
    einstellungen = AusgabeEinstellungen.laden()
    einstellungen.nicht_dran_rot = True
    einstellungen.save()
    h = haushalt(tage="Mo", ausweis_gueltig_bis=dt.date(2099, 1, 1))
    a = aktion(heute)
    assert sonderaktionen.ausgeschlossen(h, heute) == "Nicht bei roter Ampel."
    with pytest.raises(sonderaktionen.SonderaktionFehler, match="roter Ampel"):
        _eintragen(a, h, heute)


def test_heutige_abholung_macht_nicht_rot():
    """Die Sonderaktion wird oft nach der Abholung eingetragen; „heute schon abgeholt“ zählt
    deshalb nicht – wohl aber eine Abholung von früher, die die Höchstzahl erreicht."""
    heute = dt.date(2026, 12, 10)
    h = haushalt(ausweis_gueltig_bis=dt.date(2099, 1, 1))
    a = aktion(heute)
    Abholung.objects.create(haushalt=h, datum=heute)
    assert sonderaktionen.ausgeschlossen(h, heute) == ""
    assert _eintragen(a, h, heute).kundennummer == "5100"

    einstellungen = AusgabeEinstellungen.laden()
    einstellungen.max_abholungen = 1
    einstellungen.zeitraum = AusgabeEinstellungen.Zeitraum.MONAT
    einstellungen.save()
    h2 = haushalt("5101", ausweis_gueltig_bis=dt.date(2099, 1, 1))
    Abholung.objects.create(haushalt=h2, datum=heute - dt.timedelta(days=2))
    assert sonderaktionen.ausgeschlossen(h2, heute) == "Nicht bei roter Ampel."


def test_einlass_zeigt_keinen_knopf_und_lehnt_ab(client, benutzer_mit_rolle, anmelden):
    heute = timezone.localdate()
    h = haushalt(ausweis_gueltig_bis=heute - dt.timedelta(days=1))
    a = aktion(heute)
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    seite = client.get(reverse("ausgabe:empfang"), {"nummer": "5100"}, **HX).content.decode()
    assert "Sonderaktion: Wintergutschein" in seite
    assert "Nur mit gültigem Ausweis" in seite and "ausgeben und eintragen" not in seite
    url = reverse("ausgabe:sonderaktion_eintragen", args=[h.kundennummer, a.pk])
    seite = client.post(url, **HX).content.decode()
    assert "Nicht eingetragen: Nur mit gültigem Ausweis" in seite
    assert not Teilnahme.objects.exists()
