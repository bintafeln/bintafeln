"""Modul Gebäude: Batteriewarnung (ADR 0219) – Eule in der Kopfzeile, „Gelesen“ mit Ruhe,
Warnung bei verstummter Batterie, Hinweis auf der Seite „Batterien“."""

import datetime as dt
import json

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.models import BatteriePush, BatterieRuhe, GebaeudeEinstellungen, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
EULE = reverse("gebaeude:batterie_eule")
GELESEN = reverse("gebaeude:batterie_gelesen")


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def batterie(name, raum="Lager", anzeigen=True):
    return Geraet.objects.create(kennung=f"sensor.{name.lower()}_batterie", name=name, raum=raum,
                                 art=Geraet.Art.BATTERIE, anzeigen=anzeigen)  # fmt: skip


def melden(client, **zustaende):
    """Home Assistant meldet die Zustände, z. B. melden(client, Thermostat="7")."""
    schluessel = ablauf.schluessel_neu()
    zeilen = [{"id": f"sensor.{n.lower()}_batterie", "zustand": z, "klasse": "battery",
               "einheit": "%"} for n, z in zustaende.items()]  # fmt: skip
    antwort = client.post(reverse("gebaeude:melden"), json.dumps({"geraete": zeilen}),
                          content_type="application/json",
                          headers={"X-Gebaeude-Schluessel": schluessel})  # fmt: skip
    assert antwort.status_code == 200


def arten(benutzer):
    return [(w.geraet.name, w.art) for w in ablauf.batterie_warnungen(benutzer)]


def test_unter_der_grenze_kommt_die_eule(client, admin, admin_client):
    batterie("Thermostat")
    batterie("Fenster")
    melden(client, Thermostat="9.4", Fenster="20")
    assert arten(admin) == [("Thermostat", "tief")]
    seite = admin_client.get(EULE).content.decode()
    assert "Thermostat" in seite and "nur noch 9 %" in seite and "(Lager)" in seite
    assert "Fenster" not in seite
    assert 'class="eulen-zahl">1<' in seite


def test_ohne_warnung_bleibt_die_kopfzeile_leer(client, admin, admin_client):
    batterie("Thermostat")
    melden(client, Thermostat="55")
    seite = admin_client.get(EULE).content.decode()
    assert "eulen-zahl" not in seite and "hidden" in seite


def test_gelesen_gibt_ruhe_und_nach_den_tagen_kommt_sie_wieder(client, admin, admin_client):
    g = batterie("Thermostat")
    melden(client, Thermostat="5")
    antwort = admin_client.post(GELESEN, {"warnung": f"{g.pk}-tief"}, headers={"HX-Request": "1"})
    assert antwort.status_code == 200 and "eulen-zahl" not in antwort.content.decode()
    ruhe = BatterieRuhe.objects.get()
    assert ruhe.benutzer == admin and ruhe.art == "tief"
    assert ruhe.bis - timezone.now() > dt.timedelta(days=2, hours=23)
    assert arten(admin) == []
    # die Ruhe gilt nur für die Person, die gelesen hat
    andere = rollen_benutzer()
    assert arten(andere) == [("Thermostat", "tief")]
    # nach drei Tagen, immer noch zu schwach: die Eule kommt wieder
    BatterieRuhe.objects.update(bis=timezone.now() - dt.timedelta(seconds=1))
    melden(client, Thermostat="4")
    assert arten(admin) == [("Thermostat", "tief")]


def rollen_benutzer():
    from apps.konten.models import Benutzer

    return Benutzer.objects.create_user("hausmeister", password="x-erfunden-1")


def test_verstummt_nach_tief_kommt_sofort_eine_eigene_eule(client, admin, admin_client):
    g = batterie("Thermostat")
    melden(client, Thermostat="6")
    admin_client.post(GELESEN, {"warnung": f"{g.pk}-tief"})
    assert arten(admin) == []
    melden(client, Thermostat="unavailable")
    assert arten(admin) == [("Thermostat", "stumm")]
    seite = admin_client.get(EULE).content.decode()
    assert "war unter 20 % und liefert jetzt keinen Wert mehr" in seite
    admin_client.post(GELESEN, {"warnung": f"{g.pk}-stumm"})
    assert arten(admin) == []
    assert BatterieRuhe.objects.filter(art="stumm").exists()


def test_verstummt_ohne_vorher_tief_warnt_nicht(client, admin):
    batterie("Thermostat")
    melden(client, Thermostat="40")
    melden(client, Thermostat="unavailable")
    assert arten(admin) == []


def test_wieder_ueber_der_grenze_vergisst_alles(client, admin, admin_client):
    g = batterie("Thermostat")
    melden(client, Thermostat="3")
    admin_client.post(GELESEN, {"warnung": f"{g.pk}-tief"})
    melden(client, Thermostat="100")  # neue Batterie
    g.refresh_from_db()
    assert g.batterie_tief_seit is None and not BatterieRuhe.objects.exists()
    melden(client, Thermostat="8")  # Monate später wieder leer: sofort eine Eule
    assert arten(admin) == [("Thermostat", "tief")]


def test_grenze_und_tage_sind_einstellbar(client, admin, admin_client):
    batterie("Thermostat")
    seite = reverse("gebaeude:einrichten")
    antwort = admin_client.post(seite, {"batteriewarnung": "1", "warnung-warnen_unter": "25",
                                        "warnung-erinnern_nach": "7"})  # fmt: skip
    assert antwort.status_code == 302
    e = GebaeudeEinstellungen.laden()
    assert (e.warnen_unter, e.erinnern_nach) == (25, 7)
    melden(client, Thermostat="20")
    assert arten(admin) == [("Thermostat", "tief")]
    g = Geraet.objects.get()
    admin_client.post(GELESEN, {"warnung": f"{g.pk}-tief"})
    assert BatterieRuhe.objects.get().bis - timezone.now() > dt.timedelta(days=6, hours=23)
    # 0 schaltet die Warnung aus
    admin_client.post(seite, {"batteriewarnung": "1", "warnung-warnen_unter": "0",
                              "warnung-erinnern_nach": "3"})  # fmt: skip
    assert ablauf.batterie_warnungen() == []


def test_falsche_einstellung_wird_abgelehnt(admin_client):
    antwort = admin_client.post(
        reverse("gebaeude:einrichten"),
        {"batteriewarnung": "1", "warnung-warnen_unter": "120", "warnung-erinnern_nach": "0"},
    )
    assert antwort.status_code == 200
    assert GebaeudeEinstellungen.laden().warnen_unter == 20


def test_unbekannte_oder_alte_warnung_wird_nicht_bestaetigt(client, admin, admin_client):
    g = batterie("Thermostat")
    melden(client, Thermostat="50")
    antwort = admin_client.post(GELESEN, {"warnung": [f"{g.pk}-tief", "x", "999-tief"]})
    assert antwort.status_code == 302 and antwort.url == reverse("gebaeude:batterien")
    assert not BatterieRuhe.objects.exists()


def test_nur_batterien_auf_der_seite_warnen(client, admin):
    batterie("Thermostat", anzeigen=False)
    melden(client, Thermostat="2")
    assert arten(admin) == []


def test_seite_zeigt_hinweis_und_kritische_kachel(client, admin_client):
    batterie("Thermostat")
    batterie("Fenster")
    melden(client, Thermostat="7", Fenster="20")
    seite = admin_client.get(reverse("gebaeude:batterien")).content.decode()
    assert "batterie-warnung" in seite and "nur noch 7 %" in seite
    assert seite.count("batterie--kritisch") == 1 and "batterie--niedrig" in seite
    assert "Dunkelrot mit Rahmen: unter 20 %" in seite


def test_kopfzeile_nur_mit_recht(client, admin_client, benutzer_mit_rolle, anmelden):
    batterie("Thermostat")
    melden(client, Thermostat="7")
    assert 'id="batterie-eule"' in admin_client.get(reverse("core:start")).content.decode()
    hausmeister = benutzer_mit_rolle("hausmeister", "Büro")
    anmelden(client, hausmeister)
    assert 'id="batterie-eule"' not in client.get(reverse("core:start")).content.decode()
    assert client.get(EULE).status_code == 403
    assert client.post(GELESEN).status_code == 403


def test_recht_reicht_ohne_admin(client, benutzer_mit_rolle, recht_geben, anmelden):
    batterie("Thermostat")
    melden(client, Thermostat="7")
    person = benutzer_mit_rolle("hausmeister", "Büro")
    recht_geben("Büro", "gebaeude.batterie_warnung")
    anmelden(client, person)
    assert rollen.hat_recht(person, "gebaeude.batterie_warnung")
    seite = client.get(EULE).content.decode()
    assert "nur noch 7 %" in seite and "Zu den Batterien" not in seite  # Seite darf sie nicht sehen
    g = Geraet.objects.get()
    antwort = client.post(GELESEN, {"warnung": f"{g.pk}-tief"})
    assert antwort.url == reverse("core:start")


def test_fristen_raeumen_abgelaufene_ruhe_ab(client, admin, admin_client):
    g = batterie("Thermostat")
    melden(client, Thermostat="7")
    admin_client.post(GELESEN, {"warnung": f"{g.pk}-tief"})
    ablauf.fristen()
    assert BatterieRuhe.objects.count() == 1
    BatterieRuhe.objects.update(bis=timezone.now() - dt.timedelta(minutes=1))
    ablauf.fristen()
    assert not BatterieRuhe.objects.exists()


# --- Push-Nachricht aufs Handy -------------------------------------------------------------


@pytest.fixture
def handy(admin, monkeypatch):
    """Die Chefin hat Nachrichten auf dem Handy eingeschaltet; ``gesendet`` sammelt, was ankäme
    (entschlüsselt wie im Browser)."""
    from apps.core import push
    from tests.test_aufruf_handy import _browser, _entschluesseln

    privat, p256dh, auth = _browser()
    push.abonnieren(admin, "https://fcm.googleapis.com/fcm/send/chefin", p256dh, auth)
    gesendet = []

    def _senden(adresse, daten, kopf):
        if not adresse.endswith("/chefin"):  # andere Konten: nur merken, wohin es ginge
            gesendet.append({"an": adresse})
        else:
            gesendet.append(json.loads(_entschluesseln(daten, privat, p256dh, auth)))
        return 201

    monkeypatch.setattr(push, "_senden", _senden)
    monkeypatch.setattr(push, "_im_hintergrund", lambda fn: fn())
    # sonst erst nach dem Ende der Transaktion, die der Test nie beendet
    monkeypatch.setattr(push, "nach_speichern", lambda fn: fn())
    return gesendet


def test_push_einmal_je_warnung(client, admin, admin_client, handy):
    batterie("Thermostat")
    melden(client, Thermostat="7")
    assert len(handy) == 1
    assert handy[0]["titel"] == "Batterie prüfen"
    assert handy[0]["text"] == "Thermostat (Lager): nur noch 7 %"
    assert handy[0]["link"] == reverse("gebaeude:batterien")
    melden(client, Thermostat="6")  # dieselbe Warnung: keine zweite Nachricht
    assert len(handy) == 1


def test_push_bei_kein_wert_mehr_und_nach_der_ruhe(client, admin, admin_client, handy):
    g = batterie("Thermostat")
    melden(client, Thermostat="7")
    admin_client.post(GELESEN, {"warnung": f"{g.pk}-tief"})
    melden(client, Thermostat="5")  # Ruhe: nichts
    assert len(handy) == 1
    melden(client, Thermostat="unavailable")  # verstummt: sofort
    assert len(handy) == 2 and "liefert jetzt keinen Wert mehr" in handy[1]["text"]
    admin_client.post(GELESEN, {"warnung": f"{g.pk}-stumm"})
    melden(client, Thermostat="4")
    assert len(handy) == 2
    BatterieRuhe.objects.update(bis=timezone.now() - dt.timedelta(seconds=1))
    melden(client, Thermostat="4")  # nach der Ruhe wieder
    assert len(handy) == 3 and handy[2]["text"] == "Thermostat (Lager): nur noch 4 %"


def test_push_nach_wechsel_von_vorn(client, admin, handy):
    batterie("Thermostat")
    batterie("Fenster")
    melden(client, Thermostat="7", Fenster="8")
    assert handy[0]["titel"] == "2 Batterien prüfen"
    melden(client, Thermostat="100", Fenster="8")
    melden(client, Thermostat="9", Fenster="8")
    assert len(handy) == 2 and handy[1]["text"] == "Thermostat (Lager): nur noch 9 %"


def test_kein_push_ohne_recht(client, admin, handy, benutzer_mit_rolle):
    from apps.core import push
    from tests.test_aufruf_handy import _browser

    person = benutzer_mit_rolle("hausmeister", "Büro")
    _, p256dh, auth = _browser()
    push.abonnieren(person, "https://fcm.googleapis.com/fcm/send/haus", p256dh, auth)
    batterie("Thermostat")
    melden(client, Thermostat="7")
    assert len(handy) == 1 and "an" not in handy[0]  # nur die Chefin
    assert not BatteriePush.objects.filter(benutzer=person).exists()
