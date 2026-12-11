"""Kontoumsätze: Ist die Kategorie einmal gesetzt, steht sie in der Liste als Text (wie „Spende“)
und nicht mehr als Auswahl – ändern nur über „ändern“. Löschen ebenfalls nur auf der Seite des
Umsatzes. Alle Daten sind erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core.models import PapierkorbEintrag, TafelEinstellungen

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def miete():
    return Kategorie.objects.create(name="Miete Muster")


def _umsatz(nr, **mehr):
    return Umsatz.objects.create(
        schluessel=f"u{nr}", datum=TAG, betrag=D("-107.10"), name="Hausverwaltung Muster",
        zweck=f"Miete Lager {nr}", konto_name="Girokonto", stand="uebergangen", **mehr,
    )  # fmt: skip


def _zeile(html, zweck):
    return html[html.index(zweck) :].split("</tr>")[0]


def test_ohne_kategorie_auswahl_mit_kategorie_text(admin_client, miete):
    offen, fest = _umsatz(1), _umsatz(2, kategorie=miete)
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    z_offen, z_fest = _zeile(html, "Miete Lager 1"), _zeile(html, "Miete Lager 2")
    assert reverse("bank:kategorie_setzen", args=[offen.pk]) in z_offen and "<select" in z_offen
    assert reverse("bank:kategorie_setzen", args=[fest.pk]) not in z_fest
    assert "<select" not in z_fest
    assert '<span class="kategorie-fest">Miete Muster</span>' in z_fest
    # ändern geht weiter über die Seite des Umsatzes
    aendern = reverse("bank:umsatz_aendern", args=[fest.pk])
    assert aendern in z_fest
    seite = admin_client.get(aendern).content.decode()
    assert reverse("bank:kategorie_setzen", args=[fest.pk]) in seite and "selected" in seite


def test_gelernte_kategorie_bleibt_gekennzeichnet(admin_client, miete):
    _umsatz(3, kategorie=miete, kategorie_gelernt=True)
    z = _zeile(admin_client.get(LISTE, {"stand": "alle"}).content.decode(), "Miete Lager 3")
    assert "kategorie-fest" in z and ">gelernt</span>" in z and "<select" not in z


def test_loeschen_nur_auf_der_seite_des_umsatzes(admin_client, miete):
    u = _umsatz(4, kategorie=miete)
    weg = reverse("bank:umsatz_loeschen", args=[u.pk])
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    assert weg not in html and "löschen</button>" not in html
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[u.pk])).content.decode()
    assert weg in seite and "In den Papierkorb legen" in seite
    admin_client.post(weg, {"zurueck": LISTE})
    assert not Umsatz.objects.exists() and PapierkorbEintrag.objects.count() == 1


def test_von_hand_gebuchtes_loeschen_auf_der_buchungsseite(admin_client):
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse Muster")
    u = Umsatz.objects.create(schluessel="h1", datum=TAG, betrag=D("-5.00"), name="Postfiliale",
                              zweck="Briefmarken", konto=kasse, von_hand=True,
                              stand="uebergangen")  # fmt: skip
    weg = reverse("bank:umsatz_loeschen", args=[u.pk])
    html = admin_client.get(LISTE, {"stand": "alle", "konto": kasse.pk}).content.decode()
    assert "Briefmarken" in html and weg not in html
    seite = admin_client.get(reverse("bank:kasse_buchung_aendern", args=[u.pk])).content.decode()
    assert weg in seite
    antwort = admin_client.post(weg, {"zurueck": f"{LISTE}?stand=alle&konto={kasse.pk}"})
    assert antwort.url == f"{LISTE}?stand=alle&konto={kasse.pk}"
    assert not Umsatz.objects.exists()


def test_mit_spende_kein_loeschen_angeboten(admin_client):
    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende

    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    s = Spende.objects.create(art="geld", adresse=a, datum=TAG, betrag=D("50"))
    u = Umsatz.objects.create(schluessel="s1", datum=TAG, betrag=D("50"), name="Erika Beispiel",
                              zweck="Spende", stand="spende", spende=s)  # fmt: skip
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[u.pk])).content.decode()
    assert reverse("bank:umsatz_loeschen", args=[u.pk]) not in seite


def test_kategorien_stehen_nur_einmal_auf_der_seite(admin_client, miete):
    """Die Auswahl je Zeile ist leer; die Kategorien stehen einmal als Vorlage auf der Seite und
    kommen erst beim Antippen ins Feld (static/js/auswahl_nachladen.js) – sonst wird die Liste bei
    großen Konten riesig."""
    for nr in range(1, 4):
        _umsatz(nr)
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    assert html.count('data-optionen="bank-kategorien"') == 4  # drei Zeilen + Leiste unten
    assert html.count(">Miete Muster</option>") == 2  # Filter oben und die Vorlage, nicht je Zeile
    assert '<template id="bank-kategorien">' in html


def test_alle_zeigt_hoechstens_tausend(admin_client):
    from apps.bank import views

    assert views.ALLE_HOECHSTENS == 1000
    Umsatz.objects.bulk_create([
        Umsatz(schluessel=f"v{nr}", datum=TAG, betrag=D("1.00"), name="Muster",
               konto_name="Girokonto", stand="uebergangen")
        for nr in range(1001)
    ])  # fmt: skip
    antwort = admin_client.get(LISTE, {"stand": "alle", "zeilen": "alle"})
    assert len(antwort.context["seite"]) == 1000 and antwort.context["seite"].has_next()


def test_neue_kategorie_aus_der_auswahl(admin_client):
    """``bank:kategorie_neu`` legt an, was im Suchfeld getippt wurde, und antwortet mit Wert und
    Text für das Auswahlfeld; „Ober › Unter“ wird eine Unterkategorie. Fehler kommen als Satz."""
    adresse = reverse("bank:kategorie_neu")
    assert admin_client.get(adresse).status_code == 405
    antwort = admin_client.post(adresse, {"name": "  Reifen   Muster "})
    neu = Kategorie.objects.get(name="Reifen Muster")
    assert antwort.json() == {"wert": str(neu.pk), "text": "Reifen Muster"}
    assert neu.aktiv and neu.ober is None

    for text in ("reifen muster › Winter", "REIFEN MUSTER > Sommer"):
        antwort = admin_client.post(adresse, {"name": text})
        assert antwort.status_code == 200 and antwort.json()["text"].startswith("Reifen Muster › ")
    assert set(neu.unter.values_list("name", flat=True)) == {"Winter", "Sommer"}

    for text, grund in (
        ("reifen muster", "gibt es schon"),
        ("", "Bitte einen Namen"),
        ("a > b > c", "Bitte einen Namen"),
        ("Unbekannt > Neu", "„Unbekannt“ gibt es nicht"),
        ("Winter > Unter", "gibt es nicht"),  # eine Unterkategorie hat selbst keine
    ):
        antwort = admin_client.post(adresse, {"name": text})
        assert "wert" not in antwort.json() and grund in antwort.json()["fehler"], text
    assert Kategorie.objects.filter(name__in=["Neu", "Unter", "c"]).count() == 0
