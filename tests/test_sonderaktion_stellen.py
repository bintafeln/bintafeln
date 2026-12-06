"""Seite einer Sonderaktion: mehrere Ausgabestellen wählen, alle Zahlen folgen der Auswahl.
Alle Daten sind erfunden."""

import datetime as dt
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe.models import Ausgabestelle, Sonderaktion, SonderaktionAuswahl, Teilnahme

pytestmark = pytest.mark.django_db


@pytest.fixture
def aktion():
    heute = timezone.localdate()
    a = Sonderaktion.objects.create(bezeichnung="Gutscheine", von=heute,
                                    bis=heute + dt.timedelta(days=5))  # fmt: skip
    nord = Ausgabestelle.objects.create(name="Nordstadt")
    sued = Ausgabestelle.objects.create(name="Südstadt")
    markt = Ausgabestelle.objects.create(name="Am Markt")
    gut = SonderaktionAuswahl.objects.create(aktion=a, bezeichnung="Gutschein")
    for nummer, stelle, menge in (("1", nord, 1), ("2", nord, 1), ("3", sued, 2), ("4", markt, 1),
                                  ("5", None, 1)):  # fmt: skip
        Teilnahme.objects.create(aktion=a, kundennummer=nummer, ausgabestelle=stelle,
                                 auswahl=gut, menge=menge)  # fmt: skip
    return a, nord, sued, markt


def _seite(client, a, **params):
    return client.get(reverse("ausgabe:sonderaktion", args=[a.pk]), params).content.decode()


def _zeile_auswahl(html):
    teil = html.split("<td>Gutschein</td>")[1]
    return [z.split("<")[0] for z in teil.split('class="zahl">')[1:3]]


def test_ohne_auswahl_alle_zahlen(admin_client, aktion):
    a, *_ = aktion
    html = _seite(admin_client, a)
    assert "5 Haushalte, 6 Stück" in html
    assert _zeile_auswahl(html) == ["5", "6"]
    assert "alle Ausgabestellen" in html


def test_eine_stelle_auch_oben(admin_client, aktion):
    a, nord, *_ = aktion
    html = _seite(admin_client, a, stelle=nord.pk)
    assert "<strong>2</strong> von 5 Haushalten, 2 Stück – Nordstadt" in html
    assert _zeile_auswahl(html) == ["2", "2"]


def test_mehrere_stellen(admin_client, aktion):
    a, nord, sued, _ = aktion
    html = _seite(admin_client, a, stelle=[nord.pk, sued.pk])
    assert "<strong>3</strong> von 5 Haushalten, 4 Stück" in html
    assert _zeile_auswahl(html) == ["3", "4"]
    assert html.count('type="checkbox" name="stelle"') == 4  # drei Stellen + ohne
    angehakt = {m for m in re.findall(r'<input[^>]*name="stelle"[^>]*>', html) if "checked" in m}
    assert {re.search(r'value="(\w+)"', m).group(1) for m in angehakt} == {
        str(nord.pk),
        str(sued.pk),
    }


def test_stelle_und_ohne(admin_client, aktion):
    a, _, _, markt = aktion
    html = _seite(admin_client, a, stelle=[markt.pk, "ohne"])
    assert "<strong>2</strong> von 5 Haushalten" in html and "ohne Ausgabestelle" in html


def test_csv_mit_mehreren_stellen(admin_client, aktion):
    a, nord, sued, _ = aktion
    url = reverse("ausgabe:sonderaktion", args=[a.pk])
    html = _seite(admin_client, a, stelle=[nord.pk, sued.pk], sort="kundennummer")
    assert f"stelle={nord.pk}&amp;stelle={sued.pk}&amp;sort=kundennummer&amp;format=csv" in html
    csv = admin_client.get(url, {"stelle": [nord.pk, sued.pk], "sort": "kundennummer",
                                 "format": "csv"})  # fmt: skip
    zeilen = csv.content.decode("utf-8-sig").strip().splitlines()[1:]
    assert [z.split(";")[0].split(",")[0] for z in zeilen] == ["1", "2", "3"]


def test_mehrere_bleiben_gemerkt(admin_client, aktion):
    a, nord, sued, _ = aktion
    url = reverse("ausgabe:sonderaktion", args=[a.pk])
    admin_client.get(url, {"stelle": [nord.pk, sued.pk]})
    weiter = admin_client.get(url)
    assert weiter.status_code == 302
    assert f"stelle={nord.pk}" in weiter["Location"] and f"stelle={sued.pk}" in weiter["Location"]


def test_unsinn_heisst_alle(admin_client, aktion):
    a, *_ = aktion
    assert "5 Haushalte, 6 Stück" in _seite(admin_client, a, stelle=["x", "99999"])


def _haushalt(nummer, gruppe, kinder=0, status=None):
    from apps.kunden.models import Haushalt, Person

    h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=gruppe,
                                status=status or Haushalt.Status.AKTIV)  # fmt: skip
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster",
                          geburtsdatum=dt.date(1980, 1, 1))  # fmt: skip
    for i in range(kinder):
        Person.objects.create(haushalt=h, vorname="Kim", nachname=f"Muster{i}",
                              geburtsdatum=dt.date(2020, 1, 1))  # fmt: skip
    return h


@pytest.fixture
def bestand(aktion):
    from apps.kunden.models import Haushalt, Kundengruppe

    a, nord, sued, markt = aktion
    g_nord = Kundengruppe.objects.create(name="Nord Mo", ausgabestelle=nord)
    g_sued = Kundengruppe.objects.create(name="Süd Di", ausgabestelle=sued)
    for i in range(4):
        _haushalt(f"N{i}", g_nord, kinder=1 if i == 0 else 0)
    _haushalt("S1", g_sued, kinder=2)
    _haushalt("S2", g_sued, status=Haushalt.Status.BEENDET)  # zählt nicht
    return aktion


def test_nach_stellen(bestand):
    from apps.ausgabe import sonderaktionen

    a, *_ = bestand
    zeilen, summe = sonderaktionen.nach_stellen(a)
    werte = [(z.name, z.ist, z.haushalte, z.stueck, z.anteil) for z in zeilen]
    assert werte == [
        ("Am Markt", 0, 1, 1, None),
        ("Nordstadt", 4, 2, 2, 50),
        ("Südstadt", 1, 1, 2, 100),
        ("ohne Ausgabestelle", None, 1, 1, None),
    ]
    assert (summe.ist, summe.haushalte, summe.stueck) == (5, 5, 6)
    a.nur_mit_kindern = True
    zeilen, _ = sonderaktionen.nach_stellen(a)
    assert [z.ist for z in zeilen] == [0, 1, 1, None]
    assert sonderaktionen.ist_titel(a) == "Ist-Haushalte mit Kindern"


def test_nur_stellen_der_aktion_und_mit_teilnahme(bestand):
    from apps.ausgabe import sonderaktionen

    a, nord, sued, markt = bestand
    Ausgabestelle.objects.create(name="Geschlossen", aktiv=False)
    leer = Ausgabestelle.objects.create(name="Leerstadt")
    assert "Leerstadt" in [z.name for z in sonderaktionen.nach_stellen(a)[0]]
    assert "Geschlossen" not in [z.name for z in sonderaktionen.nach_stellen(a)[0]]
    a.ausgabestellen.set([nord])
    namen = [z.name for z in sonderaktionen.nach_stellen(a)[0]]
    assert namen == ["Am Markt", "Nordstadt", "Südstadt", "ohne Ausgabestelle"]
    assert leer.name not in namen


def test_seite_und_pdf(admin_client, bestand, pdf_text):
    a, *_ = bestand
    html = _seite(admin_client, a)
    assert "Nach Ausgabestellen" in html and "Ist-Haushalte" in html and "50 %" in html
    assert "Übersicht als PDF" in html
    antwort = admin_client.get(reverse("ausgabe:sonderaktion_pdf", args=[a.pk]))
    text = pdf_text(antwort)
    assert "Gutscheine" in text and "Nordstadt" in text and "Ist-Haushalte" in text
    assert "Zusammen" in text and "50 %" in text


def test_pdf_nur_mit_recht(client, benutzer_mit_rolle, anmelden, aktion):
    from apps.konten import rollen

    a, *_ = aktion
    anmelden(client, benutzer_mit_rolle(rollen.AUSGABESTELLE))
    assert client.get(reverse("ausgabe:sonderaktion_pdf", args=[a.pk])).status_code == 403


def test_pdf_mit_text_aus_serienbrief(admin_client, bestand, pdf_text):
    from apps.serienbriefe.models import Vorlage

    a, *_ = bestand
    v = Vorlage.objects.create(name="Bericht an den Vorstand", betreff="Weihnachtsaktion {jahr}",
                               text="{anrede}\n\nhier die Zahlen der Aktion.")  # fmt: skip
    html = _seite(admin_client, a)
    assert "Text aus Serienbrief" in html and "Bericht an den Vorstand" in html
    url = reverse("ausgabe:sonderaktion_pdf", args=[a.pk])
    text = pdf_text(admin_client.get(url, {"vorlage": v.pk}))
    jahr = timezone.localdate().year
    assert f"Weihnachtsaktion {jahr}" in text and "hier die Zahlen der Aktion" in text
    assert "Sehr geehrte Damen und Herren" in text and "Nordstadt" in text
    ohne = pdf_text(admin_client.get(url, {"vorlage": ""}))
    assert "hier die Zahlen" not in ohne and "Nordstadt" in ohne


def test_filter_nur_aktive_stellen(admin_client, aktion):
    a, nord, *_ = aktion
    Ausgabestelle.objects.create(name="Geschlossen", aktiv=False)
    nord.aktiv = False
    nord.save()  # inaktiv, hat aber Teilnahmen: bleibt wählbar
    html = _seite(admin_client, a)
    assert "Geschlossen" not in html and "Nordstadt" in html
    zu = Ausgabestelle.objects.get(name="Geschlossen")
    assert "Geschlossen" in _seite(admin_client, a, stelle=zu.pk)  # gewählt: bleibt sichtbar
