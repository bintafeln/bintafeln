"""Kundenmonitor vorübergehend für eine andere Seite, hier den Finanzbericht (ADR 0269).
Alle Daten erfunden."""

import datetime as dt
import json
from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.aufruf import ablauf, uebernahme
from apps.aufruf.models import AufrufEinstellungen, MonitorUebernahme
from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core import datensicherung, module
from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle

pytestmark = pytest.mark.django_db
INHALT = "bank.finanzbericht"


@pytest.fixture(autouse=True)
def module_an():
    t = TafelEinstellungen.laden()
    t.module = ["aufruf", "bank"]
    t.save()


@pytest.fixture
def mitte():
    return Ausgabestelle.objects.create(name="Mitte")


@pytest.fixture
def umsaetze():
    konto = Bankkonto.objects.create(bezeichnung="Girokonto (Test)")
    strom = Kategorie.objects.create(name="Strom (Test)")
    for nr, betrag in enumerate(["-300.00", "1200.00"]):
        Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"m{nr}",
                              datum=dt.date(2026, 4, 1), betrag=Decimal(betrag),
                              name="Max Probe", zweck="Test", kategorie=strom if nr == 0 else None,
                              stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip


def _monitor(stelle) -> str:
    return reverse("aufruf:monitor", args=[AufrufEinstellungen.laden(stelle).schluessel])


def _schluessel(stelle) -> str:
    return AufrufEinstellungen.laden(stelle).schluessel


def _starten(client, stelle, dauer=120, **mehr):
    return client.post(reverse("aufruf:uebernahme_neu"), {
        "inhalt": INHALT, "jahr": "2026", "stelle": stelle.pk, "dauer": dauer,
        "geprueft": "ja", "sicher": "ja", **mehr,
    })  # fmt: skip


def test_knopf_nur_mit_recht_und_modul(admin_client, client, anmelden, benutzer_mit_rolle,
                                        recht_geben, mitte):  # fmt: skip
    assert INHALT in module.monitorinhalte()
    seite = admin_client.get(reverse("bank:finanzbericht_zeigen") + "?jahr=2026").content.decode()
    assert "Auf Monitor zeigen" in seite
    assert reverse("aufruf:uebernahme_neu") + "?inhalt=bank.finanzbericht&amp;jahr=2026" in seite
    # Ohne das Recht des Finanzberichts: kein Knopf, keine Seite
    recht_geben(rollen.BUERO, "aufruf.steuern")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    assert client.get(reverse("aufruf:uebernahme_neu") + f"?inhalt={INHALT}").status_code == 403
    assert client.post(reverse("aufruf:uebernahme_folgen"), json.dumps({"inhalt": INHALT}),
                       content_type="application/json").status_code == 403  # fmt: skip
    # Mit dem Recht des Finanzberichts, aber ohne das Recht zum Umschalten: ebenso nichts
    recht_geben(rollen.BUERO, "bank.finanzbericht")
    assert "Auf Monitor zeigen" not in client.get(
        reverse("bank:finanzbericht_zeigen") + "?jahr=2026").content.decode()  # fmt: skip
    assert client.get(reverse("aufruf:uebernahme_neu") + f"?inhalt={INHALT}").status_code == 403
    assert _starten(client, mitte).status_code == 403
    assert not MonitorUebernahme.objects.exists()
    # Erst mit dem eigenen Recht (zunächst hat es nur der Admin)
    recht_geben(rollen.BUERO, "aufruf.monitor_uebernehmen")
    assert "Auf Monitor zeigen" in client.get(
        reverse("bank:finanzbericht_zeigen") + "?jahr=2026").content.decode()  # fmt: skip
    # Ohne Modul Aufruf: kein Knopf
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    seite = admin_client.get(reverse("bank:finanzbericht_zeigen") + "?jahr=2026").content.decode()
    assert "Auf Monitor zeigen" not in seite


def test_starten_monitor_folgt_und_zurueckgeben(admin_client, mitte, umsaetze):
    seite = admin_client.get(reverse("aufruf:uebernahme_neu") + f"?inhalt={INHALT}&jahr=2026")
    assert seite.status_code == 200 and "Kundenmonitor Mitte" in seite.content.decode()
    antwort = _starten(admin_client, mitte)
    assert antwort.status_code == 302
    assert antwort["Location"] == reverse("bank:finanzbericht_zeigen") + "?jahr=2026"
    u = MonitorUebernahme.objects.get(ausgabestelle=mitte)
    assert u.daten == {"jahr": "2026"} and u.aktiv
    assert dt.timedelta(minutes=119) < u.bis - timezone.now() <= dt.timedelta(minutes=120)

    # Die steuernde Seite zeigt den Stand und meldet ihre Schritte
    html = admin_client.get(reverse("bank:finanzbericht_zeigen") + "?jahr=2026").content.decode()
    assert "Wird auf Monitor „Mitte“ gezeigt" in html and "data-monitor-folgen" in html
    assert "Monitor zurückgeben" in html

    # Der Monitor (ohne Anmeldung) wechselt unter seiner Adresse zum Finanzbericht
    monitor = Client()
    k = _schluessel(mitte)
    stand = monitor.get(reverse("aufruf:anzeige_stand", args=[k]) + "?monitor=1").json()
    assert stand == {"uebernahme": True}
    assert "uebernahme" not in monitor.get(reverse("aufruf:anzeige_stand", args=[k])).json()
    weiter = monitor.get(_monitor(mitte))
    assert weiter.status_code == 302
    assert weiter["Location"] == reverse("aufruf:uebernahme_anzeige", args=[k])
    html = monitor.get(weiter["Location"]).content.decode()
    assert "Finanzbericht 2026" in html and "Strom (Test)" in html
    assert 'data-folgen="' + reverse("aufruf:uebernahme_stand", args=[k]) in html
    assert "fb-leiste" not in html and "Max Probe" not in html

    antwort = admin_client.post(reverse("aufruf:uebernahme_folgen"), json.dumps({
        "inhalt": INHALT, "daten": {"jahr": "2026"}, "folie": 3, "schritt": 2,
    }), content_type="application/json")  # fmt: skip
    assert antwort.json() == {"monitore": 1}
    stand = monitor.get(reverse("aufruf:uebernahme_stand", args=[k])).json()
    assert stand == {"aktiv": True, "folie": 3, "schritt": 2}
    # Ein anderes Jahr steuert diesen Monitor nicht
    admin_client.post(reverse("aufruf:uebernahme_folgen"), json.dumps({
        "inhalt": INHALT, "daten": {"jahr": "2025"}, "folie": 5, "schritt": 0,
    }), content_type="application/json")  # fmt: skip
    assert monitor.get(reverse("aufruf:uebernahme_stand", args=[k])).json()["folie"] == 3

    # Zurückgeben: der Monitor zeigt wieder den Aufruf
    zurueck = reverse("bank:finanzbericht_zeigen") + "?jahr=2026"
    antwort = admin_client.post(
        reverse("aufruf:uebernahme_ende", args=[u.pk]), {"zurueck": zurueck}
    )
    assert antwort.status_code == 302 and antwort["Location"] == zurueck
    stand = monitor.get(reverse("aufruf:uebernahme_stand", args=[k])).json()
    assert stand == {"aktiv": False, "zurueck": _monitor(mitte)}
    assert monitor.get(_monitor(mitte)).status_code == 200
    assert monitor.get(reverse("aufruf:uebernahme_anzeige", args=[k]))["Location"] == _monitor(
        mitte
    )


def test_fremde_ruecksprungadresse_wird_nicht_benutzt(admin_client, mitte):
    _starten(admin_client, mitte)
    u = MonitorUebernahme.objects.get()
    antwort = admin_client.post(reverse("aufruf:uebernahme_ende", args=[u.pk]),
                                {"zurueck": "https://example.invalid/"})  # fmt: skip
    assert antwort["Location"] == reverse("bank:finanzbericht_zeigen") + "?jahr=2026"


def test_ohne_auswahl_kein_start(admin_client, mitte):
    antwort = admin_client.post(reverse("aufruf:uebernahme_neu"),
                                {"inhalt": INHALT, "stelle": "", "dauer": "120"})  # fmt: skip
    assert antwort.status_code == 200 and "Bitte einen Monitor wählen" in antwort.content.decode()
    antwort = _starten(admin_client, mitte, dauer=7)
    assert "Bitte eine Dauer wählen" in antwort.content.decode()
    assert not MonitorUebernahme.objects.exists()


def test_aufruf_laesst_sich_nicht_starten_und_zeit_laeuft_ab(admin_client, mitte):
    inhalt = module.monitorinhalte()[INHALT]
    u = uebernahme.starten(mitte, inhalt, {"jahr": "2026"}, 60, None)
    with pytest.raises(ablauf.AufrufFehler, match="Kundenmonitor zeigt gerade „Finanzbericht“"):
        ablauf.starten(mitte, timezone.localdate())
    k = AufrufEinstellungen.laden(mitte).steuer_schluessel
    seite = admin_client.get(reverse("aufruf:mobil", args=[k])).content.decode()
    assert "Der Kundenmonitor zeigt gerade „Finanzbericht“" in seite
    # Ist die Zeit um, gilt die Übernahme nicht mehr
    MonitorUebernahme.objects.filter(pk=u.pk).update(bis=timezone.now() - dt.timedelta(seconds=1))
    assert uebernahme.von_stelle(mitte) is None
    assert Client().get(_monitor(mitte)).status_code == 200
    assert "Der Kundenmonitor zeigt gerade" not in admin_client.get(
        reverse("aufruf:mobil", args=[k])).content.decode()  # fmt: skip


def test_vorschau_im_programm_bleibt_beim_aufruf(admin_client, mitte):
    uebernahme.starten(mitte, module.monitorinhalte()[INHALT], {"jahr": "2026"}, 60, None)
    pk = AufrufEinstellungen.laden(mitte).pk
    assert admin_client.get(reverse("aufruf:vorschau", args=[pk])).status_code == 200


def test_restzeit_und_datensicherung(mitte):
    u = MonitorUebernahme(
        ausgabestelle=mitte, bis=timezone.now() + dt.timedelta(minutes=107, seconds=30)
    )
    assert uebernahme.rest(u) == "1:47 h"
    u.bis = timezone.now() + dt.timedelta(minutes=12, seconds=30)
    assert uebernahme.rest(u) == "12 min"
    assert "aufruf.monitoruebernahme" in datensicherung.AUSGENOMMEN


def test_zweimal_ausdruecklich_bestaetigen(admin_client, mitte):
    adresse = reverse("aufruf:uebernahme_neu")
    angaben = {"inhalt": INHALT, "jahr": "2026", "stelle": mitte.pk, "dauer": 120}
    seite = admin_client.get(adresse + f"?inhalt={INHALT}&jahr=2026").content.decode()
    assert "keine Ausgabe läuft" in seite and 'name="geprueft"' in seite
    # Ohne das Häkchen geht es nicht weiter
    antwort = admin_client.post(adresse, angaben)
    assert "Bitte bestätigen Sie, dass an dieser Ausgabestelle" in antwort.content.decode()
    # Mit Häkchen kommt erst die zweite Rückfrage – umgeschaltet ist noch nichts
    antwort = admin_client.post(adresse, {**angaben, "geprueft": "ja"})
    html = antwort.content.decode()
    assert antwort.status_code == 200 and "wirklich umschalten?" in html
    assert "Ja, es läuft keine Ausgabe – jetzt umschalten" in html and 'name="sicher"' in html
    assert not MonitorUebernahme.objects.exists()
    # Erst die zweite Bestätigung schaltet um
    assert (
        admin_client.post(adresse, {**angaben, "geprueft": "ja", "sicher": "ja"}).status_code == 302
    )
    assert MonitorUebernahme.objects.get().aktiv


def test_laufender_aufruf_braucht_eigene_bestaetigung(admin_client, mitte, monkeypatch):
    assert uebernahme.ausgabe_laeuft(mitte) is False
    monkeypatch.setattr(uebernahme, "ausgabe_laeuft", lambda stelle: True)
    adresse = reverse("aufruf:uebernahme_neu")
    seite = admin_client.get(adresse + f"?inhalt={INHALT}&jahr=2026").content.decode()
    assert "Aufruf läuft gerade" in seite and 'name="trotzdem"' in seite
    antwort = _starten(admin_client, mitte)
    assert "läuft gerade der Aufruf" in antwort.content.decode()
    assert not MonitorUebernahme.objects.exists()
    html = _starten(admin_client, mitte, sicher="", trotzdem="ja").content.decode()
    assert "heute gestartet und noch nicht zu Ende" in html
    assert _starten(admin_client, mitte, trotzdem="ja").status_code == 302
    assert MonitorUebernahme.objects.get().aktiv
