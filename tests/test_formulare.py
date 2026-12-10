"""Formulare zum Ausdrucken (ADR 0267): Übersicht unter „Post und Formulare → Formulare“, PDF
„Karte vergessen“, Recht „formulare.drucken“. Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

from apps.core import formulare
from apps.konten import rechte, rollen

pytestmark = pytest.mark.django_db
LISTE = reverse("core:formulare")
KARTE = reverse("core:formular_pdf", args=["karte-vergessen"])


def test_recht_im_katalog_und_vorgaben():
    assert formulare.RECHT in rechte.ALLE
    for rolle in ("Büro", "Ausgabestelle", "Verteilung"):
        assert formulare.RECHT in rechte.VORGABEN[rolle]


def test_mitgelieferte_rollen_haben_das_recht(benutzer_mit_rolle):
    for rolle in (rollen.BUERO, rollen.AUSGABESTELLE, rollen.VERTEILUNG):
        assert rollen.hat_recht(benutzer_mit_rolle(f"x{rolle}", rolle), formulare.RECHT)


def test_liste_zeigt_karte_vergessen(admin_client):
    html = admin_client.get(LISTE).content.decode()
    assert "Karte vergessen" in html and f'href="{KARTE}"' in html


def test_pdf_karte_vergessen(admin_client, pdf_text):
    text = pdf_text(admin_client.get(KARTE))
    assert text.count("(Kundennummer:)") == formulare.ZETTEL
    for feld in ("Datum", "Kundennummer", "Personen gesamt", "Erwachsene", "Kinder"):
        assert feld in text


def test_unbekanntes_formular(admin_client):
    assert admin_client.get(reverse("core:formular_pdf", args=["gibt-es-nicht"])).status_code == 404


def test_ohne_recht_gesperrt(client, anmelden, benutzer_mit_rolle):
    anmelden(client, benutzer_mit_rolle("fahrer", rollen.FAHRER))
    assert client.get(LISTE).status_code == 403
    assert client.get(KARTE).status_code == 403


def test_formular_mit_eigenem_recht(client, anmelden, benutzer_mit_rolle, monkeypatch):
    geheim = formulare.Formular("nur-buero", "Nur Büro", "Test", lambda: b"%PDF-1.4",
                                recht="spenden.sehen")  # fmt: skip
    monkeypatch.setattr(formulare, "FORMULARE", [*formulare.FORMULARE, geheim])
    anmelden(client, benutzer_mit_rolle("as", rollen.AUSGABESTELLE))
    assert "Nur Büro" not in client.get(LISTE).content.decode()
    assert client.get(reverse("core:formular_pdf", args=["nur-buero"])).status_code == 403
    assert client.get(KARTE).status_code == 200


def test_menue_unter_post_und_formulare(admin_client):
    html = admin_client.get(LISTE).content.decode()
    assert "Post und Formulare" in html


# --- Hochgeladene Formulare (ADR 0268) ------------------------------------------------------

NEU = reverse("core:formular_neu")


def _hochladen(client, titel="Aufnahmeantrag", gruppe="Verein", rollen_pks=(), name="antrag.pdf",
               inhalt=b"%PDF-1.4 erfunden"):  # fmt: skip
    from django.core.files.uploadedfile import SimpleUploadedFile

    daten = {"titel": titel, "beschreibung": "Zum Ausfüllen", "gruppe": gruppe,
             "rollen": list(rollen_pks), "hochladen": SimpleUploadedFile(name, inhalt)}  # fmt: skip
    return client.post(NEU, daten)


def test_recht_verwalten_nur_buero():
    assert formulare.VERWALTEN in rechte.ALLE
    assert formulare.VERWALTEN in rechte.VORGABEN["Büro"]
    assert formulare.VERWALTEN not in rechte.VORGABEN["Ausgabestelle"]


def test_hochladen_herunterladen_und_ueberschrift(admin_client):
    from apps.core.models import FormularDatei

    antwort = _hochladen(admin_client)
    d = FormularDatei.objects.get()
    assert antwort.status_code == 302
    assert antwort["Location"] == reverse("core:formular_bearbeiten", args=[d.pk])
    assert (d.dateiname, d.typ, d.groesse) == ("antrag.pdf", "application/pdf", 17)
    assert d.hochgeladen_von
    html = admin_client.get(LISTE).content.decode()
    assert "<h2>Verein</h2>" in html and "Aufnahmeantrag" in html
    assert html.index("<h2>Verein</h2>") < html.index(f"<h2>{formulare.EINGEBAUT}</h2>")
    datei = admin_client.get(reverse("core:formular_datei", args=[d.pk]))
    assert datei.content == b"%PDF-1.4 erfunden"
    assert datei["Content-Disposition"].startswith("inline")


def test_word_wird_heruntergeladen(admin_client):
    from apps.core.models import FormularDatei

    _hochladen(admin_client, titel="Fahrtenbuch", gruppe="", name="fahrtenbuch.docx",
               inhalt=b"PK erfunden")  # fmt: skip
    d = FormularDatei.objects.get()
    antwort = admin_client.get(reverse("core:formular_datei", args=[d.pk]))
    assert antwort["Content-Disposition"].startswith("attachment")
    assert "fahrtenbuch.docx" in antwort["Content-Disposition"]
    html = admin_client.get(LISTE).content.decode()
    assert f"<h2>{formulare.WEITERE}</h2>" in html and "Herunterladen" in html


def test_falsche_datei_und_ohne_datei(admin_client):
    from apps.core.models import FormularDatei

    antwort = _hochladen(admin_client, name="programm.exe")
    assert "Diese Art von Datei geht nicht" in antwort.content.decode()
    antwort = admin_client.post(NEU, {"titel": "Ohne", "gruppe": ""})
    assert "Bitte eine Datei wählen." in antwort.content.decode()
    assert not FormularDatei.objects.exists()


def test_neue_fassung_ersetzt_datei(admin_client):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.core import privatdateien
    from apps.core.models import FormularDatei

    _hochladen(admin_client)
    d = FormularDatei.objects.get()
    alt = d.datei
    admin_client.post(reverse("core:formular_bearbeiten", args=[d.pk]), {
        "titel": "Aufnahmeantrag 2027", "gruppe": "Verein",
        "hochladen": SimpleUploadedFile("antrag-2027.pdf", b"%PDF-1.4 neu"),
    })  # fmt: skip
    d.refresh_from_db()
    assert d.titel == "Aufnahmeantrag 2027" and d.dateiname == "antrag-2027.pdf"
    assert privatdateien.lesen(FormularDatei.ORDNER, alt) is None
    # ohne neue Datei bleibt die alte
    admin_client.post(reverse("core:formular_bearbeiten", args=[d.pk]),
                      {"titel": "Aufnahmeantrag", "gruppe": "Verein"})  # fmt: skip
    d.refresh_from_db()
    assert d.dateiname == "antrag-2027.pdf"


def test_nur_angehakte_rollen_laden_herunter(client, anmelden, admin_client, benutzer_mit_rolle):
    from django.contrib.auth.models import Group

    from apps.core.models import FormularDatei

    buero = Group.objects.get(name=rollen.BUERO)
    _hochladen(admin_client, titel="Fahrtenbuch", gruppe="Touren", rollen_pks=[buero.pk])
    d = FormularDatei.objects.get()
    anmelden(client, benutzer_mit_rolle("as2", rollen.AUSGABESTELLE))
    assert f'id="formular-datei-{d.pk}"' not in client.get(LISTE).content.decode()
    assert client.get(reverse("core:formular_datei", args=[d.pk])).status_code == 403
    anmelden(client, benutzer_mit_rolle("bu2", rollen.BUERO))
    assert f'id="formular-datei-{d.pk}"' in client.get(LISTE).content.decode()
    assert client.get(reverse("core:formular_datei", args=[d.pk])).status_code == 200


def test_ohne_verwalten_kein_hochladen(client, anmelden, admin_client, benutzer_mit_rolle):
    from apps.core.models import FormularDatei

    _hochladen(admin_client)
    d = FormularDatei.objects.get()
    anmelden(client, benutzer_mit_rolle("as3", rollen.AUSGABESTELLE))
    assert "Formular hochladen" not in client.get(LISTE).content.decode()
    assert client.get(NEU).status_code == 403
    assert client.get(reverse("core:formular_bearbeiten", args=[d.pk])).status_code == 403
    assert client.post(reverse("core:formular_loeschen", args=[d.pk])).status_code == 403


def test_loeschen_in_den_papierkorb(admin_client):
    from apps.core.models import FormularDatei, PapierkorbEintrag

    _hochladen(admin_client)
    d = FormularDatei.objects.get()
    antwort = admin_client.post(reverse("core:formular_loeschen", args=[d.pk]))
    assert antwort["Location"] == LISTE
    assert not FormularDatei.objects.exists()
    assert PapierkorbEintrag.objects.filter(bezeichnung="Aufnahmeantrag").exists()
