"""Fehlerhaft ausgestellte Zuwendungsbestätigung löschen (Papierkorb). Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import papierkorb
from apps.core.models import PapierkorbEintrag
from apps.spenden import bestaetigung as bst
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
JAHR = 2026


@pytest.fixture(autouse=True)
def im_jahr(monkeypatch):
    """Die Tests rechnen mit Spenden aus JAHR, ausgestellt im selben Jahr: Uhr dort anhalten."""
    from django.utils import timezone

    fest = timezone.make_aware(dt.datetime(JAHR, 12, 15, 12, 0))
    monkeypatch.setattr(timezone, "now", lambda: fest)


@pytest.fixture
def bestaetigt():
    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.save()
    a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Muster",
                               strasse="Weg 3", plz="12345", ort="Musterstadt")  # fmt: skip
    for monat in (2, 5):
        Spende.objects.create(adresse=a, datum=dt.date(JAHR, monat, 1), betrag=Decimal("20"))
    return bst.geld_ausstellen(a, JAHR, "anton")


def test_im_januar_ausgestellt_steht_beim_spendenjahr(admin_client):
    """Es zählt das Jahr der Spenden: Was im Januar für das Vorjahr ausgestellt wird, steht in
    der Ansicht „Ausgestellt“ beim Vorjahr – auch nach dem Stornieren."""
    a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Muster",
                               strasse="Weg 3", plz="12345", ort="Musterstadt")  # fmt: skip
    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.save()
    Spende.objects.create(adresse=a, datum=dt.date(JAHR, 11, 3), betrag=Decimal("20"))
    b = bst.geld_ausstellen(a, JAHR, "anton")
    b.ausgestellt_am = dt.date(JAHR + 1, 1, 5)  # ausgestellt erst im Januar darauf
    b.save()
    assert bst.jahr_von(b) == JAHR
    liste = reverse("spenden:bestaetigungen")
    url = reverse("spenden:bestaetigung_loeschen", args=[b.nummer])

    def seite(jahr):
        return admin_client.get(liste, {"jahr": jahr, "ansicht": "ausgestellt"}).content.decode()

    assert url in seite(JAHR) and url not in seite(JAHR + 1)
    antwort = admin_client.post(reverse("spenden:stornieren", args=[b.nummer]))
    assert f"jahr={JAHR}&" in antwort.url
    # ohne Spenden (z. B. nach dem Neubestätigen) zählt das Jahr des Ausstellens
    b.spenden.update(bestaetigung=None)
    assert bst.jahr_von(b) == JAHR + 1
    assert list(bst.im_jahr(JAHR + 1)) == [b] and not bst.im_jahr(JAHR).exists()


def test_loeschen_aus_der_liste(admin_client, bestaetigt):
    liste = reverse("spenden:bestaetigungen")
    url = reverse("spenden:bestaetigung_loeschen", args=[bestaetigt.nummer])
    # die ausgestellten stehen in ihrer eigenen Ansicht
    assert url not in admin_client.get(liste, {"jahr": JAHR}).content.decode()
    seite = admin_client.get(liste, {"jahr": JAHR, "ansicht": "ausgestellt"}).content.decode()
    assert url in seite
    antwort = admin_client.post(url)
    assert antwort.url.endswith(f"?jahr={bestaetigt.ausgestellt_am.year}&ansicht=ausgestellt")
    assert not Zuwendungsbestaetigung.objects.exists()
    assert not Spende.objects.filter(bestaetigung__isnull=False).exists()  # wieder offen
    # die Nummer wird nicht neu vergeben
    neu = bst.geld_ausstellen(bestaetigt.adresse, JAHR, "anton")
    assert neu.nummer == bestaetigt.nummer + 1


def test_loeschen_von_der_spende(admin_client, bestaetigt):
    s = Spende.objects.first()
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[s.pk])).content.decode()
    assert "Fehlerhafte Bestätigung löschen" in seite
    url = reverse("spenden:bestaetigung_loeschen", args=[bestaetigt.nummer])
    antwort = admin_client.post(url, {"spende": s.pk})
    assert antwort.url == reverse("spenden:bearbeiten", args=[s.pk])
    seite = admin_client.get(antwort.url).content.decode()
    assert "Fehlerhafte Bestätigung löschen" not in seite and "data-autosave" in seite


def test_wiederherstellen(admin_user, bestaetigt):
    bst.loeschen(bestaetigt, admin_user)
    papierkorb.wiederherstellen(PapierkorbEintrag.objects.get(), admin_user)
    b = Zuwendungsbestaetigung.objects.get()
    assert b.nummer == bestaetigt.nummer and b.spenden.count() == 2


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, bestaetigt):
    from apps.konten import rollen

    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    url = reverse("spenden:bestaetigung_loeschen", args=[bestaetigt.nummer])
    assert client.post(url).status_code == 403
    assert Zuwendungsbestaetigung.objects.exists()
