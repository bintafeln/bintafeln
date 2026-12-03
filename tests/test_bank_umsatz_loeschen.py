"""Einen Kontoumsatz von Hand in den Papierkorb legen – z. B. eine Buchung, die doppelt in der
Liste steht."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank.models import Umsatz
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def _umsatz(schluessel, tag, **mehr):
    return Umsatz.objects.create(schluessel=schluessel, datum=tag, betrag=Decimal("2502.51"),
                                 zweck="DATUM 27.11.2026, 11.27 UHR ANZAHL 69", **mehr)  # fmt: skip


def test_doppelten_umsatz_von_hand_loeschen(admin_client):
    doppelt = _umsatz("a", dt.date(2026, 11, 27))
    echt = _umsatz("b", dt.date(2026, 12, 1))
    liste = reverse("bank:umsaetze")
    # nicht in der Liste (zu leicht versehentlich), sondern auf der Seite des Umsatzes
    html = admin_client.get(liste, {"stand": "alle"}).content.decode()
    assert reverse("bank:umsatz_loeschen", args=[doppelt.pk]) not in html
    seite = admin_client.get(reverse("bank:umsatz_aendern", args=[doppelt.pk])).content.decode()
    assert reverse("bank:umsatz_loeschen", args=[doppelt.pk]) in seite
    antwort = admin_client.post(reverse("bank:umsatz_loeschen", args=[doppelt.pk]),
                                {"zurueck": liste + "?stand=alle"})  # fmt: skip
    assert antwort.url == liste + "?stand=alle"
    assert list(Umsatz.objects.all()) == [echt]
    assert "27.11.2026" in PapierkorbEintrag.objects.get().bezeichnung


def test_umsatz_mit_spende_bleibt(admin_client):
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    spende = Spende.objects.create(art="geld", adresse=a, datum=dt.date(2026, 12, 1),
                                   betrag=Decimal("50"))  # fmt: skip
    u = Umsatz.objects.create(schluessel="s", datum=dt.date(2026, 12, 1), betrag=Decimal("50"),
                              name="Erika Beispiel", zweck="Spende", stand="spende",
                              spende=spende)  # fmt: skip
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert reverse("bank:umsatz_loeschen", args=[u.pk]) not in html
    admin_client.post(reverse("bank:umsatz_loeschen", args=[u.pk]))
    assert Umsatz.objects.filter(pk=u.pk).exists() and not PapierkorbEintrag.objects.exists()


def test_loeschen_nur_mit_recht(client, benutzer_mit_rolle, anmelden):
    from apps.konten import rollen

    u = _umsatz("a", dt.date(2026, 11, 27))
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    assert client.post(reverse("bank:umsatz_loeschen", args=[u.pk])).status_code == 403
    assert Umsatz.objects.filter(pk=u.pk).exists()
