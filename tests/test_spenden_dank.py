"""Dankesbriefe an Spender und hochgeladene Belege (ADR 0056). Alle Daten sind erfunden."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from django.core import mail as postfach
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import geheimnis
from apps.core.models import MailEinstellungen
from apps.core.pdf import Pdf
from apps.konten import rollen
from apps.serienbriefe.models import Versand, Vorlage
from apps.spenden import dank
from apps.spenden.models import (
    Spende,
    SpendenBeleg,
    SpendenEinstellungen,
    Zuwendungsbestaetigung,
)

pytestmark = pytest.mark.django_db
JAHR = 2025


def pdf_datei(name, text="Beleg aus WISO MeinVerein"):
    doc = Pdf(text)
    return SimpleUploadedFile(name, doc.erzeugen(), content_type="application/pdf")


@pytest.fixture(autouse=True)
def belege_modul():
    """Hochgeladene Belege bietet der Dankesbrief nur an, solange das Modul dafür an ist."""
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = [*(t.module or []), "vereinsportal"]
    t.save()


@pytest.fixture
def einstellungen():
    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von = "Erika Muster, Kassenwartin"
    e.save()
    return e


@pytest.fixture
def vorlage():
    return Vorlage.objects.create(name="Dank", betreff="Danke für Ihre Spende",
                                  text="{anrede}\n\nvielen Dank für {anzahl_spenden} Spende(n) am "
                                       "{spendendaten} über {spendensumme}.")  # fmt: skip


@pytest.fixture
def spender():
    einmal = Adresse.objects.create(art="person", anrede="Herr", vorname="Max", nachname="Probe",
                                    strasse="Weg 2", plz="12345", ort="Musterstadt")  # fmt: skip
    oft = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Muster",
                                 strasse="Weg 3", plz="12345", ort="Musterstadt",
                                 email="erika@example.org",
                                 einwilligung_email=dt.date(2025, 1, 1))  # fmt: skip
    Spende.objects.create(adresse=einmal, datum=dt.date(JAHR, 3, 1), betrag=Decimal("50"),
                          belegnummer="MV-000123")  # fmt: skip
    for monat in (1, 2):
        Spende.objects.create(adresse=oft, datum=dt.date(JAHR, monat, 15), betrag=Decimal("25"))
    Spende.objects.create(adresse=oft, datum=dt.date(JAHR - 1, 5, 1), betrag=Decimal("9"))
    return einmal, oft


def test_einzelner_spender_nach_namen(admin_client, vorlage, spender):
    """Mit einem Namen zeigt die Vorschau nur die passenden Spender; die Liste hat ein Suchfeld,
    jede Spende steht in einer eigenen Zeile."""
    einmal, oft = spender
    assert [d.adresse for d in dank.auswahl(JAHR, name=einmal.nachname.upper())] == [einmal]
    assert dank.auswahl(JAHR, name="gibt es nicht") == []
    assert len(dank.auswahl(JAHR, name="  ")) == 2
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "name": einmal.nachname, "schritt": "vorschau"}  # fmt: skip
    antwort = admin_client.post(reverse("spenden:dank"), daten)
    assert [x.adresse for x in antwort.context["danke"]] == [einmal]
    seite = antwort.content.decode()
    assert 'data-tabellen-suche="dank-tabelle"' in seite and 'class="dank-spende"' in seite
    assert "Spenden für diesen Brief" in seite and "neu bedankt" not in seite
    # Belege hochladen abgeschaltet: weder Auswahl noch Spalte
    e = SpendenEinstellungen.laden()
    e.belege_hochladen = False
    e.save()
    ohne = admin_client.post(reverse("spenden:dank"), daten).content.decode()
    assert "Hochgeladene Belege" not in ohne
    # wieder an, aber das Modul für Belege aus dem anderen Programm ist ausgeschaltet
    e.belege_hochladen = True
    e.save()
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = [m for m in t.module or [] if m != "vereinsportal"]
    t.save()
    assert (
        "Hochgeladene Belege"
        not in admin_client.post(reverse("spenden:dank"), daten).content.decode()
    )
    t.module = [*t.module, "vereinsportal"]
    t.save()
    assert (
        "Hochgeladene Belege" in admin_client.post(reverse("spenden:dank"), daten).content.decode()
    )


def test_auswahl(spender):
    einmal, oft = spender
    assert [d.adresse for d in dank.auswahl(JAHR)] == [oft, einmal]
    assert [d.adresse for d in dank.auswahl(JAHR, "einfach")] == [einmal]
    mehrfach = dank.auswahl(JAHR, "mehrfach")
    assert [d.adresse for d in mehrfach] == [oft] and mehrfach[0].anzahl_im_jahr == 2
    assert mehrfach[0].per_mail and not dank.auswahl(JAHR, "einfach")[0].per_mail
    Spende.objects.filter(adresse=oft, datum__month=1).update(bedankt_am=dt.date(JAHR, 2, 1))
    d = dank.auswahl(JAHR, "mehrfach")[0]
    assert len(d.spenden) == 1 and d.anzahl_im_jahr == 2  # zählt weiter als Mehrfachspender
    assert len(dank.auswahl(JAHR, "mehrfach", nur_offen=False)[0].spenden) == 2
    e = dank.werte(d, JAHR)
    assert e.werte["anzahl_spenden"] == 2 and e.werte["spendendaten"] == "15.02.2025"


def test_belege_zuordnen(admin_client, spender):
    einmal, oft = spender
    assert dank.zuordnen("Spendenbeleg_000123.pdf").adresse == einmal
    assert dank.zuordnen("ohne-nummer.pdf") is None
    assert dank.zuordnen("Beleg_999.pdf") is None
    url = reverse("spenden:belege") + f"?jahr={JAHR}"
    antwort = admin_client.post(url, {"aktion": "hochladen", "dateien": [
        pdf_datei("Spendenbeleg_000123.pdf"), pdf_datei("Sammelbescheinigung_Muster.pdf"),
        SimpleUploadedFile("bild.png", b"x", content_type="image/png"),
    ]}, follow=True)  # fmt: skip
    seite = antwort.content.decode()
    assert "1 Beleg(e) über die Belegnummer zugeordnet, 1 bitte von Hand" in seite
    assert "bild.png" in seite  # Fehlermeldung
    zugeordnet = SpendenBeleg.objects.get(dateiname="Spendenbeleg_000123.pdf")
    assert zugeordnet.adresse == einmal and zugeordnet.spende.belegnummer == "MV-000123"
    offen = SpendenBeleg.objects.get(adresse__isnull=True)
    assert offen.jahr == JAHR and "Noch zuzuordnen" in seite
    admin_client.post(url, {"aktion": "zuordnen", "beleg": offen.pk, "adresse": oft.pk})
    offen.refresh_from_db()
    assert offen.adresse == oft
    admin_client.post(url, {"aktion": "zuordnen", "beleg": offen.pk, "adresse": ""})
    offen.refresh_from_db()
    assert offen.adresse == oft  # ohne Auswahl keine Änderung
    antwort = admin_client.get(reverse("spenden:beleg", args=[offen.pk]))
    assert antwort["Content-Type"] == "application/pdf"
    admin_client.post(url, {"aktion": "loeschen", "beleg": zugeordnet.pk})
    assert not SpendenBeleg.objects.filter(pk=zugeordnet.pk).exists()
    SpendenBeleg.objects.filter(pk=offen.pk).update(datei="fehlt.bin")
    assert admin_client.get(reverse("spenden:beleg", args=[offen.pk])).status_code == 404
    assert "Belege hochladen" in admin_client.get(url).content.decode()


def test_belege_angehakt_loeschen(admin_client, spender):
    """Einzelne, mehrere oder alle Belege (beide Listen) auf einmal in den Papierkorb."""
    from apps.core.models import PapierkorbEintrag

    einmal, _ = spender
    url = reverse("spenden:belege") + f"?jahr={JAHR}"
    admin_client.post(url, {"aktion": "hochladen", "dateien": [
        pdf_datei("Spendenbeleg_000123.pdf"), pdf_datei("Muster_a.pdf"), pdf_datei("Muster_b.pdf"),
    ]})  # fmt: skip
    seite = admin_client.get(url).content.decode()
    assert "Alle Belege auswählen" in seite and "Angehakte löschen" in seite
    a, b, c = SpendenBeleg.objects.order_by("dateiname")
    admin_client.post(url, {"aktion": "angehakte_loeschen", "id": [a.pk]})
    assert SpendenBeleg.objects.count() == 2
    antwort = admin_client.post(url, {"aktion": "angehakte_loeschen", "id": [b.pk, c.pk, "x"]},
                                follow=True)  # fmt: skip
    assert not SpendenBeleg.objects.exists()
    assert "2 Beleg(e) in den Papierkorb gelegt" in antwort.content.decode()
    assert PapierkorbEintrag.objects.count() == 3
    admin_client.post(url, {"aktion": "angehakte_loeschen"})  # nichts angehakt: nichts passiert


def test_belege_hochladen_abschalten(admin_client, vorlage, spender):
    """Kommt alles aus bintafeln, verschwinden Menüpunkt, Hinweis und Auswahl beim Dankesbrief."""

    def menue():
        return admin_client.get(reverse("spenden:liste")).content.decode()

    assert f'href="{reverse("spenden:belege")}"' in menue()
    assert "mit_belegen" in admin_client.get(reverse("spenden:dank")).content.decode()
    e = SpendenEinstellungen.laden()
    e.belege_hochladen = False
    e.save()
    assert f'href="{reverse("spenden:belege")}"' not in menue()
    dank_seite = admin_client.get(reverse("spenden:dank")).content.decode()
    assert "mit_belegen" not in dank_seite and "Belege hochladen" not in dank_seite
    seite = admin_client.get(reverse("spenden:belege")).content.decode()
    assert "Das Hochladen ist ausgeschaltet" in seite and 'name="dateien"' not in seite
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "schritt": "pdf",
             "mit_belegen": "on"}  # fmt: skip
    antwort = admin_client.post(reverse("spenden:dank"), daten)
    assert antwort["Content-Type"] == "application/pdf"


def test_dankesbriefe_als_pdf(admin_client, einstellungen, vorlage, spender, pdf_text):
    einmal, oft = spender
    admin_client.post(
        reverse("spenden:belege") + f"?jahr={JAHR}",
        {"aktion": "hochladen", "dateien": [pdf_datei("Spendenbeleg_123.pdf")]},
    )
    SpendenBeleg.objects.create(adresse=einmal, jahr=JAHR, dateiname="kaputt",
                                datei=_kaputt())  # fmt: skip
    url = reverse("spenden:dank")
    assert "Dankesbriefe an Spender" in admin_client.get(url).content.decode()
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "mit_bestaetigungen": "on", "mit_belegen": "on"}  # fmt: skip
    seite = admin_client.post(url, daten | {"schritt": "vorschau"}).content.decode()
    assert "2 Spender" in seite and "wird ausgestellt" in seite and "(2 per Brief)" in seite
    # nichts ist vorab angehakt, und die Seite sagt, was die Knöpfe tun
    tabelle = seite.split('id="dank-tabelle"')[1].split("</table>")[0]
    assert tabelle.count('name="adresse"') == 2 and " checked" not in tabelle
    assert "Angehakt ist zunächst <strong>niemand</strong>" in seite
    assert (
        "Hochgeladene Belege</th>" in seite and "Vor dem Senden kommt immer eine Vorschau" in seite
    )
    antwort = admin_client.post(url, daten | {"schritt": "pdf"})
    text = pdf_text(antwort)
    assert "Sehr geehrte Frau Muster" in text and "2 Spende(n) am 15.01.2025, 15.02.2025" in text
    assert "Sammelbest" in text and "Beleg aus WISO MeinVerein" in text
    assert Spende.objects.filter(datum__year=JAHR, bedankt_am__isnull=True).count() == 0
    assert not Spende.objects.filter(datum__year=JAHR, bestaetigung__isnull=True).exists()
    assert SpendenBeleg.objects.get(dateiname="Spendenbeleg_123.pdf").beigelegt_am is not None
    v = Versand.objects.get()
    assert v.anzahl == 2 and v.art == Versand.Art.BRIEF and "Dankesbriefe 2025" in v.auswahl
    seite = admin_client.post(url, daten | {"schritt": "vorschau"}).content.decode()
    assert "0 Spender" in seite and "Keine passenden Spenden" in seite
    auskunft = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[einmal.pk])))
    assert "Hochgeladene Spendenbelege" in auskunft and "Spendenbeleg_123.pdf" in auskunft


def test_dankesbriefe_nur_fuer_angehakte_in_der_reihenfolge_der_seite(
    admin_client, einstellungen, vorlage, spender, pdf_text
):
    """Auf der Seite sind alle angehakt; erstellt wird nur für die angehakten, in der
    Reihenfolge, in der sie (nach dem Sortieren) in der Tabelle stehen."""
    einmal, oft = spender
    url = reverse("spenden:dank")
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "mit_auswahl": "1"}  # fmt: skip
    seite = admin_client.post(url, daten | {"schritt": "vorschau"}).content.decode()
    assert seite.count('name="adresse"') == 2 and "data-sortierbar" in seite
    assert "Nachname / Organisation" in seite and "Angehakte Briefe ansehen" in seite
    # nichts angehakt: Meldung, nichts gilt als bedankt
    seite = admin_client.post(url, daten | {"schritt": "pdf"}).content.decode()
    assert "mindestens einen Spender anhaken" in seite
    assert not Spende.objects.filter(bedankt_am__isnull=False).exists()
    # angehakt ist nur einer – per E-Mail geht er nicht
    seite = admin_client.post(url, daten | {"schritt": "senden", "adresse": [oft.pk]})
    assert "keiner für den Versand per E-Mail" in seite.content.decode()
    # nur „oft“: ein Brief, „einmal“ bleibt offen
    text = pdf_text(admin_client.post(url, daten | {"schritt": "pdf", "adresse": [oft.pk]}))
    assert "Frau Muster" in text and "Herr Probe" not in text
    assert Spende.objects.filter(adresse=einmal, bedankt_am__isnull=True).exists()
    offen = Spende.objects.filter(adresse=oft, datum__year=JAHR, bedankt_am__isnull=True)
    assert not offen.exists() and Versand.objects.get().anzahl == 1


def test_dankesbriefe_reihenfolge_wie_angehakt(admin_client, einstellungen, vorlage, spender,
                                               pdf_text):  # fmt: skip
    einmal, oft = spender
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "mit_auswahl": "1", "schritt": "pdf"}  # fmt: skip
    text = pdf_text(admin_client.post(reverse("spenden:dank"),
                                      daten | {"adresse": [einmal.pk, oft.pk]}))  # fmt: skip
    assert text.index("Herr Probe") < text.index("Frau Muster")
    Spende.objects.update(bedankt_am=None)
    text = pdf_text(admin_client.post(reverse("spenden:dank"),
                                      daten | {"adresse": [oft.pk, einmal.pk]}))  # fmt: skip
    assert text.index("Frau Muster") < text.index("Herr Probe")


def _kaputt():
    from apps.core import privatdateien

    return privatdateien.speichern(SpendenBeleg.ORDNER, SimpleUploadedFile(
        "k.pdf", b"kein pdf", content_type="application/pdf"))  # fmt: skip


def test_kaputter_beleg_gibt_warnung(einstellungen, vorlage, spender):
    einmal, _ = spender
    SpendenBeleg.objects.create(adresse=einmal, jahr=JAHR, dateiname="kaputt", datei=_kaputt())
    danke = dank.auswahl(JAHR, "einfach")
    inhalt, warnungen = dank.briefe(danke, vorlage, JAHR, mit_bestaetigungen=False)
    assert inhalt.startswith(b"%PDF") and warnungen == [
        "Max Probe: „kaputt.pdf“ ist kein lesbares PDF."
    ]
    assert dank.anlagen(danke[0], False, False) == []


def test_fehlende_angaben(admin_client, vorlage, spender):
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "mit_bestaetigungen": "on", "schritt": "pdf"}  # fmt: skip
    seite = admin_client.post(reverse("spenden:dank"), daten).content.decode()
    assert "fehlen noch Angaben" in seite
    assert not Spende.objects.filter(bedankt_am__isnull=False).exists()
    # ohne Bestätigungen geht es trotzdem
    del daten["mit_bestaetigungen"]
    antwort = admin_client.post(reverse("spenden:dank"), daten)
    assert antwort["Content-Type"] == "application/pdf"


def test_per_mail_mit_anhang(admin_client, einstellungen, vorlage, spender):
    einmal, oft = spender
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "mit_bestaetigungen": "on", "mit_belegen": "on", "mail": "on"}  # fmt: skip
    seite = admin_client.post(reverse("spenden:dank"), daten | {"schritt": "vorschau"})
    seite = seite.content.decode()
    assert "(1 per E-Mail)" in seite and "(1 per Brief)" in seite
    seite = admin_client.post(reverse("spenden:dank"), daten | {"schritt": "senden"})
    assert "1 Dankesbrief per E-Mail gesendet" in seite.content.decode()
    nachricht = postfach.outbox[0]
    assert nachricht.to == ["erika@example.org"] and "Sehr geehrte Frau Muster" in nachricht.body
    assert nachricht.attachments[0][0].startswith("Zuwendungsbestaetigung-")
    assert (
        Spende.objects.filter(adresse=oft, datum__year=JAHR, bedankt_am__isnull=True).count() == 0
    )
    assert Spende.objects.filter(adresse=einmal, bedankt_am__isnull=True).count() == 1
    assert Versand.objects.get().art == Versand.Art.EMAIL


def test_mailfehler(admin_client, einstellungen, vorlage, spender, monkeypatch):
    from apps.core import mail

    MailEinstellungen.objects.update(
        server="mail.example.org",
        port=587,
        benutzer="x",
        absender="t@example.org",
        passwort_verschluesselt=geheimnis.verschluesseln("x"),
    )

    def kaputt(*a, **k):
        raise mail.MailFehler("Mailserver nicht erreichbar.")

    monkeypatch.setattr(mail, "senden", kaputt)
    Adresse.objects.update(email="a@example.org", einwilligung_email=dt.date(2025, 1, 1))
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on", "mail": "on",
             "schritt": "senden"}  # fmt: skip
    seite = admin_client.post(reverse("spenden:dank"), daten).content.decode()
    assert "Nicht gesendet" in seite and not Versand.objects.exists()


def test_mail_ohne_mailserver(admin_client, vorlage, spender):
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on", "mail": "on",
             "schritt": "vorschau"}  # fmt: skip
    seite = admin_client.post(reverse("spenden:dank"), daten).content.decode()
    assert "zuerst unter „Post und Formulare → Einstellungen → E-Mail“" in seite


def test_rechte(admin, benutzer_mit_rolle, anmelden):
    c = anmelden(Client(), benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    for name in ("spenden:dank", "spenden:belege"):
        assert c.get(reverse(name)).status_code == 403
    b = anmelden(Client(), benutzer_mit_rolle("berta", rollen.BUERO))
    assert b.get(reverse("spenden:dank")).status_code == 200


def test_beidseitiger_druck_jedes_schreiben_auf_neuem_blatt(einstellungen, vorlage, spender, admin):
    """Für den beidseitigen Druck: Nach jedem Schreiben mit ungerader Seitenzahl kommt eine
    Leerseite – so landet keine Bescheinigung auf der Rückseite des Briefs und kein Brief auf
    der Rückseite des vorigen Spenders."""
    from pypdf import PdfReader

    danke = dank.auswahl(JAHR)
    assert not dank.fehlende_ausstellen(danke, JAHR, "chefin", admin)
    danke = dank.auswahl(JAHR)
    einfach, _ = dank.briefe(danke, vorlage, JAHR, True, False)
    doppelt, _ = dank.briefe(danke, vorlage, JAHR, True, False, beidseitig=True)
    n1, n2 = len(PdfReader(io.BytesIO(einfach)).pages), len(PdfReader(io.BytesIO(doppelt)).pages)
    assert n2 > n1 and n2 % 2 == 0
    # jedes Schreiben beginnt auf einer ungeraden Seite: Brief und Bestätigung je zwei Seiten
    assert n2 == 2 * sum(1 + len(d.bestaetigungen) for d in danke)


def test_hinweis_nur_fuer_spender_ohne_email(spender):
    """Wer keine E-Mail-Adresse hat, bekommt im Brief den Hinweis, alle anderen nichts."""
    from types import SimpleNamespace

    from apps.serienbriefe import empfaenger as emp
    from apps.serienbriefe import gestaltung
    from apps.spenden.models import HINWEIS_OHNE_EMAIL, SpendenEinstellungen

    einmal, oft = spender  # „oft“ hat eine E-Mail-Adresse, „einmal“ nicht
    assert oft.email and not einmal.email
    vorlage = SimpleNamespace(
        betreff="Danke", text="<p>{anrede}</p><p>{hinweis_email}</p><p>Gruß</p>"
    )
    allgemein = emp.allgemein(JAHR)

    def html(adresse):
        return gestaltung.brief(vorlage, emp.aus_adresse(adresse, JAHR), allgemein)[1]

    assert HINWEIS_OHNE_EMAIL in html(einmal)
    mit = html(oft)
    assert "per E-Mail" not in mit and "{hinweis_email}" not in mit
    assert mit.count("<p") == 2  # der leere Absatz bleibt nicht stehen
    # eigener Text der Tafel; leer = kein Hinweis, auch ohne E-Mail-Adresse
    e = SpendenEinstellungen.laden()
    e.hinweis_ohne_email = "Bitte nennen Sie uns Ihre Mailadresse."
    e.save()
    assert "Bitte nennen Sie uns Ihre Mailadresse." in html(einmal)
    assert emp.beispiel()["hinweis_email"] == "Bitte nennen Sie uns Ihre Mailadresse."
    e.hinweis_ohne_email = ""
    e.save()
    assert html(einmal).count("<p") == 2
    # andere Empfänger (z. B. ohne Adresse) lassen die Stelle leer
    assert "{hinweis_email}" not in gestaltung.einsetzen("<p>x {hinweis_email}</p>", allgemein)


def test_vorschau_des_briefs_vor_dem_senden(admin_client, einstellungen, vorlage, spender):
    """Vor dem Senden bzw. Erstellen zeigt eine Zwischenseite den fertigen Brief; dabei wird
    nichts gesendet, ausgestellt oder vermerkt. Erst ihr Knopf führt aus."""
    einmal, oft = spender
    for a in (einmal, oft):
        Adresse.objects.filter(pk=a.pk).update(email=f"spender{a.pk}@example.org",
                                               einwilligung_email=dt.date(JAHR, 1, 1))  # fmt: skip
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    url = reverse("spenden:dank")
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "mit_bestaetigungen": "on", "mail": "on", "mit_auswahl": "1"}  # fmt: skip
    liste = admin_client.post(url, daten | {"schritt": "vorschau"}).content.decode()
    assert 'value="pruefen_mail"' in liste and 'value="senden"' not in liste
    # ohne Haken keine Vorschau
    leer = admin_client.post(url, daten | {"schritt": "pruefen_mail"}).content.decode()
    assert "Bitte zuerst mindestens einen Spender anhaken." in leer
    wahl = daten | {"adresse": [einmal.pk, oft.pk]}
    seite = admin_client.post(url, wahl | {"schritt": "pruefen_mail"}).content.decode()
    assert "Noch ist <strong>nichts gesendet</strong>" in seite and "1 von 2" in seite
    assert f"spender{einmal.pk}@example.org" in seite and "wird erst beim Senden" in seite
    assert seite.count('name="adresse"') == 2 and 'name="schritt" value="senden"' in seite
    zweite = admin_client.post(url, wahl | {"schritt": "pruefen_mail", "zeige": "1"})
    assert "2 von 2" in zweite.content.decode()
    assert not postfach.outbox and not Zuwendungsbestaetigung.objects.exists()
    assert not Spende.objects.filter(bedankt_am__isnull=False).exists()
    # zurück zur Liste: die Haken bleiben
    zurueck = admin_client.post(url, wahl | {"schritt": ["pruefen_mail", "vorschau"]})
    assert zurueck.content.decode().count(" checked aria-label") == 2
    # erst der Knopf der Vorschauseite sendet (sein „schritt“ kommt nach dem versteckten Feld)
    admin_client.post(url, wahl | {"schritt": ["pruefen_mail", "senden"]})
    assert len(postfach.outbox) == 2
    assert Spende.objects.filter(bedankt_am__isnull=False).exists()


def test_vorschau_des_briefs_vor_dem_pdf(admin_client, einstellungen, vorlage, spender):
    einmal, oft = spender
    daten = {"vorlage": vorlage.pk, "jahr": JAHR, "art": "alle", "nur_offen": "on",
             "mit_auswahl": "1", "adresse": [oft.pk], "schritt": "pruefen_pdf"}  # fmt: skip
    seite = admin_client.post(reverse("spenden:dank"), daten).content.decode()
    assert (
        "Noch ist <strong>nichts erstellt</strong>" in seite and "data:image/png;base64," in seite
    )
    assert 'name="schritt" value="pdf"' in seite and "1 von 1" in seite
    assert not Spende.objects.filter(bedankt_am__isnull=False).exists()
