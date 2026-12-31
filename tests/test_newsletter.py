"""Newsletter: eigene Empfängerliste (ADR 0292). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.ausgabe.models import EinladungAbmeldung
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.kunden.models import Haushalt, Person
from apps.mitglieder.models import Mitglied
from apps.newsletter import liste
from apps.newsletter.models import Empfaenger
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["newsletter"]
    t.save()


def kunde(nummer, email, land="", **mehr):
    h = Haushalt.objects.create(kundennummer=nummer, email=email, **mehr)
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Eva",
                          nachname=f"Muster{nummer}", staatsangehoerigkeit=land)  # fmt: skip
    return h


@pytest.fixture
def lage():
    kunde("100", "Eva@Example.org")
    kunde("101", "olena@example.org", land="Ukraine")
    kunde("102", "eva@example.org")  # dieselbe Adresse noch einmal
    kunde("103", "")  # ohne E-Mail
    kunde("104", "weg@example.org", status=Haushalt.Status.BEENDET)
    kunde("105", "nein@example.org")
    EinladungAbmeldung.objects.create(kundennummer="105")
    spender = Adresse.objects.create(vorname="Max", nachname="Probe", email="max@example.org")
    Spende.objects.create(adresse=spender, datum=dt.date(2026, 3, 1), betrag=50, art="geld")
    # Spenderin, die auch Kundin ist
    beides = Adresse.objects.create(vorname="Eva", nachname="Muster", email="eva@example.org")
    Spende.objects.create(adresse=beides, datum=dt.date(2026, 4, 1), betrag=20, art="geld")
    Adresse.objects.create(vorname="Ohne", nachname="Spende", email="ohne@example.org")
    mitglied = Adresse.objects.create(vorname="Mia", nachname="Mitglied", email="mia@example.org")
    Mitglied.objects.create(adresse=mitglied, nummer="M1", eintritt=dt.date(2020, 1, 1))
    frueher = Adresse.objects.create(vorname="Fritz", nachname="Früher", email="fritz@example.org")
    Mitglied.objects.create(adresse=frueher, nummer="M2", eintritt=dt.date(2015, 1, 1),
                            austritt=dt.date(2022, 12, 31))  # fmt: skip


def _zahlen(gruppe):
    return next(z for z in liste.vorschau() if z["gruppe"] == gruppe)


def test_einlesen_nach_vorschau(lage):
    assert [f.email for f in liste.funde("kunde")] == ["eva@example.org", "olena@example.org"]
    assert _zahlen("kunde") | {"titel": ""} == {
        "gruppe": "kunde", "titel": "", "gefunden": 2, "neu": 2, "dazu": 0, "schon": 0,
        "abbestellt": 0,
    }  # fmt: skip
    assert _zahlen("spender")["neu"] == 2 and _zahlen("mitglied")["gefunden"] == 1
    assert not Empfaenger.objects.exists()  # die Vorschau trägt nichts ein

    assert liste.einlesen(["kunde"]) == {"neu": 2, "dazu": 0}
    olena = Empfaenger.objects.get(email="olena@example.org")
    assert olena.kunde and olena.sprache == "uk" and olena.name == "Eva Muster101"
    assert olena.sprache_name == "Ukrainisch"
    # Spender dazu: die Kundin steht nur einmal in der Liste und hat jetzt beide Gruppen
    assert _zahlen("spender") | {"titel": ""} == {
        "gruppe": "spender", "titel": "", "gefunden": 2, "neu": 1, "dazu": 1, "schon": 0,
        "abbestellt": 0,
    }  # fmt: skip
    assert liste.einlesen(["spender", "mitglied"]) == {"neu": 2, "dazu": 1}
    eva = Empfaenger.objects.get(email="eva@example.org")
    assert eva.gruppen == ["Kunden", "Spender"]
    assert Empfaenger.objects.count() == 4
    assert liste.einlesen(["kunde", "spender", "mitglied"]) == {"neu": 0, "dazu": 0}
    assert liste.zahlen() == {"alle": 4, "an": 4, "ab": 0, "kunde": 2, "spender": 2,
                              "mitglied": 1, "ehrenamt": 0, "selbst": 0}  # fmt: skip


def test_abbestellt_bleibt_abbestellt(lage):
    liste.einlesen(["kunde"])
    eva = Empfaenger.objects.get(email="eva@example.org")
    assert liste.abbestellen(eva) and not liste.abbestellen(eva)
    eva.refresh_from_db()
    assert not eva.angemeldet and eva.abbestellt_durch == liste.UEBER_LINK
    assert _zahlen("kunde")["abbestellt"] == 1 and _zahlen("spender")["abbestellt"] == 1
    # das Einlesen merkt sich die neue Gruppe, meldet aber nicht wieder an
    assert liste.einlesen(["kunde", "spender"]) == {"neu": 1, "dazu": 0}
    eva.refresh_from_db()
    assert not eva.angemeldet and eva.spender
    assert liste.anmelden(eva) and eva.angemeldet and eva.abbestellt_am is None


def test_link_zum_abbestellen(client, admin, lage):
    liste.einlesen(["kunde"])
    eva = Empfaenger.objects.get(email="eva@example.org")
    adresse = reverse("newsletter:abbestellen", args=[liste.marke(eva)])
    seite = client.get(adresse)  # ohne Anmeldung; ein bloßer Aufruf ändert nichts
    assert seite.status_code == 200 and "Ja, Newsletter abbestellen" in seite.content.decode()
    assert (
        "eva@example.org" not in seite.content.decode() and "Muster" not in seite.content.decode()
    )
    eva.refresh_from_db()
    assert eva.angemeldet
    assert client.post(adresse).status_code == 302
    eva.refresh_from_db()
    assert not eva.angemeldet and eva.abbestellt_am
    assert "keinen Newsletter mehr" in client.get(adresse).content.decode()
    assert client.get(reverse("newsletter:abbestellen", args=["erfunden"])).status_code == 404
    assert liste.aus_marke(liste.marke(eva) + "x") is None


def test_liste_filtern_aendern_loeschen(admin_client, admin, lage):
    liste.einlesen(["kunde", "spender", "mitglied"])
    eva = Empfaenger.objects.get(email="eva@example.org")
    seite = admin_client.get(reverse("newsletter:liste")).content.decode()
    assert "<strong>4</strong> angemeldet" in seite and "Kunden: 2" in seite
    assert "olena@example.org" in seite and "mia@example.org" in seite

    def gefiltert(**werte):
        # nur die Tabelle – eine Meldung darüber nennt die Adresse auch
        html = admin_client.get(reverse("newsletter:liste"), werte).content.decode()
        return html[html.index('id="ergebnis"') :]

    assert "mia@example.org" not in gefiltert(gruppe="kunde")
    assert "mia@example.org" in gefiltert(q="Mitglied") and "max@" not in gefiltert(q="Mitglied")
    # von Hand abbestellen: steht dann nur noch unter „abbestellt“
    admin_client.post(reverse("newsletter:stand", args=[eva.pk]), {"stand": "ab"})
    eva.refresh_from_db()
    assert not eva.angemeldet and eva.abbestellt_durch == str(admin)
    assert "eva@example.org" not in gefiltert() and "eva@example.org" in gefiltert(stand="ab")
    admin_client.post(reverse("newsletter:stand", args=[eva.pk]), {"stand": "an"})
    assert "eva@example.org" in gefiltert()
    # ändern: Adresse wird klein geschrieben, eine vorhandene nicht doppelt
    daten = {"email": "Eva.Neu@Example.org", "name": "Eva Muster", "kunde": "on", "sprache": ""}
    antwort = admin_client.post(reverse("newsletter:empfaenger", args=[eva.pk]), daten)
    assert antwort.status_code == 302
    eva.refresh_from_db()
    assert eva.email == "eva.neu@example.org" and eva.kunde and not eva.spender
    doppelt = admin_client.post(reverse("newsletter:empfaenger", args=[eva.pk]),
                                {**daten, "email": "MIA@example.org"})  # fmt: skip
    assert "steht schon in der Liste" in doppelt.content.decode()
    # von Hand eintragen
    admin_client.post(reverse("newsletter:empfaenger_neu"),
                      {"email": "neu@example.org", "name": "", "sprache": "tr"})  # fmt: skip
    assert Empfaenger.objects.get(email="neu@example.org").gruppen == []
    assert "neu@example.org" in gefiltert(gruppe="ohne")
    # löschen geht in den Papierkorb
    admin_client.post(reverse("newsletter:loeschen", args=[eva.pk]))
    assert not Empfaenger.objects.filter(pk=eva.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Newsletter-Empfänger").count() == 1


def test_einlesen_seite(admin_client, lage):
    seite = admin_client.get(reverse("newsletter:einlesen")).content.decode()
    assert "Kunden" in seite and "Ehrenamtliche" in seite and "Selbst angemeldet" not in seite
    antwort = admin_client.post(reverse("newsletter:einlesen"), {"gruppe": []}, follow=True)
    assert "mindestens eine Gruppe" in antwort.content.decode() and not Empfaenger.objects.exists()
    antwort = admin_client.post(reverse("newsletter:einlesen"),
                                {"gruppe": ["kunde", "selbst"]}, follow=True)  # fmt: skip
    assert "2 neue Adressen eingetragen" in antwort.content.decode()
    assert Empfaenger.objects.count() == 2


def test_nur_mit_recht_und_modul(anmelden, benutzer_mit_rolle, recht_geben, lage):
    from apps.konten import rollen

    wer = benutzer_mit_rolle("bea", rollen.BUERO)
    c = anmelden(Client(), wer)
    assert c.get(reverse("newsletter:liste")).status_code == 403
    recht_geben(rollen.BUERO, "newsletter.verwalten")
    assert c.get(reverse("newsletter:liste")).status_code == 200
    t = TafelEinstellungen.laden()
    t.module = []
    t.save()
    assert c.get(reverse("newsletter:liste")).status_code == 404


def test_auskunft_nennt_den_eintrag(admin_client, lage, pdf_text):
    liste.einlesen(["kunde"])
    liste.abbestellen(Empfaenger.objects.get(email="eva@example.org"))
    antwort = admin_client.get(reverse("kunden:auskunft", args=["100"]))
    text = pdf_text(antwort)
    assert "Newsletter" in text and f"abbestellt am {timezone.localdate():%d.%m.%Y}" in text
