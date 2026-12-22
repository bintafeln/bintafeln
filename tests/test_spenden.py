"""Spenden und Zuwendungsbestätigungen (ADR 0045). Alle Daten sind erfunden."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from django.urls import reverse
from pypdf import PdfReader

from apps.adressen.models import Adresse
from apps.konten import rollen
from apps.spenden import bestaetigung as bst
from apps.spenden import dank, vordruck, worte
from apps.spenden.forms import SpendenEinstellungenForm
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def einstellungen():
    e = SpendenEinstellungen.laden()
    e.koerperschaft, e.anschrift = "Tafel Musterstadt e. V.", "Marktweg 1, 12345 Musterstadt"
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von, e.ort = "Erika Muster, Kassenwartin", "Musterstadt"
    e.save()
    return e


@pytest.fixture
def spender():
    return Adresse.objects.create(art="person", anrede="Herr", vorname="Max", nachname="Probe",
                                  strasse="Weg 2", plz="12345", ort="Musterstadt")  # fmt: skip


def geld(adresse, tag, betrag, **mehr):
    return Spende.objects.create(adresse=adresse, datum=tag, betrag=D(betrag), **mehr)


def test_worte():
    assert worte.zahl(1999) == "eintausendneunhundertneunundneunzig"
    assert worte.zahl(71) == "einundsiebzig" and worte.zahl(0) == "null"
    assert worte.zahl(1_250_000) == "eine Million zweihundertfünfzigtausend"
    assert worte.euro(D("150.50")) == "einhundertfünfzig Euro und fünfzig Cent"
    assert worte.euro(D("1")) == "ein Euro" and worte.euro(D("2001.01")) == (
        "zweitausendeins Euro und ein Cent")  # fmt: skip
    with pytest.raises(ValueError):
        worte.zahl(-1)


def test_fehlende_angaben_verhindern_bestaetigung(spender):
    geld(spender, dt.date(2026, 1, 5), "50")
    e = SpendenEinstellungen.laden()
    assert "Steuernummer" in e.fehlende_angaben()
    with pytest.raises(bst.BestaetigungsFehler, match="fehlen noch Angaben"):
        bst.geld_ausstellen(spender, 2026, "chefin")
    e.grundlage = e.Grundlage.FESTSTELLUNG
    assert "Veranlagungszeitraum" not in e.fehlende_angaben()
    # wer unterschreibt, ist keine Pflichtangabe mehr (ADR 0136) und steht nicht im Formular
    assert "Unterschrift" not in e.fehlende_angaben()
    assert "unterzeichnet_von" not in SpendenEinstellungenForm().fields


def test_einzel_und_sammelbestaetigung(einstellungen, spender, pdf_text, admin_client):
    andere = Adresse.objects.create(organisation="Bäckerei Probe", strasse="Am Markt 2", plz="1",
                                    ort="X")  # fmt: skip
    geld(spender, dt.date(2026, 1, 5), "50")
    geld(spender, dt.date(2026, 3, 1), "100.50", verzicht_aufwand=True)
    geld(spender, dt.date(2025, 12, 31), "20")  # anderes Jahr
    geld(andere, dt.date(2026, 2, 2), "30")
    assert [(a.name, s, n) for a, s, n in bst.jahresliste(2026)] == [
        ("Max Probe", D("150.50"), 2), ("Bäckerei Probe", D("30.00"), 1)]  # fmt: skip
    einstellungen.naechste_nummer = 7
    einstellungen.save()
    sammel = bst.geld_ausstellen(spender, 2026, "chefin")
    assert (sammel.nummer, sammel.art, sammel.betrag) == (7, "sammel", D("150.50"))
    einzel = bst.geld_ausstellen(andere, 2026, "chefin")
    assert (einzel.nummer, einzel.art) == (8, "geld")
    with pytest.raises(bst.BestaetigungsFehler, match="keine unbestätigten"):
        bst.geld_ausstellen(spender, 2026, "chefin")  # nie doppelt
    assert bst.jahresliste(2026) == []

    antwort = admin_client.get(reverse("spenden:pdf"), {"nummern": "7,8"})
    text = pdf_text(antwort)
    assert "Sammelbestätigung über Geldzuwendungen/Mitgliedsbeiträge" in text
    # wie im Vordruck: Betrag ziffernweise, Zeitraum, Anlage mit allen Spenden (neueste zuerst)
    assert "eins-fünf-null-komma-fünf-null" in text and "05.01.2026 - 01.03.2026" in text
    assert "Anlage zur Sammelbestätigung" in text and "Nr. 7" in text and "Herr Max Probe" in text
    assert text.rindex("01.03.2026") < text.rindex("05.01.2026")
    assert (
        "12/345/67890" in text and "§ 63 Abs. 5 AO" in text and "drei-null-komma-null-null" in text
    )

    # Storno: Nummer bleibt, Spenden lassen sich neu bestätigen
    bst.stornieren(sammel, "chefin")
    assert "STORNIERT" in pdf_text(admin_client.get(reverse("spenden:pdf"), {"nummern": "7"}))
    neu = bst.geld_ausstellen(spender, 2026, "chefin")
    assert neu.nummer == 9 and Zuwendungsbestaetigung.objects.count() == 3


def test_sachspende(einstellungen, spender, pdf_text, admin_client):
    s = Spende.objects.create(adresse=spender, art="sach", datum=dt.date(2026, 4, 1),
                              beschreibung="Kühlschrank, 2 Jahre alt, sehr gut", herkunft="privat",
                              unterlagen=True)  # fmt: skip
    with pytest.raises(bst.BestaetigungsFehler, match="Ohne Wert"):
        bst.sach_ausstellen(s, "chefin")
    s.betrag = D("120")
    s.save()
    b = bst.sach_ausstellen(s, "chefin")
    text = pdf_text(admin_client.get(reverse("spenden:pdf"), {"nummern": b.nummer}))
    assert "Bestätigung über Sachzuwendungen" in text and "Kühlschrank" in text
    assert "aus dem Privatvermögen" in text and "eins-zwei-null-komma-null-null" in text


def test_mitgliedsbeitraege_nicht_abziehbar(einstellungen, spender):
    geld(spender, dt.date(2026, 1, 5), "24", mitgliedsbeitrag=True)
    assert bst.jahresliste(2026)
    einstellungen.mitgliedsbeitraege_abziehbar = False
    einstellungen.save()
    assert bst.jahresliste(2026) == []


def test_oberflaeche(admin_client, einstellungen, spender, pdf_text):
    neu = reverse("spenden:neu")
    seite = admin_client.get(neu, {"adresse": spender.pk}).content.decode()
    assert f'name="adresse" value="{spender.pk}"' in seite and "Überweisung" in seite
    fehlt = admin_client.post(neu, {"art": "geld", "adresse": spender.pk, "datum": "2026-01-05"})
    assert "Bei einer Geldspende bitte den Betrag angeben." in fehlt.content.decode()
    antwort = admin_client.post(neu, {"art": "geld", "adresse": spender.pk, "datum": "2026-01-05",
                                      "betrag": "50,00", "zahlungsweg": "Überweisung"})  # fmt: skip
    assert antwort.url == reverse("adressen:adresse", args=[spender.pk])
    s = Spende.objects.get()
    assert s.betrag == D("50") and s.eingetragen_von == "chefin"
    adresse = admin_client.get(antwort.url).content.decode()
    assert "Geldspenden je Jahr" in adresse and "50,00 €" in adresse
    liste = admin_client.get(reverse("spenden:liste"), {"jahr": "2026"}).content.decode()
    assert ">Probe</a>" in liste and '<td data-titel="Vorname">Max</td>' in liste
    assert "50,00 €" in liste
    csv = admin_client.get(reverse("spenden:liste"), {"jahr": "2026", "aktion": "csv"})
    inhalt = csv.content.decode()
    # zwischen Ort und Betrag stehen die übrigen Adressfelder des Spenders
    assert "Max Probe;12345;Musterstadt;Herr;Weg 2;;;;;;50,00" in inhalt
    # Alle ausstellen, dann PDF-Link
    url = reverse("spenden:ausstellen") + "?jahr=2026"
    seite = admin_client.post(url, follow=True).content.decode()
    assert "1 Zuwendungsbestätigung ausgestellt" in seite and "nummern=1" in seite
    # Bestätigte Spende: nicht mehr änderbar, Adresse nicht löschbar
    adresse = reverse("spenden:bearbeiten", args=[s.pk])
    assert "Spende ansehen" in admin_client.get(adresse).content.decode()
    admin_client.post(adresse, {"art": "geld", "adresse": s.adresse_id, "datum": "01.02.2026",
                                "betrag": "999"})  # fmt: skip
    s.refresh_from_db()
    assert s.betrag != 999
    admin_client.post(reverse("spenden:loeschen", args=[s.pk]))
    assert Spende.objects.exists()
    admin_client.post(reverse("adressen:loeschen", args=[spender.pk]))
    assert Adresse.objects.filter(pk=spender.pk).exists()
    auskunft = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[spender.pk])))
    assert "Zuwendungsbestätigungen" in auskunft and "Nr. 1" in auskunft
    # Einstellungen
    seite = admin_client.get(reverse("spenden:einstellungen")).content.decode()
    assert "Steuerbegünstigte Zwecke" in seite


def test_rechte(client, admin, benutzer_mit_rolle, anmelden, spender):
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    assert client.get(reverse("spenden:liste")).status_code == 200
    assert client.get(reverse("spenden:bestaetigungen")).status_code == 200
    assert client.get(reverse("spenden:einstellungen")).status_code == 403
    client.logout()
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert client.get(reverse("spenden:liste")).status_code == 403


def test_spendenliste_nach_nachname_und_vorname_sortieren(admin_client):
    """Nachname und Vorname sind getrennte, einzeln sortierbare Spalten; Organisationen stehen
    mit ihrem Namen zwischen den Nachnamen."""

    def adresse(**angaben):
        return Adresse.objects.create(strasse="Weg 1", plz="12345", ort="Musterstadt", **angaben)

    zeta = adresse(art="person", vorname="Anna", nachname="Zeta")
    alpha = adresse(art="person", vorname="Zoe", nachname="Alpha")
    markt = adresse(organisation="Markt Beispiel")
    for nr, a in enumerate((zeta, alpha, markt), start=1):
        geld(a, dt.date(2026, 1, nr), "10")

    def reihenfolge(sort):
        seite = admin_client.get(reverse("spenden:liste"), {"jahr": 2026, "sort": sort})
        return [s.adresse.name for s in seite.context["seite"]]

    assert reihenfolge("spender") == ["Zoe Alpha", "Markt Beispiel", "Anna Zeta"]
    assert reihenfolge("-spender") == ["Anna Zeta", "Markt Beispiel", "Zoe Alpha"]
    assert reihenfolge("vorname")[-2:] == ["Anna Zeta", "Zoe Alpha"]  # ohne Vornamen zuerst
    assert reihenfolge("datum") == ["Anna Zeta", "Zoe Alpha", "Markt Beispiel"]
    inhalt = admin_client.get(reverse("spenden:liste"), {"jahr": 2026}).content.decode()
    assert "Nachname / Organisation" in inhalt and ">Markt Beispiel</a>" in inhalt


def test_spenderliste_filtern_suchen_sortieren(admin_client, einstellungen):
    """Die Spenderliste der Zuwendungsbestätigungen filtert nach Bescheinigung, sucht nach Name
    und Ort, sortiert nach jeder Spalte und merkt sich das – auch nach dem Ausstellen."""
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                                   strasse="Weg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    max_ = Adresse.objects.create(art="person", vorname="Max", nachname="Probe", ort="Neudorf")
    geld(erika, dt.date(2026, 2, 1), "20")
    geld(max_, dt.date(2026, 2, 1), "50")
    geld(max_, dt.date(2026, 3, 1), "50")
    seite = reverse("spenden:bestaetigungen")

    def namen(**werte):
        html = admin_client.get(seite, {"jahr": 2026} | werte).content.decode()
        teil = (
            html.split('id="offen-tabelle"')[1].split("</table>")[0]
            if "offen-tabelle" in html
            else ""
        )
        return [n for n in ("Beispiel", "Probe") if f">{n}</a>" in teil], teil

    html = admin_client.get(seite, {"jahr": 2026}).content.decode()
    assert 'id="spender-filter"' in html and "Nach Summe sortieren" in html
    assert namen()[0] == ["Beispiel", "Probe"]
    _, teil = namen(sort="-summe")
    assert teil.index(">Probe</a>") < teil.index(">Beispiel</a>")
    _, teil = namen(sort="vorname")
    assert teil.index(">Beispiel</a>") < teil.index(">Probe</a>")
    assert namen(q="neudorf")[0] == ["Probe"]
    assert namen(q="erika")[0] == ["Beispiel"]
    assert namen(stand="anschrift")[0] == ["Probe"]
    assert namen(stand="bintafeln")[0] == []
    # ausstellen: zurück mit Filter, Suche und Sortierung
    antwort = admin_client.post(reverse("spenden:ausstellen") + "?jahr=2026&q=erika&sort=-summe",
                                {"einzeln": erika.pk})  # fmt: skip
    assert "q=erika" in antwort.url and "sort=-summe" in antwort.url and "jahr=2026" in antwort.url
    assert namen(stand="bintafeln")[0] == ["Beispiel"]
    # gemerkt: ohne Angaben kommt die zuletzt gewählte Ansicht
    admin_client.get(seite, {"jahr": 2026, "stand": "offen"})
    assert "stand=offen" in admin_client.get(seite).url


def test_bestaetigungen_fuer_angehakte_ausstellen_und_oeffnen(admin_client, einstellungen):
    """Auf der Seite lassen sich einzelne Spender anhaken: ausgestellt wird nur für sie, in der
    Reihenfolge der Seite; ebenso öffnet „Ausgewählte als PDF“ nur die angehakten."""
    spender = [Adresse.objects.create(art="person", vorname="V", nachname=name, strasse="Weg 1",
                                      plz="12345", ort="Musterstadt")
               for name in ("Alpha", "Beta", "Gamma")]  # fmt: skip
    for a in spender:
        geld(a, dt.date(2026, 2, 1), "20")
    alpha, beta, gamma = spender
    url = reverse("spenden:ausstellen") + "?jahr=2026"
    seite = admin_client.get(reverse("spenden:bestaetigungen"), {"jahr": 2026}).content.decode()
    assert 'name="adresse"' in seite and "Ausgewählte ausstellen" in seite
    # die Knöpfe stehen über der Liste (bei vielen Spendern sonst weit unten)
    assert seite.index("Ausgewählte ausstellen") < seite.index('id="offen-tabelle"')
    assert "Nach Nachname / Organisation sortieren" in seite
    # nichts angehakt: Meldung, nichts ausgestellt
    antwort = admin_client.post(url, {"auswahl": "1"}, follow=True)
    assert "mindestens einen Spender anhaken" in antwort.content.decode()
    assert not Zuwendungsbestaetigung.objects.exists()
    # zwei angehakt, in der Reihenfolge der Seite (Gamma vor Alpha)
    admin_client.post(url, {"auswahl": "1", "adresse": [gamma.pk, alpha.pk]})
    assert [b.adresse for b in Zuwendungsbestaetigung.objects.order_by("nummer")] == [gamma, alpha]
    # der Knopf in der Zeile stellt nur diesen einen aus, auch wenn andere angehakt sind
    admin_client.post(url, {"einzeln": beta.pk, "adresse": [alpha.pk]})
    assert Zuwendungsbestaetigung.objects.count() == 3
    # „Alle“ gilt für alle offenen, auch mit Haken
    neu = Adresse.objects.create(art="person", nachname="Delta", strasse="Weg 1", plz="12345",
                                 ort="Musterstadt")  # fmt: skip
    geld(neu, dt.date(2026, 3, 1), "5")
    geld(alpha, dt.date(2026, 3, 2), "5")
    admin_client.post(url, {"alle": "1", "adresse": [neu.pk]})
    assert Zuwendungsbestaetigung.objects.count() == 5
    # ausgewählte als PDF: nur die angehakten, in der Reihenfolge der Seite
    nummern = [b.nummer for b in Zuwendungsbestaetigung.objects.order_by("nummer")]
    pdf = admin_client.get(reverse("spenden:pdf"), {"nr": [nummern[2], nummern[0]]})
    assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"
    assert f"zuwendungsbestaetigung-{nummern[2]}-bis-{nummern[0]}" in pdf["Content-Disposition"]
    leer = admin_client.get(reverse("spenden:pdf"), follow=True)
    assert "mindestens eine Bestätigung anhaken" in leer.content.decode()
    assert admin_client.get(reverse("spenden:pdf"), {"nummern": "9999"}).status_code == 404


# --- Kategorie „Spender“ (ADR 0132) -----------------------------------------------------------


def _kategorien(adresse):
    return set(adresse.kategorien.values_list("name", flat=True))


def test_spende_macht_zum_spender_und_nimmt_nichts_weg(spender):
    """Wer spendet, bekommt die Kategorie „Spender“; vorhandene Kategorien bleiben."""
    from apps.adressen.models import AdressKategorie

    spender.kategorien.add(AdressKategorie.objects.get_or_create(name="Helfer")[0])
    geld(spender, dt.date(2026, 3, 1), "20")
    assert _kategorien(spender) == {"Spender", "Helfer"}
    geld(spender, dt.date(2026, 4, 1), "30")  # zweite Spende: keine doppelte Zuordnung
    assert spender.kategorien.filter(name="Spender").count() == 1


def test_mitgliedsbeitrag_macht_nicht_zum_spender(spender):
    geld(spender, dt.date(2026, 3, 1), "24", mitgliedsbeitrag=True)
    assert _kategorien(spender) == set()


def test_abgeschaltete_kategorie_wird_nicht_vergeben(spender):
    from apps.adressen.models import AdressKategorie

    AdressKategorie.objects.update_or_create(name="Spender", defaults={"aktiv": False})
    geld(spender, dt.date(2026, 3, 1), "20")
    assert _kategorien(spender) == set()


def test_fehlende_kategorie_wird_angelegt(spender):
    from apps.adressen.models import AdressKategorie

    AdressKategorie.objects.filter(name="Spender").delete()
    geld(spender, dt.date(2026, 3, 1), "20")
    assert _kategorien(spender) == {"Spender"}


def test_nachtrag_markiert_vorhandene_spender(spender):
    """Die Datenmigration markiert alle, die schon gespendet haben – nicht die reinen
    Beitragszahler."""
    import importlib

    from django.apps import apps

    beitrag = Adresse.objects.create(art="person", vorname="Berta", nachname="Beitrag")
    geld(spender, dt.date(2026, 3, 1), "20")
    geld(beitrag, dt.date(2026, 3, 1), "24", mitgliedsbeitrag=True)
    spender.kategorien.clear()  # Stand vor dem Update: noch nicht markiert
    nachtrag = importlib.import_module("apps.spenden.migrations.0007_spender_kategorie")
    nachtrag.markieren(apps, None)
    assert _kategorien(spender) == {"Spender"} and _kategorien(beitrag) == set()


def test_vordruck_betraege():
    assert vordruck.ziffern(D("500")) == "fünf-null-null-komma-null-null"
    assert vordruck.ziffern(D("2000")) == "zwei-null-null-null-komma-null-null"
    assert vordruck.ziffern(D("12.5")) == "eins-zwei-komma-fünf-null"
    assert vordruck.betrag(D("2000")) == "2.000,00" and vordruck.betrag(D("0.5")) == "0,50"
    assert vordruck.zeile("Tafel e. V.", "Marktweg 1, 12345 Musterstadt") == (
        "Tafel e. V. | Marktweg 1 | 12345 Musterstadt")  # fmt: skip


def test_vordruck_grundlage_und_maschinelle_erstellung(einstellungen, spender, pdf_text,
                                                       admin_client):  # fmt: skip
    geld(spender, dt.date(2026, 1, 5), "50", verzicht_aufwand=True)
    b = bst.geld_ausstellen(spender, 2026, "chefin")
    url = reverse("spenden:pdf")
    text = pdf_text(admin_client.get(url, {"nummern": b.nummer}))
    assert "Bestätigung über Geldzuwendungen/Mitgliedsbeitrag" in text
    assert "Es handelt sich um den Verzicht auf Erstattung von Aufwendungen" in text
    assert "Aussteller (Bezeichnung und Anschrift der steuerbegünstigten Einrichtung)" in text
    assert "Tafel Musterstadt e. V. | Marktweg 1 | 12345 Musterstadt" in text
    assert "Weg 2 | 12345 Musterstadt" in text and "Tag der Zuwendung:" in text
    # Freistellungsbescheid: Angaben in den Lücken des ersten Ankreuzfelds
    assert "2021 bis 2023" in text and "01.03.2025" in text
    assert "R 10b.1" not in text  # ohne Anzeige beim Finanzamt kein Satz dazu
    einstellungen.grundlage = einstellungen.Grundlage.FESTSTELLUNG
    einstellungen.maschinell_angezeigt = True
    einstellungen.save()
    text = pdf_text(admin_client.get(url, {"nummern": b.nummer}))
    assert "2021 bis 2023" not in text and "01.03.2025" in text
    assert "Finanzamt Musterstadt gem" in text and "R 10b.1 Abs. 4 EStR angezeigt" in text
    einstellungen.finanzamt = "Finanzamt Musterstadt-Süd"
    einstellungen.save()
    text = pdf_text(admin_client.get(url, {"nummern": b.nummer}))
    assert "Finanzamt Musterstadt-Süd gem" in text and "Finanzamt Finanzamt" not in text


def test_vordruck_lange_anlage_auf_mehreren_seiten(einstellungen, spender, pdf_text,
                                                   admin_client):  # fmt: skip
    for i in range(70):
        geld(spender, dt.date(2026, 1, 1) + dt.timedelta(days=i * 5), "10",
             mitgliedsbeitrag=i == 0)  # fmt: skip
    b = bst.geld_ausstellen(spender, 2026, "chefin")
    inhalt = bst.pdf([b])
    assert len(PdfReader(io.BytesIO(inhalt)).pages) == 3  # Bestätigung + zwei Seiten Anlage
    text = pdf_text(admin_client.get(reverse("spenden:pdf"), {"nummern": b.nummer}))
    assert text.count("Anlage zur Sammelbestätigung") == 3  # Satz auf Seite 1 + zwei Überschriften
    assert "Mitgliedsbeitrag" in text and "700,00" in text


def test_spenderuebersicht_zeigt_alle_spender(einstellungen, admin_client):
    """Alle Spender des Jahres mit dem Stand ihrer Bescheinigung; ausstellen lässt sich nur für
    das, was weder in WISO MeinVerein verschickt noch von bintafeln bestätigt ist."""

    def person(nachname):
        return Adresse.objects.create(art="person", vorname="Eva", nachname=nachname,
                                      strasse="Weg 1", plz="12345", ort="Musterstadt")  # fmt: skip

    mehrfach, portal, einfach, fertig = (person(n) for n in ("Anton", "Berg", "Clausen", "Dorn"))
    geld(mehrfach, dt.date(2026, 2, 1), "10")
    geld(mehrfach, dt.date(2026, 3, 1), "20")
    geld(portal, dt.date(2026, 2, 1), "50", fremdbeleg="versendet", belegnummer="1")
    geld(einfach, dt.date(2026, 2, 1), "30", fremdbeleg="offen", belegnummer="2")
    geld(fertig, dt.date(2026, 1, 1), "40")
    bst.geld_ausstellen(fertig, 2026, "chefin")
    zeilen = {z["adresse"]: z for z in bst.spenderuebersicht(2026)}
    assert [z["adresse"] for z in bst.spenderuebersicht(2026)] == [
        mehrfach,
        portal,
        einfach,
        fertig,
    ]
    assert (zeilen[mehrfach]["offen"], zeilen[mehrfach]["offen_summe"]) == (2, D("30"))
    assert (zeilen[portal]["im_portal"], zeilen[portal]["offen"]) == (1, 0)
    # eine einzelne, in WISO MeinVerein noch nicht versendete Spende bestätigt bintafeln selbst
    assert zeilen[einfach]["offen"] == 1
    assert (zeilen[fertig]["von_hier"], zeilen[fertig]["offen"]) == (1, 0)

    seite = admin_client.get(reverse("spenden:bestaetigungen"), {"jahr": 2026}).content.decode()
    assert "Spender 2026" in seite and "Dorn" in seite and "Berg" in seite
    assert "✓ 1 in WISO MeinVerein verschickt" in seite and "✓ 1 von bintafeln bestätigt" in seite
    assert "2 offen (30,00 €)" in seite and "Sammelbestätigung aus bintafeln" in seite
    assert "Einzelbestätigung aus bintafeln" in seite and "Alle 2 offenen ausstellen" in seite
    assert seite.count('name="adresse" value=') == 2  # nur die offenen sind anzuhaken
    admin_client.post(reverse("spenden:ausstellen") + "?jahr=2026", {"alle": "1"})
    assert einfach.spenden.get().bestaetigung.art == "geld"
    assert mehrfach.spenden.first().bestaetigung.art == "sammel"
    assert portal.spenden.get().bestaetigung is None
    seite = admin_client.get(reverse("spenden:bestaetigungen"), {"jahr": 2026}).content.decode()
    assert "Alle Spender haben ihre Bescheinigung." in seite
    leer = admin_client.get(reverse("spenden:bestaetigungen"), {"jahr": 2020}).content.decode()
    assert "Keine Geldspenden im Jahr 2020." in leer


def test_adresse_zeigt_alle_spenden_und_loescht_angehakte(spender, admin_client):
    """Auf der Adressseite stehen alle Spenden (nicht nur die neuesten 20); angehakte lassen sich
    auf einmal in den Papierkorb legen – bestätigte und fremde nie."""
    from apps.core.models import PapierkorbEintrag

    spenden = [
        geld(spender, dt.date(2024, 1, 1) + dt.timedelta(days=10 * i), "5") for i in range(29)
    ]
    zb = Zuwendungsbestaetigung.objects.create(
        nummer=1, art="geld", adresse=spender, ausgestellt_am=dt.date(2024, 1, 1), betrag=D("7")
    )
    bestaetigt = geld(spender, dt.date(2023, 5, 1), "7", bestaetigung=zb)
    andere = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    fremd = geld(andere, dt.date(2024, 2, 2), "9")
    seite = reverse("adressen:adresse", args=[spender.pk])
    html = admin_client.get(seite).content.decode()
    assert html.count('name="spende"') == 29  # alle unbestätigten, die bestätigte ohne Haken
    assert spenden[0].datum.strftime("%d.%m.%Y") in html  # auch die älteste
    # nach Spalten sortierbar (im Browser), Datum mit sortierbarem Wert
    assert 'data-sortierbar id="adresse-spenden"' in html
    assert f'data-wert="{spenden[0].datum:%Y-%m-%d}"' in html
    weg = [spenden[0].pk, spenden[1].pk, bestaetigt.pk, fremd.pk]
    antwort = admin_client.post(
        reverse("spenden:mehrere_loeschen", args=[spender.pk]), {"spende": weg}
    )
    assert antwort.url == seite
    assert not Spende.objects.filter(pk__in=weg[:2]).exists()
    assert Spende.objects.filter(pk__in=[bestaetigt.pk, fremd.pk]).count() == 2
    eintrag = PapierkorbEintrag.objects.get(art="Spende")
    assert eintrag.bezeichnung.startswith("2 Spenden von") and "10,00 €" in eintrag.bezeichnung


def test_ohne_vollstaendige_anschrift_keine_bestaetigung(einstellungen, spender):
    ohne = Adresse.objects.create(vorname="Anna", nachname="Abel", plz="12345", ort="Musterstadt")
    geld(ohne, dt.date(2026, 2, 2), "30")
    sach = Spende.objects.create(adresse=ohne, datum=dt.date(2026, 2, 3), art=Spende.Art.SACH,
                                 betrag=D("10"), beschreibung="Kekse")  # fmt: skip
    assert ohne.name not in [a.name for a, _, _ in bst.jahresliste(2026)]
    assert bst.ohne_anschrift(2026) == 1
    with pytest.raises(bst.BestaetigungsFehler, match="vollständige Anschrift"):
        bst.geld_ausstellen(ohne, 2026, "chefin")
    with pytest.raises(bst.BestaetigungsFehler, match="vollständige Anschrift"):
        bst.sach_ausstellen(sach, "chefin")
    assert not Zuwendungsbestaetigung.objects.filter(adresse=ohne).exists()
    assert ohne.pk not in [d.adresse.pk for d in dank.auswahl(2026)]
    ohne.strasse = "Musterweg 3"
    ohne.save()
    assert bst.ohne_anschrift(2026) == 0
    assert bst.geld_ausstellen(ohne, 2026, "chefin").betrag == D("30")


def test_vordruck_werte_stehen_mittig_im_kasten(monkeypatch):
    """Der Wert klebt nicht unter der Beschriftung: über und unter ihm ist im Kasten gleich viel
    Platz (bis auf einen Punkt); langer Text lässt den Kasten wachsen statt herauszuragen."""
    v = vordruck.Vordruck("Test", "Test")
    gesetzt = []  # (Oberkante, Unterkante) jedes Werts
    absatz = v.absatz

    def merken(inhalt, t, stil=vordruck.TEXT, **kw):
        unten = absatz(inhalt, t, stil, **kw)
        if stil is vordruck.WERT:
            gesetzt.append((t, unten))
        return unten

    monkeypatch.setattr(v, "absatz", merken)

    def luft(oben, unten, beschriftung=9 - 2.5):
        """(Platz über dem Wert ab der Beschriftung, Platz darunter)."""
        return gesetzt[0][0] - (oben + beschriftung), unten - gesetzt[-1][1]

    unten = v.feldkasten(100, "Aussteller", ["Tafel Musterstadt e. V. | Musterweg 1"], 41)
    assert unten == 141
    ueber, unter = luft(100, unten)
    assert ueber > 5 and abs(unter - ueber) <= 2.5  # vorher: 0 darüber, alles darunter

    gesetzt.clear()
    unten = v.betragskasten(200, [("in Ziffern", "500,00"), ("in Buchstaben", "fünf-null-null"),
                                  ("Tag", "01.12.2026")], 41)  # fmt: skip
    assert unten == 241 and len(gesetzt) == 3 and len({o for o, _ in gesetzt}) == 1
    assert gesetzt[0][0] > 200 + 9 + 5  # deutlich unter der Beschriftung

    gesetzt.clear()
    unten = v.feldkasten(300, "Sachzuwendung", ["sehr langer Text " * 60], 30)
    assert unten > 330 and gesetzt[-1][1] <= unten - 4  # Kasten wächst, Text bleibt drin


def test_liste_warnt_vor_geldspenden_ueber_null(admin_client, spender):
    """Eine Geldspende über 0 € ist ein Versehen: Die Liste nennt die Anzahl und zeigt sie auf
    Wunsch allein."""
    liste = reverse("spenden:liste")
    Spende.objects.create(adresse=spender, datum=dt.date(2026, 2, 3), betrag=Decimal("30"))
    assert 'id="ohne-betrag"' not in admin_client.get(liste, {"jahr": 2026}).content.decode()
    null = Spende.objects.create(adresse=spender, datum=dt.date(2026, 2, 4), betrag=Decimal("0"))
    seite = admin_client.get(liste, {"jahr": 2026})
    assert "1 Geldspende über 0,00 €" in seite.content.decode()
    nur = admin_client.get(liste, {"jahr": 2026, "pruefen": "betrag"})
    assert [s.pk for s in nur.context["seite"]] == [null.pk]


def test_bestaetigungen_drei_ansichten_und_blaettern(admin_client, einstellungen, monkeypatch):
    """Statt einer langen Seite: Spender, Sachspenden und Ausgestellt als eigene Ansichten;
    lange Listen werden geblättert, Ausstellen führt in dieselbe Ansicht und Seite zurück."""
    from apps.spenden import views

    monkeypatch.setattr(views, "JE_SEITE", 2)
    jahr = dt.date.today().year  # „Ausgestellt“ zählt nach dem Tag des Ausstellens
    for name in ("Alpha", "Beta", "Gamma"):
        a = Adresse.objects.create(art="person", vorname="Eva", nachname=name, strasse="Weg 1",
                                   plz="12345", ort="Musterstadt")  # fmt: skip
        geld(a, dt.date(jahr, 2, 1), "10")
    sach = Spende.objects.create(adresse=a, art=Spende.Art.SACH, datum=dt.date(jahr, 3, 1),
                                 betrag=Decimal("40"), beschreibung="Regal")  # fmt: skip
    url = reverse("spenden:bestaetigungen")
    eins = admin_client.get(url, {"jahr": jahr}).content.decode()
    assert "3 Spender · 3 bereit zum Ausstellen" in eins
    assert "Sachspenden ohne Bestätigung (1)" in eins
    assert "Ausgestellt (0)" in eins
    assert 'id="offen-tabelle"' in eins and 'id="ausgestellt-tabelle"' not in eins
    assert "Regal" not in eins
    assert "Alpha" in eins and "Beta" in eins and ">Gamma<" not in eins and "Seite 1 von 2" in eins
    zwei = admin_client.get(url, {"jahr": jahr, "seite": 2}).content.decode()
    assert ">Gamma<" in zwei and ">Alpha<" not in zwei
    # Ausstellen von Seite 2 führt dorthin zurück
    antwort = admin_client.post(reverse("spenden:ausstellen") + f"?jahr={jahr}&seite=2",
                                {"einzeln": a.pk})  # fmt: skip
    assert "seite=2" in antwort.url
    # Sachspenden und Ausgestellt je für sich
    seite = admin_client.get(url, {"jahr": jahr, "ansicht": "sach"}).content.decode()
    assert "Regal" in seite and 'id="offen-tabelle"' not in seite
    antwort = admin_client.post(reverse("spenden:ausstellen") + f"?jahr={jahr}&ansicht=sach",
                                {"spende": sach.pk})  # fmt: skip
    assert "ansicht=sach" in antwort.url
    seite = admin_client.get(url, {"jahr": jahr, "ansicht": "ausgestellt"}).content.decode()
    assert "Ausgestellt (2)" in seite and 'id="ausgestellt-tabelle"' in seite
    assert 'id="offen-tabelle"' not in seite
    # unbekannte Ansicht: die erste
    assert (
        'id="offen-tabelle"'
        in admin_client.get(url, {"jahr": jahr, "ansicht": "x"}).content.decode()
    )


def test_bestaetigungen_zeilen_je_seite_und_letzte_seite(admin_client, einstellungen):
    """Wie viele Zeilen auf einer Seite stehen, wählt man selbst (auch „alle“); geblättert wird
    über und unter der Liste, auch gleich zur ersten und letzten Seite."""
    jahr = dt.date.today().year
    for i in range(60):
        a = Adresse.objects.create(art="person", vorname="Eva", nachname=f"Probe{i:02}",
                                   strasse="Weg 1", plz="12345", ort="Musterstadt")  # fmt: skip
        geld(a, dt.date(jahr, 2, 1), "10")
    url = reverse("spenden:bestaetigungen")
    seite = admin_client.get(url, {"jahr": jahr, "je": "25"}).content.decode()
    assert "Seite 1 von 3" in seite and seite.count('class="blaettern"') == 2
    assert "Letzte ⏭" in seite and "seite=3" in seite and "⏮ Erste" not in seite
    assert "je=25" in seite  # bleibt beim Blättern und nach dem Ausstellen
    letzte = admin_client.get(url, {"jahr": jahr, "je": "25", "seite": 3}).content.decode()
    assert "⏮ Erste" in letzte and "Letzte ⏭" not in letzte and ">Probe59<" in letzte
    alle = admin_client.get(url, {"jahr": jahr, "je": "alle"}).content.decode()
    assert ">Probe00<" in alle and ">Probe59<" in alle and 'class="blaettern"' not in alle
    # unbekannter Wert: die Vorgabe
    seite = admin_client.get(url, {"jahr": jahr, "je": "7"}).content.decode()
    assert '<option value="100" selected>' in seite and 'class="blaettern"' not in seite


def test_spendenliste_zeilen_je_seite_und_letzte_seite(admin_client, spender, monkeypatch):
    """Auch die Spendenliste: Zeilen je Seite wählbar, „alle“ mit Obergrenze, Sprung zur ersten
    und letzten Seite."""
    from apps.spenden import views

    for i in range(60):
        geld(spender, dt.date(2026, 3, 1), str(10 + i))
    url = reverse("spenden:liste")
    seite = admin_client.get(url, {"jahr": 2026, "je": "25"}).content.decode()
    assert "Seite 1 von 3" in seite and "Letzte ⏭" in seite and "⏮ Erste" not in seite
    assert "je=25" in seite and '<option value="25" selected>' in seite
    letzte = admin_client.get(url, {"jahr": 2026, "je": "25", "seite": 3}).content.decode()
    assert "Seite 3 von 3" in letzte and "⏮ Erste" in letzte and "Letzte ⏭" not in letzte
    alle = admin_client.get(url, {"jahr": 2026, "je": "alle"}).content.decode()
    assert 'class="blaettern"' not in alle
    # sehr lange Liste: „alle“ teilt trotzdem und sagt es
    monkeypatch.setattr(views, "LISTE_ALLE_HOECHSTENS", 40)
    alle = admin_client.get(url, {"jahr": 2026, "je": "alle"}).content.decode()
    assert "Seite 1 von 2" in alle and "höchstens 40 Zeilen" in alle
    # 500 je Seite ist keine Begrenzung von „alle“; unbekannter Wert: die Vorgabe 50
    seite = admin_client.get(url, {"jahr": 2026, "je": "9"}).content.decode()
    assert '<option value="50" selected>' in seite and "Seite 1 von 2" in seite
    assert "höchstens" not in seite
