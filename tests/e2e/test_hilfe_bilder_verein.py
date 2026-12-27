"""Bilder für das Handbuch: Anträge, Aufnahme, Sonderaktionen, Adressbuch, Mitglieder,
Serienbriefe, Spenden, Zuwendungsbestätigungen, Statistik (Werkzeug und Anleitung in
``hilfe_bilder.py``)."""

import datetime as dt
import re
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.adressen.models import Adresse, AdressKategorie
from apps.antraege.models import Antrag, AntragEinstellungen, AntragPerson
from apps.ausgabe.models import Sonderaktion, SonderaktionAuswahl, Teilnahme
from apps.kunden.models import Abholung, Ausgabestelle, Einkommensart, Haushalt, Person
from apps.mitglieder.models import Mitglied
from apps.spenden.models import Spende, SpendenEinstellungen
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

JAHR = timezone.localdate().year


def _antrag(**mehr) -> Antrag:
    daten = {"vorname": "Erika", "nachname": "Muster", "geburtsdatum": dt.date(1961, 4, 12),
             "strasse": "Erfundene Gasse 1", "plz": "12345", "ort": "Musterstadt",
             "telefon": "0123 456789", "email": "erika@example.org", **mehr}  # fmt: skip
    return Antrag.objects.create(**daten)


def _spender():
    spender = AdressKategorie.objects.get(name="Spender")
    probe = Adresse.objects.create(art="person", anrede="Herr", vorname="Max", nachname="Probe",
                                   strasse="Lindenweg 2", plz="12345", ort="Musterstadt",
                                   email="max.probe@example.org",
                                   einwilligung_post=dt.date(JAHR, 1, 10))  # fmt: skip
    markt = Adresse.objects.create(organisation="Frischmarkt Beispiel", ansprechperson="Lena Test",
                                   strasse="Marktplatz 5", plz="12345", ort="Musterstadt",
                                   telefon="0123 98765")  # fmt: skip
    verein = Adresse.objects.create(organisation="Förderkreis Musterstadt", plz="12345",
                                    ort="Musterstadt")  # fmt: skip
    for a in (probe, markt, verein):
        a.kategorien.add(spender)
    return probe, markt, verein


def _ohne_menue(seite):
    """Menü einfahren, damit die Bilder nur den Inhalt zeigen (bleibt beim Seitenwechsel)."""
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()


# --- Anträge und Aufnahme ---------------------------------------------------------------------


def test_hilfe_bild_antrag_formular(seite, admin, muster):
    e = AntragEinstellungen.laden()
    e.aktiv = True
    e.save()
    seite.set_viewport_size({"width": 1000, "height": 860})
    seite.goto("/antrag/de/")
    hinweis = seite.locator("#sprach-hinweis")
    expect(hinweis).to_be_visible()
    seite.locator(".sprach-hinweis-zu").click()
    expect(hinweis).to_be_hidden()
    seite.get_by_label("Vorname").first.fill("Erika")
    seite.get_by_label("Nachname").first.fill("Muster")
    formular = seite.locator("form.antrag-formular")
    art = formular.locator("> .feld").first
    namen = formular.locator(".reihe-3").first
    aufnehmen(seite, "antraege-formular", [seite.locator("header.kopf"), art, namen],
              Marke(seite.locator("#sprache"), nummer=1, von="unten", laenge=40),
              Marke(art, "rahmen", 2),
              Marke(namen, "rahmen", 3))  # fmt: skip


def test_hilfe_bild_antrag_pflichtangaben(seite, admin, muster):
    """Pflichtangaben fehlen: rote Felder, Kasten über dem Knopf, gesperrter Knopf."""
    e = AntragEinstellungen.laden()
    e.aktiv = True
    e.save()
    seite.set_viewport_size({"width": 700, "height": 900})
    seite.goto("/antrag/de/")
    seite.locator(".sprach-hinweis-zu").click()
    seite.get_by_label("Vorname").first.fill("Erika")
    for name in ("Nachname", "Geburtsdatum"):
        seite.get_by_label(name).first.fill("Muster" if name == "Nachname" else "03.02.1980")
    seite.locator(".antrag-absenden").click(force=True)
    kasten = seite.locator("#antrag-pruefung")
    expect(kasten).to_be_visible()
    feld = seite.locator(".feld.hat-fehler").first
    aufnehmen(seite, "antraege-pflichtangaben",
              [kasten, seite.locator(".antrag-absenden"), seite.locator(".antrag-noch-offen")],
              Marke(kasten, "rahmen", 1),
              Marke(seite.locator(".antrag-absenden"), "rahmen", 2))  # fmt: skip
    assert feld.is_visible()


def test_hilfe_bild_antraege_liste(angemeldet, admin, muster):
    _antrag(vorname="Jonas", nachname="Probe", geburtsdatum=dt.date(1990, 2, 1),
            email="jonas@example.org", staatsangehoerigkeit="deutsch")  # fmt: skip
    a = _antrag(staatsangehoerigkeit="deutsch")
    seite = oeffnen(angemeldet, admin, reverse("antraege:liste"), breite=1850)
    _ohne_menue(seite)
    zeile = seite.locator("tr", has=seite.get_by_role("link", name=a.nummer, exact=True))
    aufnehmen(seite, "antraege-liste", seite.locator("section.karte").first,
              Marke(seite.locator(".liste-kopf"), "rahmen", 1),
              Marke(zeile.locator(".zeilen-aktionen"), "rahmen", 2),
              Marke(zeile.locator("a.aufnehmen"), nummer=3, von="rechts", laenge=40))  # fmt: skip


def _aufnahme_daten(muster):
    from apps.kunden.models import Kundengruppe

    stelle = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    stelle.strasse, stelle.plz, stelle.ort = "Marktplatz 1", "12345", "Musterstadt"
    stelle.save()
    Ausgabestelle.objects.filter(name="Ausgabestelle Nord").update(
        strasse="Feldweg 3", plz="12347", ort="Musterstadt")  # fmt: skip
    Einkommensart.objects.create(bezeichnung="Bürgergeld", aktiv=True)
    muster.strasse, muster.plz, muster.ort = "Alte Straße 9", "12345", "Musterstadt"
    muster.save()
    gruppe = muster.kundengruppe
    gruppe.maximum = 40
    gruppe.save()
    Kundengruppe.objects.create(kuerzel="B", name="Gruppe B", ausgabestelle=stelle, maximum=40,
                                wochentage="Di, Do")  # fmt: skip
    a = _antrag(vorname="Muster", nachname="Erika", strasse="Neue Straße 7")
    AntragPerson.objects.create(antrag=a, vorname="Max", nachname="Muster",
                                geburtsdatum=dt.date(2014, 9, 3))  # fmt: skip
    return a


def test_hilfe_bild_aufnahme(angemeldet, admin, muster):
    a = _aufnahme_daten(muster)
    seite = oeffnen(angemeldet, admin, reverse("antraege:aufnahme", args=[a.pk]))
    _ohne_menue(seite)
    treffer = seite.locator('input[name="haushalt"][value="00042"]')
    treffer.check()
    weiter = seite.get_by_role("button", name="Weiter")
    aufnehmen(seite, "aufnahme-kunde", [seite.locator("section.karte").first,
                                         seite.locator("form section.karte")],
              Marke(treffer, nummer=1, von="oben", laenge=40),
              Marke(seite.locator(".treffer-neu"), "rahmen", 2),
              Marke(weiter, nummer=3, von="unten", laenge=25))  # fmt: skip
    weiter.click()
    seite.locator('input[name="wahl_strasse"][value="antrag"]').check()
    aufnehmen(seite, "aufnahme-abgleich", [seite.locator("section.karte").first,
                                            seite.locator("form section.karte")],
              Marke(seite.locator('input[name="wahl_vorname"][value="bestand"]'), nummer=1),
              Marke(seite.locator('input[name="wahl_strasse"][value="antrag"]'), nummer=2),
              Marke(seite.get_by_role("button", name="Weiter"), nummer=3, von="unten",
                    laenge=25))  # fmt: skip
    seite.get_by_role("button", name="Weiter").click()
    expect(seite.get_by_role("heading", name="3. Angehörige")).to_be_visible()
    seite.goto(reverse("antraege:aufnahme_schritt", args=[a.pk, "gruppe"]))
    weg = seite.get_by_role("link", name="Ausgabestelle Nord ↗")
    aufnehmen(seite, "aufnahme-gruppe", [seite.locator("form section.karte").first],
              Marke(seite.locator("#kunden-adresse"), nummer=1, von="oben", laenge=30),
              Marke(weg, nummer=2, von="rechts", laenge=40),
              Marke(seite.locator('input[name="kundengruppe"]').first, nummer=3, von="links",
                    laenge=30))  # fmt: skip


# --- Sonderaktionen ---------------------------------------------------------------------------


def test_hilfe_bild_sonderaktion(angemeldet, admin, muster):
    heute = timezone.localdate()
    seite = oeffnen(angemeldet, admin, reverse("ausgabe:sonderaktion_neu"))
    _ohne_menue(seite)
    seite.get_by_label("Bezeichnung").fill("Weihnachtsaktion")
    seite.get_by_label("Von").fill(heute.isoformat())
    seite.get_by_label("Bis einschließlich").fill((heute + dt.timedelta(days=14)).isoformat())
    menge = seite.get_by_label("Wie viel je Haushalt")
    menge.select_option("je_kind")
    seite.get_by_label("Nur Haushalte mit Kindern").check()
    seite.get_by_label("Hinweis für den Einlass").fill("Nur gegen Unterschrift ausgeben")
    seite.get_by_label("Auswahlmöglichkeiten").fill("Spielzeug\nKleidung")
    aufnehmen(seite, "sonderaktionen-neu", seite.locator("section.karte").first,
              Marke(seite.locator(".formular-raster .feld").nth(0), "rahmen", 1),
              Marke(menge, "rahmen", 2),
              Marke(seite.get_by_label("Hinweis für den Einlass"), "rahmen", 3),
              Marke(seite.get_by_label("Auswahlmöglichkeiten"), "rahmen", 4),
              Marke(seite.get_by_role("button", name="Anlegen"), nummer=5, von="rechts",
                    laenge=40))  # fmt: skip

    aktion = Sonderaktion.objects.create(bezeichnung="Schulranzen", von=heute,
                                         bis=heute + dt.timedelta(days=14),
                                         menge=Sonderaktion.Menge.JE_KIND)  # fmt: skip
    rot = SonderaktionAuswahl.objects.create(aktion=aktion, bezeichnung="Ranzen rot")
    blau = SonderaktionAuswahl.objects.create(aktion=aktion, bezeichnung="Ranzen blau")
    stelle = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    for nummer, wahl, stueck in (("00042", rot, 1), ("00057", blau, 2), ("00063", rot, 1)):
        Teilnahme.objects.create(aktion=aktion, kundennummer=nummer, auswahl=wahl,
                                 menge=stueck, ausgabestelle=stelle,
                                 eingetragen_von="Clara Beispiel")  # fmt: skip
    seite.goto(reverse("ausgabe:sonderaktion", args=[aktion.pk]))
    aufnehmen(seite, "sonderaktionen-ergebnis", seite.locator("section.karte").first,
              Marke(seite.locator(".sonderaktion-uebersicht table.kompakt"), "rahmen", 1),
              Marke(seite.locator("#stelle").locator("xpath=ancestor::form[1]"), "rahmen", 2),
              Marke(seite.locator("table.tabelle").last, "rahmen", 3),
              Marke(seite.get_by_role("link", name="CSV-Export"), "rahmen", 4),
              Marke(seite.locator("table.sonderaktion-stellen"), "rahmen", 5),
              Marke(seite.locator("form.sonderaktion-pdf"), "rahmen", 6))  # fmt: skip


def test_hilfe_bild_sonderaktion_nachtragen(angemeldet, admin, muster):
    """Teilnahmen nachtragen (ADR 0241): „alle anhaken“, Auswahl, eintragen."""
    seite = angemeldet(admin)
    heute = timezone.localdate()
    gestern = heute - dt.timedelta(days=1)
    gruppe, stelle = muster.kundengruppe, muster.kundengruppe.ausgabestelle
    haushalte = [muster]
    for nummer, vorname, nachname, ausweis in (
        ("00057", "Jonas", "Beispiel", heute + dt.timedelta(days=90)),
        ("00063", "Lena", "Probe", heute + dt.timedelta(days=60)),
        ("00071", "Paul", "Erfunden", None),
    ):
        h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=gruppe,
                                    ausweis_gueltig_bis=ausweis)  # fmt: skip
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname=vorname,
                              nachname=nachname, geburtsdatum=dt.date(1975, 3, 1))  # fmt: skip
        haushalte.append(h)
    for h in haushalte:
        Abholung.objects.create(haushalt=h, datum=gestern, ausgabestelle=stelle)
    aktion = Sonderaktion.objects.create(bezeichnung="Wintergutschein", von=gestern,
                                         bis=heute + dt.timedelta(days=14))  # fmt: skip
    SonderaktionAuswahl.objects.create(aktion=aktion, bezeichnung="Gutschein 20 €")
    Teilnahme.objects.create(aktion=aktion, kundennummer="00063", menge=1, ausgabestelle=stelle,
                             eingetragen_von="Clara Beispiel")  # fmt: skip
    seite.goto(reverse("ausgabe:sonderaktion_nachtragen", args=[aktion.pk])
               + f"?datum={gestern:%Y-%m-%d}&stelle={stelle.pk}")  # fmt: skip
    seite.get_by_label("Alle anhaken").check()
    expect(seite.locator('input[name="nummer"]:checked')).to_have_count(2)
    seite.select_option("#auswahl", label="Gutschein 20 €")
    aufnehmen(seite, "sonderaktionen-nachtragen", seite.locator("section.karte").first,
              Marke(seite.locator("form.filter"), "rahmen", 1),
              Marke(seite.get_by_label("Alle anhaken"), nummer=2, von="links"),
              Marke(seite.locator("#zeigen"), "rahmen", 3),
              Marke(seite.get_by_role("button", name="Angehakte eintragen"), nummer=4,
                    von="rechts"))  # fmt: skip
    seite.get_by_role("button", name="Angehakte eintragen").click()
    expect(seite.get_by_text("2 Haushalte nachgetragen")).to_be_visible()
    assert Teilnahme.objects.filter(aktion=aktion).count() == 3


# --- Adressbuch und Mitglieder ----------------------------------------------------------------


def test_hilfe_bild_adressbuch(angemeldet, admin, muster):
    probe, _, _ = _spender()
    Mitglied.objects.create(adresse=probe, nummer="17", art="Aktives Mitglied",
                            eintritt=dt.date(2019, 5, 1))  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("adressen:liste"))
    _ohne_menue(seite)
    aufnehmen(seite, "adressbuch-liste", seite.locator("section.karte").first,
              Marke(seite.locator("#q"), "rahmen", 1),
              Marke(seite.locator("#verein"), nummer=2, von="unten", laenge=40),
              Marke(seite.locator("a.knopf-zweitrangig", has_text="Mitglieder"), "rahmen", 3),
              Marke(seite.get_by_role("link", name="+ Neue Adresse"), "rahmen", 4))  # fmt: skip


def test_hilfe_bild_kategorien_zusammenfuehren(angemeldet, admin, muster):
    weg = AdressKategorie.objects.get(name="Lieferant/Markt")
    bleibt = AdressKategorie.objects.create(name="Markt")
    for name in ("Frischmarkt Muster", "Bäckerei Probe"):
        Adresse.objects.create(organisation=name, plz="12345", ort="Musterstadt").kategorien.add(
            weg
        )
    url = reverse("adressen:kategorien_zusammenfuehren")
    seite = oeffnen(angemeldet, admin, f"{url}?weg={weg.pk}&bleibt={bleibt.pk}")
    knopf = seite.get_by_role("button", name=re.compile("zusammenführen"))
    aufnehmen(
        seite,
        "adressbuch-kategorien-zusammenfuehren",
        seite.locator("section.karte"),
        Marke(seite.locator("#weg"), nummer=1, von="rechts"),
        Marke(seite.locator("#bleibt"), nummer=2, von="rechts"),
        Marke(seite.get_by_role("button", name="Ansehen"), nummer=3, von="rechts"),
        Marke(knopf, nummer=4, von="rechts"),
    )


def test_hilfe_bild_dauerspender(angemeldet, admin, muster):
    from apps.adressen.models import Bankverbindung

    for vorname, nachname, abo, betrag in (("Erika", "Beispiel", "monat", "10.00"),
                                           ("Max", "Probe", "monat", "25.00"),
                                           ("Ida", "Muster", "quartal", "30.00"),
                                           ("Karl", "Erfunden", "jahr", "120.00")):  # fmt: skip
        adresse = Adresse.objects.create(art="person", vorname=vorname, nachname=nachname)
        Bankverbindung.objects.create(adresse=adresse, abo=abo, abo_betrag=Decimal(betrag))
    seite = oeffnen(angemeldet, admin, reverse("adressen:dauerspender"))
    aufnehmen(
        seite,
        "adressbuch-dauerspender",
        seite.locator("main"),
        Marke(seite.locator("#monat"), "rahmen", 1),
        Marke(seite.get_by_role("link", name="Liste aus Excel einlesen"), nummer=2, von="rechts"),
        Marke(seite.get_by_role("heading", name=re.compile("Monatlich")), nummer=3, von="rechts"),
    )


def test_hilfe_bild_mitglied_aufnehmen(angemeldet, admin, muster):
    seite = oeffnen(angemeldet, admin, reverse("adressen:neu") + "?mitglied=1")
    _ohne_menue(seite)
    seite.get_by_label("Vorname").first.fill("Lena")
    seite.get_by_label("Nachname").first.fill("Test")
    bereich = seite.locator("section.mitglied-wahl")
    haken = bereich.locator("label", has=seite.locator('input[name="ist_mitglied"]'))
    expect(haken.locator("input")).to_be_checked()
    bereich.scroll_into_view_if_needed()
    knopf = seite.get_by_role("button", name="Speichern")
    aufnehmen(seite, "mitglieder-aufnehmen", [bereich, knopf],
              Marke(haken.locator("input"), nummer=1, laenge=60),
              Marke(seite.locator("#id_m-nummer"), "rahmen", 2),
              Marke(seite.locator("#id_m-art"), "rahmen", 2),
              Marke(seite.locator("#id_m-eintritt"), "rahmen", 2),
              Marke(knopf, nummer=3, von="unten", laenge=30))  # fmt: skip


# --- Serienbriefe -----------------------------------------------------------------------------


def test_hilfe_bild_serienbrief(angemeldet, admin, muster):
    probe, markt, _ = _spender()
    markt.einwilligung_post = dt.date(JAHR, 1, 3)
    markt.save()
    Spende.objects.create(adresse=probe, datum=dt.date(JAHR, 2, 1), betrag=Decimal("150"))
    Spende.objects.create(adresse=markt, datum=dt.date(JAHR, 3, 1), betrag=Decimal("80"))
    seite = oeffnen(angemeldet, admin, reverse("serienbriefe:erstellen"), breite=1400)
    _ohne_menue(seite)
    seite.get_by_label("Vorlage").select_option(index=1)
    seite.locator("#id_quelle summary").click()
    seite.locator("#id_quelle").get_by_label("Spender eines Jahres", exact=True).check()
    seite.keyboard.press("Escape")
    formular = seite.locator("form.serienbrief-auswahl")
    raster = formular.locator(".formular-raster")
    aufnehmen(seite, "serienbriefe-auswahl", [raster.first, raster.last],
              Marke(seite.locator("#id_vorlage"), "rahmen", 1),
              Marke(seite.locator("#id_quelle"), "rahmen", 2),
              Marke(seite.locator("#id_mindestbetrag"), "rahmen", 3))  # fmt: skip
    from apps.kunden.models import Kundengruppe

    for kuerzel, tag in (("B", "Mo"), ("C", "Di"), ("D", "Mi"), ("E", "Do"), ("F", "Fr"),
                         ("G", "Sa"), ("H", "Mo"), ("I", "Di")):  # fmt: skip
        Kundengruppe.objects.create(kuerzel=kuerzel, name=f"Gruppe {kuerzel}", wochentage=tag)
    seite.reload()  # Menü bleibt eingefahren
    seite.get_by_label("Vorlage").select_option(index=1)
    wahl = seite.locator("details#id_quelle")
    wahl.locator("summary").click()
    wahl.get_by_label("Spender eines Jahres", exact=True).uncheck()
    wahl.get_by_label("Kunden (Haushalte)", exact=True).check()
    seite.keyboard.press("Escape")
    menue = seite.locator("details#id_kundengruppen")
    menue.locator("summary").click()
    menue.get_by_label("Gruppe A").check()
    aufnehmen(seite, "serienbriefe-kundengruppen", [formular.locator(".formular-raster").last,
                                                    menue.locator(".mehrfach-liste")],
              Marke(menue.locator("summary"), "rahmen", 1),
              Marke(menue.locator(".mehrfach-suche"), nummer=2, von="rechts"),
              Marke(menue.locator(".mehrfach-eintrag").first, "rahmen", 3))  # fmt: skip
    seite.keyboard.press("Escape")
    wahl.locator("summary").click()
    wahl.get_by_label("Kunden (Haushalte)", exact=True).uncheck()
    wahl.get_by_label("Spender eines Jahres", exact=True).check()
    seite.keyboard.press("Escape")
    seite.get_by_role("button", name="Vorschau").click()
    pdf = seite.get_by_role("button", name="PDF mit Briefen erzeugen (2)")
    # einzelne Empfänger abhaken: die Zahl im Knopf läuft mit, „Alle anhaken“ holt sie zurück
    haken = seite.locator("#sb-empfaenger input[name=an]")
    expect(haken).to_have_count(2)
    haken.first.uncheck()
    expect(seite.get_by_role("button", name="PDF mit Briefen erzeugen (1)")).to_be_visible()
    seite.get_by_role("button", name="Keinen").click()
    expect(seite.get_by_role("button", name="PDF mit Briefen erzeugen (0)")).to_be_visible()
    seite.get_by_role("button", name="Alle anhaken").click()
    expect(pdf).to_be_visible()
    # Suche: blendet nur aus; „Keinen“ gilt dann nur für die Treffer
    suche = seite.get_by_label("Empfänger suchen")
    zeilen = seite.locator("#sb-empfaenger tbody tr")
    suche.fill("frischmarkt")
    expect(zeilen.filter(visible=True)).to_have_count(1)
    expect(seite.locator("#sb-treffer")).to_have_text("1 Treffer")
    seite.get_by_role("button", name="Keinen").click()
    expect(seite.get_by_role("button", name="PDF mit Briefen erzeugen (1)")).to_be_visible()
    suche.fill("")
    expect(zeilen.filter(visible=True)).to_have_count(2)
    expect(seite.locator("#sb-treffer")).to_be_hidden()
    # sortieren wie in allen Listen: Klick auf die Spaltenüberschrift
    expect(zeilen.first).to_contain_text("Probe")
    seite.locator("#sb-empfaenger thead button", has_text="Nachname").click()
    expect(zeilen.first).to_contain_text("Frischmarkt")
    kopf = seite.locator("#sb-empfaenger thead input[type=checkbox]")
    kopf.check()
    expect(pdf).to_be_visible()
    kopf.uncheck()
    expect(seite.get_by_role("button", name="PDF mit Briefen erzeugen (0)")).to_be_visible()
    seite.get_by_role("button", name="Alle anhaken").click()
    expect(pdf).to_be_visible()
    raster = seite.locator(".seiten-raster")
    aufnehmen(seite, "serienbriefe-vorschau", [seite.locator(".aktionsleiste"), raster],
              Marke(seite.get_by_role("button", name="Vorschau"), "rahmen", 1),
              Marke(raster, "rahmen", 2),
              Marke(pdf, nummer=3, von="rechts"))  # fmt: skip


def test_hilfe_bild_serienbrief_vorlage(angemeldet, admin, muster):
    from apps.serienbriefe.models import Vorlage

    v = Vorlage.objects.get(name="Dank für Spenden")
    v.text = (
        "<p>{anrede}</p><p>im Jahr {jahr} haben Sie die {tafel} mit Spenden von insgesamt "
        "<b>{spendensumme}</b> unterstützt. Dafür danken wir Ihnen von Herzen.</p>"
        '<div class="kasten" style="padding:12px 16px;border-radius:8px;margin:8px 0;'
        'background-color:#fdf3d8"><p>Ihre Hilfe kommt direkt den Menschen zugute, die bei uns '
        "Lebensmittel erhalten.</p></div><p>Mit freundlichen Grüßen</p><p>{tafel}</p>"
    )
    v.fusszeile = "<p>Bankverbindung: Musterbank · IBAN DE00 1234 5678 9000 0000 00</p>"
    v.save()
    seite = oeffnen(angemeldet, admin, reverse("serienbriefe:vorlage", args=[v.pk]), breite=1400,
                    hoehe=1100)  # fmt: skip
    _ohne_menue(seite)
    editor = seite.locator(".editor", has=seite.locator("#id_text"))
    flaeche = editor.locator(".editor-flaeche")
    flaeche.locator(".kasten p").click()
    seite.keyboard.press("End")
    seite.keyboard.type(" Danke, ")
    seite.locator('[data-platzhalter-karte="vorname"]').click()
    seite.keyboard.type("!")
    expect(flaeche.locator('.kasten [data-platzhalter="vorname"]')).to_be_visible()
    bild = seite.locator("img[data-brief-vorschau]")
    seite.wait_for_timeout(1200)  # Vorschau lädt nach der letzten Änderung neu
    expect(bild).to_have_attribute("src", re.compile(r"^blob:"))
    expect(seite.locator(".brief-vorschau")).not_to_have_class(re.compile("laedt"))
    spalte = seite.locator(".brief-vorschau")
    aufnehmen(seite, "serienbriefe-vorlage", [seite.locator("#vorlage-formular"), spalte],
              Marke(editor.locator(".editor-leiste"), "rahmen", 1),
              Marke(flaeche.locator('[data-platzhalter="vorname"]'), nummer=2, von="unten",
                    laenge=40),
              Marke(seite.locator('[data-platzhalter-karte="vorname"]'), "rahmen", 3),
              Marke(seite.get_by_label("Briefkopf"), "rahmen", 4),
              Marke(seite.get_by_role("button", name="Vorschau (PDF)"), "rahmen", 5),
              Marke(seite.locator(".brief-vorschau-knopf"), "rahmen", 6))  # fmt: skip


def test_hilfe_bild_serienbrief_grafik(angemeldet, admin, muster):
    import io

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image, ImageDraw

    from apps.serienbriefe import grafiken
    from apps.serienbriefe.models import Vorlage

    for farbe, text in (((232, 113, 10), "Logo"), ((46, 125, 50), "Sommerfest")):
        bild = Image.new("RGB", (480, 300), farbe)
        ImageDraw.Draw(bild).text((40, 130), text, fill="white", font_size=56)
        puffer = io.BytesIO()
        bild.save(puffer, "PNG")
        grafiken.speichern(SimpleUploadedFile(f"{text}.png", puffer.getvalue()))
    v = Vorlage.objects.get(name="Dank für Spenden")
    seite = oeffnen(angemeldet, admin, reverse("serienbriefe:vorlage", args=[v.pk]), breite=1400,
                    hoehe=900)  # fmt: skip
    _ohne_menue(seite)
    editor = seite.locator(".editor", has=seite.locator("#id_text"))
    editor.locator(".editor-flaeche p").first.click()
    editor.locator(".editor-leiste").get_by_role("button", name="Grafik").click()
    dialog = seite.locator("dialog.grafik-dialog")
    expect(dialog.locator(".grafik-wahl")).to_have_count(2)
    # ohne Modal-Ebene, damit die Marken darüber liegen
    dialog.evaluate(
        "d => { d.close(); Object.assign(d.style, {position: 'fixed', top: '160px', left: '0', "
        "right: '0', margin: '0 auto', zIndex: '10'}); d.show(); }"
    )
    seite.wait_for_timeout(300)
    aufnehmen(seite, "serienbriefe-grafik", [dialog],
              Marke(dialog.locator(".grafik-groesse"), "rahmen", 1),
              Marke(dialog.locator(".grafik-wahl").first, "rahmen", 2),
              Marke(dialog.locator(".grafik-hochladen"), "rahmen", 3))  # fmt: skip


# --- Spenden und Zuwendungsbestätigungen ------------------------------------------------------


def test_hilfe_bild_spendenentwicklung(angemeldet, admin, muster):
    """Erfundene Spenden über zwei Jahre (Jahr davor vollständig, dieses bis heute)."""
    import random

    probe, markt, verein = _spender()
    zufall = random.Random(7)  # noqa: S311 – nur erfundene Beispieldaten
    heute = timezone.localdate()
    for jahr in (heute.year - 1, heute.year):
        for monat in range(1, 13 if jahr < heute.year else heute.month + 1):
            for adresse in (probe, markt, verein):
                if zufall.random() < 0.7:
                    betrag = Decimal(zufall.choice(["20", "25", "50", "50", "100", "250"]))
                    tag = dt.date(jahr, monat, zufall.randint(1, 28))
                    Spende.objects.create(adresse=adresse, betrag=betrag, datum=tag)
    seite = oeffnen(angemeldet, admin, reverse("spenden:entwicklung"), breite=1250)
    _ohne_menue(seite)
    verlauf = seite.locator("#verlauf")
    aufnehmen(seite, "spenden-entwicklung", [seite.locator("section.karte").first, verlauf],
              Marke(seite.locator("#jahr"), nummer=1, von="rechts", laenge=30),
              Marke(seite.locator("#spenden-kennzahlen"), "rahmen", 2),
              Marke(verlauf.locator("svg"), "rahmen", 3),
              Marke(verlauf.get_by_role("link", name="CSV"), nummer=4, von="links",
                    laenge=30))  # fmt: skip


def test_hilfe_bild_spende_erfassen(angemeldet, admin, muster):
    probe, _, _ = _spender()
    seite = oeffnen(angemeldet, admin, reverse("spenden:neu") + f"?adresse={probe.pk}",
                    breite=1250)  # fmt: skip
    _ohne_menue(seite)
    seite.get_by_label("Betrag").first.fill("50,00")
    seite.get_by_label("Zahlungsweg").select_option(index=1)
    aufnehmen(seite, "spenden-erfassen", seite.locator("section.karte").first,
              Marke(seite.locator("#id_spender"), "rahmen", 1),
              Marke(seite.get_by_label("Betrag").first, "rahmen", 2),
              Marke(seite.get_by_label("Zahlungsweg"), "rahmen", 2),
              Marke(seite.locator(".spende-art"), "rahmen", 3),
              Marke(seite.get_by_role("button", name="Speichern und nächste Spende"), nummer=4,
                    von="unten", laenge=30))  # fmt: skip


def _unterschrift_bild() -> bytes:
    """Eine gezeichnete, erfundene Unterschrift (keine echte)."""
    import io

    from PIL import Image, ImageDraw

    bild = Image.new("RGB", (520, 160), "white")
    stift = ImageDraw.Draw(bild)
    punkte = [(20, 110), (60, 40), (90, 120), (130, 50), (165, 115), (200, 70), (240, 110),
              (290, 60), (330, 115), (380, 80), (430, 105), (500, 60)]  # fmt: skip
    stift.line(punkte, fill=(20, 30, 110), width=5, joint="curve")
    stift.line([(30, 135), (480, 125)], fill=(20, 30, 110), width=3)
    puffer = io.BytesIO()
    bild.save(puffer, "PNG")
    return puffer.getvalue()


def test_hilfe_bild_unterschrift(angemeldet, admin, muster):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.spenden import unterschrift as unterschriften

    datei = SimpleUploadedFile("unterschrift.png", _unterschrift_bild(), "image/png")
    unterschriften.speichern(admin, "Clara Beispiel, Vorsitzende", datei)
    seite = oeffnen(angemeldet, admin, reverse("spenden:unterschrift"))
    _ohne_menue(seite)
    aufnehmen(seite, "zuwendungsbestaetigungen-unterschrift", seite.locator("section.karte"),
              Marke(seite.locator(".zugang-kasten"), "rahmen", 1),
              Marke(seite.locator(".unterschrift-vorschau"), "rahmen", 2),
              Marke(seite.get_by_label("Name und Funktion"), "rahmen", 3),
              Marke(seite.locator("input[type=file]"), nummer=4, von="rechts",
                    laenge=40))  # fmt: skip


def test_hilfe_bild_bescheinigungen_verschicken(angemeldet, admin, muster):
    from apps.core import geheimnis
    from apps.core.models import MailEinstellungen

    e = SpendenEinstellungen.laden()
    e.koerperschaft, e.anschrift = "Tafel Musterstadt e. V.", "Marktweg 1, 12345 Musterstadt"
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(JAHR - 1, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von, e.ort = "Clara Beispiel, Vorsitzende", "Musterstadt"
    e.save()
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    probe, markt, verein = _spender()
    for tag in (dt.date(JAHR, 1, 15), dt.date(JAHR, 2, 15)):
        Spende.objects.create(adresse=probe, datum=tag, betrag=Decimal("50"))
    Spende.objects.create(adresse=markt, datum=dt.date(JAHR, 3, 2), betrag=Decimal("250"))
    Spende.objects.create(adresse=verein, datum=dt.date(JAHR, 4, 20), betrag=Decimal("100"))
    seite = oeffnen(angemeldet, admin, reverse("spenden:verschicken"))
    _ohne_menue(seite)
    per_mail = seite.locator("#email")
    aufnehmen(seite, "bescheinigungen-verschicken",
              [seite.locator("section.karte").first, per_mail, seite.locator("#brief")],
              Marke(seite.locator("#jahr"), nummer=1, von="rechts", laenge=30),
              Marke(seite.locator("nav.reiter"), "rahmen", 2),
              Marke(per_mail.locator("thead input[type=checkbox]"), nummer=3, von="links",
                    laenge=30),
              Marke(per_mail.get_by_role("button", name="Weiter: angehakte E-Mails ansehen"),
                    "rahmen", 4),
              Marke(per_mail.locator("input[data-tabellen-suche]"), nummer=5, von="rechts",
                    laenge=30))  # fmt: skip


def test_hilfe_bild_zuwendungsbestaetigungen(angemeldet, admin, muster):
    e = SpendenEinstellungen.laden()
    e.koerperschaft, e.anschrift = "Tafel Musterstadt e. V.", "Marktweg 1, 12345 Musterstadt"
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(JAHR - 1, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von, e.ort = "Clara Beispiel, Vorsitzende", "Musterstadt"
    e.save()
    probe, markt, verein = _spender()
    for tag in (dt.date(JAHR, 1, 15), dt.date(JAHR, 2, 15)):
        Spende.objects.create(adresse=probe, datum=tag, betrag=Decimal("50"))
    Spende.objects.create(adresse=markt, datum=dt.date(JAHR, 3, 2), betrag=Decimal("250"))
    Spende.objects.create(adresse=verein, datum=dt.date(JAHR, 4, 20), betrag=Decimal("100"))
    # eine Spenderin, deren Bescheinigung schon über WISO MeinVerein verschickt ist
    portal = Adresse.objects.create(
        art="person", vorname="Greta", nachname="Gärtner", strasse="Lindenweg 4", plz="12345",
        ort="Musterstadt",
    )  # fmt: skip
    Spende.objects.create(adresse=portal, datum=dt.date(JAHR, 2, 3), betrag=Decimal("80"),
                          belegnummer="17", fremdbeleg=Spende.Fremdbeleg.VERSENDET)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("spenden:bestaetigungen"))
    _ohne_menue(seite)
    offen = seite.locator("section.karte").nth(1)
    zeile = offen.locator("tr", has_text="Probe")
    aufnehmen(seite, "zuwendungsbestaetigungen-ausstellen",
              [seite.locator("section.karte").first, offen],
              Marke(seite.locator("#jahr"), nummer=1, von="rechts", laenge=30),
              Marke(zeile.get_by_role("button", name="ausstellen"), nummer=2, von="rechts"),
              Marke(offen.get_by_role("button", name="Ausgewählte ausstellen"), "rahmen", 3),
              Marke(offen.get_by_role("button", name="Alle 2 offenen ausstellen"), nummer=4,
                    von="oben", laenge=40),
              Marke(offen.locator(".marke-warnung"), nummer=5, von="rechts", laenge=50),
              Marke(offen.get_by_role("link", name="Bescheinigung"), nummer=6, von="rechts",
                    laenge=30),
              Marke(offen.locator("tr", has_text="Gärtner").locator(".status"), nummer=7,
                    von="rechts", laenge=40))  # fmt: skip
    zeile.get_by_role("button", name="ausstellen").click()
    reiter = seite.locator("#ansichten").get_by_role("link", name="Ausgestellt (1)")
    reiter.click()
    seite.wait_for_url("**ansicht=ausgestellt**")
    reiter = seite.locator("#ansichten").get_by_role("link", name="Ausgestellt (1)")
    ausgestellt = seite.locator("section.karte").last
    aufnehmen(seite, "zuwendungsbestaetigungen-ausgestellt",
              [seite.locator("#ansichten"), ausgestellt],
              Marke(reiter, nummer=1, von="rechts"),
              Marke(ausgestellt.get_by_role("button", name="stornieren"), nummer=2,
                    von="rechts", laenge=50),
              Marke(ausgestellt.get_by_role("button", name="Ausgewählte als PDF öffnen"),
                    nummer=3, von="rechts"))  # fmt: skip


# --- Statistik --------------------------------------------------------------------------------


def test_hilfe_bild_statistik(angemeldet, admin, muster):
    heute = timezone.localdate()
    haushalte = [muster]
    for i, nummer in enumerate(("00057", "00063", "00071", "00078", "00085")):
        h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=muster.kundengruppe)
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Kim", nachname="Probe",
                              geburtsdatum=dt.date(1970 + 5 * i, 3, 1))  # fmt: skip
        haushalte.append(h)
    for monat in range(12):  # jeden Monat ein paar Abholungen mehr oder weniger
        j, m = divmod(heute.year * 12 + heute.month - 1 - monat, 12)
        tag = min(heute, dt.date(j, m + 1, 5))
        for h in haushalte[: 3 + (monat * 5) % 4]:
            Abholung.objects.create(haushalt=h, datum=tag)
    seite = oeffnen(angemeldet, admin, reverse("statistik:uebersicht"), breite=1400)
    _ohne_menue(seite)
    kopf = seite.locator(".statistik-kopf form")
    aufnehmen(seite, "statistik-kopf", seite.locator("section.karte").first,
              Marke(kopf.first, "rahmen", 1),
              Marke(seite.locator(".statistik-sprung"), "rahmen", 2),
              Marke(kopf.last, "rahmen", 3))  # fmt: skip
    abschnitt = seite.locator("section.statistik-abschnitt").first
    aufnehmen(seite, "statistik-abschnitt", abschnitt,
              Marke(abschnitt.locator(".liste-kopf > span"), "rahmen", 1),
              Marke(abschnitt.locator("summary").first, "rahmen", 2))  # fmt: skip


def test_hilfe_bild_serienbrief_frei(angemeldet, admin, muster):
    """Unterschriften frei auf der Seite (ADR 0166): ziehen in der Vorschau speichert sofort."""
    import io
    import json

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image, ImageDraw

    from apps.serienbriefe import grafiken
    from apps.serienbriefe.models import Vorlage

    eintraege = []
    for nummer, name in enumerate(("Erika Beispiel", "Max Muster", "Clara Beispiel")):
        bild = Image.new("RGB", (700, 260), "white")
        zeichnen = ImageDraw.Draw(bild)
        zeichnen.text((40, 70), name, fill=(25, 35, 110), font_size=78)
        zeichnen.line([(40, 190), (620, 170)], fill=(25, 35, 110), width=5)
        puffer = io.BytesIO()
        bild.save(puffer, "PNG")
        g = grafiken.speichern(SimpleUploadedFile(f"Unterschrift {name}.png", puffer.getvalue()),
                               freistellen=True)  # fmt: skip
        eintraege.append({"grafik": g.pk, "x": 25 + nummer * 52, "y": 205 + (nummer % 2) * 6,
                          "breite": 55, "seite": "letzte"})  # fmt: skip
    v = Vorlage.objects.get(name="Dank für Spenden")
    v.text = ("<p>{anrede}</p><p>im Jahr {jahr} haben Sie die {tafel} unterstützt. Dafür danken "
              "wir Ihnen von Herzen.</p><p>Mit freundlichen Grüßen</p>")  # fmt: skip
    v.freie_grafiken = eintraege
    v.save()
    seite = oeffnen(angemeldet, admin, reverse("serienbriefe:vorlage", args=[v.pk]), breite=1400,
                    hoehe=1300)  # fmt: skip
    _ohne_menue(seite)
    stuecke = seite.locator(".frei-stueck")
    expect(stuecke).to_have_count(3)
    expect(seite.locator(".frei-tabelle tbody tr")).to_have_count(3)
    expect(seite.locator("img[data-brief-vorschau]")).to_have_attribute("src", re.compile("^blob:"))
    # Erst wenn das Bild der Vorschau geladen ist, hat die Seite ihre Größe: Vorher verschöbe
    # sich die Unterschrift noch unter der Maus weg, und das Ziehen ginge ins Leere.
    seite.wait_for_function(
        "() => { const b = document.querySelector('img[data-brief-vorschau]');"
        " const e = document.querySelector('[data-brief-frei-ebene]');"
        " return b.complete && b.naturalWidth > 0 && e.getBoundingClientRect().height > 100; }"
    )
    # Auch die Unterschriften selbst müssen geladen sein: Ohne ihr Bild hat das Stück noch keine
    # Höhe, und die Maus griffe daneben.
    seite.wait_for_function(
        "() => [...document.querySelectorAll('.frei-stueck img')].every("
        "b => b.complete && b.naturalWidth > 0 && b.getBoundingClientRect().height > 5)"
    )
    # Die erste Unterschrift ein Stück nach rechts unten ziehen
    erste = stuecke.first
    box = erste.bounding_box()
    seite.mouse.move(box["x"] + box["width"] / 3, box["y"] + box["height"] / 2)
    seite.mouse.down()
    seite.mouse.move(box["x"] + box["width"] / 3 + 30, box["y"] + box["height"] / 2 + 20, steps=5)
    seite.mouse.up()
    expect(seite.locator(".autosave-ok")).to_be_visible()
    v.refresh_from_db()
    assert v.freie_grafiken[0]["x"] > 25 and v.freie_grafiken[0]["y"] > 205
    links = seite.locator(".frei-tabelle tbody tr").first.locator("input").nth(0)
    assert float(links.input_value()) == v.freie_grafiken[0]["x"]
    # Größe an der Ecke ändern
    griff = stuecke.nth(2).locator(".frei-griff")
    g = griff.bounding_box()
    seite.mouse.move(g["x"] + g["width"] / 2, g["y"] + g["height"] / 2)
    seite.mouse.down()
    seite.mouse.move(g["x"] - 25, g["y"] + 2, steps=5)
    seite.mouse.up()
    seite.wait_for_function(
        "n => JSON.parse(document.getElementById('id_freie_grafiken').value)[2].breite < n", arg=55
    )
    # Maß in der Tabelle eintragen
    zeile = seite.locator(".frei-tabelle tbody tr").nth(1)
    zeile.locator("input").nth(1).fill("240")
    zeile.locator("input").nth(1).press("Tab")
    seite.wait_for_function(
        "() => JSON.parse(document.getElementById('id_freie_grafiken').value)[1].y === 240"
    )
    seite.wait_for_timeout(800)
    v.refresh_from_db()
    assert v.freie_grafiken[1]["y"] == 240
    assert json.loads(seite.locator("#id_freie_grafiken").input_value())[2]["breite"] < 55
    aufnehmen(seite, "serienbriefe-frei",
              [seite.locator(".frei-grafiken"), seite.locator(".brief-vorschau")],
              Marke(erste, "rahmen", 1),
              Marke(stuecke.nth(2).locator(".frei-griff"), nummer=2, von="rechts", laenge=50),
              Marke(seite.locator(".frei-tabelle"), "rahmen", 3),
              Marke(seite.locator(".frei-hochladen"), "rahmen", 4))  # fmt: skip


def test_hilfe_bild_jahreshauptversammlung(angemeldet, admin, muster):
    from apps.serienbriefe.models import Vorlage

    for nr, (vorname, nachname) in enumerate([("Erika", "Beispiel"), ("Max", "Probe")], start=1):
        a = Adresse.objects.create(art="person", vorname=vorname, nachname=nachname)
        Mitglied.objects.create(adresse=a, nummer=f"9{nr}", art="Aktives Mitglied",
                                eintritt=dt.date(JAHR - 3, 1, 1))  # fmt: skip
    assert Vorlage.objects.filter(verwendung="einladung_jhv").exists()  # mitgeliefert
    from apps.mitglieder.models import Tagesordnungspunkt

    heute = dt.date.today().year
    for titel, unter in (("Begrüßung", ""), ("Bericht des Vorstands", "Kassenbericht\nAussprache"),
                         ("Verschiedenes", "")):  # fmt: skip
        Tagesordnungspunkt.objects.create(jahr=heute, titel=titel, unterpunkte=unter)
    seite = oeffnen(angemeldet, admin, reverse("mitglieder:versammlung"))
    _ohne_menue(seite)
    seite.locator("#tagesordnung ~ .tabelle-rahmen tbody tr").first.wait_for()
    einladung = seite.get_by_role("button", name="Einladung als Serienbrief")
    aufnehmen(
        seite, "mitglieder-versammlung", seite.locator("section.karte"),
        Marke(seite.locator("#versammlung-tag"), "rahmen", 1),
        Marke(seite.get_by_role("link", name="＋ hinzufügen").first, nummer=2, von="rechts"),
        Marke(einladung, nummer=3, von="rechts"),
        Marke(seite.get_by_role("link", name="Teilnehmerliste (PDF)"), nummer=4, von="rechts"),
        Marke(seite.get_by_role("link", name="Versammlung durchführen"), nummer=5, von="rechts"),
    )  # fmt: skip
