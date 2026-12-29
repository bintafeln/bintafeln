"""Adressbuch (ADR 0044). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.adressen import importieren
from apps.adressen.models import Adresse, AdressKategorie
from apps.core import suche
from apps.konten import rollen

pytestmark = pytest.mark.django_db
LISTE = reverse("adressen:liste")


@pytest.fixture
def markt():
    a = Adresse.objects.create(organisation="Frischmarkt Muster", ansprechperson="Frau Probe",
                               strasse="Marktweg 1", plz="12345", ort="Musterstadt",
                               email="info@frischmarkt.example")  # fmt: skip
    a.kategorien.set([AdressKategorie.objects.get(name="Lieferant/Markt")])
    return a


def test_vorgaben_und_name():
    assert list(AdressKategorie.objects.values_list("name", flat=True)) == [
        "Spender", "Lieferant/Markt", "Partner", "Presse", "Behörde",
        "Helfer", "Ehemalige Helfer", "Verstorben"]  # fmt: skip
    p = Adresse(art=Adresse.Art.PERSON, anrede="Frau", vorname="Erika", nachname="Muster",
                strasse="Weg 2", plz="12345", ort="Musterstadt")  # fmt: skip
    assert p.name == "Erika Muster"
    assert p.anschrift_zeilen == ["Frau Erika Muster", "Weg 2", "12345 Musterstadt"]
    o = Adresse(organisation="Bäckerei Probe", ansprechperson="Herr Test", plz="1", ort="X")
    assert o.anschrift_zeilen == ["Bäckerei Probe", "Herr Test", "1 X"]


def test_anlegen_bearbeiten_loeschen(admin_client):
    neu = reverse("adressen:neu")
    seite = admin_client.get(neu).content.decode()
    assert "<legend>Anschrift und Kontakt</legend>" in seite and "Lieferant/Markt" in seite
    # Neue Adresse ist standardmäßig eine Person (nicht Organisation)
    assert '<option value="person" selected>' in seite
    # Organisation und Ansprechperson erscheinen nur bei einer Organisation (ganzes Feld samt Label)
    assert seite.count('data-zeigen-bei="art=organisation"') >= 2
    fehlt = admin_client.post(neu, {"art": "person", "vorname": "Erika"}).content.decode()
    assert "Bei einer Person ist der Nachname nötig." in fehlt
    spender = AdressKategorie.objects.get(name="Spender")
    # Das Geburtsdatum gibt es nur bei einer Person (zeigen_bei.js blendet es sonst aus).
    assert 'data-zeigen-bei="art=person"' in seite
    antwort = admin_client.post(neu, {
        "art": "person", "anrede": "Frau", "vorname": "Erika", "nachname": "Muster",
        "geburtsdatum": "1980-03-15", "plz": "12345", "ort": "Musterstadt",
        "kategorien": [spender.pk], "einwilligung_post": "2026-01-02",
    })  # fmt: skip
    a = Adresse.objects.get()
    assert antwort.url == reverse("adressen:adresse", args=[a.pk])
    assert a.geaendert_von == "chefin" and a.einwilligung_post == dt.date(2026, 1, 2)
    assert a.geburtsdatum == dt.date(1980, 3, 15)
    assert list(a.kategorien.all()) == [spender]
    seite = admin_client.get(antwort.url).content.decode()
    assert "Frau Erika Muster" in seite and "ja, seit 02.01.2026" in seite
    assert "Geburtsdatum" in seite and "15.03.1980" in seite
    # Inaktive Kategorie bleibt bei der Adresse wählbar, fehlt aber bei neuen
    AdressKategorie.objects.filter(pk=spender.pk).update(aktiv=False)
    assert (
        "Spender" in admin_client.get(reverse("adressen:bearbeiten", args=[a.pk])).content.decode()
    )
    assert ">\n Spender" not in admin_client.get(neu).content.decode()
    admin_client.post(reverse("adressen:loeschen", args=[a.pk]))
    assert not Adresse.objects.exists()


def test_rolle_ohne_konto_legt_konto_an(admin_client):
    """Rollen hängen am Konto (ADR 0097). Gibt man einer neuen Person eine Rolle (z. B. Beifahrer)
    ohne verknüpftes Konto, legt bintafeln automatisch ein Konto an – sonst ginge die Rolle beim
    Speichern verloren."""
    admin_client.post(reverse("adressen:neu"), {
        "art": "person", "vorname": "René", "nachname": "Wiechert", "rollen": [rollen.BEIFAHRER],
    })  # fmt: skip
    a = Adresse.objects.get(nachname="Wiechert")
    assert a.konto_id is not None
    assert list(a.konto.groups.values_list("name", flat=True)) == [rollen.BEIFAHRER]
    assert a.konto.username == "rene.wiechert" and not a.konto.has_usable_password()
    # Eintritt: der Tag, an dem die Person angelegt wurde
    assert a.konto.stammdaten.eintritt == timezone.localdate()
    # Erneut aufrufen: die Rolle ist noch da (nicht mehr verloren) – im Formular vorausgewählt
    antwort = admin_client.get(reverse("adressen:bearbeiten", args=[a.pk]))
    assert rollen.BEIFAHRER in antwort.context["form"].initial["rollen"]

    # Ohne Rolle und ohne Konto bleibt es eine reine Adresse (kein Konto)
    admin_client.post(reverse("adressen:neu"),
                      {"art": "person", "vorname": "Ohne", "nachname": "Rolle"})  # fmt: skip
    assert Adresse.objects.get(nachname="Rolle").konto_id is None


def test_rollen_nacheinander_anhaken_legt_nur_ein_konto_an(admin_client, django_user_model):
    """Die Adress-Maske speichert sofort, ohne die Seite neu zu laden: Nach dem ersten Häkchen bei
    den Rollen weiß die offene Seite noch nichts vom frisch angelegten Konto und schickt „kein
    Konto“ mit. Daraus darf weder ein zweites Konto entstehen noch das Konto gelöst werden."""
    a = Adresse.objects.create(art="person", vorname="Rosa", nachname="Dreifach")
    url = reverse("adressen:bearbeiten", args=[a.pk])
    vorher = django_user_model.objects.count()
    daten = {
        "art": "person",
        "vorname": "Rosa",
        "nachname": "Dreifach",
        "konto": "",
        "konto_stand": "",
    }  # Stand der offenen Seite: noch kein Konto
    for gewaehlt in ([rollen.FAHRER], [rollen.FAHRER, rollen.BEIFAHRER],
                     [rollen.FAHRER, rollen.BEIFAHRER, rollen.BUERO]):  # fmt: skip
        admin_client.post(url, daten | {"rollen": gewaehlt})
    a.refresh_from_db()
    assert django_user_model.objects.count() == vorher + 1
    assert set(a.konto.groups.values_list("name", flat=True)) == {
        rollen.FAHRER, rollen.BEIFAHRER, rollen.BUERO
    }  # fmt: skip
    # Alle Häkchen wieder weg, Seite immer noch die alte: Konto bleibt verknüpft, Fehler am Feld
    antwort = admin_client.post(url, daten)
    a.refresh_from_db()
    assert antwort.status_code == 200 and a.konto_id is not None
    assert "mindestens eine Rolle" in antwort.content.decode()
    # Frisch geladene Seite kennt das Konto: bewusst lösen geht weiterhin
    seite = admin_client.get(url).content.decode()
    assert f'name="konto_stand" value="{a.konto_id}"' in seite
    a.konto.is_active = False
    a.konto.save()
    admin_client.post(url, daten | {"konto_stand": str(a.konto_id)})
    a.refresh_from_db()
    assert a.konto_id is None


def test_mitarbeit_in_der_adress_maske(admin_client, admin, django_user_model, client, anmelden,
                                       benutzer_mit_rolle, recht_geben):  # fmt: skip
    """Ausgabetage, Ausgabestellen, Beschäftigung und Benutzername lassen sich im Adressbuch
    bearbeiten – ohne in die Team-Liste zu wechseln."""
    from apps.kunden.models import Ausgabestelle

    mitte = Ausgabestelle.objects.create(name="Mitte")
    nord = Ausgabestelle.objects.create(name="Nord")
    alt = Ausgabestelle.objects.create(name="Alt", aktiv=False)
    # neu anlegen: Rolle, Ausgabestelle und Tage in einem Zug – das Konto entsteht dabei
    daten = {"art": "person", "vorname": "Tilda", "nachname": "Tagwerk", "mitarbeit_felder": "1",
             "rollen": [rollen.AUSGABESTELLE], "beschaeftigung": "ehrenamtlich",
             "ausgabestellen": [mitte.pk], "ausgabetage": ["Mi", "Mo"]}  # fmt: skip
    admin_client.post(reverse("adressen:neu"), daten)
    a = Adresse.objects.get(nachname="Tagwerk")
    konto = a.konto
    assert (konto.ausgabetage, konto.beschaeftigung) == ("Mo, Mi", "ehrenamtlich")
    assert list(konto.ausgabestellen.all()) == [mitte]
    # bearbeiten: die Maske zeigt den Stand und nimmt Änderungen an
    url = reverse("adressen:bearbeiten", args=[a.pk])
    seite = admin_client.get(url).content.decode()
    assert 'name="benutzername" value="tilda.tagwerk"' in seite
    assert "Ausgabetage" in seite and ">Alt<" not in seite  # nur aktive Ausgabestellen
    daten |= {"beschaeftigung": "fest", "ausgabestellen": [mitte.pk, nord.pk],
              "ausgabetage": ["Fr"], "benutzername": "tilda", "konto": konto.pk,
              "konto_stand": str(konto.pk)}  # fmt: skip
    assert admin_client.post(url, daten).status_code == 302
    konto.refresh_from_db()
    assert (konto.username, konto.beschaeftigung, konto.ausgabetage) == ("tilda", "fest", "Fr")
    assert set(konto.ausgabestellen.all()) == {mitte, nord}
    # gespeicherte, inzwischen inaktive Ausgabestelle bleibt wählbar
    konto.ausgabestellen.add(alt)
    wahl = admin_client.get(url).context["form"].fields["ausgabestellen"].queryset
    assert set(wahl) == {mitte, nord, alt}
    # vergebener Benutzername: Fehler am Feld, nichts geändert
    antwort = admin_client.post(url, daten | {"benutzername": admin.username})
    assert "bereits vergeben" in antwort.content.decode()
    konto.refresh_from_db()
    assert konto.username == "tilda"
    # eine Anfrage ohne die Felder (z. B. von einer alten Seite) leert nichts
    ohne = {"art": "person", "vorname": "Tilda", "nachname": "Tagwerk", "konto": konto.pk,
            "rollen": [rollen.AUSGABESTELLE]}  # fmt: skip
    admin_client.post(url, ohne)
    konto.refresh_from_db()
    assert konto.ausgabetage == "Fr" and konto.ausgabestellen.count() == 3
    # ohne das Recht, Mitarbeitende zu verwalten, gibt es die Felder nicht
    recht_geben(rollen.AUSGABESTELLE, "adressen.sehen", "adressen.bearbeiten")
    anmelden(client, benutzer_mit_rolle("bea", rollen.AUSGABESTELLE))
    seite = client.get(url).content.decode()
    assert "Nachname" in seite and 'name="ausgabetage"' not in seite
    assert 'name="mitarbeit_felder"' not in seite


def test_stammdaten_in_der_adress_maske(admin_client, admin):
    """Eintritt, Notfallkontakt, Führerschein und Belehrungen stehen in der Adress-Maske; Anschrift
    und Kontakt bleiben dabei unberührt (die stehen in der Adresse selbst)."""
    import datetime as dt

    from apps.konten import verwaltung
    from apps.konten.models import Stammdaten

    a = Adresse.objects.create(art="person", vorname="Nora", nachname="Notfall",
                               strasse="Beispielweg 3", telefon="0000 111")  # fmt: skip
    url = reverse("adressen:bearbeiten", args=[a.pk])
    assert "Stammdaten der Mitarbeit" not in admin_client.get(url).content.decode()  # kein Konto
    konto = verwaltung.konto_fuer_adresse(admin, a, [rollen.FAHRER])
    verwaltung.stammdaten_aus_adresse(a)
    seite = admin_client.get(url).content.decode()
    ziel = reverse("konten:stammdaten", args=[konto.pk])
    assert "Stammdaten der Mitarbeit" in seite and f'action="{ziel}"' in seite
    stamm = admin_client.get(url).context["stamm_form"]
    assert "notfall_name" in stamm.fields and "eintritt" in stamm.fields
    assert not {"strasse", "telefon", "anrede"} & set(stamm.fields)
    antwort = admin_client.post(ziel, {
        "teil": "mitarbeit", "weiter": f"{url}#stammdaten", "eintritt": "01.03.2024",
        "notfall_name": "Nils Notfall", "notfall_telefon": "0000 222", "fs_klassen": ["B", "C1"],
        "fs_gueltig_bis": "31.12.2030",
    })  # fmt: skip
    assert antwort.url == f"{url}#stammdaten"
    s = Stammdaten.objects.get(benutzer=konto)
    assert (s.eintritt, s.notfall_name, s.fs_klassen) == (dt.date(2024, 3, 1), "Nils Notfall",
                                                          "B, C1")  # fmt: skip
    # Anschrift und Kontakt sind nicht geleert worden – weder in den Stammdaten noch in der Adresse
    a.refresh_from_db()
    assert (s.strasse, s.telefon) == ("Beispielweg 3", "0000 111")
    assert (a.strasse, a.telefon) == ("Beispielweg 3", "0000 111")
    # fremdes Ziel wird nicht angesprungen
    antwort = admin_client.post(ziel, {"teil": "mitarbeit", "weiter": "https://boese.example/"})
    assert antwort.url == ziel
    # die Stammdaten-Seite selbst arbeitet weiter mit allen Feldern
    assert "strasse" in admin_client.get(ziel).context["form"].fields


def test_zugang_in_der_adress_maske(admin_client, admin):
    """Passwort, Online-Zugang und Zwei-Faktor eines Kontos lassen sich von der Adress-Maske aus
    verwalten; danach landet man wieder dort."""
    import datetime as dt

    from apps.konten import verwaltung

    a = Adresse.objects.create(
        art="person",
        vorname="Zita",
        nachname="Zugang",
        geburtsdatum=dt.date(1980, 3, 15),
        strasse="Beispielweg 3",
    )
    url = reverse("adressen:bearbeiten", args=[a.pk])
    assert 'id="zugang"' not in admin_client.get(url).content.decode()  # ohne Konto kein Abschnitt
    konto = verwaltung.konto_fuer_adresse(admin, a, [rollen.AUSGABESTELLE])
    verwaltung.stammdaten_aus_adresse(a)
    seite = admin_client.get(url).content.decode()
    weiter = f"{url}#zugang"
    assert 'id="zugang"' in seite and "Online-Zugang noch nicht freigeschaltet" in seite
    assert "{#" not in seite and "#}" not in seite  # kein Vorlagen-Kommentar als Text auf der Seite
    assert f'name="weiter" value="{weiter}"' in seite
    # Sperren und Löschen bleiben beim eigenen Abschnitt „Mitarbeit beenden“
    assert reverse("konten:sperren", args=[konto.pk]) not in seite
    assert "Person hört auf" in seite
    # Online-Zugang freigeben: zurück zur Adresse
    antwort = admin_client.post(reverse("konten:zugang_freigeben", args=[konto.pk]),
                                {"weiter": weiter})  # fmt: skip
    assert antwort.url == weiter
    konto.refresh_from_db()
    assert konto.has_usable_password()
    # Online-Zugang sperren und wieder freigeben
    antwort = admin_client.post(reverse("konten:zugang_sperren", args=[konto.pk]),
                                {"weiter": weiter})  # fmt: skip
    konto.refresh_from_db()
    assert antwort.url == weiter and konto.zugang_gesperrt
    assert "Online-Zugang gesperrt" in admin_client.get(url).content.decode()
    # Passwort zurücksetzen: „Fertig“ führt zurück zur Adresse
    seite = admin_client.post(reverse("konten:passwort_zuruecksetzen", args=[konto.pk]),
                              {"weiter": weiter}).content.decode()  # fmt: skip
    assert f'href="{weiter}">Fertig' in seite
    # ohne Angabe und bei fremder Adresse: wie bisher zur Seite des Kontos
    seite_konto = reverse("konten:mitarbeiter", args=[konto.pk])
    ziel = reverse("konten:werkseinstellungen", args=[konto.pk])
    assert admin_client.post(ziel).url == seite_konto
    assert admin_client.post(ziel, {"weiter": "https://boese.example/"}).url == seite_konto
    # die Seite des Kontos zeigt denselben Abschnitt, dort mit „Sperren“
    assert (
        reverse("konten:sperren", args=[konto.pk]) in admin_client.get(seite_konto).content.decode()
    )


def test_liste_filter_csv_auskunft(admin_client, markt, pdf_text):
    Adresse.objects.create(art="person", vorname="Max", nachname="Presse", ort="Anderswo")
    inhalt = admin_client.get(LISTE, {"q": "frisch"}).content.decode()
    assert "Frischmarkt Muster" in inhalt and "Max Presse" not in inhalt and "1 Adresse" in inhalt
    kat = AdressKategorie.objects.get(name="Lieferant/Markt").pk
    assert "Max Presse" not in admin_client.get(LISTE, {"kategorie": kat}).content.decode()
    assert "Frischmarkt" not in admin_client.get(LISTE, {"art": "person"}).content.decode()
    csv = admin_client.get(LISTE, {"aktion": "csv"})
    text = csv.content.decode("utf-8")
    assert text.startswith("﻿art;organisation") and "Frischmarkt Muster" in text
    assert ";Lieferant/Markt;" in text
    pdf = admin_client.get(reverse("adressen:auskunft", args=[markt.pk]))
    assert "Frischmarkt Muster" in pdf_text(pdf) and "Frau Probe" in pdf_text(pdf)


def test_liste_blaettern_und_getrennte_spalten(admin_client):
    for i in range(30):
        Adresse.objects.create(art="person", vorname=f"V{i:02d}", nachname=f"N{i:02d}")
    # Vorgabe blättert (25 je Seite), „alle“ zeigt alles auf einer Seite.
    assert admin_client.get(LISTE).context["seite"].paginator.num_pages >= 2
    alle = admin_client.get(LISTE, {"anzahl": "alle"})
    assert alle.context["seite"].paginator.num_pages == 1
    # Getrennte Spalten wie bei den Mitarbeitenden, standardmäßig sichtbar.
    inhalt = alle.content.decode()
    assert "Nachname" in inhalt and "Vorname" in inhalt and "Straße" in inhalt and "Handy" in inhalt
    assert {"vorname", "strasse", "mobil"} <= alle.context["sichtbar"]
    # Nach Vorname sortierbar.
    nach_v = admin_client.get(LISTE, {"anzahl": "alle", "sort": "vorname"}).context["seite"]
    vornamen = [a.vorname for a in nach_v if a.vorname]
    assert vornamen == sorted(vornamen)


def test_liste_spalte_geburtstag(admin_client):
    """Die Liste hat eine wählbare, sortierbare Spalte „Geburtstag"."""
    Adresse.objects.create(art="person", nachname="Alt", geburtsdatum=dt.date(1950, 2, 3))
    Adresse.objects.create(art="person", nachname="Jung", geburtsdatum=dt.date(1990, 7, 1))
    seite = admin_client.get(LISTE, {"anzahl": "alle"})
    assert "geburtsdatum" in seite.context["sichtbar"]  # standardmäßig sichtbar
    inhalt = seite.content.decode()
    assert "Geburtstag" in inhalt and "03.02.1950" in inhalt
    # auch zur Wahl im Spaltenwähler
    assert any(k == "geburtsdatum" for k, *_ in seite.context["spalten_wahl"])
    # sortierbar nach Geburtsdatum
    nach_geb = admin_client.get(LISTE, {"anzahl": "alle", "sort": "geburtsdatum"}).context["seite"]
    daten = [a.geburtsdatum for a in nach_geb if a.geburtsdatum]
    assert daten == sorted(daten)


CSV = (
    "organisation;vorname;nachname;geburtsdatum;plz;ort;email;kategorien;einwilligung_post;quatsch\n"
    "Frischmarkt Muster;;;;12345;Musterstadt;;Lieferant/Markt;;x\n"  # schon da (Name + PLZ)
    "Bäckerei Probe;;;;12345;Musterstadt;;Spender, Neue Kategorie;01.02.2026;\n"
    ";Erika;Muster;15.03.1980;12345;Musterstadt;erika@example.org;;;\n"
    ";Kaputt;;;;;;;;\n"  # Person ohne Nachname
    "Firma;;;;;;keine-mail;;;\n"
    ";Erika;Muster;;99999;Woanders;ERIKA@example.org;;;\n"  # E-Mail schon in der Datei
    ";;;;;;;;;\n"
)


def test_import_pruefen_und_uebernehmen(markt):
    bericht = importieren.pruefen(CSV)
    assert [d["organisation"] or d["nachname"] for d in bericht.neu] == ["Bäckerei Probe", "Muster"]
    assert [z for z, _ in bericht.vorhanden] == [2, 7]
    assert [z for z, _ in bericht.fehler] == [5, 6]
    assert "keine gültige E-Mail" in bericht.fehler[1][1]
    assert bericht.neue_kategorien == ["Neue Kategorie"] and bericht.unbekannte_spalten == [
        "quatsch"
    ]
    assert importieren.uebernehmen(bericht, "chefin") == 2
    b = Adresse.objects.get(organisation="Bäckerei Probe")
    assert b.art == "organisation" and b.einwilligung_post == dt.date(2026, 2, 1)
    assert sorted(k.name for k in b.kategorien.all()) == ["Neue Kategorie", "Spender"]
    erika = Adresse.objects.get(nachname="Muster")
    assert erika.art == "person" and erika.geburtsdatum == dt.date(1980, 3, 15)
    # Export lässt sich wieder einlesen: alles schon vorhanden
    zurueck = importieren.pruefen(importieren.exportieren(Adresse.objects.all()).lstrip("﻿"))
    assert not zurueck.neu and len(zurueck.vorhanden) == 3
    with pytest.raises(importieren.ImportFehler, match="Spaltennamen"):
        importieren.pruefen("a;b\n1;2\n")
    assert importieren.text_lesen("Bäckerei".encode("cp1252")) == "Bäckerei"


def test_import_oberflaeche(admin_client):
    url = reverse("adressen:importieren")
    datei = SimpleUploadedFile("adressen.csv", CSV.encode("cp1252"))
    bericht = admin_client.post(url, {"datei": datei}).content.decode()
    assert "Prüfbericht" in bericht and "3 Adressen übernehmen" in bericht
    assert not Adresse.objects.exists()
    erledigt = admin_client.post(url, {"schritt": "uebernehmen"}, follow=True).content.decode()
    assert "3 Adressen übernommen" in erledigt and Adresse.objects.count() == 3
    nochmal = admin_client.post(url, {"schritt": "uebernehmen"}, follow=True).content.decode()
    assert "Keine geprüfte Datei" in nochmal


def test_suche_und_rechte(client, admin, benutzer_mit_rolle, anmelden, markt):
    gruppen = {g.bereich: g for g in suche.suchen(admin, "frisch").gruppen}
    assert gruppen["adressen"].treffer[0].titel == "Frischmarkt Muster · Musterstadt"
    assert suche.suchen(admin, "ad probe").gruppen[0].bereich == "adressen"
    buero = benutzer_mit_rolle("berta", rollen.BUERO)
    anmelden(client, buero)
    assert client.get(LISTE).status_code == 200
    assert "Adressbuch</a>" in client.get(reverse("core:start")).content.decode()
    assert client.post(reverse("adressen:loeschen", args=[markt.pk])).status_code == 403
    client.logout()
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    anmelden(client, anton)
    assert client.get(LISTE).status_code == 403
    assert not any(g.bereich == "adressen" for g in suche.suchen(anton, "frisch").gruppen)


def test_filter_im_verein(admin_client, benutzer_mit_rolle, anmelden, client):
    """Spender, aktive und passive Mitglieder, ehrenamtliche Helfer ohne Mitgliedschaft."""
    import datetime as dt

    from apps.mitglieder.models import Mitglied
    from apps.spenden.models import Spende

    def adresse(name, *kategorien):
        a = Adresse.objects.create(art="person", nachname=name)
        a.kategorien.set(AdressKategorie.objects.filter(name__in=kategorien))
        return a

    adresse("Helferin", "Helfer")
    aktiv = adresse("Aktiv")
    Mitglied.objects.create(adresse=aktiv, nummer="1", art="Aktives Mitglied",
                            eintritt=dt.date(2020, 1, 1))  # fmt: skip
    passiv = adresse("Passiv")
    Mitglied.objects.create(adresse=passiv, nummer="2", art="Nicht aktives Mitglied",
                            eintritt=dt.date(2020, 1, 1))  # fmt: skip
    alt = adresse("Ausgetreten")
    Mitglied.objects.create(adresse=alt, nummer="3", art="Aktives Mitglied",
                            eintritt=dt.date(2020, 1, 1), austritt=dt.date(2024, 12, 31),
                            austrittsgrund="Umzug")  # fmt: skip
    adresse("Spenderin", "Spender")
    gebend = adresse("Gebend")
    Spende.objects.create(adresse=gebend, datum=dt.date(2026, 1, 5), betrag=10)
    adresse("Markt", "Lieferant/Markt")

    def namen(**p):
        antwort = admin_client.get(reverse("adressen:liste"), p)
        return sorted(a.nachname for a in antwort.context["seite"])

    assert namen(verein="mitglied") == ["Aktiv", "Passiv"]
    assert namen(verein="aktiv") == ["Aktiv"]
    assert namen(verein="passiv") == ["Passiv"]
    assert namen(verein="helfer") == ["Aktiv", "Helferin"]
    assert namen(verein="spender") == ["Gebend", "Spenderin"]
    assert len(namen(verein="quatsch")) == 7
    # Ohne Recht auf Mitglieder: nur Helfer und Spender wählbar
    from apps.konten.models import Rolle

    r = Rolle.objects.get(gruppe__name=rollen.BUERO)
    r.rechte = [x for x in r.rechte if x != "mitglieder.sehen"]
    r.save()
    anmelden(client, benutzer_mit_rolle("bea", rollen.BUERO))
    antwort = client.get(reverse("adressen:liste"), {"verein": "passiv"})
    assert [w for w, _ in antwort.context["verein_wahl"]] == ["helfer", "spender"]
    assert antwort.context["filter"]["verein"] == ""


def test_konto_und_rollen_verknuepfen(admin_client, django_user_model):
    konto = django_user_model.objects.create_user("helga", first_name="Helga",
                                                   last_name="Helfer")  # fmt: skip
    neu = reverse("adressen:neu")
    # Die Maske bietet den Abschnitt „Mitarbeit" mit Rollen-Häkchen
    inhalt = admin_client.get(neu).content.decode()
    assert "<legend>Mitarbeit</legend>" in inhalt and "Rollen" in inhalt
    # Ohne Rolle lässt sich ein Konto nicht verknüpfen
    fehlt = admin_client.post(neu, {
        "art": "person", "vorname": "Helga", "nachname": "Helfer", "konto": konto.pk,
    }).content.decode()  # fmt: skip
    assert "mindestens eine Rolle" in fehlt
    # Mit Rolle Ausgabestelle: Konto verknüpft und Rolle gesetzt
    antwort = admin_client.post(neu, {
        "art": "person", "vorname": "Helga", "nachname": "Helfer", "plz": "1", "ort": "X",
        "konto": konto.pk, "rollen": [rollen.AUSGABESTELLE],
    })  # fmt: skip
    a = Adresse.objects.get(nachname="Helfer")
    assert antwort.url == reverse("adressen:adresse", args=[a.pk])
    assert a.konto_id == konto.pk
    assert set(konto.groups.values_list("name", flat=True)) == {rollen.AUSGABESTELLE}
    # Detailseite: Abschnitt Mitarbeit mit Rolle und Verweis auf die Stammdaten des Kontos
    seite = admin_client.get(antwort.url).content.decode()
    assert "Mitarbeit" in seite and "Ausgabe" in seite and "Stammdaten" in seite
    # Liste: Filter „ehrenamtliche Helfer" findet Mitarbeitende, Spalte zeigt die Rolle
    liste = admin_client.get(LISTE, {"verein": "helfer"})
    assert a in list(liste.context["seite"]) and "Ausgabe" in liste.content.decode()


def test_ausgeschiedener_ohne_rolle_und_sperren(admin_client, django_user_model):
    from apps.konten import verwaltung

    konto = django_user_model.objects.create_user("jan", first_name="Jan", last_name="Beispiel")
    admin_client.post(reverse("adressen:neu"), {
        "art": "person", "vorname": "Jan", "nachname": "Beispiel", "plz": "1", "ort": "X",
        "konto": konto.pk, "rollen": [rollen.BEIFAHRER]})  # fmt: skip
    a = Adresse.objects.get(nachname="Beispiel")
    bearb = reverse("adressen:bearbeiten", args=[a.pk])
    daten = {"art": "person", "vorname": "Jan", "nachname": "Beispiel", "plz": "1", "ort": "X",
             "konto": konto.pk}  # fmt: skip
    # Solange das Konto aktiv ist, ist mindestens eine Rolle Pflicht.
    assert "mindestens eine Rolle" in admin_client.post(bearb, daten).content.decode()
    # „Konto sperren" (Person hört auf): archiviert, Kategorie Ehemalige, Historie bleibt.
    admin_client.post(reverse("adressen:konto_sperren", args=[a.pk]))
    konto.refresh_from_db()
    assert not konto.is_active
    assert verwaltung.EHEMALIGE_KATEGORIE in a.kategorien.values_list("name", flat=True)
    # Jetzt lässt sich die Person ohne Rolle speichern.
    assert admin_client.post(bearb, daten).status_code == 302
    # Entsperren macht das Konto wieder aktiv.
    admin_client.post(reverse("adressen:konto_entsperren", args=[a.pk]))
    konto.refresh_from_db()
    assert konto.is_active


def test_adresse_loeschen_nimmt_konto_mit(admin_client, django_user_model):
    """Adresse und Anmelde-Konto gehören zusammen: Löscht man die Adresse, kommt das Konto mit in
    den Papierkorb – kein verwaister Zugang bleibt übrig (auch bei aktivem Konto)."""
    from apps.core.models import PapierkorbEintrag

    konto = django_user_model.objects.create_user("rene.w", first_name="René", last_name="Wiechert")
    a = Adresse.objects.create(art="person", vorname="René", nachname="Wiechert", konto=konto)
    assert admin_client.post(reverse("adressen:loeschen", args=[a.pk])).url == LISTE
    assert not Adresse.objects.filter(pk=a.pk).exists()
    assert not django_user_model.objects.filter(pk=konto.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Mitarbeiter").exists()


def test_adresse_loeschen_konto_braucht_recht(client, anmelden, benutzer_mit_rolle,
                                              recht_geben, django_user_model):  # fmt: skip
    """Ohne das Recht, Mitarbeitende zu löschen, lässt sich eine Adresse MIT Konto nicht löschen."""
    recht_geben(rollen.BUERO, "adressen.loeschen")  # nur Adressen, nicht Mitarbeitende löschen
    nutzer = benutzer_mit_rolle("bob", rollen.BUERO)
    anmelden(client, nutzer)
    konto = django_user_model.objects.create_user("mit.konto", last_name="Konto")
    a = Adresse.objects.create(art="person", nachname="Konto", konto=konto)
    client.post(reverse("adressen:loeschen", args=[a.pk]))
    # Nichts gelöscht, weil das Recht fehlt
    assert Adresse.objects.filter(pk=a.pk).exists()
    assert django_user_model.objects.filter(pk=konto.pk).exists()


def test_konto_nur_bei_person(admin_client, django_user_model):
    konto = django_user_model.objects.create_user("firmenkonto")
    fehlt = admin_client.post(reverse("adressen:neu"), {
        "art": "organisation", "organisation": "Firma X", "konto": konto.pk,
    }).content.decode()  # fmt: skip
    assert "Ein Konto gibt es nur bei einer Person." in fehlt
    assert not Adresse.objects.filter(organisation="Firma X").exists()


def test_einsatztage_bei_der_person(admin_client, pdf_text):
    """Regelmäßige Einsätze (Dienstplan + Fahrdienst) erscheinen bei der Person und in der
    Auskunft, aber nur bei eingeschaltetem Modul (ADR 0097, Schritt 3)."""
    import datetime as dt

    from apps.core.models import TafelEinstellungen
    from apps.dienstplan import models as dp
    from apps.dienstplan import plan as dplan
    from apps.fahrdienst import models as fd
    from apps.fahrdienst import plan as fplan
    from apps.kunden.models import Ausgabestelle

    person = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Max", nachname="Muster")
    # Dienstplan: Freitag an der Ausgabestelle Mitte, Aufgabe Kasse
    stelle = Ausgabestelle.objects.create(name="Mitte")
    ds = dp.DienstStelle.objects.create(ausgabestelle=stelle, aktiv=True, tage="Fr")
    aufgabe = dp.Aufgabe.objects.create(stelle=ds, wochentag="Fr", name="Kasse", reihenfolge=1,
                                        von=dt.time(9), bis=dt.time(15), pflicht=True)  # fmt: skip
    dp.Besetzung.objects.create(aufgabe=aufgabe, helfer=person)
    # Fahrdienst: Montag, Tour Nord, Platz 1 (Fahrer)
    tour = fd.Tour.objects.create(name="Nord", reihenfolge=1, plaetze=2, mindestbesetzung=2)
    fd.Besetzung.objects.create(tour=tour, wochentag="Mo", platz=1, person=person)

    # Ohne Module: die Logik liefert zwar Daten, die Seite zeigt sie aber nicht an.
    assert dplan.einsatztage(person) == [("Fr", "Mitte: Kasse 09.00-15.00")]
    assert fplan.einsatztage(person) == [("Mo", "Tour Nord: Fahrer")]
    seite = admin_client.get(reverse("adressen:adresse", args=[person.pk])).content.decode()
    assert "Einsätze im Dienstplan" not in seite and "Einsätze im Fahrdienst" not in seite

    # Module an: beide Abschnitte erscheinen auf der Seite und in der Auskunft.
    t = TafelEinstellungen.laden()
    t.module = ["dienstplan", "fahrdienst"]
    t.save()
    seite = admin_client.get(reverse("adressen:adresse", args=[person.pk])).content.decode()
    assert "Einsätze im Dienstplan" in seite and "Mitte: Kasse" in seite
    assert "Einsätze im Fahrdienst" in seite and "Tour Nord: Fahrer" in seite
    text = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[person.pk])))
    assert "Regelmäßige Einsätze" in text and "Kasse" in text and "Fahrer" in text
    assert "Fahrdienst" in text  # Spalte „Bereich" der Einsätze-Tabelle


def test_datumsfeld_tippbar_und_deutsches_format(admin_client):
    """Datumsfelder sind Textfelder zum Tippen (TT.MM.JJJJ), kein erzwungener Kalender; der Server
    nimmt die getippte deutsche Schreibweise an. Der 📅-Knopf kommt per JavaScript dazu."""
    seite = admin_client.get(reverse("adressen:neu")).content.decode()
    # Geburtsdatum als Textfeld mit Markierung fürs Kalender-Skript, nicht als type="date".
    assert 'name="geburtsdatum"' in seite
    feld = seite[seite.index('name="geburtsdatum"') - 60 : seite.index('name="geburtsdatum"') + 120]
    assert 'type="text"' in feld and "data-datum" in feld and 'type="date"' not in feld

    # Getippte deutsche Schreibweise wird gespeichert.
    antwort = admin_client.post(reverse("adressen:neu"), {
        "art": "person", "vorname": "Tim", "nachname": "Tipp", "geburtsdatum": "15.03.1980",
        "plz": "1", "ort": "X",
    })  # fmt: skip
    a = Adresse.objects.get(nachname="Tipp")
    assert antwort.url == reverse("adressen:adresse", args=[a.pk])
    assert a.geburtsdatum == dt.date(1980, 3, 15)
    # Auf der Seite erscheint das Datum wieder deutsch (das Feld zeigt den gespeicherten Wert).
    seite = admin_client.get(reverse("adressen:bearbeiten", args=[a.pk])).content.decode()
    assert 'value="15.03.1980"' in seite


DRUCK = reverse("adressen:druckliste")


def test_druckliste_zusammenstellen_und_pdf(admin_client, django_user_model, pdf_text):
    """Admin (darf Mitarbeitende verwalten): Mitarbeiter-Filter und -Spalten da, PDF in A3 quer."""
    from django.contrib.auth.models import Group

    Adresse.objects.create(art=Adresse.Art.PERSON, nachname="Spender", vorname="Sven",
                           plz="12345", ort="Musterstadt", telefon="0123")  # fmt: skip
    konto = django_user_model.objects.create_user("helga", first_name="Helga", last_name="Helfer",
                                                   beschaeftigung="ehrenamtlich")  # fmt: skip
    konto.groups.add(Group.objects.get(name=rollen.AUSGABESTELLE))
    Adresse.objects.create(art=Adresse.Art.PERSON, nachname="Helfer", vorname="Helga",
                           konto=konto)  # fmt: skip

    seite = admin_client.get(DRUCK)
    assert seite.context["darf_mitarbeit"] is True
    inhalt = seite.content.decode()
    # Mitarbeiter-Filter stehen zur Wahl, ebenso die Konto-Spalten
    assert "Adressen ohne Konto" in inhalt and "Ausgabestelle" in inhalt
    assert 'value="rollen"' in inhalt and 'value="notfall"' in inhalt
    # Vorschau enthält beide Personen
    assert seite.context["anzahl"] == 2
    # Vorschau-Tabelle hat ein vollständiges Gitter (Zeilen- und Spaltentrenner)
    assert "tabelle-gitter" in inhalt

    # Absenden mit „alle“ (leere Rolle/Stelle) lässt die Liste NICHT leer werden (Bugfix): das
    # Formular sendet rolle= und stelle= mit – diese leeren Werte dürfen nicht filtern.
    abgesendet = admin_client.get(
        DRUCK, {"mitarbeit": "alle", "status": "alle", "rolle": "", "stelle": "", "suche": ""}
    )
    assert abgesendet.context["anzahl"] == 2

    # Spalte „Rollen" zuschalten: Kopf und Vorschau zeigen die Rolle der Mitarbeiterin
    mit_rollen = admin_client.get(DRUCK, {"spalte": ["nachname", "rollen"]})
    assert "Rollen" in mit_rollen.context["kopf"]
    werte = [w for _, zeile in mit_rollen.context["vorschau"] for w in zeile]
    assert rollen.AUSGABESTELLE in werte

    # Filter „nur Ehrenamtliche" grenzt auf die Mitarbeiterin ein
    nur_ehr = admin_client.get(DRUCK, {"mitarbeit": "ehrenamtlich"})
    assert nur_ehr.context["anzahl"] == 1

    # PDF in A3 quer
    pdf = admin_client.get(DRUCK, {"aktion": "pdf", "format": "a3", "ausrichtung": "quer"})
    text = pdf_text(pdf)
    assert "Helfer" in text and "Spender" in text


def test_druckliste_ohne_mitarbeiter_recht(client, anmelden, admin, django_user_model):
    """Büro-Recht (adressen.sehen, nicht mitarbeitende.verwalten): nur reine Adressangaben,
    keine Mitarbeiter-Filter/-Spalten – auch nicht über Parameter erzwingbar. ``admin`` legt nur
    den für die Einrichtungs-Middleware nötigen Superuser an."""
    from django.contrib.auth.models import Group

    nutzer = django_user_model.objects.create_user("bueromensch")
    nutzer.groups.add(Group.objects.get(name=rollen.BUERO))
    anmelden(client, nutzer)

    konto = django_user_model.objects.create_user("klara", last_name="Klein",
                                                   beschaeftigung="fest")  # fmt: skip
    Adresse.objects.create(art=Adresse.Art.PERSON, nachname="Klein", konto=konto)

    seite = client.get(DRUCK)
    assert seite.status_code == 200 and seite.context["darf_mitarbeit"] is False
    inhalt = seite.content.decode()
    assert "Adressen ohne Konto" not in inhalt and 'value="notfall"' not in inhalt
    # Konto-Spalte lässt sich nicht über die URL erzwingen
    erzwungen = client.get(DRUCK, {"spalte": ["nachname", "notfall"], "mitarbeit": "angestellt"})
    assert "Notfallkontakt" not in erzwungen.context["kopf"]
    assert erzwungen.context["f"]["mitarbeit"] == []


def test_personen_art_heilen_zeigt_sie_in_der_druckliste(admin_client, django_user_model):
    """Falsch als „Organisation" gespeicherte Personen (mit Konto oder ohne Organisationsnamen,
    aber mit Nachnamen) fehlen in der Druckliste. Die Heilung macht sie zu Personen; eine echte
    Organisation bleibt unberührt."""
    from apps.adressen import wartung

    konto = django_user_model.objects.create_user("x", last_name="Konto")
    # Konto-Adresse fälschlich als Organisation
    Adresse.objects.create(art=Adresse.Art.ORGANISATION, nachname="Konto", konto=konto)
    # Person ohne Organisationsnamen, aber mit Nachnamen, fälschlich als Organisation
    Adresse.objects.create(art=Adresse.Art.ORGANISATION, nachname="Allein")
    # echte Organisation – bleibt, wie sie ist
    orga = Adresse.objects.create(art=Adresse.Art.ORGANISATION, organisation="Großmarkt")

    assert admin_client.get(DRUCK).context["anzahl"] == 0  # vorher: keine Person → leer
    assert wartung.personen_art_heilen() == 2
    orga.refresh_from_db()
    assert orga.art == Adresse.Art.ORGANISATION  # echte Organisation unberührt
    nachher = admin_client.get(DRUCK)
    assert nachher.context["anzahl"] == 2
    namen = {a.nachname for a in Adresse.objects.filter(art=Adresse.Art.PERSON)}
    assert namen == {"Konto", "Allein"}
    # idempotent
    assert wartung.personen_art_heilen() == 0


def test_blaettern_folgt_der_liste(admin_client):
    """Aus der Liste kommt man aufs Adressblatt mit Vor-/Zurück-Blättern in genau der Reihenfolge
    (Filter + Sortierung) der Liste; die Listenlinks reichen den Filter weiter."""
    namen = ["Anders", "Berger", "Conrad", "Diehl"]
    adr = {n: Adresse.objects.create(art=Adresse.Art.PERSON, nachname=n) for n in namen}

    def blatt(name, **daten):
        return admin_client.get(reverse("adressen:adresse", args=[adr[name].pk]), daten)

    # Die Listenlinks tragen die Filter-Abfrage, damit das Blättern auf dem Blatt weiß, woher.
    liste = admin_client.get(LISTE, {"art": "person"})
    assert liste.context["blaetter_abfrage"] == "art=person"
    ziel = reverse("adressen:adresse", args=[adr["Berger"].pk]) + "?art=person"
    assert f'href="{ziel}"' in liste.content.decode()

    # Mittendrin: Position 2 von 4, davor Anders, danach Conrad.
    mitte = blatt("Berger", art="person")
    assert mitte.context["blaetter_pos"] == (2, 4)
    assert mitte.context["vorige"] == adr["Anders"].pk
    assert mitte.context["naechste"] == adr["Conrad"].pk
    assert mitte.context["zurueck"] == "art=person"
    inhalt = mitte.content.decode()
    assert "2 von 4" in inhalt and "← vorige" in inhalt and "nächste →" in inhalt

    # Am Anfang kein „vorige“, am Ende kein „nächste“.
    erste = blatt("Anders", art="person")
    assert erste.context["blaetter_pos"] == (1, 4) and erste.context["vorige"] is None
    assert erste.context["naechste"] == adr["Berger"].pk
    letzte = blatt("Diehl", art="person")
    assert letzte.context["blaetter_pos"] == (4, 4) and letzte.context["naechste"] is None

    # Andere Sortierung dreht die Reihenfolge – das Blättern folgt ihr.
    rueck = blatt("Berger", art="person", sort="-name")
    assert rueck.context["blaetter_pos"] == (3, 4)
    assert rueck.context["vorige"] == adr["Conrad"].pk
    assert rueck.context["naechste"] == adr["Anders"].pk

    # Ohne Filter-Abfrage kein Blättern (und kein Filter-Rücksprung).
    ohne = blatt("Berger")
    assert ohne.context.get("blaetter_pos") is None and ohne.context["zurueck"] == ""
    assert "von 4" not in ohne.content.decode()


def test_sammel_bearbeiten(admin_client):
    """Sammelweises Bearbeiten: die gefilterte Seite auf einmal ändern; Name und Nummer bleiben
    gesperrt (kein Eingabefeld, serverseitig nicht änderbar)."""
    a1 = Adresse.objects.create(art=Adresse.Art.PERSON, nachname="Alt", vorname="Anna")
    a2 = Adresse.objects.create(art=Adresse.Art.PERSON, nachname="Beta", vorname="Ben")
    url = reverse("adressen:sammel_bearbeiten")
    from apps.adressen.models import AdressKategorie

    kat = AdressKategorie.objects.create(name="Probekategorie")
    seite = admin_client.get(url)
    inhalt = seite.content.decode()
    assert "Alt" in inhalt and "Beta" in inhalt
    assert 'name="form-0-ort"' in inhalt  # Ort ist ein Eingabefeld
    assert "nachname" not in inhalt  # Name ist gesperrt, kein Feld dafür
    # Zusatzfelder sind immer da (unabhängig von den Listenspalten)
    assert 'name="form-0-kategorien"' in inhalt and 'name="form-0-notiz"' in inhalt
    assert 'name="form-0-einwilligung_post"' in inhalt

    formset = seite.context["formset"]
    n = str(len(formset.forms))
    daten = {"form-TOTAL_FORMS": n, "form-INITIAL_FORMS": n,
             "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "1000"}  # fmt: skip
    for i, form in enumerate(formset.forms):
        daten[f"form-{i}-id"] = str(form.instance.pk)
        for feld in ("anrede", "strasse", "plz", "ort", "telefon", "mobil", "email"):
            daten[f"form-{i}-{feld}"] = getattr(form.instance, feld)
        daten[f"form-{i}-ort"] = "Neustadt"  # bei allen denselben Ort setzen
    # Bei der ersten Zeile zusätzlich Kategorie, Einwilligung und Notiz setzen
    daten["form-0-kategorien"] = str(kat.pk)
    daten["form-0-einwilligung_post"] = "15.03.2026"
    daten["form-0-notiz"] = "Vielen Dank"
    antwort = admin_client.post(url, daten)
    assert antwort.status_code == 302
    a1.refresh_from_db()
    a2.refresh_from_db()
    assert a1.ort == "Neustadt" and a2.ort == "Neustadt"
    assert a1.nachname == "Alt" and a2.nachname == "Beta"  # Name unverändert
    assert a1.geaendert_von == "chefin"
    assert list(a1.kategorien.all()) == [kat]
    assert a1.einwilligung_post == dt.date(2026, 3, 15) and a1.notiz == "Vielen Dank"
    assert not a2.kategorien.exists() and a2.notiz == ""  # nur die erste Zeile geändert


def test_sammel_bearbeiten_nur_sichtbare_grundspalten(admin_client):
    """Ein in der Liste ausgeblendetes Grundfeld fehlt auch im Sammel-Bearbeiten; die Zusatzfelder
    (Kategorien, Einwilligungen, Notiz) bleiben immer."""
    Adresse.objects.create(art=Adresse.Art.PERSON, nachname="Alt")
    # In der Liste nur die Straße eingeblendet lassen (Ort u. a. abgewählt)
    admin_client.post(reverse("adressen:spalten"), {"spalte": ["strasse"]},
                      HTTP_REFERER=reverse("adressen:liste"))  # fmt: skip
    inhalt = admin_client.get(reverse("adressen:sammel_bearbeiten")).content.decode()
    assert 'name="form-0-ort"' not in inhalt and 'name="form-0-strasse"' in inhalt
    assert 'name="form-0-kategorien"' in inhalt and 'name="form-0-notiz"' in inhalt


def test_sammel_bearbeiten_braucht_recht(client, anmelden, admin, django_user_model):
    """Ohne das Recht „adressen.bearbeiten“ ist das Sammel-Bearbeiten gesperrt."""
    nutzer = django_user_model.objects.create_user("helfer")
    from django.contrib.auth.models import Group

    nutzer.groups.add(Group.objects.get(name=rollen.AUSGABESTELLE))
    anmelden(client, nutzer)
    antwort = client.get(reverse("adressen:sammel_bearbeiten"))
    assert antwort.status_code == 403


# --- Adressnummern (ADR 0133) -----------------------------------------------------------------


def _person(nachname, **mehr):
    return Adresse.objects.create(art="person", nachname=nachname, **mehr)


def test_adressnummern_ab_2000_und_mitgliedsnummern_ueberspringen():
    from apps.mitglieder.models import Mitglied

    erste, zweite = _person("Erste"), _person("Zweite")
    assert (erste.nummer, zweite.nummer) == (2000, 2001)
    # Ein Mitglied mit der Nummer 2002 (von Hand vergeben): die Adressnummer springt darüber
    m_adresse = Adresse(art="person", nachname="Mitglied")
    m_adresse.als_mitglied = True
    m_adresse.save()
    Mitglied.objects.create(adresse=m_adresse, nummer="2002", art="Aktives Mitglied",
                            eintritt=dt.date(2026, 1, 1))  # fmt: skip
    assert m_adresse.nummer is None and m_adresse.nummer_anzeige == "2002"
    assert _person("Dritte").nummer == 2003
    erste.save()  # erneutes Speichern ändert die Nummer nicht
    assert Adresse.objects.get(pk=erste.pk).nummer == 2000


def test_neues_mitglied_bekommt_keine_adressnummer_spender_behaelt_seine(admin_client):
    from apps.mitglieder.models import Mitglied

    daten = {"art": "person", "nachname": "Probe", "ist_mitglied": "1", "m-nummer": "5",
             "m-art": "Aktives Mitglied", "m-eintritt": "2026-01-01"}  # fmt: skip
    admin_client.post(reverse("adressen:neu"), daten)
    probe = Adresse.objects.get(nachname="Probe")
    assert probe.nummer is None and probe.nummer_anzeige == "5"
    # Ein Spender wird später Mitglied: Er behält die Adressnummer, angezeigt wird die
    # Mitgliedsnummer.
    spender = _person("Spender")
    Mitglied.objects.create(adresse=spender, nummer="6", art="Aktives Mitglied",
                            eintritt=dt.date(2026, 1, 1))  # fmt: skip
    spender = Adresse.objects.get(pk=spender.pk)
    assert spender.nummer == 2000 and spender.nummer_anzeige == "6"
    seite = admin_client.get(reverse("adressen:adresse", args=[spender.pk])).content.decode()
    assert "Mitgliedsnummer 6 · Adressnummer 2000" in seite
    seite = admin_client.get(reverse("adressen:adresse", args=[_person("Neu").pk])).content.decode()
    assert "Adressnummer 2001" in seite


def test_liste_zeigt_sucht_und_sortiert_nummern(admin_client):
    from apps.mitglieder.models import Mitglied

    spender = _person("Zander")
    mitglied = Adresse(art="person", nachname="Abel")
    mitglied.als_mitglied = True
    mitglied.save()
    Mitglied.objects.create(adresse=mitglied, nummer="9", art="Aktives Mitglied",
                            eintritt=dt.date(2026, 1, 1))  # fmt: skip
    _person("Berg")  # 2001
    seite = admin_client.get(LISTE, {"sort": "nummer"}).content.decode()
    assert seite.index("Abel") < seite.index("Zander") < seite.index("Berg")  # 9 < 2000 < 2001
    assert 'title="Mitgliedsnummer">9</td>' in seite and 'title="Adressnummer">2000</td>' in seite
    seite = admin_client.get(LISTE, {"sort": "-nummer"}).content.decode()
    assert seite.index("Berg") < seite.index("Zander") < seite.index("Abel")
    gefunden = admin_client.get(LISTE, {"q": str(spender.nummer)}).content.decode()
    assert "Zander" in gefunden and "Berg" not in gefunden
    assert "Abel" in admin_client.get(LISTE, {"q": "9"}).content.decode()


def test_nachtrag_vergibt_nummern_in_anlage_reihenfolge():
    import importlib

    from django.apps import apps

    from apps.adressen.models import AdressEinstellungen
    from apps.mitglieder.models import Mitglied

    alt = _person("Alt")
    _person("Jung")
    mitglied = _person("Mitglied")
    Mitglied.objects.create(adresse=mitglied, nummer="2001", art="Aktives Mitglied",
                            eintritt=dt.date(2026, 1, 1))  # fmt: skip
    Adresse.objects.update(nummer=None)  # Stand vor dem Update: noch keine Nummern
    Adresse.objects.filter(pk=alt.pk).update(angelegt_am=dt.datetime(2020, 1, 1, tzinfo=dt.UTC))
    nachtrag = importlib.import_module("apps.adressen.migrations.0015_adressnummer")
    nachtrag.nummern_vergeben(apps, None)
    nummern = dict(Adresse.objects.values_list("nachname", "nummer"))
    assert nummern == {"Alt": 2000, "Jung": 2002, "Mitglied": None}  # 2001 ist Mitgliedsnummer
    assert AdressEinstellungen.laden().naechste_nummer == 2003


def test_einstellung_naechste_adressnummer_und_warnung(admin_client):
    from apps.adressen.models import AdressEinstellungen
    from apps.mitglieder.models import MitgliederEinstellungen

    url = reverse("mitglieder:einstellungen")
    seite = admin_client.get(url).content.decode()
    assert 'name="adr-naechste_nummer"' in seite and 'value="2000"' in seite
    admin_client.post(url, {"naechste_nummer": 1, "adr-naechste_nummer": 5000})
    assert AdressEinstellungen.laden().naechste_nummer == 5000
    assert _person("Hoch").nummer == 5000
    assert "erreicht den Bereich der Adressnummern" not in admin_client.get(url).content.decode()
    MitgliederEinstellungen.objects.update(naechste_nummer=5000)
    seite = admin_client.get(url).content.decode()
    assert "erreicht den Bereich der Adressnummern" in seite and "(ab 5000)" in seite


def test_konto_auswahl_nur_ohne_konto_und_teamliste_oeffnet_adresse(
    admin_client, admin, client, anmelden, benutzer_mit_rolle, recht_geben
):
    """Ist ein Konto verknüpft, zeigt die Maske kein Auswahlfeld „Konto“ mehr (nur noch den
    Benutzernamen); die Team-Liste öffnet die Adressseite der Person."""
    from apps.konten import verwaltung

    a = Adresse.objects.create(art="person", vorname="Marta", nachname="Muster")
    url = reverse("adressen:bearbeiten", args=[a.pk])
    seite = admin_client.get(url).content.decode()
    assert '<select name="konto"' in seite  # noch keins: vorhandenes Konto wählbar
    konto = verwaltung.konto_fuer_adresse(admin, a, [rollen.FAHRER])
    seite = admin_client.get(url).content.decode()
    assert '<select name="konto"' not in seite and ">Konto</label>" not in seite
    assert f'<input type="hidden" name="konto" value="{konto.pk}"' in seite
    assert 'name="benutzername"' in seite and konto.username in seite
    # Speichern behält die Verknüpfung
    admin_client.post(url, {"art": "person", "vorname": "Marta", "nachname": "Muster",
                            "konto": konto.pk, "konto_stand": str(konto.pk),
                            "rollen": [rollen.FAHRER], "mitarbeit_felder": "1",
                            "beschaeftigung": "ehrenamtlich"})  # fmt: skip
    a.refresh_from_db()
    assert a.konto_id == konto.pk

    liste = admin_client.get(reverse("konten:ehrenamtliche")).content.decode()
    assert f'href="{url}">Muster</a>' in liste
    # ohne Recht, Adressen zu bearbeiten: wie bisher die Konto-Seite
    ohne = benutzer_mit_rolle("teamleitung", rollen.AUSGABESTELLE)
    recht_geben(rollen.AUSGABESTELLE, "mitarbeitende.verwalten")
    anmelden(client, ohne)
    liste = client.get(reverse("konten:ehrenamtliche")).content.decode()
    assert url not in liste
    assert f'href="{reverse("konten:mitarbeiter", args=[konto.pk])}">Muster</a>' in liste


def test_email_von_adresse_und_konto_bleibt_gleich(admin_client, admin):
    """Die E-Mail steht an Adresse und Konto; wer sie an einer Stelle einträgt, hat sie an beiden –
    sonst fehlte sie in der Team-Liste, obwohl sie in der Adresse steht."""
    from apps.konten import verwaltung

    a = Adresse.objects.create(art="person", vorname="Edda", nachname="Emsig")
    konto = verwaltung.konto_fuer_adresse(admin, a, [rollen.FAHRER])
    assert konto.email == ""
    # in der Adresse eingetragen: gilt auch fürs Konto und steht in der Team-Liste – aber nur,
    # wenn die Ansicht geprüft hat, dass die Person das Konto verwalten darf
    a.email = "edda@example.org"
    a.save()
    konto.refresh_from_db()
    assert konto.email == ""
    a.email_darf_ans_konto = True
    a.save()
    konto.refresh_from_db()
    assert konto.email == "edda@example.org"
    # ohne diese Prüfung bleibt die E-Mail des Kontos stehen (dorthin geht der Passwort-Link)
    b = Adresse.objects.get(pk=a.pk)
    b.email = "fremd@example.org"
    b.save()
    konto.refresh_from_db()
    assert konto.email == "edda@example.org" and b.email == "edda@example.org"
    assert "edda@example.org" in admin_client.get(reverse("konten:ehrenamtliche")).content.decode()
    # am Konto geändert: gilt auch in der Adresse
    konto.email = "emsig@example.org"
    konto.save()
    a.refresh_from_db()
    assert a.email == "emsig@example.org"
    # leer löscht die andere Seite nicht
    a = Adresse.objects.get(pk=a.pk)
    a.email = ""
    a.save()
    konto.refresh_from_db()
    assert konto.email == "emsig@example.org"
    # andere Felder speichern (z. B. Anmeldung) fasst die Adresse nicht an
    konto.save(update_fields=["last_login"])
    a.refresh_from_db()
    assert a.email == ""


def test_migration_gleicht_email_an(admin):
    """Die Nachtrag-Migration füllt nur die leere Seite; Abweichendes bleibt."""
    import importlib

    from django.apps import apps as django_apps
    from django.contrib.auth import get_user_model

    Benutzer = get_user_model()
    paare = []
    for name, adr_mail, konto_mail in (("nur-adresse", "a@example.org", ""),
                                       ("nur-konto", "", "k@example.org"),
                                       ("beide", "x@example.org", "y@example.org")):  # fmt: skip
        konto = Benutzer.objects.create(username=name)
        a = Adresse.objects.create(art="person", nachname=name, konto=konto)
        Adresse.objects.filter(pk=a.pk).update(email=adr_mail)
        Benutzer.objects.filter(pk=konto.pk).update(email=konto_mail)
        paare.append((a, konto))
    modul = importlib.import_module("apps.adressen.migrations.0016_email_konto_adresse")
    modul.angleichen(django_apps, None)
    stand = []
    for a, konto in paare:
        a.refresh_from_db()
        konto.refresh_from_db()
        stand.append((a.email, konto.email))
    assert stand == [("a@example.org", "a@example.org"), ("k@example.org", "k@example.org"),
                     ("x@example.org", "y@example.org")]  # fmt: skip


def test_migration_benennt_helfer_kategorien_um():
    """„Ehrenamtliche Helfer“ → „Helfer“, „Ehemalige Ehrenamtliche“ → „Ehemalige Helfer“:
    Zuordnungen bleiben; gibt es den neuen Namen schon, werden beide zusammengeführt."""
    import importlib

    from django.apps import apps as django_apps

    modul = importlib.import_module("apps.adressen.migrations.0017_kategorien_helfer")
    namen = set(AdressKategorie.objects.values_list("name", flat=True))
    assert {"Helfer", "Ehemalige Helfer"} <= namen  # frische Installation: schon umbenannt
    assert not {"Ehrenamtliche Helfer", "Ehemalige Ehrenamtliche"} & namen
    # alter Stand: „Helfer“ gibt es (von der Tafel angelegt) neben der alten Kategorie
    alt = AdressKategorie.objects.create(name="Ehrenamtliche Helfer")
    AdressKategorie.objects.filter(name="Ehemalige Helfer").update(name="Ehemalige Ehrenamtliche")
    a = Adresse.objects.create(art="person", nachname="Alt")
    a.kategorien.add(alt, AdressKategorie.objects.get(name="Ehemalige Ehrenamtliche"))
    modul.vorwaerts(django_apps, None)
    assert set(a.kategorien.values_list("name", flat=True)) == {"Helfer", "Ehemalige Helfer"}
    assert not AdressKategorie.objects.filter(name__startswith="Ehrenamtliche").exists()
    assert AdressKategorie.objects.filter(name="Helfer").count() == 1
    # und zurück (für das Einspielen einer älteren Version)
    modul.rueckwaerts(django_apps, None)
    assert set(a.kategorien.values_list("name", flat=True)) == {
        "Ehrenamtliche Helfer", "Ehemalige Ehrenamtliche"}  # fmt: skip
    modul.vorwaerts(django_apps, None)


def test_weitere_email_adressen(admin_client, pdf_text):
    """Neben der Haupt-E-Mail lassen sich weitere Adressen eintragen: geprüft, ohne Doppelte, in
    Ansicht, Liste (wählbare Spalte), Export, Import und Auskunft."""
    from apps.adressen import importieren

    a = Adresse.objects.create(art="person", vorname="Vera", nachname="Viel",
                               email="vera@example.org")  # fmt: skip
    url = reverse("adressen:bearbeiten", args=[a.pk])
    daten = {"art": "person", "vorname": "Vera", "nachname": "Viel", "email": "vera@example.org"}
    # ungültige Adresse: Fehler am Feld, nichts gespeichert
    antwort = admin_client.post(url, daten | {"email_weitere": "buero@example.org, kaputt"})
    assert "„kaputt“ ist keine gültige E-Mail-Adresse." in antwort.content.decode()
    # gültig: Trenner egal, Doppelte und die Haupt-E-Mail fallen weg
    wirr = "buero@example.org; VERA@example.org privat@example.org,buero@example.org"
    admin_client.post(url, daten | {"email_weitere": wirr})
    a.refresh_from_db()
    assert a.email_weitere == "buero@example.org, privat@example.org"
    assert a.emails == ["vera@example.org", "buero@example.org", "privat@example.org"]
    # ohne Haupt-E-Mail rückt die erste nach
    b = Adresse(art="person", nachname="Ohne", email_weitere="eins@example.org, zwei@example.org")
    b.clean()
    assert (b.email, b.email_weitere) == ("eins@example.org", "zwei@example.org")

    seite = admin_client.get(reverse("adressen:adresse", args=[a.pk])).content.decode()
    assert "Weitere E-Mail-Adressen" in seite and 'href="mailto:privat@example.org"' in seite
    liste = reverse("adressen:liste")
    inhalt = admin_client.get(liste).content.decode()
    assert 'value="email_weitere"' in inhalt and "privat@example.org" not in inhalt  # Vorgabe: aus
    admin_client.post(reverse("adressen:spalten"), {"spalte": ["vorname", "email_weitere"]})
    assert "privat@example.org" in admin_client.get(liste).content.decode()
    csv_text = admin_client.get(liste, {"aktion": "csv"}).content.decode("utf-8-sig")
    assert "email_weitere" in csv_text and "buero@example.org, privat@example.org" in csv_text
    auskunft = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[a.pk])))
    assert "privat@example.org" in auskunft

    # Import: Spalte freiwillig, wird geprüft und geordnet
    kopf = "nachname;plz;email;email_weitere\r\n"
    bericht = importieren.pruefen(kopf + "Neu;12345;neu@example.org;a@example.org, a@example.org"
                                  "\r\nSchief;12345;;nix\r\n")  # fmt: skip
    assert [d["email_weitere"] for d in bericht.neu] == ["a@example.org"]
    assert len(bericht.fehler) == 1 and "nix" in str(bericht.fehler[0])
    alt = importieren.pruefen("nachname;plz\r\nAlt;54321\r\n")  # Datei ohne die Spalte
    assert alt.neu[0]["email_weitere"] == ""


def test_telefonnummern_sind_anklickbar(admin_client, admin):
    """Telefon und Handy sind Links zum Anrufen (tel:), wie die E-Mail zum Schreiben – in der
    Adresse, im Adressbuch und in der Team-Liste; im Link nur Ziffern."""
    from apps.core.templatetags.liste import anrufen
    from apps.konten import verwaltung

    assert anrufen("0375 / 12 34-5") == '<a href="tel:037512345">0375 / 12 34-5</a>'
    assert anrufen("+49 (171) 555") == '<a href="tel:+49171555">+49 (171) 555</a>'
    assert anrufen("") == "" and anrufen(None) == "" and anrufen("privat") == "privat"
    assert "&lt;b&gt;" in anrufen("<b>0375 1</b>")  # nichts Eingetragenes wird ausgeführt

    a = Adresse.objects.create(art="person", vorname="Tina", nachname="Ton",
                               telefon="0375 12345", mobil="0171/555 66")  # fmt: skip
    verwaltung.konto_fuer_adresse(admin, a, [rollen.FAHRER])
    verwaltung.stammdaten_aus_adresse(a)
    for url in (reverse("adressen:adresse", args=[a.pk]), reverse("adressen:liste"),
                reverse("konten:ehrenamtliche")):  # fmt: skip
        seite = admin_client.get(url).content.decode()
        assert '<a href="tel:037512345">0375 12345</a>' in seite, url
        assert '<a href="tel:017155566">0171/555 66</a>' in seite, url


def test_druckliste_mehrfach_filtern_und_kategorie(admin_client, admin, client, anmelden,
                                                   benutzer_mit_rolle, recht_geben):  # fmt: skip
    """„Liste zusammenstellen“: Wer, Rolle, Ausgabestelle und Kategorie sind mehrfach wählbar;
    nach Kategorie (z. B. „Helfer“, „Ehemalige Helfer“) filtert jede Person mit Adressbuch-Recht."""
    from apps.konten import verwaltung

    def namen(c=admin_client, **filter_):
        seite = c.get(DRUCK, filter_ | {"spalte": ["nachname"]})
        return {zeile[0] for _, zeile in seite.context["vorschau"]}

    def person(nachname, rolle=None, art="ehrenamtlich"):
        a = Adresse.objects.create(art="person", vorname="V", nachname=nachname)
        if rolle:
            konto = verwaltung.konto_fuer_adresse(admin, a, [rolle])
            konto.beschaeftigung = art
            konto.save(update_fields=["beschaeftigung"])
        return a

    person("Fahrerin", rollen.FAHRER)
    person("Ausgeberin", rollen.AUSGABESTELLE, art="fest")
    ehemalig = person("Ehemals", rollen.BEIFAHRER)
    verwaltung.sperren(admin, ehemalig.konto)
    spender = person("Spenderin")
    spender.kategorien.add(AdressKategorie.objects.get(name="Spender"))
    helfer = AdressKategorie.objects.get(name=verwaltung.HELFER_KATEGORIE)
    ehemalige = AdressKategorie.objects.get(name=verwaltung.EHEMALIGE_KATEGORIE)
    alle = {"Fahrerin", "Ausgeberin", "Ehemals", "Spenderin"}
    assert alle <= namen()

    # Kategorie: eine oder mehrere
    assert namen(kategorie=[ehemalige.pk]) & alle == {"Ehemals"}
    assert namen(kategorie=[helfer.pk]) & alle == {"Fahrerin", "Ausgeberin", "Ehemals"}
    spender_pk = AdressKategorie.objects.get(name="Spender").pk
    assert namen(kategorie=[ehemalige.pk, spender_pk]) & alle == {"Ehemals", "Spenderin"}
    # Wer: mehrere Gruppen zusammen
    assert namen(mitarbeit=["angestellt"]) & alle == {"Ausgeberin"}
    assert namen(mitarbeit=["angestellt", "ohne_konto"]) & alle == {"Ausgeberin", "Spenderin"}
    # Rollen: mehrere; zusammen mit dem Status
    assert namen(rolle=[rollen.FAHRER, rollen.BEIFAHRER]) & alle == {"Fahrerin", "Ehemals"}
    assert namen(rolle=[rollen.FAHRER, rollen.BEIFAHRER], status="aktiv") & alle == {"Fahrerin"}
    # alte Links und leere Angaben zeigen weiter alle bzw. die Mitarbeitenden
    assert alle <= namen(mitarbeit="alle", rolle="", stelle="", kategorie="")
    assert namen(mitarbeit="mitarbeitende") & alle == {"Fahrerin", "Ausgeberin", "Ehemals"}

    seite = admin_client.get(DRUCK, {"kategorie": [helfer.pk, ehemalige.pk]}).content.decode()
    assert seite.count('name="kategorie"') >= 3 and "data-mehrfach" in seite
    assert f'name="kategorie" value="{helfer.pk}" ' in seite.replace("checked", " checked")
    # das PDF folgt den Filtern
    pdf = admin_client.get(DRUCK, {"kategorie": [ehemalige.pk], "aktion": "pdf"})
    assert pdf["Content-Type"] == "application/pdf"

    # ohne Mitarbeiter-Recht: Kategorie ja, Konto-Filter nein
    ohne = benutzer_mit_rolle("nur.adressen", rollen.AUSGABESTELLE)
    recht_geben(rollen.AUSGABESTELLE, "adressen.sehen")
    anmelden(client, ohne)
    inhalt = client.get(DRUCK).content.decode()
    assert 'name="kategorie"' in inhalt and 'name="rolle"' not in inhalt
    assert namen(client, kategorie=[spender_pk]) & alle == {"Spenderin"}
    assert alle <= namen(client, mitarbeit=["angestellt"])  # wird ohne Recht nicht angewandt


# ── Kategorien zusammenführen ────────────────────────────────────────────────


def test_kategorien_zusammenfuehren(admin_client, admin, markt):
    from apps.core.models import PapierkorbEintrag

    weg = AdressKategorie.objects.get(name="Lieferant/Markt")
    bleibt = AdressKategorie.objects.create(name="Markt")
    beide = Adresse.objects.create(organisation="Bäckerei Probe", plz="12345", ort="Musterstadt")
    beide.kategorien.set([weg, bleibt])
    url = reverse("adressen:kategorien_zusammenfuehren")
    liste = admin_client.get(reverse("kunden:liste", args=["adresskategorien"])).content.decode()
    assert url in liste
    # Erst ansehen: wie viele Adressen es betrifft
    seite = admin_client.get(url, {"weg": weg.pk, "bleibt": bleibt.pk}).content.decode()
    assert "<strong>2</strong> Adressen" in seite and "1 davon hat sie schon" in seite
    assert AdressKategorie.objects.filter(pk=weg.pk).exists()  # Ansehen ändert nichts
    antwort = admin_client.post(url, {"weg": weg.pk, "bleibt": bleibt.pk}, follow=True)
    assert "zusammengeführt (2 Adressen)" in antwort.content.decode()
    assert not AdressKategorie.objects.filter(pk=weg.pk).exists()
    assert list(markt.kategorien.values_list("name", flat=True)) == ["Markt"]
    assert list(beide.kategorien.values_list("name", flat=True)) == ["Markt"]
    # Aus dem Papierkorb kommt die alte Kategorie samt ihren Adressen zurück
    from apps.core import papierkorb

    eintrag = PapierkorbEintrag.objects.get(art="Adresskategorie")
    assert eintrag.recht == "einstellungen.listen"
    papierkorb.wiederherstellen(eintrag, admin)
    assert set(markt.kategorien.values_list("name", flat=True)) == {"Markt", "Lieferant/Markt"}


def test_kategorien_zusammenfuehren_schutz(admin_client, client, anmelden, benutzer_mit_rolle):
    spender = AdressKategorie.objects.get(name="Spender")
    partner = AdressKategorie.objects.get(name="Partner")
    url = reverse("adressen:kategorien_zusammenfuehren")
    # Was bintafeln selbst setzt, kann nicht wegfallen – auch nicht mit einer gebauten Anfrage
    antwort = admin_client.post(url, {"weg": spender.pk, "bleibt": partner.pk})
    assert "setzt bintafeln selbst" in antwort.content.decode()
    assert AdressKategorie.objects.filter(pk=spender.pk).exists()
    seite = admin_client.get(url).content.decode()
    wahl_weg = seite.split('id="weg"')[1].split("</select>")[0]
    assert "Partner" in wahl_weg and "Spender" not in wahl_weg and "Helfer" not in wahl_weg
    # dieselbe zweimal, nur eine gewählt
    antwort = admin_client.post(url, {"weg": partner.pk, "bleibt": partner.pk})
    assert "zwei verschiedene Kategorien" in antwort.content.decode()
    assert (
        "Bitte beide Kategorien wählen"
        in admin_client.get(url, {"weg": partner.pk}).content.decode()
    )
    assert AdressKategorie.objects.filter(pk=partner.pk).exists()
    # ohne das Recht für die Listen nicht erreichbar
    anmelden(client, benutzer_mit_rolle("buero-ohne", rollen.BUERO))
    assert client.get(url).status_code == 403
    assert client.post(url, {"weg": partner.pk, "bleibt": spender.pk}).status_code == 403
    assert AdressKategorie.objects.filter(pk=partner.pk).exists()


def test_email_eines_kontos_nicht_ueber_das_adressbuch_aendern(admin, benutzer_mit_rolle):
    """Wer nur Adressen bearbeiten darf, ändert nicht die E-Mail eines Kontos – dorthin geht der
    Link von „Passwort vergessen“."""
    from django.forms.models import model_to_dict

    from apps.adressen.forms import AdresseForm
    from apps.konten import verwaltung

    admin.email = "chefin@example.org"
    admin.save()
    verwaltung.adresse_abgleichen(admin)
    a = Adresse.objects.get(konto=admin)
    daten = {k: v for k, v in model_to_dict(a).items() if v not in (None, "", [])}
    daten["email"] = "fremd@example.org"
    # Büro: darf Adressen bearbeiten, aber keine Mitarbeitenden verwalten
    buero = benutzer_mit_rolle("bine", rollen.BUERO)
    form = AdresseForm(daten, instance=a, konto_waehlbar=False, verwalter=buero)
    assert not form.is_valid() and "Anmelde-Konto" in str(form.errors["email"])
    # Admin: darf
    form = AdresseForm(daten, instance=Adresse.objects.get(pk=a.pk), konto_waehlbar=True,
                       verwalter=admin)  # fmt: skip
    assert "email" not in form.errors and form.email_aenderbar()


def test_suche_und_sortierung_nach_strasse(admin_client):
    for name, strasse in (("Zander", "birkenweg 3"), ("Abel", "Ahornallee 12"), ("Moll", ""),
                          ("Kern", "Cäcilienstraße 1")):  # fmt: skip
        Adresse.objects.create(art="person", nachname=name, strasse=strasse)
    liste = reverse("adressen:liste")
    html = admin_client.get(liste + "?q=birkenw").content.decode()
    assert "Zander" in html and "Abel" not in html
    assert 'placeholder="Name, Straße, Ort' in html

    def folge(sort):
        html = admin_client.get(f"{liste}?sort={sort}").content.decode()
        return sorted(("Abel", "Zander", "Kern", "Moll"), key=html.index)

    # ohne Groß-/Kleinschreibung; die Adresse ohne Straße steht in beiden Richtungen am Ende
    assert folge("strasse") == ["Abel", "Zander", "Kern", "Moll"]
    assert folge("-strasse") == ["Kern", "Zander", "Abel", "Moll"]


# --- Bankverbindung, Mandat und Spenden-Abo (ADR 0190) -------------------------------------------

IBAN = "DE89370400440532013000"  # die bekannte Beispiel-IBAN, kein echtes Konto


def test_iban_pruefen():
    from apps.adressen.models import iban_gueltig, iban_normal

    assert iban_normal(" de89 3704 0044 0532 0130 00 ") == IBAN
    assert iban_gueltig("DE89 3704 0044 0532 0130 00")
    assert not iban_gueltig("DE89370400440532013001")  # Prüfziffer
    assert not iban_gueltig("DE89") and not iban_gueltig("1234567890123456")


def test_titel_zweite_zeile_und_eheleute():
    from apps.serienbriefe.empfaenger import briefanrede

    p = Adresse(art=Adresse.Art.PERSON, anrede="Eheleute", titel="Dr.", vorname="Erika und Max",
                nachname="Muster", strasse="Weg 2", zusatz="c/o Probe", plz="12345",
                ort="Musterstadt")  # fmt: skip
    assert p.anschrift_zeilen == ["Eheleute Dr. Erika und Max Muster", "c/o Probe", "Weg 2",
                                  "12345 Musterstadt"]  # fmt: skip
    assert briefanrede("Eheleute", "Erika und Max", "Muster", False) == (
        "Sehr geehrte Eheleute Muster,")  # fmt: skip
    assert briefanrede("Familie", "", "Muster", False) == "Sehr geehrte Familie Muster,"


def test_bankdaten_nur_mit_recht(admin_client, benutzer_mit_rolle, anmelden, recht_geben,
                                 pdf_text):  # fmt: skip
    from django.test import Client

    from apps.adressen.models import Bankverbindung
    from apps.core.models import PapierkorbEintrag

    a = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Erika", nachname="Muster")
    seite = reverse("adressen:adresse", args=[a.pk])
    bank = reverse("adressen:bankdaten", args=[a.pk])
    # ohne das Recht: kein Abschnitt, keine Seite
    recht_geben(rollen.BUERO, "adressen.sehen", "adressen.bearbeiten")
    buero = anmelden(Client(), benutzer_mit_rolle("bine", rollen.BUERO))
    assert "Bankverbindung" not in buero.get(seite).content.decode()
    assert buero.get(bank).status_code == 403
    # mit dem Recht (Admin): eintragen, prüfen, ansehen
    assert "Keine Bankverbindung" in admin_client.get(seite).content.decode()
    angaben = {"iban": "de89 3704 0044 0532 0130 00", "zahlungsart": "lastschrift",
               "mandat_art": "Basismandat", "mandat_erteilt_am": "03.02.2025",
               "mandat_gueltig_bis": "", "abo": "monat", "abo_betrag": ""}  # fmt: skip
    html = admin_client.post(bank, angaben).content.decode()
    assert "Bitte den Betrag des Spenden-Abos angeben" in html
    html = admin_client.post(bank, angaben | {"iban": "DE00123", "abo_betrag": "10"})
    assert "Diese IBAN stimmt nicht" in html.content.decode()
    admin_client.post(bank, angaben | {"abo_betrag": "10,00"})
    b = Bankverbindung.objects.get(adresse=a)
    assert (b.iban, b.abo, b.abo_betrag, b.mandat_erteilt_am) == (
        IBAN, "monat", 10, dt.date(2025, 2, 3))  # fmt: skip
    html = admin_client.get(seite).content.decode()
    assert "DE89 3704 0044 0532 0130 00" in html and "monatlich, 10,00 €" in html
    assert "Basismandat" in html and "03.02.2025" in html
    # die Auskunft nennt die Bankdaten
    text = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[a.pk])))
    assert "Bankverbindung und Spenden-Abo" in text and "DE89 3704" in text
    # alles geleert: der Datensatz geht in den Papierkorb
    admin_client.post(bank, dict.fromkeys(angaben, ""))
    assert not Bankverbindung.objects.exists()
    assert PapierkorbEintrag.objects.filter(art="Bankverbindung").exists()


def test_filter_ohne_kategorie(admin_client, markt):
    """Kategorie „– ohne Kategorie –“ zeigt Adressen, die keine tragen – auch zusammen mit einer
    gewählten Kategorie (dann genügt eines von beiden)."""
    ohne = Adresse.objects.create(art="person", vorname="Ole", nachname="Ohnekat")
    presse = Adresse.objects.create(art="person", vorname="Pia", nachname="Presse")
    presse.kategorien.add(AdressKategorie.objects.get(name="Presse"))
    antwort = admin_client.get(LISTE, {"kategorie": "ohne", "anzahl": "alle"})
    gefunden = {a.pk for a in antwort.context["seite"]}
    assert ohne.pk in gefunden and markt.pk not in gefunden and presse.pk not in gefunden
    assert "– ohne Kategorie –" in antwort.content.decode()
    kat = AdressKategorie.objects.get(name="Presse").pk
    antwort = admin_client.get(LISTE, {"kategorie": ["ohne", kat], "anzahl": "alle"})
    gefunden = {a.pk for a in antwort.context["seite"]}
    assert {ohne.pk, presse.pk} <= gefunden and markt.pk not in gefunden


def test_doppelte_namen_finden(admin_client):
    """„Nur doppelte Namen“: gleiche Namenswörter, egal in welchem Feld und in welcher
    Reihenfolge; Umlaute, Titel und Satzzeichen zählen nicht. Gleiche stehen untereinander."""
    from apps.adressen import doppelte

    p = Adresse.Art.PERSON
    clara = [
        Adresse.objects.create(art=p, vorname="Clara", nachname="Mustermann"),
        Adresse.objects.create(art=p, vorname="", nachname="Clara Mustermann"),
        Adresse.objects.create(art=p, vorname="Mustermann", nachname="Clara"),
        Adresse.objects.create(art=p, vorname="", nachname="MUSTERMANN, Clara"),
        Adresse.objects.create(art=p, titel="Dr.", vorname="Dr. Clara", nachname="Mustermann"),
    ]
    juergen = [Adresse.objects.create(art=p, vorname="Jürgen", nachname="Groß"),
               Adresse.objects.create(art=p, vorname="", nachname="Juergen Gross")]  # fmt: skip
    Adresse.objects.create(art=p, vorname="Max", nachname="Mustermann")
    Adresse.objects.create(art=p, vorname="Clara", nachname="Beispiel")
    assert doppelte.schluessel("Mustermann", "Clara") == doppelte.schluessel("", "Clara Mustermann")
    antwort = admin_client.get(reverse("adressen:liste"), {"doppelte": "1", "anzahl": "alle"})
    reihe = [a.pk for a in antwort.context["seite"]]
    assert sorted(reihe) == sorted(a.pk for a in clara + juergen)
    # Gleiche stehen untereinander
    positionen = sorted(reihe.index(a.pk) for a in clara)
    assert positionen == list(range(positionen[0], positionen[0] + len(clara)))
    html = antwort.content.decode()
    assert "Nur doppelte Namen" in html and "auch als:" in html
    # zusammen mit anderen Filtern
    antwort = admin_client.get(reverse("adressen:liste"), {"doppelte": "1", "q": "Gross"})
    assert {a.pk for a in antwort.context["seite"]} == {juergen[1].pk}
    assert "Groß" in antwort.content.decode()  # der andere Eintrag als „auch als“


def test_gleiche_maerkte_an_verschiedenen_orten_sind_nicht_doppelt(admin_client):
    """Organisationen mit gleichem Namen sind nur doppelt, wenn auch die Anschrift gleich ist –
    Filialen einer Kette an verschiedenen Standorten nicht."""
    from apps.adressen import doppelte

    def markt(strasse, plz, ort="Musterstadt"):
        return Adresse.objects.create(art="organisation", organisation="Frischmarkt Discount",
                                      strasse=strasse, plz=plz, ort=ort)  # fmt: skip

    a = markt("Hauptstraße 12", "12345")
    b = markt("Hauptstr. 12", "12345")  # derselbe Standort, anders geschrieben
    markt("Bahnhofstraße 3", "12345")  # andere Filiale
    markt("Hauptstraße 12", "54321", "Anderswo")  # gleiche Straße, anderer Ort
    assert doppelte.anschrift("Hauptstraße 12", "12345", "") == doppelte.anschrift(
        "Hauptstr.12", "12345 ", "Musterstadt")  # fmt: skip
    antwort = admin_client.get(reverse("adressen:liste"), {"doppelte": "1", "anzahl": "alle"})
    assert {x.pk for x in antwort.context["seite"]} == {a.pk, b.pk}


def test_adresse_mit_knopf_karte(admin_client):
    """Neben der Anschrift steht der Knopf „Karte“ (Google Maps) – nur mit Straße und Ort."""
    from apps.core.models import TafelEinstellungen

    a = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Erika", nachname="Beispiel",
                               strasse="Lindenweg 3", plz="12345", ort="Musterstadt")  # fmt: skip
    seite = admin_client.get(reverse("adressen:adresse", args=[a.pk])).content.decode()
    assert 'class="anschrift-karte"' in seite and "google.com/maps/search/" in seite
    assert "Lindenweg+3%2C+12345+Musterstadt" in seite
    # mit der Anschrift der Tafel: die Route von dort
    TafelEinstellungen.objects.update(strasse="Hauptstraße 1", plz="12345", ort="Musterstadt")
    assert "google.com/maps/dir/" in admin_client.get(
        reverse("adressen:adresse", args=[a.pk])).content.decode()  # fmt: skip
    ohne = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Max", nachname="Probe")
    seite = admin_client.get(reverse("adressen:adresse", args=[ohne.pk])).content.decode()
    assert "anschrift-karte" not in seite
