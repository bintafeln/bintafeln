"""Farben im Kalender selbst wählen (ADR 0256). Alle Namen sind erfunden."""

import datetime as dt

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe.models import Schliesszeit
from apps.kalender import termine
from apps.kalender.models import Kalender, Termin
from apps.kunden.models import Ausgabestelle
from tests import test_kalender as tk

pytestmark = pytest.mark.django_db
modul_an = tk.modul_an


def _quellen(benutzer):
    return {k: farbe for k, _, farbe in termine.quellen(benutzer)}


def test_farbe_je_quelle_und_person(admin, benutzer_mit_rolle, modul_an):
    k = Kalender.objects.create(name="Allgemein", farbe="2")
    beginn = timezone.make_aware(dt.datetime(2026, 12, 10, 9))
    Termin.objects.create(kalender=k, uid="a@test", titel="Sitzung", beginn=beginn,
                          ende=beginn + dt.timedelta(hours=1))  # fmt: skip
    stelle = Ausgabestelle.objects.create(name="Nord")
    Schliesszeit.objects.create(ausgabestelle=stelle, von=dt.date(2026, 12, 23),
                                bis=dt.date(2026, 12, 31))  # fmt: skip
    assert _quellen(admin)[f"k{k.pk}"] == "2"
    assert _quellen(admin)["schliesszeiten"] == "grau"

    assert termine.farbe_setzen(admin, "schliesszeiten", "#A1B2C3")
    assert termine.farbe_setzen(admin, f"k{k.pk}", "#112233")
    assert _quellen(admin)["schliesszeiten"] == "#a1b2c3"
    farben = {e.titel: e.farbe for e in termine.eintraege(admin, dt.date(2026, 12, 1),
                                                          dt.date(2027, 1, 1))}  # fmt: skip
    assert farben["Sitzung"] == "#112233"
    assert farben["Nord geschlossen"] == "#a1b2c3"

    # Unbekannte Quellen und ungültige Werte werden nicht gemerkt
    assert not termine.farbe_setzen(admin, "k999999", "#112233")
    assert not termine.farbe_setzen(admin, "schliesszeiten", "rot; background: url(x)")
    assert _quellen(admin)["schliesszeiten"] == "#a1b2c3"

    # Jede Person wählt für sich
    anna = benutzer_mit_rolle("anna", "Büro")
    assert termine.eigene_farben(anna) == {}

    # Leer nimmt die Wahl zurück
    assert termine.farbe_setzen(admin, "schliesszeiten", "")
    assert _quellen(admin)["schliesszeiten"] == "grau"
    assert termine.eigene_farben(admin) == {f"k{k.pk}": "#112233"}


def test_farbfeld_auf_der_seite(admin_client, admin, modul_an):
    k = Kalender.objects.create(name="Allgemein", farbe="2")
    seite = admin_client.get(reverse("kalender:start")).content.decode()
    assert 'type="color"' in seite and 'data-quelle="m:warteliste"' in seite
    assert 'value="#1baf7a"' in seite and 'value="#8a918c"' in seite
    konto = reverse("konten:mein_konto")
    assert "Eigene Farben zurücksetzen" not in admin_client.get(konto).content.decode()

    antwort = admin_client.post(reverse("kalender:farbe"),
                                {"quelle": f"k{k.pk}", "farbe": "#ff00aa"})  # fmt: skip
    assert antwort.status_code == 302
    admin.refresh_from_db()
    assert termine.eigene_farben(admin) == {f"k{k.pk}": "#ff00aa"}
    seite = admin_client.get(reverse("kalender:start")).content.decode()
    # zurücksetzen steht nicht mehr im Kalender, sondern auf „Mein Konto“ – nur mit eigener Farbe
    assert 'value="#ff00aa"' in seite and "Eigene Farben zurücksetzen" not in seite
    assert "Einsätze in einen Kalender legen" not in seite
    assert "Eigene Farben zurücksetzen" in admin_client.get(konto).content.decode()

    admin_client.post(reverse("kalender:farbe"), {"quelle": "k0", "farbe": "#000000"})
    admin.refresh_from_db()
    assert termine.eigene_farben(admin) == {f"k{k.pk}": "#ff00aa"}

    antwort = admin_client.post(reverse("kalender:farbe"), {"alle": "1"})
    assert antwort.url == konto + "#kalender-abo"
    admin.refresh_from_db()
    assert termine.eigene_farben(admin) == {}


def test_farbe_nur_mit_recht(benutzer_mit_rolle, anmelden, modul_an):
    ohne = benutzer_mit_rolle("kiosk1", "Kiosk")
    c = Client()
    anmelden(c, ohne)
    assert c.post(reverse("kalender:farbe"), {"quelle": "schliesszeiten",
                                              "farbe": "#000000"}).status_code == 403  # fmt: skip


def test_filter_im_template():
    from apps.kalender.templatetags.kalender_farbe import kal_klasse, kal_stil, kal_wert

    assert kal_klasse("3") == "kal-farbe-3" and kal_stil("3") == ""
    assert kal_klasse("#aabbcc") == "kal-farbe-eigen"
    assert kal_stil("#aabbcc") == ' style="--kal: #aabbcc"'
    assert kal_wert("grau") == "#8a918c" and kal_wert("#aabbcc") == "#aabbcc"
