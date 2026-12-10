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
    for feld in ("Kundennummer", "Personen gesamt", "davon Erwachsene", "davon Kinder"):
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
