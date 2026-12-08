"""Jahreshauptversammlung vorbereiten (ADR 0262): Seite, Teilnehmerliste, Einladung über den
Serienbrief, Abschnitte der Module."""

import dataclasses
import datetime as dt
import re

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import module
from apps.mitglieder import versammlung
from apps.mitglieder.models import Mitglied
from apps.serienbriefe.models import Vorlage

pytestmark = pytest.mark.django_db
TAG = dt.date(2027, 3, 20)


def _mitglied(nr, vorname, nachname, eintritt, austritt=None, **adresse):
    a = Adresse.objects.create(art="person", vorname=vorname, nachname=nachname, **adresse)
    return Mitglied.objects.create(adresse=a, nummer=nr, art="Aktives Mitglied",
                                   eintritt=eintritt, austritt=austritt)  # fmt: skip


@pytest.fixture
def mitglieder():
    return [
        _mitglied(
            "2",
            "Max",
            "Probe",
            dt.date(2020, 1, 1),
            strasse="Musterweg 1",
            plz="12345",
            ort="Musterstadt",
            email="max@example.org",
        ),  # fmt: skip
        _mitglied("1", "Erika", "Beispiel", dt.date(2021, 5, 1), strasse="Beispielstr. 2"),
        _mitglied("3", "Clara", "Muster", dt.date(2019, 1, 1), austritt=dt.date(2026, 12, 31)),
        _mitglied("4", "Anna", "Abel", dt.date(2027, 6, 1)),  # tritt erst später ein
    ]


def test_mitglieder_am_tag_nach_name(mitglieder):
    namen = [m.adresse.nachname for m in versammlung.mitglieder_am(TAG)]
    assert namen == ["Beispiel", "Probe"]
    zeilen = versammlung.zeilen(TAG)
    assert zeilen[1] == ["2", "Probe, Max", "Musterweg 1, 12345 Musterstadt", "max@example.org",
                         "", ""]  # fmt: skip
    assert zeilen[0][3] == ""  # ohne E-Mail: leeres Feld zum Nachtragen


def test_seite_und_teilnehmerliste(admin_client, mitglieder, pdf_text):
    Vorlage.objects.create(name="Einladung Muster", text="<p>Hallo {anrede}</p>")
    seite = admin_client.get(reverse("mitglieder:versammlung"), {"datum": "20.03.2027"})
    html = seite.content.decode()
    assert "Jahreshauptversammlung vorbereiten" in html
    assert "2 Mitglieder" in html
    assert 'name="quelle" value="mitglieder"' in html and "Einladung Muster" in html
    assert "teilnehmerliste/?datum=2027-03-20" in html
    text = pdf_text(admin_client.get(reverse("mitglieder:versammlung_liste"),
                                     {"datum": "2027-03-20"}))  # fmt: skip
    assert "Jahreshauptversammlung am 20.03.2027" in text
    assert "Probe, Max" in text and "Beispiel, Erika" in text
    assert "Muster, Clara" not in text and "Abel" not in text
    assert "Unterschrift" in text and "max@example.org" in text


def test_ohne_recht_gesperrt(client, anmelden, benutzer_mit_rolle):
    anmelden(client, benutzer_mit_rolle("ohne_rechte"))
    assert client.get(reverse("mitglieder:versammlung")).status_code == 403
    assert client.get(reverse("mitglieder:versammlung_liste")).status_code == 403


def test_serienbrief_mit_mitgliedern_vorgewaehlt(admin_client):
    v = Vorlage.objects.create(name="Einladung Muster", text="<p>Hallo</p>")
    html = admin_client.get(reverse("serienbriefe:erstellen"),
                            {"vorlage": v.pk, "quelle": "mitglieder"}).content.decode()  # fmt: skip
    feld = re.search(r'<input[^>]*name="quelle"[^>]*value="mitglieder"[^>]*>', html).group(0)
    assert "checked" in feld
    # nur feste Gruppen lassen sich so vorwählen
    html = admin_client.get(reverse("serienbriefe:erstellen"), {"quelle": "unsinn"})
    assert html.status_code == 200


def test_abschnitte_der_module(admin_client, monkeypatch):
    aufrufe = []

    def abschnitt(request, tag):
        aufrufe.append(tag)
        return "<h2>Muster-Abschnitt</h2>"

    muster = dataclasses.replace(module.alle()[0], versammlung=abschnitt)
    monkeypatch.setattr(module, "alle", lambda: [muster])
    monkeypatch.setattr(module, "eingeschaltet", lambda: {muster.kennung})
    html = admin_client.get(reverse("mitglieder:versammlung"), {"datum": "2027-03-20"})
    assert "Muster-Abschnitt" in html.content.decode() and aufrufe == [TAG]
