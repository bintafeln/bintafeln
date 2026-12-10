"""Kontoumsätze: Kategorie für viele angehakte Umsätze auf einmal setzen. Umsätze mit Spende,
Aufteilung auf Spenden-Abos oder Personalkosten bleiben, wie sie sind. Alle Daten sind erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.bank import kategorien
from apps.bank.models import Kategorie, Personalposten, Sammelteil, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")
SAMMELN = reverse("bank:kategorien_sammeln")
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def internet():
    return Kategorie.objects.create(name="Telefon Muster")


def _umsatz(nr, **mehr):
    werte = dict(schluessel=f"s{nr}", datum=TAG, betrag=D("-5.00"), name="Netzfirma Muster",
                 zweck=f"Rechnung {nr}", konto_name="Girokonto", stand="uebergangen")  # fmt: skip
    werte.update(mehr)
    return Umsatz.objects.create(**werte)


def _meldung(antwort):
    return " ".join(str(m) for m in get_messages(antwort.wsgi_request))


def test_liste_hat_haken_und_leiste(admin_client):
    u = _umsatz(1)
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    assert f'name="id" value="{u.pk}" form="kategorie-sammeln"' in html
    assert 'data-alle="id" form="kategorie-sammeln"' in html
    assert f'action="{SAMMELN}"' in html and "Angehakte einordnen als" in html


def test_ohne_umsaetze_keine_leiste(admin_client):
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    assert 'id="kategorie-sammeln"' not in html


def test_viele_auf_einmal_auch_mit_anderer_kategorie(admin_client, internet):
    alt = Kategorie.objects.create(name="Umbuchung Muster alt")
    a, b = _umsatz(1, kategorie=alt), _umsatz(2)
    c = _umsatz(3, umbuchung=True)
    nicht = _umsatz(4)
    antwort = admin_client.post(SAMMELN, {"id": [a.pk, b.pk, c.pk], "kategorie": internet.pk,
                                          "zurueck": LISTE})  # fmt: skip
    assert antwort.status_code == 302
    for u in (a, b, c, nicht):
        u.refresh_from_db()
    assert a.kategorie == b.kategorie == c.kategorie == internet
    assert not c.umbuchung and nicht.kategorie is None
    assert _meldung(antwort) == "3 Umsätze als „Telefon Muster“ eingeordnet."


def test_spende_aufteilung_personalkosten_bleiben(admin, internet):
    mit_spende = _umsatz(1, betrag=D("20.00"), stand="spende")
    sammel = _umsatz(2, betrag=D("30.00"))
    Sammelteil.objects.create(umsatz=sammel, name="Erika Beispiel", betrag=D("30.00"))
    gehalt = _umsatz(3, betrag=D("-100.00"))
    Personalposten.objects.create(umsatz=gehalt, person=admin, betrag=D("-100.00"))
    frei = _umsatz(4)
    geaendert, ausgelassen = kategorien.viele_setzen(
        Umsatz.objects.order_by("pk"), internet, "Muster"
    )
    assert geaendert == 1
    assert ausgelassen == {"mit Spende": 1, "auf Spenden-Abos aufgeteilt": 1,
                           "mit Personalkosten": 1}  # fmt: skip
    for u in (mit_spende, sammel, gehalt, frei):
        u.refresh_from_db()
    assert frei.kategorie == internet
    assert mit_spende.kategorie is None and sammel.kategorie is None and gehalt.kategorie is None


def test_als_umbuchung(admin_client, internet):
    a, b = _umsatz(1, kategorie=internet), _umsatz(2, umbuchung=True)
    admin_client.post(SAMMELN, {"id": [a.pk, b.pk], "kategorie": "umbuchung"})
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.umbuchung and a.kategorie is None and b.umbuchung


def test_ausgelassene_stehen_in_der_meldung(admin_client, internet):
    s = _umsatz(1, betrag=D("20.00"), stand="spende")
    antwort = admin_client.post(SAMMELN, {"id": [s.pk], "kategorie": internet.pk})
    assert _meldung(antwort).startswith("0 Umsätze als „Telefon Muster“ eingeordnet. "
                                        "Ausgelassen: 1 mit Spende")  # fmt: skip


def test_ohne_kategorie_oder_ohne_haken(admin_client, internet):
    u = _umsatz(1)
    antwort = admin_client.post(SAMMELN, {"id": [u.pk], "kategorie": ""})
    assert _meldung(antwort) == "Bitte eine Kategorie wählen."
    antwort = admin_client.post(SAMMELN, {"kategorie": internet.pk})
    assert _meldung(antwort).endswith("Bitte zuerst die Umsätze anhaken.")
    u.refresh_from_db()
    assert u.kategorie is None


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, internet):
    u = _umsatz(1)
    anmelden(client, benutzer_mit_rolle("ohne_recht"))
    assert client.post(SAMMELN, {"id": [u.pk], "kategorie": internet.pk}).status_code == 403
    u.refresh_from_db()
    assert u.kategorie is None


def test_csv_spende_und_umbuchung_haben_kategorie(admin_client, internet):
    _umsatz(1, betrag=D("20.00"), stand="spende", name="Erika Beispiel")
    _umsatz(2, kategorie=internet, name="Netz Muster")
    _umsatz(3, name="Offen Muster", stand="offen", betrag=D("7.00"))
    _umsatz(4, umbuchung=True, name="Umbuchung Muster")
    csv = admin_client.get(LISTE, {"stand": "alle", "export": "csv"}).content.decode("utf-8-sig")
    zeilen = {z.split(";")[2]: z.split(";")[6] for z in csv.splitlines()[1:]}
    assert zeilen["Erika Beispiel"] == "Spende"
    assert zeilen["Netz Muster"] == "Telefon Muster"
    assert zeilen["Offen Muster"] == ""
    assert zeilen["Umbuchung Muster"] == "Umbuchung"


def test_filter_ohne_kategorie_ohne_spenden(admin_client):
    frei = _umsatz(1, name="Firma Ohne Muster")
    _umsatz(2, betrag=D("20.00"), stand="spende", name="Erika Beispiel")
    sammel = _umsatz(3, betrag=D("30.00"), name="Sammel Muster")
    Sammelteil.objects.create(umsatz=sammel, name="Max Probe", betrag=D("30.00"))
    _umsatz(4, umbuchung=True, name="Umbuchung Muster")
    html = admin_client.get(LISTE, {"stand": "alle", "kategorie": "ohne"}).content.decode()
    assert "Firma Ohne Muster" in html
    for name in ("Erika Beispiel", "Sammel Muster", "Umbuchung Muster"):
        assert name not in html
    assert frei.kategorie is None
