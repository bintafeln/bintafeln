"""Belege zu Buchungen in einem Konto ohne Bank (ADR 0205)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.bank import ablauf, kasse
from apps.bank.dienst import BankFehler
from apps.bank.models import BankEinstellungen, Bankkonto, Beleg, Umsatz
from apps.core import privatdateien
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
GESTERN = timezone.localdate() - dt.timedelta(days=1)
PDF = b"%PDF-1.4 erfundene Quittung"


@pytest.fixture(autouse=True)
def umgebung(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def barkasse():
    return Bankkonto.objects.create(bezeichnung="Barkasse", stand_von_hand=Decimal("100"),
                                    stand_von_hand_am=GESTERN - dt.timedelta(days=30))  # fmt: skip


def _pdf(name="quittung.pdf", inhalt=PDF, typ="application/pdf"):
    return SimpleUploadedFile(name, inhalt, content_type=typ)


def _buchung(**mehr):
    return {"datum": GESTERN.strftime("%d.%m.%Y"), "richtung": "aus", "betrag": "12,30",
            "name": "Baumarkt", "zweck": "Schrauben"} | mehr  # fmt: skip


def test_buchung_mit_beleg_eintragen_ansehen_entfernen(admin_client, barkasse):
    admin_client.post(reverse("bank:kasse_buchung", args=[barkasse.pk]), _buchung(beleg=_pdf()))
    b = Beleg.objects.get()
    assert b.umsatz == Umsatz.objects.get() and b.hochgeladen_von_name
    assert PDF not in privatdateien.pfad(Beleg.ORDNER, b.datei).read_bytes()  # verschlüsselt
    ansehen = reverse("bank:beleg", args=[b.pk])
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert ansehen in html
    antwort = admin_client.get(ansehen)
    assert antwort.content == PDF and antwort["Content-Type"] == "application/pdf"
    aendern = reverse("bank:kasse_buchung_aendern", args=[b.umsatz_id])
    assert ansehen in admin_client.get(aendern).content.decode()
    # zweiter Beleg beim Ändern
    admin_client.post(aendern, _buchung(beleg=_pdf("zwei.pdf")))
    assert Beleg.objects.count() == 2
    antwort = admin_client.post(reverse("bank:beleg_weg", args=[b.pk]))
    assert antwort.url == aendern and Beleg.objects.count() == 1
    assert "Beleg" in PapierkorbEintrag.objects.get().art


def test_falsche_datei_buchung_bleibt(admin_client, barkasse):
    datei = _pdf("liste.txt", b"kein Beleg", "text/plain")
    antwort = admin_client.post(reverse("bank:kasse_buchung", args=[barkasse.pk]),
                                _buchung(beleg=datei), follow=True)  # fmt: skip
    assert Umsatz.objects.count() == 1 and not Beleg.objects.exists()
    assert "Der Beleg wurde nicht abgelegt" in antwort.content.decode()


def test_nur_zu_von_hand_gebuchtem_und_hoechstens_zehn(barkasse):
    abgerufen = Umsatz.objects.create(schluessel="a", datum=GESTERN, betrag=Decimal("5"))
    with pytest.raises(BankFehler):
        kasse.beleg_ablegen(abgerufen, _pdf(), "Test")
    u = kasse.buchen(barkasse, GESTERN, Decimal("-5"), "Post", "Porto", "Test")
    for _ in range(kasse.BELEGE_HOECHSTENS):
        kasse.beleg_ablegen(u, _pdf(), "Test")
    with pytest.raises(BankFehler):
        kasse.beleg_ablegen(u, _pdf(), "Test")


def test_buchung_loeschen_nimmt_belege_mit_in_den_papierkorb(admin_client, barkasse):
    u = kasse.buchen(barkasse, GESTERN, Decimal("-5"), "Post", "Porto", "Test")
    kasse.beleg_ablegen(u, _pdf(), "Test")
    admin_client.post(reverse("bank:umsatz_loeschen", args=[u.pk]))
    assert not Umsatz.objects.exists() and not Beleg.objects.exists()
    assert PapierkorbEintrag.objects.get().dateien


def test_fehlende_datei_ist_404(admin_client, barkasse):
    u = kasse.buchen(barkasse, GESTERN, Decimal("-5"), "Post", "Porto", "Test")
    b = Beleg.objects.create(umsatz=u, datei="fehlt.bin", datei_typ="image/png")
    assert admin_client.get(reverse("bank:beleg", args=[b.pk])).status_code == 404


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, barkasse):
    u = kasse.buchen(barkasse, GESTERN, Decimal("-5"), "Post", "Porto", "Test")
    b = kasse.beleg_ablegen(u, _pdf("foto.png", b"\x89PNG erfunden", "image/png"), "Test")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    assert client.get(reverse("bank:beleg", args=[b.pk])).status_code == 403
    recht_geben(rollen.BUERO, "bank.umsaetze")
    antwort = client.get(reverse("bank:beleg", args=[b.pk]))  # sehen ja
    assert antwort.status_code == 200 and ".png" in antwort["Content-Disposition"]
    assert client.post(reverse("bank:beleg_weg", args=[b.pk])).status_code == 403
    assert Beleg.objects.exists()


def test_frist_laesst_von_hand_gebuchtes_stehen(barkasse):
    e = BankEinstellungen.laden()
    e.aufbewahren_monate = 1
    e.save()
    alt = timezone.localdate() - dt.timedelta(days=400)
    kasse.buchen(barkasse, alt, Decimal("-5"), "Post", "Porto", "Test")
    Umsatz.objects.create(schluessel="a", datum=alt, betrag=Decimal("5"))
    ablauf.fristen()
    assert [u.von_hand for u in Umsatz.objects.all()] == [True]
