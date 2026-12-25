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
from apps.mitglieder.models import Mitglied, Tagesordnungspunkt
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


def _punkte():
    """Drei erfundene Punkte für 2027, einer für ein anderes Jahr."""
    punkte = (("Begrüßung", ""), ("Bericht des Vorstands", "Kassenbericht\n\n Aussprache "),
              ("Verschiedenes", ""))  # fmt: skip
    for titel, unter in punkte:
        Tagesordnungspunkt.objects.create(jahr=2027, titel=titel, unterpunkte=unter)
    Tagesordnungspunkt.objects.create(jahr=2026, titel="Altes Jahr")


def test_tagesordnung_des_jahres_in_reihenfolge(admin_client):
    _punkte()
    assert [p.titel for p in versammlung.tagesordnung(2027)] == [
        "Begrüßung", "Bericht des Vorstands", "Verschiedenes",
    ]  # fmt: skip
    assert versammlung.tagesordnung_text(2027) == (
        "1. Begrüßung\n2. Bericht des Vorstands\na) Kassenbericht\nb) Aussprache\n3. Verschiedenes"
    )
    assert versammlung.tagesordnung_text(2025) == ""
    assert [versammlung.buchstabe(i) for i in (0, 25, 26, 27)] == ["a", "z", "aa", "ab"]
    # Ziehen in der Liste: die Reihenfolge gilt danach überall
    pks = [p.pk for p in versammlung.tagesordnung(2027)]
    antwort = admin_client.post(reverse("core:reihenfolge", args=["mitglieder.tagesordnung"]),
                                {"pk": [pks[2], pks[0], pks[1]]})  # fmt: skip
    assert antwort.status_code < 400
    assert versammlung.tagesordnung_text(2027).startswith("1. Verschiedenes\n2. Begrüßung")
    html = admin_client.get(reverse("mitglieder:versammlung"), {"datum": "20.03.2027"})
    html = html.content.decode()
    assert "1. Tagesordnung 2027" in html and "Kassenbericht" in html
    assert "Altes Jahr" not in html and 'name="jahr" value="2027"' in html


def test_punkt_anlegen_aendern_loeschen(admin_client):
    neu = reverse("mitglieder:punkt_neu") + "?datum=2027-03-20"
    assert "Anlegen" in admin_client.get(neu).content.decode()
    antwort = admin_client.post(neu, {"titel": "Wahlen", "unterpunkte": "Vorsitz"})
    assert antwort.url.endswith("?datum=2027-03-20#tagesordnung")
    p = Tagesordnungspunkt.objects.get()
    assert (p.jahr, p.titel, p.unterpunkt_liste) == (2027, "Wahlen", ["Vorsitz"])
    assert admin_client.post(neu, {"titel": ""}).status_code == 200  # ohne Titel: Fehler am Feld
    seite = reverse("mitglieder:punkt", args=[p.pk])
    assert "data-autosave" in admin_client.get(seite).content.decode()
    antwort = admin_client.post(seite + "?datum=2026-01-05", {"titel": "Neuwahlen"})
    assert antwort.url.endswith("?datum=2027-01-01#tagesordnung")  # der Tag passt nicht zum Jahr
    p.refresh_from_db()
    assert (p.titel, p.unterpunkte) == ("Neuwahlen", "")
    admin_client.post(reverse("mitglieder:punkt_loeschen", args=[p.pk]) + "?datum=2027-03-20")
    assert not Tagesordnungspunkt.objects.exists()  # liegt im Papierkorb


def test_tagesordnung_nur_lesen_ohne_recht_zum_bearbeiten(client, anmelden, benutzer_mit_rolle,
                                                         recht_geben):  # fmt: skip
    _punkte()
    konto = benutzer_mit_rolle("helferin", "Verteilung")
    recht_geben("Verteilung", "mitglieder.sehen")
    anmelden(client, konto)
    html = client.get(reverse("mitglieder:versammlung"), {"datum": "2027-03-20"}).content.decode()
    assert "Begrüßung" in html and "Neuer Punkt" not in html and "data-reihenfolge" not in html
    p = Tagesordnungspunkt.objects.first()
    assert client.get(reverse("mitglieder:punkt_neu")).status_code == 403
    assert client.get(reverse("mitglieder:punkt", args=[p.pk])).status_code == 403
    assert client.post(reverse("mitglieder:punkt_loeschen", args=[p.pk])).status_code == 403
    assert Tagesordnungspunkt.objects.filter(pk=p.pk).exists()


def test_platzhalter_tagesordnung_in_der_einladung(admin_client):
    from django.utils import timezone

    from apps.serienbriefe import empfaenger as emp
    from apps.serienbriefe import gestaltung

    _punkte()
    werte = emp.allgemein(2027)
    html = gestaltung.einsetzen("<p>Tagesordnung:</p><p>{tagesordnung}</p>", werte)
    assert "1. Begrüßung<br>2. Bericht des Vorstands<br>a) Kassenbericht" in html
    assert emp.allgemein(2025)["tagesordnung"] == ""
    # Die Einladung geht oft im Vorjahr hinaus: das kommende Jahr lässt sich wählen
    naechstes = timezone.localdate().year + 1
    html = admin_client.get(reverse("serienbriefe:erstellen"), {"jahr": naechstes})
    assert re.search(rf'<option value="{naechstes}"[^>]*selected', html.content.decode())
    html = admin_client.get(reverse("serienbriefe:erstellen")).content.decode()
    assert re.search(rf'<option value="{naechstes - 1}"[^>]*selected', html)


def _zustaende(jahr=2027):
    return [z["zustand"] for z in versammlung.stand(jahr)]


def test_versammlung_schritt_fuer_schritt():
    _punkte()
    assert _zustaende() == ["offen", "offen", "offen"]
    versammlung.schritt(2027, "zurueck")  # vor dem Beginn: nichts
    assert _zustaende() == ["offen", "offen", "offen"]
    versammlung.schritt(2027, "weiter")
    assert _zustaende() == ["aktuell", "offen", "offen"]
    versammlung.schritt(2027, "weiter")
    assert _zustaende() == ["erledigt", "aktuell", "offen"]
    versammlung.schritt(2027, "zurueck")
    assert _zustaende() == ["aktuell", "offen", "offen"]
    versammlung.schritt(2027, "zurueck")  # vom ersten Punkt zurück: noch nicht begonnen
    assert _zustaende() == ["offen", "offen", "offen"]
    letzter = versammlung.tagesordnung(2027)[-1]
    versammlung.schritt(2027, "punkt", letzter.pk)
    assert _zustaende() == ["erledigt", "erledigt", "aktuell"]
    versammlung.schritt(2027, "punkt", 0)  # unbekannter Punkt: nichts
    versammlung.schritt(2027, "unsinn")
    assert _zustaende() == ["erledigt", "erledigt", "aktuell"]
    versammlung.schritt(2027, "weiter")  # nach dem letzten: alles erledigt
    assert _zustaende() == ["erledigt", "erledigt", "erledigt"]
    versammlung.schritt(2027, "weiter")
    assert _zustaende() == ["erledigt", "erledigt", "erledigt"]
    versammlung.schritt(2027, "zurueck")
    assert _zustaende() == ["erledigt", "erledigt", "aktuell"]
    versammlung.schritt(2027, "vorn")
    assert _zustaende() == ["offen", "offen", "offen"]
    assert _zustaende(2026) == ["offen"]  # ein anderes Jahr bleibt für sich
    # Der laufende Punkt wird gelöscht: Die Versammlung steht wieder vor dem Beginn
    versammlung.schritt(2027, "weiter")
    versammlung.tagesordnung(2027)[0].delete()
    assert _zustaende() == ["offen", "offen"]
    versammlung.schritt(2025, "weiter")  # ohne Tagesordnung: nichts
    assert versammlung.stand(2025) == []


def test_seite_zum_durchfuehren(admin_client, client, anmelden, benutzer_mit_rolle, recht_geben):
    _punkte()
    zeigen = reverse("mitglieder:versammlung_zeigen")
    schritt = reverse("mitglieder:versammlung_schritt")
    html = admin_client.get(zeigen, {"jahr": 2027}).content.decode()
    assert html.count("to-offen") == 3 and "Beginnen" in html and "Altes Jahr" not in html
    antwort = admin_client.post(schritt, {"jahr": 2027, "aktion": "weiter"})
    assert antwort.url == zeigen + "?jahr=2027"
    admin_client.post(schritt, {"jahr": 2027, "aktion": "weiter"})
    html = admin_client.get(zeigen, {"jahr": 2027}).content.decode()
    assert html.count("to-erledigt") == 1 and html.count("to-aktuell") == 1
    assert "Weiter" in html and "Kassenbericht" in html
    dritter = versammlung.tagesordnung(2027)[2]
    admin_client.post(schritt, {"jahr": 2027, "aktion": "punkt", "punkt": dritter.pk})
    admin_client.post(schritt, {"jahr": 2027, "aktion": "weiter"})
    html = admin_client.get(zeigen, {"jahr": 2027}).content.decode()
    assert html.count("to-erledigt") == 3 and "Alle Punkte sind erledigt." in html
    leer = admin_client.get(zeigen, {"jahr": 2024}).content.decode()
    assert "noch keine Tagesordnung" in leer and 'id="to-weiter"' not in leer
    assert "Versammlung durchführen" in admin_client.get(
        reverse("mitglieder:versammlung"), {"datum": "2027-03-20"}).content.decode()  # fmt: skip
    # Wer nur sehen darf, schaut zu und steuert nicht
    konto = benutzer_mit_rolle("helferin", "Verteilung")
    recht_geben("Verteilung", "mitglieder.sehen")
    anmelden(client, konto)
    html = client.get(zeigen, {"jahr": 2027}).content.decode()
    assert (
        "Begrüßung" in html
        and 'id="to-weiter"' not in html
        and '<button type="submit" form' not in html
    )
    assert client.post(schritt, {"jahr": 2027, "aktion": "vorn"}).status_code == 403
    assert _zustaende() == ["erledigt", "erledigt", "erledigt"]


def test_tagesordnung_auf_anderem_bildschirm(admin, client, mitglieder):
    """Ohne Anmeldung, nur mit dem Code: die Punkte mit ihrem Stand, keine Namen, keine Knöpfe."""
    from apps.core import bildschirmlink

    _punkte()
    versammlung.schritt(2027, "weiter")
    inhalt = module.monitorinhalte()["mitglieder.tagesordnung"]
    assert inhalt.zurueck({"jahr": "2027"}).endswith("/zeigen/?jahr=2027")
    b = bildschirmlink.starten(inhalt, {"jahr": "2027"}, 60, admin)
    html = client.get(reverse("core:bildschirm", args=[b.code])).content.decode()
    assert "Begrüßung" in html and html.count("to-aktuell") == 1 and "data-folgen=" in html
    assert "fb-leiste" not in html and "Probe" not in html and "<form" not in html
    # ohne Jahr im Link: das laufende Jahr (dort gibt es keine Punkte)
    Tagesordnungspunkt.objects.filter(jahr=2026).delete()
    b = bildschirmlink.starten(inhalt, {}, 60, admin)
    html = client.get(reverse("core:bildschirm", args=[b.code])).content.decode()
    assert "Begrüßung" not in html
