"""Rollen und Rechte (ADR 0033). Alle Daten sind erfunden."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.konten import rechte, rollen, verwaltung
from apps.konten.models import Rolle

pytestmark = pytest.mark.django_db


def rolle(name):
    return Rolle.objects.get(gruppe__name=name)


def test_katalog_eindeutig_und_vorgaben_gueltig():
    codes = [r.code for r in rechte.KATALOG]
    assert len(codes) == len(set(codes))
    for name, liste in rechte.VORGABEN.items():
        assert set(liste) <= rechte.ALLE, name
    assert set(rolle("Büro").rechte) == set(rechte.VORGABEN["Büro"])
    assert set(rolle("Ausgabestelle").rechte) == set(rechte.VORGABEN["Ausgabestelle"])


def test_rolle_aufnahme_mitgeliefert():
    """Die mitgelieferte Rolle „Aufnahme" hat genau die Rechte für Neuaufnahmen (Anträge in den
    Kundenstamm) und verlangt Zwei-Faktor."""
    r = rolle("Aufnahme")
    assert set(r.rechte) == {
        "antraege.sehen",
        "antraege.bearbeiten",
        "antraege.aufnehmen",
        "kunden.liste",
        "kunden.ansehen",
        "kunden.ausweis",
        "kalender.mein",  # Mein Kalender bekommt jede Rolle von Personen (kalender/0007)
    }
    assert r.zwei_faktor_pflicht and r.reihenfolge == 15


def test_rolle_aufnahme_zugriff(client, admin, benutzer_mit_rolle, anmelden):
    """Mit der Rolle Aufnahme kommt man an die Anträge, aber nicht an fremde Bereiche.
    (``admin`` sorgt dafür, dass die Einrichtung abgeschlossen ist.)"""
    anmelden(client, benutzer_mit_rolle("ayse", "Aufnahme"))
    assert client.get(reverse("antraege:liste")).status_code == 200  # darf Anträge sehen
    assert client.get(reverse("konten:rollen")).status_code == 403  # keine Rollenverwaltung


def test_rechte_von(admin, benutzer_mit_rolle):
    assert rollen.rechte_von(admin) == rechte.ALLE
    nur_admin_gruppe = benutzer_mit_rolle("ada", rollen.ADMIN)
    assert rollen.rechte_von(nur_admin_gruppe) == rechte.ALLE
    zwei = benutzer_mit_rolle("zwei", rollen.AUSGABESTELLE, rollen.PERSONAL)
    assert "personal.sehen" in rollen.rechte_von(zwei) and "einlass.nutzen" in rollen.rechte_von(
        zwei
    )
    assert not rollen.hat_recht(zwei, "kunden.bearbeiten")
    with pytest.raises(ValueError, match="Unbekannte Rechte"):
        rollen.hat_recht(zwei, "gibt.es.nicht")
    with pytest.raises(ValueError, match="Unbekannte Rechte"):
        rollen.recht_erforderlich("gibt.es.nicht")


def test_gruppe_bekommt_automatisch_eine_rolle():
    g = Group.objects.create(name="Lager")
    assert Rolle.objects.get(gruppe=g).rechte == []


def test_neue_rolle_mit_einzelnen_rechten(client, admin_client, benutzer_mit_rolle, anmelden):
    seite = admin_client.get(reverse("konten:rolle_neu")).content.decode()
    assert "Kundenliste und Suche" in seite and "Einlass und Kasse" in seite
    antwort = admin_client.post(reverse("konten:rolle_neu"), {
        "name": "Telefondienst", "beschreibung": "Auskünfte am Telefon", "reihenfolge": "70",
        "rechte": ["kunden.liste", "kunden.ansehen", "kunden.kontakt"],
    })  # fmt: skip
    assert antwort.status_code == 302
    r = rolle("Telefondienst")
    assert r.rechte == ["kunden.liste", "kunden.ansehen", "kunden.kontakt"]
    assert not r.zwei_faktor_pflicht
    assert "Telefondienst" in admin_client.get(reverse("konten:rollen")).content.decode()

    anmelden(client, benutzer_mit_rolle("tom", "Telefondienst"))  # derselbe Client
    start = client.get("/").content.decode()
    assert "Kunden einsehen" in start and "Einlass</a>" not in start
    assert client.get(reverse("kunden:uebersicht")).status_code == 200
    assert client.get(reverse("ausgabe:empfang")).status_code == 403
    assert client.get(reverse("konten:rollen")).status_code == 403


def test_doppelter_name_und_admin_name(admin_client):
    for name in ("Büro", "büro", "admin"):
        antwort = admin_client.post(reverse("konten:rolle_neu"), {"name": name, "reihenfolge": "1"})
        assert antwort.status_code == 200, name
        assert "Rolle" in antwort.content.decode() or "vorbehalten" in antwort.content.decode()


def test_admin_rolle_geschuetzt(admin_client):
    admin_rolle = rolle(rollen.ADMIN)
    seite = admin_client.get(reverse("konten:rolle", args=[admin_rolle.pk])).content.decode()
    assert "immer <strong>alle Rechte</strong>" in seite
    admin_client.post(reverse("konten:rolle", args=[admin_rolle.pk]), {
        "name": "Chef", "beschreibung": "Leitung", "reihenfolge": "0", "zwei_faktor_pflicht": "on",
    })  # fmt: skip
    admin_rolle.refresh_from_db()
    assert admin_rolle.name == rollen.ADMIN and admin_rolle.beschreibung == "Leitung"
    assert (
        admin_client.post(reverse("konten:rolle_loeschen", args=[admin_rolle.pk])).status_code
        == 403
    )


def test_rolle_loeschen(admin_client, benutzer_mit_rolle):
    k = benutzer_mit_rolle("kim", rollen.KIOSK)
    admin_client.post(reverse("konten:rolle_loeschen", args=[rolle(rollen.KIOSK).pk]))
    assert not Group.objects.filter(name=rollen.KIOSK).exists()
    assert not k.groups.exists()


def test_nicht_admin_gibt_nur_eigene_rechte_weiter(client, benutzer_mit_rolle, anmelden, admin,
                                                    recht_geben):  # fmt: skip
    recht_geben(rollen.BUERO, "einstellungen.rollen", "mitarbeitende.verwalten")
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    personal = rolle(rollen.PERSONAL)
    seite = client.get(reverse("konten:rolle", args=[personal.pk])).content.decode()
    assert "recht-fremd" in seite  # Personal-Rechte hat das Büro nicht: grau, unveränderbar
    client.post(reverse("konten:rolle", args=[personal.pk]), {
        "name": rollen.PERSONAL, "reihenfolge": "60", "rechte": ["kunden.liste"],
    })  # fmt: skip
    personal.refresh_from_db()
    # „Mein Kalender“ (kalender/0007) hat das Büro selbst nicht abgewählt – es bleibt
    assert set(personal.rechte) == {
        "kunden.liste", "personal.sehen", "einstellungen.arbeitszeit", "kalender.mein"
    }  # fmt: skip
    # Rechte, die man nicht hat, lassen sich auch über das Formular nicht einschmuggeln
    client.post(reverse("konten:rolle", args=[rolle(rollen.KIOSK).pk]), {
        "name": rollen.KIOSK, "reihenfolge": "30", "rechte": ["system.status"],
    })  # fmt: skip
    assert rolle(rollen.KIOSK).rechte == []
    # Rollen mit fremden Rechten weder löschen noch vergeben
    client.post(reverse("konten:rolle_loeschen", args=[personal.pk]))
    assert Rolle.objects.filter(pk=personal.pk).exists()
    berta = Group.objects.get(name=rollen.BUERO).user_set.get()
    assert rollen.PERSONAL not in verwaltung.vergebbare_rollen(berta)
    assert rollen.ADMIN not in verwaltung.vergebbare_rollen(berta)
    assert rollen.KIOSK in verwaltung.vergebbare_rollen(berta)
    admin_rolle = rolle(rollen.ADMIN)
    assert client.get(reverse("konten:rolle", args=[admin_rolle.pk])).status_code == 403


def test_nicht_vergebbare_rolle_bleibt_beim_bearbeiten(benutzer_mit_rolle, recht_geben):
    recht_geben(rollen.BUERO, "mitarbeitende.verwalten")
    berta = benutzer_mit_rolle("berta", rollen.BUERO)
    paula = benutzer_mit_rolle("paula", rollen.PERSONAL, rollen.KIOSK)
    verwaltung.bearbeiten(berta, paula, [rollen.AUSGABESTELLE])
    namen = set(paula.groups.values_list("name", flat=True))
    assert namen == {rollen.PERSONAL, rollen.AUSGABESTELLE}


def test_pflichten_aus_der_rolle(benutzer_mit_rolle):
    from apps.konten import personal
    from apps.konten.models import PersonalEinstellungen

    PersonalEinstellungen.laden()
    PersonalEinstellungen.objects.update(fs_pruefung_monate=6)
    g = Group.objects.create(name="Kurier")
    Rolle.objects.filter(gruppe=g).update(braucht_fuehrerschein=True)
    benutzer_mit_rolle("karl", "Kurier")
    texte = [f.was for f in personal.faelligkeiten()]
    assert "Führerschein ansehen" in texte


def test_vorgaben_wiederherstellen():
    Rolle.objects.filter(gruppe__name=rollen.BUERO).update(rechte=[])
    rollen.vorgaben_wiederherstellen()
    assert set(rolle(rollen.BUERO).rechte) == set(rechte.VORGABEN["Büro"])


def test_admin_rolle_fuer_admins_verlinkt(admin_client):
    seite = admin_client.get(reverse("konten:rollen")).content.decode()
    assert f'href="{reverse("konten:rolle", args=[rolle(rollen.ADMIN).pk])}"' in seite


def test_rolle_personalverwaltung_umbenannt(admin_client, admin):
    """Die Rolle für Verträge und Stunden heißt „Personalverwaltung“, nicht mehr „Angestellte“ –
    der alte Name wurde mit der Beschäftigung „angestellt“ verwechselt. Die Migration benennt nur
    um; Rechte und Zuordnungen bleiben."""
    import importlib

    from django.apps import apps as django_apps
    from django.contrib.auth.models import Group

    assert rollen.PERSONAL == "Personalverwaltung"
    assert Group.objects.filter(name="Personalverwaltung").exists()
    assert not Group.objects.filter(name="Angestellte").exists()
    modul = importlib.import_module("apps.konten.migrations.0045_rolle_personalverwaltung")
    gruppe = Group.objects.get(name="Personalverwaltung")
    admin.groups.add(gruppe)
    modul.zurueck(django_apps, None)
    gruppe.refresh_from_db()
    assert gruppe.name == "Angestellte"
    modul.umbenennen(django_apps, None)
    gruppe.refresh_from_db()
    assert gruppe.name == "Personalverwaltung" and admin.groups.filter(pk=gruppe.pk).exists()
    assert "personal.sehen" in gruppe.rolle.rechte


def test_zwei_faktor_pflicht_einer_rolle_aendert_nur_wer_alle_rechte_hat():
    """Wer Rollen verwaltet, aber nicht alle Rechte hat, kann die Zwei-Faktor-Pflicht einer
    Rolle nicht abschalten."""
    from apps.konten import rechte as katalog
    from apps.konten.models import Rolle
    from apps.konten.views_rollen import RolleForm

    rolle = Rolle.objects.filter(zwei_faktor_pflicht=True).first()
    assert (
        RolleForm(instance=rolle, eigene={"einstellungen.rollen"})
        .fields["zwei_faktor_pflicht"]
        .disabled
    )
    assert (
        not RolleForm(instance=rolle, eigene=set(katalog.ALLE))
        .fields["zwei_faktor_pflicht"]
        .disabled
    )


# --- Wer darf was? (die Rechte von der anderen Seite) ---------------------------------------------


def test_wer_darf_was_zeigt_rollen_und_personen(admin_client, admin, benutzer_mit_rolle,
                                                recht_geben):  # fmt: skip
    from django.urls import reverse

    from apps.konten import views_rollen

    recht_geben(rollen.BUERO, "spenden.erfassen")
    berta = benutzer_mit_rolle("berta", rollen.BUERO)
    berta.first_name, berta.last_name = "Berta", "Büro"
    berta.save()
    gesperrt = benutzer_mit_rolle("gustav", rollen.BUERO)
    gesperrt.is_active = False
    gesperrt.save()
    zeilen = {z["recht"].code: z for b in views_rollen.wer_darf_was() for z in b["zeilen"]}
    spenden = zeilen["spenden.erfassen"]
    assert [r.name for r in spenden["rollen"]] == [rollen.BUERO]
    assert spenden["konten"] == [berta]  # ohne den Admin, ohne das gesperrte Konto
    # ein Recht, das keine Rolle hat: nur die Admins
    assert zeilen["einstellungen.rollen"]["rollen"] == []
    assert zeilen["einstellungen.rollen"]["konten"] == []
    seite = reverse("konten:wer_darf")
    html = admin_client.get(seite).content.decode()
    assert "Berta Büro" in html and "gustav" not in html and "nur Admin" in html
    assert "Admins dürfen immer alles" in html and "chefin" in html
    # Suche nach einem Wort aus dem Recht
    html = admin_client.get(seite + "?q=zuwendungsbestätigungen").content.decode()
    assert "Zuwendungsbestätigungen ausstellen" in html and "Adressen löschen" not in html
    assert "Kein Recht gefunden" in admin_client.get(seite + "?q=gibtesnicht").content.decode()
    assert seite in admin_client.get(reverse("konten:rollen")).content.decode()


def test_wer_darf_was_nur_mit_recht_und_ohne_ausgeschaltete_module(client, anmelden,
                                                                   benutzer_mit_rolle):  # fmt: skip
    from django.urls import reverse

    from apps.konten import views_rollen

    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert client.get(reverse("konten:wer_darf")).status_code == 403
    codes = {z["recht"].code for b in views_rollen.wer_darf_was() for z in b["zeilen"]}
    assert "bank.umsaetze" not in codes  # das Modul ist nicht eingeschaltet
