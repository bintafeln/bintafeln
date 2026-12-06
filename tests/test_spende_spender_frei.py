"""Spende erfassen: Spender frei eingeben, bintafeln sucht ihn im Adressbuch und legt ihn sonst neu
an."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.spenden import spender
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db


def _daten(**mehr):
    return {"art": "geld", "datum": "05.01.2026", "betrag": "20,00",
            "zahlungsweg": "Überweisung"} | mehr  # fmt: skip


@pytest.fixture
def erika():
    return Adresse.objects.create(
        art="person", vorname="Erika", nachname="Musterfrau", strasse="Lindenweg 2",
        plz="12345", ort="Musterstadt",
    )  # fmt: skip


def test_vorschlaege_beim_tippen(admin_client, erika):
    Adresse.objects.create(art="organisation", organisation="Beispiel GmbH")
    url = reverse("spenden:spender_namen")
    html = admin_client.get(url, {"spender": "muster"}).content.decode()
    assert 'data-wert="Erika Musterfrau"' in html and f'data-pk="{erika.pk}"' in html
    assert "Beispiel GmbH" not in html
    assert f"Lindenweg 2, 12345 Musterstadt · Nr. {erika.nummer}" in html
    assert admin_client.get(url, {"spender": "mu"}).content == b""  # erst ab drei Zeichen
    assert admin_client.get(url, {"spender": "xyz"}).content == b""
    seite = admin_client.get(reverse("spenden:neu")).content.decode()
    assert 'hx-sync="this:replace"' in seite and 'data-vorschlaege="id_spender"' in seite
    assert "list=" not in seite.split('id="id_spender"')[0].rsplit("<input", 1)[1]


def test_vorschlag_waehlen(admin_client, erika):
    # gleicher Name zweimal: der angeklickte Vorschlag (verstecktes Feld) entscheidet
    Adresse.objects.create(art="person", vorname="Erika", nachname="Musterfrau", ort="Anderswo")
    admin_client.post(reverse("spenden:neu"), _daten(spender="Erika Musterfrau", adresse=erika.pk))
    assert Spende.objects.get().adresse == erika


def test_mitglied_ohne_adressnummer(admin_client):
    from apps.mitglieder.models import Mitglied

    a = Adresse(art="person", vorname="Max", nachname="Musterknabe", ort="Musterstadt")
    a.als_mitglied = True
    a.save()
    Mitglied.objects.create(adresse=a, nummer="17", eintritt=dt.date(2020, 1, 1))
    assert a.nummer is None and spender.zusatz(a) == "Musterstadt · Nr. 17"
    html = admin_client.get(reverse("spenden:spender_namen"), {"spender": "knabe"}).content
    assert b"None" not in html and "Musterstadt · Nr. 17".encode() in html
    admin_client.post(reverse("spenden:neu"), _daten(spender="Max Musterknabe", adresse=a.pk))
    assert Spende.objects.get().adresse == a and Adresse.objects.count() == 1


def test_anderer_name_als_gewaehlt_zaehlt(admin_client, erika):
    # nach der Auswahl weitergetippt: der Name entscheidet, nicht die alte Auswahl
    admin_client.post(reverse("spenden:neu"), _daten(spender="Max Musterknabe", adresse=erika.pk))
    assert Spende.objects.get().adresse.nachname == "Musterknabe"


def test_name_genau_einmal_im_adressbuch(admin_client, erika):
    admin_client.post(reverse("spenden:neu"), _daten(spender=" erika  MUSTERFRAU "))
    assert Spende.objects.get().adresse == erika and Adresse.objects.count() == 1


def test_gleiche_namen_brauchen_einen_vorschlag(admin_client, erika):
    Adresse.objects.create(art="person", vorname="Erika", nachname="Musterfrau", ort="Anderswo")
    html = admin_client.post(reverse("spenden:neu"), _daten(spender="Erika Musterfrau"))
    assert "heißen 2 Adressen so" in html.content.decode() and not Spende.objects.exists()


def test_unbekannter_name_wird_neu_angelegt(admin_client, erika):
    antwort = admin_client.post(reverse("spenden:neu"), _daten(spender="Musterknabe, Max"))
    neu = Adresse.objects.get(nachname="Musterknabe")
    assert neu.vorname == "Max" and neu.art == "person" and neu.geaendert_von == "chefin"
    assert Spende.objects.get().adresse == neu
    assert antwort.url == reverse("adressen:adresse", args=[neu.pk])
    admin_client.post(reverse("spenden:neu"), _daten(spender="Musterverein e. V."))
    org = Adresse.objects.get(organisation="Musterverein e. V.")
    assert org.art == "organisation"


def test_ohne_spender_fehler(admin_client):
    html = admin_client.post(reverse("spenden:neu"), _daten(spender="  ")).content.decode()
    assert "Bitte den Spender angeben." in html and not Adresse.objects.exists()


def test_aendern_behaelt_und_wechselt_den_spender(admin_client, erika):
    s = Spende.objects.create(art="geld", adresse=erika, datum=dt.date(2026, 1, 5), betrag=20)
    url = reverse("spenden:bearbeiten", args=[s.pk])
    seite = admin_client.get(url).content.decode()
    assert 'value="Erika Musterfrau"' in seite and "✓ Im Adressbuch: <span>Lindenweg 2" in seite
    daten = _daten(adresse=erika.pk, spender="Erika Musterfrau", betrag="30,00")
    admin_client.post(url, daten)
    s.refresh_from_db()
    assert s.adresse == erika and s.betrag == 30
    admin_client.post(url, daten | {"spender": "Max Musterknabe"})
    s.refresh_from_db()
    assert s.adresse.name == "Max Musterknabe" and Adresse.objects.count() == 2


def test_vorschlaege_nur_mit_recht(client, anmelden, django_user_model):
    benutzer = django_user_model.objects.create_user("ohne", password="x")
    anmelden(client, benutzer)
    assert client.get(reverse("spenden:spender_namen"), {"spender": "muster"}).status_code == 403


def test_nach_dem_erfassen_zur_bestaetigung(admin_client, erika):
    from apps.spenden.models import SpendenEinstellungen

    seite = admin_client.get(reverse("spenden:neu")).content.decode()
    assert "Speichern und Bestätigung drucken/verschicken" in seite
    # ohne Angaben der Tafel geht es nicht: Seite der Spende mit dem Grund
    daten = _daten(adresse=erika.pk, bestaetigung="1")
    antwort = admin_client.post(reverse("spenden:neu"), daten, follow=True)
    s = Spende.objects.get()
    assert antwort.redirect_chain[-1][0] == reverse("spenden:bearbeiten", args=[s.pk])
    assert "Keine Zuwendungsbestätigung: Für Zuwendungsbestätigungen fehlen" in (
        antwort.content.decode()
    )
    e = SpendenEinstellungen.laden()
    e.zwecke, e.finanzamt, e.steuernummer = "mildtätiger Zwecke", "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.save()
    antwort = admin_client.post(reverse("spenden:neu"), _daten(adresse=erika.pk, bestaetigung="1"))
    neu = Spende.objects.latest("pk")
    assert antwort.url == reverse("spenden:versenden", args=[neu.pk])


def test_knopf_nur_mit_recht_bestaetigen(client, anmelden, benutzer_mit_rolle, recht_geben,
                                         recht_nehmen, erika):  # fmt: skip
    from apps.konten import rollen

    recht_geben(rollen.BUERO, "spenden.erfassen")
    recht_nehmen(rollen.BUERO, "spenden.bestaetigen")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    seite = client.get(reverse("spenden:neu")).content.decode()
    assert "Bestätigung drucken/verschicken" not in seite
    antwort = client.post(reverse("spenden:neu"), _daten(adresse=erika.pk, bestaetigung="1"))
    assert antwort.url == reverse("adressen:adresse", args=[erika.pk])


def test_abbrechen_behaelt_die_spende(admin_client, erika):
    from apps.spenden.models import SpendenEinstellungen

    e = SpendenEinstellungen.laden()
    e.zwecke, e.finanzamt, e.steuernummer = "mildtätiger Zwecke", "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.save()
    antwort = admin_client.post(reverse("spenden:neu"), _daten(adresse=erika.pk, bestaetigung="1"))
    s = Spende.objects.get()
    seite = admin_client.get(antwort.url).content.decode()
    assert "Die Spende ist gespeichert" in seite and "Zurück zur Eingabe der Spende" in seite
    eingabe = reverse("spenden:bearbeiten", args=[s.pk])
    assert f'href="{eingabe}?versand=abgebrochen">Abbrechen, Spende behalten' in seite
    zurueck = admin_client.get(eingabe, {"versand": "abgebrochen"}).content.decode()
    assert "eine Zuwendungsbestätigung wurde nicht ausgestellt" in zurueck
    assert 'value="20,00"' in zurueck and Spende.objects.filter(pk=s.pk, bestaetigung=None).exists()


def test_nach_dem_loeschen_zur_spendenliste(admin_client, erika):
    admin_client.post(reverse("spenden:neu"), _daten(adresse=erika.pk))
    s = Spende.objects.get()
    antwort = admin_client.post(reverse("spenden:loeschen", args=[s.pk]))
    assert antwort.url == reverse("spenden:liste") and not Spende.objects.exists()
