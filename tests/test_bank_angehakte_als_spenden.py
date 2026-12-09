"""Kontoumsätze: angehakte Eingänge auf der Seite „Spenden auswählen“ übernehmen – auch
ohne „Spende“ im Zweck. Ausgaben, Umbuchungen und Erledigtes bleiben draußen.
Alle Daten sind erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import auswahl
from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
LISTE = reverse("bank:umsaetze")
ANGEHAKTE = reverse("bank:angehakte_als_spenden")
AUSWAHL = reverse("bank:spenden_auswaehlen")
TAG = dt.date(2026, 11, 20)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def _umsatz(nr, **mehr):
    werte = dict(schluessel=f"a{nr}", datum=TAG, betrag=D("25.00"), name="Beispiel, Erika",
                 zweck=f"Danke {nr}", konto_name="Girokonto", stand="offen")  # fmt: skip
    werte.update(mehr)
    return Umsatz.objects.create(**werte)


def _meldung(antwort):
    return " ".join(str(m) for m in get_messages(antwort.wsgi_request))


def test_liste_hat_knopf(admin_client):
    _umsatz(1)
    html = admin_client.get(LISTE, {"stand": "alle"}).content.decode()
    assert f'action="{ANGEHAKTE}"' in html and "Angehakte als Spenden übernehmen …" in html


def test_ohne_recht_kein_knopf(client, anmelden, recht_geben, benutzer_mit_rolle):
    _umsatz(1)
    recht_geben(rollen.AUSGABESTELLE, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("as", rollen.AUSGABESTELLE))
    assert client.post(ANGEHAKTE, {"id": ["1"]}).status_code == 403
    html = client.get(LISTE, {"stand": "alle"}).content.decode()
    assert 'id="als-spenden"' not in html


def test_angehakte_laesst_ausgaben_umbuchungen_und_erledigte_weg():
    ein = _umsatz(1)
    aus = _umsatz(2, betrag=D("-9.00"))
    um = _umsatz(3, umbuchung=True)
    fertig = _umsatz(4, stand="uebergangen")
    pks = [ein.pk, aus.pk, um.pk, fertig.pk]
    assert list(auswahl.angehakte(pks)) == [ein]


def test_nur_die_angehakten_auf_der_auswahlseite(admin_client):
    a, b = _umsatz(1), _umsatz(2, name="Probe, Max")
    _umsatz(3, zweck="Spende fuer Kinder")  # erscheint sonst auf der Seite, hier nicht
    antwort = admin_client.post(ANGEHAKTE, {"id": [a.pk, b.pk, "x"]})
    assert antwort.url == AUSWAHL + "?angehakt=1"
    seite = admin_client.get(antwort.url)
    zeilen = [z.umsatz for z in seite.context["zeilen"]]
    assert sorted(u.pk for u in zeilen) == [a.pk, b.pk]
    html = seite.content.decode()
    assert "Die in den Kontoumsätzen angehakten offenen Eingänge" in html
    assert "&amp;angehakt=1" in html or "angehakt=1" in html


def test_ohne_gueltige_meldung_und_zurueck(admin_client):
    aus = _umsatz(1, betrag=D("-9.00"))
    zurueck = LISTE + "?stand=alle"
    antwort = admin_client.post(ANGEHAKTE, {"id": [aus.pk], "zurueck": zurueck})
    assert antwort.url == zurueck
    assert "kein offener Eingang" in _meldung(antwort)


def test_ausgelassene_werden_genannt(admin_client):
    a, aus = _umsatz(1), _umsatz(2, betrag=D("-9.00"))
    antwort = admin_client.post(ANGEHAKTE, {"id": [a.pk, aus.pk]})
    assert "1 angehakter Umsatz ausgelassen" in _meldung(antwort)


def test_uebernehmen_bleibt_bei_den_angehakten(admin_client):
    a = _umsatz(1)
    admin_client.post(ANGEHAKTE, {"id": [a.pk]})
    antwort = admin_client.post(AUSWAHL + "?angehakt=1",
                                {"umsatz": [a.pk], f"spender_{a.pk}": auswahl.NEU})  # fmt: skip
    assert antwort.url == AUSWAHL + "?angehakt=1"
    a.refresh_from_db()
    assert a.spende is not None
    assert Adresse.objects.filter(nachname="Beispiel", vorname="Erika").exists()
    assert Spende.objects.get().betrag == D("25.00")
    leer = admin_client.get(antwort.url).content.decode()
    assert "Von den angehakten Umsätzen ist keiner mehr offen" in leer


def test_ohne_merker_die_gewohnte_seite(admin_client):
    a = _umsatz(1)
    admin_client.post(ANGEHAKTE, {"id": [a.pk]})
    seite = admin_client.get(AUSWAHL)
    assert seite.context["zeilen"] == []
    assert "Alle offenen Eingänge mit „Spende“" in seite.content.decode()
