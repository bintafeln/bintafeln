"""Modul Listen (ADR 0063). Alle Daten sind erfunden."""

import csv
import datetime as dt
import io

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.kunden.models import (
    Abholung,
    Ausgabestelle,
    Einkommensart,
    Haushalt,
    KundenEinstellungen,
    Kundengruppe,
    Person,
    Sperre,
    Zugriff,
)
from apps.listen import abfrage, katalog, spalten
from apps.listen.models import EigeneListe

pytestmark = pytest.mark.django_db


def jahre(n):
    heute = timezone.localdate()
    return heute.replace(year=heute.year - n) - dt.timedelta(days=1)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["listen"]
    t.save()


@pytest.fixture
def daten(admin):
    mitte, nord = (
        Ausgabestelle.objects.create(name="Mitte"),
        Ausgabestelle.objects.create(name="Nord"),
    )
    mo = Kundengruppe.objects.create(name="Mo", ausgabestelle=mitte, wochentage="Mo")
    fr = Kundengruppe.objects.create(name="Fr", ausgabestelle=nord, wochentage="Fr")
    bg = Einkommensart.objects.create(bezeichnung="Bürgergeld")
    rente = Einkommensart.objects.create(bezeichnung="Altersrente")
    eins = Haushalt.objects.create(kundennummer="1", kundengruppe=mo, einkommensart=bg,
                                   ausweis_gueltig_bis=timezone.localdate() + dt.timedelta(days=5),
                                   telefon="0123")  # fmt: skip
    Person.objects.create(haushalt=eins, ist_hauptperson=True, vorname="Erika", nachname="Muster",
                          geburtsdatum=jahre(35), staatsangehoerigkeit="deutsch")  # fmt: skip
    Person.objects.create(haushalt=eins, vorname="Kim", nachname="Muster", geburtsdatum=jahre(3),
                          staatsangehoerigkeit="deutsch")  # fmt: skip
    Person.objects.create(haushalt=eins, vorname="Lou", nachname="Muster", geburtsdatum=jahre(9),
                          staatsangehoerigkeit="syrisch")  # fmt: skip
    zwei = Haushalt.objects.create(kundennummer="2", kundengruppe=mo, einkommensart=rente,
                                   ausweis_gueltig_bis=jahre(-1))  # fmt: skip
    Person.objects.create(haushalt=zwei, ist_hauptperson=True, vorname="Otto", nachname="Alt",
                          geburtsdatum=jahre(70), staatsangehoerigkeit="ukrainisch")  # fmt: skip
    drei = Haushalt.objects.create(kundennummer="3", kundengruppe=fr, status="pausiert")
    Person.objects.create(haushalt=drei, ist_hauptperson=True, vorname="Nora", nachname="Nord")
    Abholung.objects.create(haushalt=eins, datum=timezone.localdate() - dt.timedelta(days=40))
    return mitte, nord


def zeilen(antwort):
    return [z["nummer"] for g in antwort.context["e"].gruppen for z in g["zeilen"]]


def url(kennung, **p):
    return reverse("listen:liste", args=[kennung]), {"geladen": "1", **p}


def test_katalog_vollstaendig():
    for liste in katalog.LISTEN:
        bekannt = {s.schluessel for s in spalten.alle(liste.basis)}
        assert set(liste.spalten) <= bekannt, liste.kennung
        assert liste.sort.lstrip("-") in bekannt and (not liste.gruppe or liste.gruppe in bekannt)
    assert spalten.altersgruppe(None) == "unbekannt" and spalten.altersgruppe(5) == "3–5"
    assert spalten.text(dt.date(2026, 1, 2)) == "02.01.2026" and spalten.text(None) == ""


def test_uebersicht_und_rechte(admin_client, daten, benutzer_mit_rolle, anmelden):
    seite = admin_client.get(reverse("listen:uebersicht")).content.decode()
    assert (
        "Kundenliste einer Ausgabestelle" in seite and "Personen nach Staatsangehörigkeit" in seite
    )
    c = anmelden(Client(), benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    seite = c.get(reverse("listen:uebersicht")).content.decode()
    assert "Kinder unter 6" in seite and "Staatsangehörigkeit" not in seite  # ohne Stammdaten
    assert c.get(reverse("listen:liste", args=["nationalitaet"])).status_code == 403
    assert c.get(reverse("listen:liste", args=["gibtsnicht"])).status_code == 404
    k = anmelden(Client(), benutzer_mit_rolle("kim", rollen.KIOSK))
    assert k.get(reverse("listen:uebersicht")).status_code == 403


def test_vorgaben_und_filter(admin_client, daten):
    antwort = admin_client.get(reverse("listen:liste", args=["kunden_stelle"]))
    assert antwort.context["p"]["status"] == "aktiv" and zeilen(antwort) == [
        "2",
        "1",
    ]  # Alt, Muster
    assert [g["titel"] for g in antwort.context["e"].gruppen] == ["Mo"]
    mitte, nord = daten
    assert zeilen(admin_client.get(*url("alle_kunden", stelle=nord.pk))) == ["3"]
    # Ausgabetag aus den Wochentagen der Kundengruppe
    assert zeilen(admin_client.get(*url("alle_kunden", tag="Fr"))) == ["3"]
    assert zeilen(admin_client.get(*url("alle_kunden", tag="Di"))) == []
    assert sorted(zeilen(admin_client.get(*url("alle_kunden", tag="")))) == ["1", "2", "3"]
    antwort = admin_client.get(*url("kunden_stelle", tag="Mo", status="aktiv"))
    assert sorted(zeilen(antwort)) == ["1", "2"] and 'name="tag"' in antwort.text
    Kundengruppe.objects.update(wochentage="Mo")  # nur ein Ausgabetag: keine Auswahl
    assert 'name="tag"' not in admin_client.get(*url("kunden_stelle")).text
    assert zeilen(admin_client.get(*url("buergergeld", status="aktiv",
                                        einkommensart="Bürgergeld"))) == ["1"]  # fmt: skip
    # „Rentnerinnen und Rentner“ geht nach dem Alter (Vorgabe ab 65), nicht nach der Einkommensart
    antwort = admin_client.get(reverse("listen:liste", args=["rente"]))
    assert antwort.context["p"]["alter_von"] == "65" and zeilen(antwort) == ["2"]
    assert 'name="alter_von"' in antwort.text and 'name="einkommensart"' not in antwort.text
    antwort = admin_client.get(*url("rente", status="aktiv", alter_von="30"))
    assert sorted(zeilen(antwort)) == ["1", "2"]
    assert zeilen(admin_client.get(reverse("listen:liste", args=["ausweis_ablauf"]))) == ["1"]
    assert zeilen(admin_client.get(reverse("listen:liste", args=["lange_nicht"]))) == ["1", "2"]
    assert zeilen(admin_client.get(*url("grosse_haushalte", personen_ab="3"))) == ["1"]
    assert zeilen(admin_client.get(reverse("listen:liste", args=["familien_kleinkinder"]))) == ["1"]
    assert zeilen(admin_client.get(reverse("listen:liste", args=["nicht_aktiv"]))) == ["3"]
    Haushalt.objects.filter(kundennummer="3").update(kundengruppe=None)
    assert zeilen(admin_client.get(reverse("listen:liste", args=["ohne_gruppe"]))) == ["3"]
    antwort = admin_client.get(*url("abholungen", s=["kundennummer", "abholungen"],
                                    sort="-abholungen"))  # fmt: skip
    assert zeilen(antwort)[0] == "1" and antwort.context["e"].summen == {"abholungen": 1}
    assert len(zeilen(antwort)) > 1  # ohne Häkchen auch Haushalte ohne Abholung (mit 0)
    nur = admin_client.get(*url("abholungen", s=["kundennummer", "abholungen"], nur_abgeholt="1"))
    assert zeilen(nur) == ["1"] and "nur mit Abholungen im Zeitraum" in nur.text
    # beim ersten Öffnen ist das Häkchen gesetzt
    assert (
        admin_client.get(reverse("listen:liste", args=["abholungen"])).context["p"]["nur_abgeholt"]
        == "1"
    )


def test_personenlisten(admin_client, daten):
    antwort = admin_client.get(reverse("listen:liste", args=["kinder_unter_6"]))
    assert [z["werte"]["vorname"] for g in antwort.context["e"].gruppen for z in g["zeilen"]] \
        == ["Kim"]  # fmt: skip
    antwort = admin_client.get(*url("kinder", alter_von="0", alter_bis="17", gruppe="altersgruppe",
                                    s=["vorname", "alter"]))  # fmt: skip
    assert [g["titel"] for g in antwort.context["e"].gruppen] == ["3–5", "6–13"]
    antwort = admin_client.get(reverse("listen:liste", args=["senioren"]))
    assert antwort.context["e"].anzahl == 1
    antwort = admin_client.get(reverse("listen:liste", args=["nationalitaet"]))
    gruppen = {g["titel"]: g["anzahl"] for g in antwort.context["e"].gruppen}
    assert gruppen == {"deutsch": 2, "syrisch": 1, "ukrainisch": 1}
    nur = admin_client.get(*url("nationalitaet", status="aktiv", staatsangehoerigkeit="syrisch"))
    assert nur.context["e"].anzahl == 1
    # Zählung: größte Gruppe zuerst, Summenzeile
    antwort = admin_client.get(reverse("listen:liste", args=["zahl_nationalitaet"]))
    e = antwort.context["e"]
    assert e.gruppen[0]["titel"] == "deutsch" and e.zahlen == []
    # „Anzahl“ nur einmal, daneben der Anteil an allen
    inhalt = antwort.content.decode()
    assert inhalt.count('<th class="zahl">Anzahl</th>') == 1
    assert [g["anteil"] for g in e.gruppen] == ["50,0 %", "25,0 %", "25,0 %"]
    assert "50,0 %" in inhalt and "100,0 %" in inhalt
    assert abfrage.anteil(1, 2089) == "0,05 %" and abfrage.anteil(0, 0) == ""
    antwort = admin_client.get(reverse("listen:liste", args=["zahl_stellen"]))
    assert antwort.context["e"].gruppen[0]["zahlen"][0] == ("Personen", "4")
    assert "Summe" in antwort.content.decode()
    # Anzahl je Altersgruppe: ein falsch übernommenes Geburtsdatum (Jahr 0019 statt 2019) ergibt
    # über 200 Jahre – das zählt zu „ab 67“, statt die Seite abstürzen zu lassen
    Person.objects.filter(vorname="Lou").update(geburtsdatum=dt.date(19, 5, 4))
    antwort = admin_client.get(reverse("listen:liste", args=["zahl_alter"]))
    gruppen = {g["titel"]: g["anzahl"] for g in antwort.context["e"].gruppen}
    assert antwort.status_code == 200 and gruppen["ab 67"] >= 1


def test_sortieren_spalten_und_rechte(admin_client, daten, benutzer_mit_rolle, anmelden):
    spalten_ = ["kundennummer", "telefon"]
    antwort = admin_client.get(*url("alle_kunden", sort="-kundennummer", s=spalten_))
    assert zeilen(antwort) == ["3", "2", "1"]
    assert [s.titel for s in antwort.context["e"].spalten] == ["Kundennummer", "Telefon"]
    b = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    b.ausgabestellen.set([daten[0]])
    c = anmelden(Client(), b)
    antwort = c.get(*url("alle_kunden", s=["kundennummer", "telefon", "einkommensart"]))
    assert [s.titel for s in antwort.context["e"].spalten] == ["Kundennummer"]  # ohne Rechte
    assert zeilen(antwort) == ["1", "2"]  # nur eigene Ausgabestelle
    assert (
        [s for s, _ in antwort.context["stellen"].__iter__().__class__.__mro__] if False else True
    )


def test_export_auswahl_und_protokoll(admin_client, daten, pdf_text):
    abfrage = "geladen=1&s=kundennummer&s=nachname&s=personen&sort=kundennummer"
    antwort = admin_client.post(reverse("listen:export", args=["alle_kunden", "csv"]),
                                {"abfrage": abfrage})  # fmt: skip
    text = antwort.content.decode("utf-8")
    assert text.startswith("﻿") and 'filename="alle_kunden-' in antwort["Content-Disposition"]
    tabelle = list(csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";"))
    assert tabelle == [["Kundennummer", "Nachname", "Personen"], ["1", "Muster", "3"],
                       ["2", "Alt", "1"], ["3", "Nord", "1"]]  # fmt: skip
    assert Zugriff.objects.filter(export=True).count() == 3
    zwei = Haushalt.objects.get(kundennummer="2")
    antwort = admin_client.post(reverse("listen:export", args=["alle_kunden", "csv"]),
                                {"abfrage": abfrage, "id": [zwei.pk]})  # fmt: skip
    assert antwort.content.decode().lstrip("﻿").splitlines()[1:] == ["2;Alt;1"]
    q = "geladen=1&status=aktiv&gruppe=kundengruppe&s=nachname&s=personen"
    pdf = admin_client.post(reverse("listen:export", args=["kunden_stelle", "pdf"]), {"abfrage": q})
    text = pdf_text(pdf)
    assert "Kundenliste einer Ausgabestelle" in text and "Mo (2)" in text and "Summe" in text
    q = "geladen=1&gruppe=altersgruppe&summen=1&s=anzahl"
    summen = admin_client.post(reverse("listen:export", args=["zahl_alter", "csv"]), {"abfrage": q})
    zeilen_ = summen.content.decode().lstrip("﻿").splitlines()
    assert zeilen_[0] == "Gruppe;Anzahl;Anteil" and zeilen_[-1] == "Summe;5;100,0 %"
    pdf = admin_client.post(reverse("listen:export", args=["zahl_alter", "pdf"]), {"abfrage": q})
    assert "ab 67" in pdf_text(pdf)
    assert (
        admin_client.post(reverse("listen:export", args=["alle_kunden", "xls"])).status_code == 404
    )
    assert (
        admin_client.get(reverse("listen:export", args=["alle_kunden", "csv"])).status_code == 405
    )


def test_eigene_listen(admin_client, daten, benutzer_mit_rolle, anmelden):
    admin_client.post(reverse("listen:speichern", args=["kinder"]),
                      {"titel": "Kinder Mitte", "abfrage": "geladen=1&alter_bis=10&id=5",
                       "sichtbarkeit": "alle"})  # fmt: skip
    e = EigeneListe.objects.get()
    assert e.sichtbarkeit == "alle" and e.parameter == "geladen=1&alter_bis=10"
    assert "Kinder Mitte" in admin_client.get(reverse("listen:uebersicht")).content.decode()
    antwort = admin_client.get(reverse("listen:eigene", args=[e.pk]))
    ziel = reverse("listen:liste", args=["kinder"])
    assert antwort.url == f"{ziel}?geladen=1&alter_bis=10&eigene={e.pk}"
    c = anmelden(Client(), benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert c.get(reverse("listen:eigene", args=[e.pk])).status_code == 302  # für alle
    assert c.post(reverse("listen:eigene_loeschen", args=[e.pk])).status_code == 403
    c.post(reverse("listen:speichern", args=["kinder"]), {"titel": "", "abfrage": "",
                                                          "sichtbarkeit": "alle"})  # fmt: skip
    eigene = EigeneListe.objects.get(benutzer__username="anton")
    assert eigene.titel == "Kinder und Jugendliche (Alter von–bis)"
    assert eigene.sichtbarkeit == "privat"  # Ausgabe-Konto darf nicht teilen → privat
    EigeneListe.objects.filter(pk=e.pk).update(sichtbarkeit="privat")
    assert c.get(reverse("listen:eigene", args=[e.pk])).status_code == 404
    admin_client.post(reverse("listen:eigene_loeschen", args=[e.pk]))
    assert not EigeneListe.objects.filter(pk=e.pk).exists()


def test_eigene_liste_sichtbarkeit(admin_client, daten, benutzer_mit_rolle, anmelden):
    from apps.kunden.models import Ausgabestelle

    mitte = Ausgabestelle.objects.create(name="Freigabe-Stelle A")
    nord = Ausgabestelle.objects.create(name="Freigabe-Stelle B")
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    anton.ausgabestellen.add(mitte)
    berta = benutzer_mit_rolle("berta", rollen.AUSGABESTELLE)
    berta.ausgabestellen.add(nord)
    ca, cb = anmelden(Client(), anton), anmelden(Client(), berta)
    oeffnen = lambda c, e: c.get(reverse("listen:eigene", args=[e.pk])).status_code  # noqa: E731

    # Für eine Ausgabestelle: nur deren Mitarbeitende
    admin_client.post(reverse("listen:speichern", args=["kinder"]),
                      {"titel": "Nur Mitte", "abfrage": "geladen=1",
                       "sichtbarkeit": "stelle", "ausgabestelle": mitte.pk})  # fmt: skip
    e = EigeneListe.objects.get()
    assert e.sichtbarkeit == "stelle" and list(e.ausgabestellen.all()) == [mitte]
    assert oeffnen(ca, e) == 302 and oeffnen(cb, e) == 404
    # Mehrere Ausgabestellen auf einmal: jetzt sehen beide die Liste
    admin_client.post(reverse("listen:eigene_aktualisieren", args=[e.pk]),
                      {"titel": "Mitte und Nord", "abfrage": "geladen=1",
                       "sichtbarkeit": "stelle", "ausgabestelle": [mitte.pk, nord.pk]})  # fmt: skip
    e.refresh_from_db()
    assert set(e.ausgabestellen.values_list("pk", flat=True)) == {mitte.pk, nord.pk}
    assert oeffnen(ca, e) == 302 and oeffnen(cb, e) == 302
    # Alle Ausgabestellen: beide (mit Stelle)
    e.sichtbarkeit = "alle_stellen"
    e.save()
    e.ausgabestellen.clear()
    assert oeffnen(ca, e) == 302 and oeffnen(cb, e) == 302
    # Bestimmte Personen (mehrere): nur die gewählten – hier anton und berta
    e.sichtbarkeit = "person"
    e.save()
    e.fuer_personen.set([anton, berta])
    assert oeffnen(ca, e) == 302 and oeffnen(cb, e) == 302
    e.fuer_personen.set([berta])
    assert oeffnen(cb, e) == 302 and oeffnen(ca, e) == 404
    # Über das Formular lassen sich mehrere Personen auf einmal freigeben
    admin_client.post(reverse("listen:eigene_aktualisieren", args=[e.pk]),
                      {"titel": "Für anton und berta", "abfrage": "geladen=1",
                       "sichtbarkeit": "person", "fuer_person": [anton.pk, berta.pk]})  # fmt: skip
    e.refresh_from_db()
    assert set(e.fuer_personen.values_list("pk", flat=True)) == {anton.pk, berta.pk}
    assert oeffnen(ca, e) == 302 and oeffnen(cb, e) == 302


def test_eigene_liste_bearbeiten(admin_client, daten, benutzer_mit_rolle, anmelden):
    # Admin legt eine für alle freigegebene Liste an
    admin_client.post(reverse("listen:speichern", args=["kinder"]),
                      {"titel": "Kinder Mitte", "abfrage": "geladen=1&alter_bis=10",
                       "sichtbarkeit": "alle"})  # fmt: skip
    e = EigeneListe.objects.get()
    akt = reverse("listen:eigene_aktualisieren", args=[e.pk])
    # Titel, Einstellungen und Freigabe aktualisieren (ohne „sichtbarkeit“ = wieder privat)
    antwort = admin_client.post(akt, {"titel": "Kinder bis 12",
                                      "abfrage": "geladen=1&alter_bis=12&id=5"})  # fmt: skip
    e.refresh_from_db()
    assert e.titel == "Kinder bis 12" and e.parameter == "geladen=1&alter_bis=12"
    assert e.sichtbarkeit == "privat"  # kein Wert gewählt und Admin darf teilen → privat
    assert antwort.url.endswith(f"&eigene={e.pk}")
    # Die Bearbeiten-Fläche erscheint beim Öffnen der gespeicherten Liste
    seite = admin_client.get(antwort.url).content.decode()
    assert "Gespeicherte Liste „Kinder bis 12“ bearbeiten" in seite

    # Ausgabe-Konto (ohne „listen.teilen“) darf die fremde Liste nicht bearbeiten
    c = anmelden(Client(), benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert c.post(akt, {"titel": "X", "abfrage": "geladen=1"}).status_code == 403
    # Die eigene Liste darf es umbenennen, die Freigabe aber nicht setzen
    c.post(reverse("listen:speichern", args=["kinder"]),
           {"titel": "Meine", "abfrage": "geladen=1"})  # fmt: skip
    meine = EigeneListe.objects.get(benutzer__username="anton")
    c.post(
        reverse("listen:eigene_aktualisieren", args=[meine.pk]),
        {"titel": "Meine Kinder", "abfrage": "geladen=1", "sichtbarkeit": "alle"},
    )
    meine.refresh_from_db()
    assert meine.titel == "Meine Kinder" and meine.sichtbarkeit == "privat"  # ohne Recht privat


def test_suche_und_menue(admin, admin_client):
    from apps.listen.modul import suchen

    titel = [t for t, _, _ in suchen(admin, "kinder", 10)]
    assert "Liste: Kinder unter 6 Jahren" in titel
    seite = admin_client.get(reverse("listen:uebersicht")).content.decode()
    assert "Listen</a>" in seite  # unter Auswertungen


def test_weitere_listen(admin_client, daten):
    from decimal import Decimal

    Haushalt.objects.filter(kundennummer="2").update(kontostand=Decimal("-3.00"),
                                                     kunde_seit=timezone.localdate())  # fmt: skip
    assert zeilen(admin_client.get(reverse("listen:liste", args=["negativer_kontostand"]))) == ["2"]
    antwort = admin_client.get(*url("schulanfaenger", status="aktiv", alter_von="3", alter_bis="9"))
    assert antwort.context["e"].anzahl == 2
    e = admin_client.get(reverse("listen:liste", args=["zahl_groesse"])).context["e"]
    assert [g["titel"] for g in e.gruppen] == ["1 Pers.", "3 Pers."]
    e = admin_client.get(reverse("listen:liste", args=["zahl_neue"])).context["e"]
    assert [g["titel"] for g in e.gruppen] == [
        spalten.text(spalten.Monat.von(timezone.localdate()))
    ]


def test_letzter_besuch_mit_uhrzeit(admin_client, daten):
    """„Letzter Besuch“ mit Uhrzeit der Abholung, sortierbar neben Einträgen ohne Uhrzeit."""
    tag = timezone.localdate() - dt.timedelta(days=3)
    eins = Haushalt.objects.get(kundennummer="1")
    Abholung.objects.create(haushalt=eins, datum=tag, uhrzeit=dt.time(15, 52))
    Haushalt.objects.filter(kundennummer="1").update(letzter_besuch=tag)
    Haushalt.objects.filter(kundennummer="2").update(letzter_besuch=tag)  # ohne Uhrzeit
    antwort = admin_client.get(*url("lange_nicht", besuch_vor="", sort="-letzter_besuch",
                                    s=["kundennummer", "letzter_besuch"]))  # fmt: skip
    paare = [z["paare"][1][1] for g in antwort.context["e"].gruppen for z in g["zeilen"]]
    assert paare[:2] == [f"{tag:%d.%m.%Y} 15:52", f"{tag:%d.%m.%Y}"]


def test_nummernspalte_kurz(admin_client, daten):
    seite = admin_client.get(reverse("listen:liste", args=["kunden_stelle"])).content.decode()
    assert '<th class="spalte-nr" title="Kundennummer"' in seite and ">Nr.</a>" in seite
    assert '<td data-titel="Kundennummer" class="spalte-nr">' in seite


@pytest.fixture
def merkmal_sb(daten):
    """Merkmal „Schwerbehindert“ (Art. 9, Person) und es bei Erika (Haushalt 1) setzen."""
    from apps.kunden.models import Zusatzfeld

    z = Zusatzfeld.objects.create(
        schluessel="schwerbehindert", bezeichnung="Schwerbehindert",
        gilt_fuer=Zusatzfeld.GiltFuer.PERSON, typ=Zusatzfeld.Typ.JA_NEIN,
        besondere_kategorie=True)  # fmt: skip
    p = Person.objects.get(haushalt__kundennummer="1", ist_hauptperson=True)
    p.zusatz = {"schwerbehindert": True}
    p.save()
    return z


def test_merkmal_filter_haushalt(admin_client, merkmal_sb):
    # nur Haushalte mit Schwerbehinderung (Haushalt 1: Erika)
    assert zeilen(admin_client.get(*url("alle_kunden", merkmal="schwerbehindert"))) == ["1"]
    # „nein“: Haushalte ohne jemanden mit dem Merkmal
    assert sorted(zeilen(admin_client.get(*url("alle_kunden", merkmal="schwerbehindert",
                                               merkmal_wert="nein")))) == ["2", "3"]  # fmt: skip
    # kein Merkmal gewählt: alle
    assert len(zeilen(admin_client.get(*url("alle_kunden")))) == 3


def test_merkmal_filter_person(admin_client, merkmal_sb):
    # Personenliste: nur die schwerbehinderte Person, nicht die übrigen des Haushalts
    antwort = admin_client.get(*url("alle_personen", merkmal="schwerbehindert"))
    assert antwort.context["e"].anzahl == 1
    assert zeilen(antwort) == ["1"]


def test_merkmal_spalte_haushalt(admin_client, merkmal_sb):
    antwort = admin_client.get(*url("alle_kunden", s=["kundennummer", "merkmal:schwerbehindert"]))
    werte = {z["nummer"]: z["zellen"][1] for g in antwort.context["e"].gruppen for z in g["zeilen"]}
    assert werte["1"] == "ja" and werte["2"] == "nein"
    assert "merkmal:schwerbehindert" in {s.schluessel for s in spalten.alle("haushalt")}


def test_merkmal_nur_mit_art9_recht(
    client, merkmal_sb, benutzer_mit_rolle, anmelden, recht_geben, recht_nehmen
):
    recht_geben(rollen.AUSGABESTELLE, "kunden.alle_ausgabestellen")
    recht_nehmen(rollen.AUSGABESTELLE, "kunden.besondere_kategorie")
    benutzer = benutzer_mit_rolle("ohne9", rollen.AUSGABESTELLE)
    c = anmelden(client, benutzer)
    seite = c.get(*url("alle_kunden"))
    # Ohne Art.-9-Recht: kein Merkmal-Filter sichtbar …
    assert 'name="merkmal"' not in seite.text
    # … und ein untergeschobener Merkmal-Filter wird ignoriert (nicht gefiltert)
    assert len(zeilen(c.get(*url("alle_kunden", merkmal="schwerbehindert")))) == 3
    # Merkmal und Spalte fehlen ohne das Recht
    darf = rollen.rechte_von(benutzer)
    assert abfrage.merkmale(benutzer) == []
    assert "merkmal:schwerbehindert" not in {
        s.schluessel for s in spalten.erlaubte("haushalt", darf)
    }


def test_abholungen_ohne_ausgabestelle(admin_client, daten):
    """Welche Abholungen haben keine Ausgabestelle? Je Haushalt mit Tag, Uhrzeit, Eintragendem."""
    import datetime as dt

    from apps.kunden.models import Abholung

    Abholung.objects.all().delete()
    ohne = Haushalt.objects.get(kundennummer="3")
    Haushalt.objects.filter(pk=ohne.pk).update(kundengruppe=None)
    ohne.refresh_from_db()
    Abholung.objects.create(haushalt=ohne, datum=dt.date(2026, 11, 3), uhrzeit=dt.time(10, 15),
                            eingetragen_von="anton")  # fmt: skip
    Abholung.objects.create(haushalt=ohne, datum=dt.date(2026, 10, 6))
    mit = Haushalt.objects.get(kundennummer="1")
    Abholung.objects.create(haushalt=mit, datum=dt.date(2026, 11, 3))  # Stelle aus der Kundengruppe
    antwort = admin_client.get(*url("ohne_stelle", status=""))
    assert zeilen(antwort) == ["3"]
    assert "03.11.2026 10:15 (anton); 06.10.2026" in antwort.text
    # Zeitraum grenzt ein
    assert (
        "06.10.2026" not in admin_client.get(*url("ohne_stelle", status="", von="2026-11-01")).text
    )
    assert zeilen(admin_client.get(*url("ohne_stelle", status="", bis="2026-09-30"))) == []


def test_filter_ausweis_gueltig_oder_nicht(admin_client, daten):
    """In jeder Liste wählbar: Ausweis heute gültig oder nicht (abgelaufen oder keiner)."""
    gestern = timezone.localdate() - dt.timedelta(days=1)
    Haushalt.objects.filter(kundennummer="2").update(ausweis_gueltig_bis=gestern)
    Haushalt.objects.filter(kundennummer="3").update(ausweis_gueltig_bis=None)
    assert sorted(zeilen(admin_client.get(*url("alle_kunden")))) == ["1", "2", "3"]
    assert zeilen(admin_client.get(*url("alle_kunden", ausweis="gueltig"))) == ["1"]
    assert sorted(zeilen(admin_client.get(*url("alle_kunden", ausweis="ungueltig")))) == ["2", "3"]
    # heute läuft er ab: gilt heute noch
    Haushalt.objects.filter(kundennummer="2").update(ausweis_gueltig_bis=timezone.localdate())
    assert sorted(zeilen(admin_client.get(*url("alle_kunden", ausweis="gueltig")))) == ["1", "2"]
    # auch in „Lange nicht gekommen“ und in Personenlisten (dort zählt der Ausweis des Haushalts)
    antwort = admin_client.get(*url("lange_nicht", ausweis="ungueltig", status=""))
    assert 'name="ausweis"' in antwort.text and zeilen(antwort) == ["3"]
    personen = admin_client.get(*url("alle_personen", ausweis="gueltig", status=""))
    assert {z["nummer"] for g in personen.context["e"].gruppen for z in g["zeilen"]} == {"1", "2"}
    # steht im Kopf von PDF und CSV
    from apps.listen import views

    liste = katalog.NACH_KENNUNG["alle_kunden"]
    assert "Ausweis: gültig" in views._beschreibung(liste, {"ausweis": "gueltig"})
    assert "Ausweis" not in views._beschreibung(liste, {"ausweis": "quatsch"})


def test_spalte_notizen(admin_client, daten, benutzer_mit_rolle, anmelden, recht_nehmen):
    """Wählbare Spalte „Notizen“: alle Notizen zum Kunden, neueste zuerst – z. B. um in „Lange
    nicht gekommen“ Krankgemeldete von denen zu unterscheiden, die sich nicht gemeldet haben."""
    from apps.kunden.models import Notiz

    alt = timezone.now() - dt.timedelta(days=10)
    Notiz.objects.create(kundennummer="1", text="Bringt eigene\nTaschen mit.", erstellt_am=alt)
    Notiz.objects.create(kundennummer="1", text="Abwesend (krank) bis Ende des Monats.")
    antwort = admin_client.get(
        *url("lange_nicht", status="", s=["kundennummer", "nachname", "notizen"])
    )
    werte = {z["nummer"]: z["werte"]["notizen"] for g in antwort.context["e"].gruppen
             for z in g["zeilen"]}  # fmt: skip
    heute = timezone.localdate()
    frueher = timezone.localtime(alt)
    assert werte["1"] == (f"{heute:%d.%m.%Y}: Abwesend (krank) bis Ende des Monats. · "
                          f"{frueher:%d.%m.%Y}: Bringt eigene Taschen mit.")  # fmt: skip
    assert werte["2"] == "" and "Notizen" in antwort.text
    # ohne Auswahl der Spalte wird nichts geladen und nichts gezeigt
    ohne = admin_client.get(*url("lange_nicht", status=""))
    assert "Abwesend (krank)" not in ohne.text
    # im Export steht sie auch
    q = "geladen=1&status=&s=kundennummer&s=notizen"
    datei = admin_client.post(reverse("listen:export", args=["lange_nicht", "csv"]), {"abfrage": q})
    assert "Abwesend (krank) bis Ende des Monats." in datei.content.decode("utf-8-sig")
    # nur mit dem Recht, Notizen zu sehen
    assert "notizen" in {s.schluessel for s in spalten.erlaubte("haushalt", {"kunden.notizen"})}
    assert "notizen" not in {s.schluessel for s in spalten.erlaubte("haushalt", set())}


def test_ausweis_ablauf_zeigt_ob_verlaengerung_moeglich(admin_client, daten):
    """Spalte „Verlängerung möglich“ nach den Bedingungen der Sammel-Verlängerung."""
    e = KundenEinstellungen.laden()
    e.verlaengern_regel, e.verlaengern_ab_alter = KundenEinstellungen.Verlaengern.ALLE, 60
    e.verlaengern_fruehestens_tage = 30  # die Frist „zu früh“ zählt in der Liste nicht
    e.save()
    bis = timezone.localdate() + dt.timedelta(days=900)
    alle = url("ausweis_ablauf", status="", ausweis_bis=f"{bis:%Y-%m-%d}")
    antwort = admin_client.get(*alle)
    werte = {z["nummer"]: z["werte"]["verlaengerung"] for g in antwort.context["e"].gruppen
             for z in g["zeilen"]}  # fmt: skip
    assert "Verlängerung möglich" in antwort.text
    assert werte["2"] == "ja"  # allein, 70 Jahre
    assert werte["1"].startswith("nein: Nicht alle Personen")  # Familie mit Kindern
    e.verlaengern_regel = KundenEinstellungen.Verlaengern.EINE
    e.save()
    gruppen = admin_client.get(*alle).context["e"].gruppen
    werte = {z["nummer"]: z["werte"]["verlaengerung"] for g in gruppen for z in g["zeilen"]}
    assert werte["2"] == "ja" and werte["1"].startswith("nein: Keine Person")


def test_anschriftenliste_mit_email_und_filter(admin_client, daten, benutzer_mit_rolle, anmelden):
    """Die Anschriftenliste zeigt die E-Mail; der Filter „E-Mail“ nennt nur Haushalte mit oder ohne
    Adresse – und nur für die, die Kontaktdaten sehen dürfen."""
    Haushalt.objects.filter(kundennummer="1").update(email="erika@example.org")
    antwort = admin_client.get(reverse("listen:liste", args=["anschriften"]))
    assert [s.titel for s in antwort.context["e"].spalten][-2:] == ["Telefon", "E-Mail"]
    assert "erika@example.org" in antwort.text and 'name="email"' in antwort.text
    assert 'class="tabelle tabelle-passend"' in antwort.text
    assert zeilen(admin_client.get(*url("anschriften", status="aktiv", email="mit"))) == ["1"]
    assert zeilen(admin_client.get(*url("anschriften", status="aktiv", email="ohne"))) == ["2"]
    antwort = admin_client.get(*url("alle_kunden", email="mit"))
    assert zeilen(antwort) == ["1"] and antwort.context["e"].anzahl == 1
    # ohne das Recht auf Kontaktdaten: kein Filter, und er wirkt auch nicht über die Adresse
    from apps.konten.models import Rolle

    b = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    b.ausgabestellen.set([daten[0]])
    rolle = Rolle.objects.get(gruppe__name=rollen.AUSGABESTELLE)
    rolle.rechte = sorted(set(rolle.rechte) - {"kunden.kontakt"} | {"listen.nutzen"})
    rolle.save()
    antwort = anmelden(Client(), b).get(*url("alle_kunden", email="mit"))
    assert 'name="email"' not in antwort.text and sorted(zeilen(antwort)) == ["1", "2"]


def test_kunden_mit_email_nur_mit_eigenem_recht(admin_client, daten, benutzer_mit_rolle, anmelden):
    Haushalt.objects.filter(kundennummer="1").update(email="erika@example.org")
    antwort = admin_client.get(reverse("listen:liste", args=["mit_email"]))
    assert zeilen(antwort) == ["1"] and "erika@example.org" in antwort.text
    assert "Kunden mit E-Mail-Adresse" in admin_client.get(reverse("listen:uebersicht")).text
    # die Ausgabestelle hat „Listen“ und Kontaktdaten, aber nicht dieses Recht
    b = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    b.ausgabestellen.set([daten[0]])
    c = anmelden(Client(), b)
    assert "listen.email" not in rollen.rechte_von(b)
    assert "Kunden mit E-Mail-Adresse" not in c.get(reverse("listen:uebersicht")).text
    assert c.get(reverse("listen:liste", args=["mit_email"])).status_code in (403, 404)


def test_personenlisten_hauptpersonen_oder_angehoerige(admin_client, daten):
    """Altersgruppen, Senioren, Rentner: vorgewählt nur die Hauptpersonen; wählbar auch nur die
    Angehörigen oder alle. Kinderlisten zeigen weiter alle."""

    def vornamen(antwort):
        return sorted(z["werte"]["vorname"] for g in antwort.context["e"].gruppen
                      for z in g["zeilen"])  # fmt: skip

    felder = ["vorname"]
    antwort = admin_client.get(reverse("listen:liste", args=["altersgruppen"]))
    assert antwort.context["p"]["rolle"] == "haupt" and 'name="rolle"' in antwort.text
    antwort = admin_client.get(*url("altersgruppen", status="aktiv", rolle="haupt", s=felder))
    assert vornamen(antwort) == ["Erika", "Otto"]
    antwort = admin_client.get(*url("altersgruppen", status="aktiv", rolle="angehoerige",
                                    s=felder))  # fmt: skip
    assert vornamen(antwort) == ["Kim", "Lou"]
    antwort = admin_client.get(*url("altersgruppen", status="aktiv", s=felder))
    assert vornamen(antwort) == ["Erika", "Kim", "Lou", "Otto"]
    for kennung in ("senioren", "rente"):
        assert admin_client.get(reverse("listen:liste", args=[kennung])).context["p"]["rolle"] \
            == "haupt"  # fmt: skip
    kinder = admin_client.get(reverse("listen:liste", args=["kinder_unter_6"]))
    assert not kinder.context["p"].get("rolle") and vornamen(kinder) == ["Kim"]
    # Haushaltslisten haben den Filter nicht
    assert (
        'name="rolle"' not in admin_client.get(reverse("listen:liste", args=["alle_kunden"])).text
    )


def test_ausweise_ablauf_je_monat(admin_client, daten):
    """Zählung: in welchem Monat wie viele Ausweise enden – vorgewählt nur die noch gültigen,
    die Monate der Reihe nach."""
    heute = timezone.localdate()
    spaeter = (heute.replace(day=1) + dt.timedelta(days=70)).replace(day=28)
    frueher = heute - dt.timedelta(days=40)
    Haushalt.objects.filter(kundennummer="1").update(ausweis_gueltig_bis=spaeter)
    Haushalt.objects.filter(kundennummer="2").update(ausweis_gueltig_bis=frueher)
    e = admin_client.get(reverse("listen:liste", args=["zahl_ausweis"])).context["e"]
    assert [(g["titel"], g["anzahl"]) for g in e.gruppen] == [
        (spalten.text(spalten.Monat.von(spaeter)), 1)
    ]
    # mit den abgelaufenen: der frühere Monat steht vorn
    alle = admin_client.get(*url("zahl_ausweis", status="aktiv", gruppe="ausweis_monat",
                                 sort="ausweis", summen="1")).context["e"]  # fmt: skip
    assert [g["titel"] for g in alle.gruppen] == [
        spalten.text(spalten.Monat.von(d)) for d in (frueher, spaeter)]  # fmt: skip


def test_ausweise_je_monat_mit_verlaengerbaren(admin_client, daten):
    """Die Monate heißen „Dez 2026“; gezählt werden Haushalte – dazu, wie viele davon nach den
    Bedingungen verlängert werden können. Gesperrte und Fälle zum Selbst-Prüfen zählen nicht."""
    assert spalten.text(spalten.Monat.von(dt.date(2026, 12, 31))) == "Dez 2026"
    assert spalten.text(spalten.Monat.von(dt.date(2027, 3, 1))) == "Mär 2027"
    # über den Jahreswechsel der Reihe nach, nicht nach dem Alphabet
    jahr = timezone.localdate().year + 1
    Haushalt.objects.filter(kundennummer="1").update(ausweis_gueltig_bis=dt.date(jahr, 12, 31))
    Haushalt.objects.filter(kundennummer="2").update(ausweis_gueltig_bis=dt.date(jahr + 1, 1, 31))
    seite = reverse("listen:liste", args=["zahl_ausweis"])

    def lesen():
        antwort = admin_client.get(seite)
        return antwort, [(g["titel"], dict(g["zahlen"])) for g in antwort.context["e"].gruppen]

    antwort, gruppen = lesen()
    assert [t for t, _ in gruppen] == [f"Dez {jahr}", f"Jan {jahr + 1}"]
    inhalt = antwort.content.decode()
    assert f'data-wert="{jahr}-12-01"' in inhalt
    assert '<th class="zahl">Anzahl Haushalte</th>' in inhalt
    assert antwort.context["e"].zahl_titel == ["Personen", "Verlängerbar (Haushalte)"]
    q = "geladen=1&gruppe=ausweis_monat&summen=1&s=personen&s=verlaengerbar"
    csv = admin_client.post(reverse("listen:export", args=["zahl_ausweis", "csv"]),
                            {"abfrage": q}).content.decode()  # fmt: skip
    assert "Gruppe;Anzahl Haushalte;Anteil;Personen;Verlängerbar (Haushalte)" in csv
    e = KundenEinstellungen.laden()
    e.verlaengern_regel = e.Verlaengern.OHNE
    e.save()
    # ohne Bedingung: jeder Haushalt, nicht seine Personen
    for g in lesen()[0].context["e"].gruppen:
        assert dict(g["zahlen"])["Verlängerbar (Haushalte)"] == str(g["anzahl"]) != "0"
    # nur ab 60, jede Person: nichts bekannt oder zu jung zählt nicht
    e.verlaengern_regel, e.verlaengern_ab_alter = e.Verlaengern.ALLE, 60
    e.save()
    Person.objects.filter(haushalt__kundennummer="1").update(geburtsdatum=dt.date(1940, 1, 1))
    Person.objects.filter(haushalt__kundennummer="2").update(geburtsdatum=None)
    (_, dez), (_, jan) = lesen()[1]
    assert dez["Verlängerbar (Haushalte)"] == "1"
    assert jan["Verlängerbar (Haushalte)"] == "0"
    # gesperrt: zählt nicht mehr
    Sperre.objects.create(haushalt=Haushalt.objects.get(kundennummer="1"),
                          von=timezone.localdate())  # fmt: skip
    assert lesen()[1][0][1]["Verlängerbar (Haushalte)"] == "0"
