"""Eine Seite auf einem anderen Bildschirm zeigen, hier den Finanzbericht (ADR 0271).
Alle Daten erfunden."""

import datetime as dt
import json
from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core import bildschirmlink, datensicherung
from apps.core.models import BildschirmLink, TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
INHALT = "bank.finanzbericht"


@pytest.fixture(autouse=True)
def module_an():
    """Ohne das Modul „Aufruf“: der Link braucht keinen Kundenmonitor."""
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def umsaetze():
    konto = Bankkonto.objects.create(bezeichnung="Girokonto (Test)")
    strom = Kategorie.objects.create(name="Strom (Test)")
    for nr, betrag in enumerate(["-300.00", "1200.00"]):
        Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"b{nr}",
                              datum=dt.date(2026, 4, 1), betrag=Decimal(betrag),
                              name="Max Probe", zweck="Test", kategorie=strom if nr == 0 else None,
                              stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip


def _zeigen() -> str:
    return reverse("bank:finanzbericht_zeigen") + "?jahr=2026"


def _starten(client, dauer=120):
    return client.post(reverse("core:bildschirm_neu"),
                       {"inhalt": INHALT, "jahr": "2026", "dauer": dauer})  # fmt: skip


def _folgen(client, folie, schritt, jahr="2026"):
    return client.post(reverse("core:bildschirm_folgen"), json.dumps({
        "inhalt": INHALT, "daten": {"jahr": jahr}, "folie": folie, "schritt": schritt,
    }), content_type="application/json")  # fmt: skip


def test_knopf_und_seiten_nur_mit_dem_recht_des_inhalts(
    admin_client, anmelden, benutzer_mit_rolle, recht_geben
):
    seite = admin_client.get(_zeigen()).content.decode()
    assert "Auf anderem Bildschirm zeigen" in seite and "Auf Monitor zeigen" not in seite
    assert reverse("core:bildschirm_neu") + "?inhalt=bank.finanzbericht&amp;jahr=2026" in seite
    b = bildschirmlink.starten(_inhalt(), {"jahr": "2026"}, 60, None)

    buero = anmelden(Client(), benutzer_mit_rolle("karla", rollen.BUERO))
    assert buero.get(reverse("core:bildschirm_neu") + f"?inhalt={INHALT}").status_code == 403
    assert _starten(buero).status_code == 403
    assert _folgen(buero, 2, 1).status_code == 403
    assert buero.get(reverse("core:bildschirm_link", args=[b.pk])).status_code == 403
    assert buero.post(reverse("core:bildschirm_ende", args=[b.pk])).status_code == 403
    b.refresh_from_db()
    assert b.aktiv and b.folie == 0
    # Das Recht des Finanzberichts genügt – kein eigenes Recht, anders als beim Kundenmonitor
    recht_geben(rollen.BUERO, "bank.finanzbericht")
    assert "Auf anderem Bildschirm zeigen" not in buero.get(_zeigen()).content.decode()  # läuft
    assert "Läuft auf anderem Bildschirm" in buero.get(_zeigen()).content.decode()
    assert buero.get(reverse("core:bildschirm_link", args=[b.pk])).status_code == 200
    # Unbekannter Inhalt
    assert (
        admin_client.get(reverse("core:bildschirm_neu") + "?inhalt=gibt.es.nicht").status_code
        == 404
    )


def _inhalt():
    from apps.core import module

    return module.monitorinhalte()[INHALT]


def test_link_erzeugen_bildschirm_folgt_und_beenden(admin_client, umsaetze):
    seite = admin_client.get(reverse("core:bildschirm_neu") + f"?inhalt={INHALT}&jahr=2026")
    assert seite.status_code == 200 and "2 Stunden" in seite.content.decode()
    assert _starten(admin_client, dauer=7).status_code == 200  # keine angebotene Dauer
    assert not BildschirmLink.objects.exists()
    antwort = _starten(admin_client)
    b = BildschirmLink.objects.get()
    assert antwort.status_code == 302
    assert antwort["Location"] == reverse("core:bildschirm_link", args=[b.pk])
    assert b.daten == {"jahr": "2026"} and b.aktiv and len(b.code) == bildschirmlink.LAENGE
    assert set(b.code) <= set(bildschirmlink.ZEICHEN)
    assert dt.timedelta(minutes=119) < b.bis - timezone.now() <= dt.timedelta(minutes=120)

    # Die Seite mit Link und QR-Code
    adresse = reverse("core:bildschirm", args=[b.code])
    html = admin_client.get(antwort["Location"]).content.decode()
    assert f"http://testserver{adresse}" in html and "<svg" in html
    # Die steuernde Seite zeigt den Stand und meldet ihre Schritte
    html = admin_client.get(_zeigen()).content.decode()
    assert "Läuft auf anderem Bildschirm" in html and "Link beenden" in html
    assert 'data-monitor-folgen="' + reverse("core:bildschirm_folgen") in html

    # Der andere Bildschirm: ohne Anmeldung, ohne Leiste, nur Summen
    schirm = Client()
    html = schirm.get(adresse).content.decode()
    assert "Finanzbericht 2026" in html and "Strom (Test)" in html
    assert 'data-folgen="' + reverse("core:bildschirm_stand", args=[b.code]) in html
    assert "fb-leiste" not in html and "Max Probe" not in html
    stand = reverse("core:bildschirm_stand", args=[b.code])
    assert schirm.get(stand).json() == {"aktiv": True, "folie": 0, "schritt": 0}

    assert _folgen(admin_client, 3, 2).json() == {"bildschirme": 1}
    assert schirm.get(stand).json() == {"aktiv": True, "folie": 3, "schritt": 2}
    # Ein anderes Jahr steuert diesen Bildschirm nicht; Unsinn wird abgewiesen
    assert _folgen(admin_client, 5, 0, jahr="2025").json() == {"bildschirme": 0}
    assert _folgen(admin_client, "x", 0).status_code == 400
    assert admin_client.post(reverse("core:bildschirm_folgen"), "[1]",
                             content_type="application/json").status_code == 400  # fmt: skip
    assert admin_client.post(reverse("core:bildschirm_folgen"), "{",
                             content_type="application/json").status_code == 400  # fmt: skip
    assert schirm.get(stand).json()["folie"] == 3

    # Beenden: der Bildschirm zeigt nur noch den Hinweis, der Link ist wertlos
    antwort = admin_client.post(
        reverse("core:bildschirm_ende", args=[b.pk]), {"zurueck": _zeigen()}
    )
    assert antwort.status_code == 302 and antwort["Location"] == _zeigen()
    assert schirm.get(stand).json() == {"aktiv": False, "zurueck": adresse}
    ende = schirm.get(adresse)
    assert ende.status_code == 410 and "Die Präsentation ist beendet." in ende.content.decode()
    assert "Finanzbericht 2026" not in ende.content.decode()
    assert "Auf anderem Bildschirm zeigen" in admin_client.get(_zeigen()).content.decode()
    # Die Seite mit dem Link führt dann zurück zur Präsentation
    weg = admin_client.get(reverse("core:bildschirm_link", args=[b.pk]))
    assert weg.status_code == 302 and weg["Location"] == _zeigen()


def test_neuer_link_ersetzt_den_alten_und_zeit_laeuft_ab(admin_client):
    _starten(admin_client, dauer=30)
    alt = BildschirmLink.objects.get()
    seite = admin_client.get(reverse("core:bildschirm_neu") + f"?inhalt={INHALT}&jahr=2026")
    assert "Es läuft schon ein Link" in seite.content.decode()
    _starten(admin_client, dauer=60)
    neu = BildschirmLink.objects.exclude(pk=alt.pk).get()
    alt.refresh_from_db()
    assert not alt.aktiv and neu.aktiv and neu.code != alt.code
    schirm = Client()
    assert schirm.get(reverse("core:bildschirm", args=[alt.code])).status_code == 410
    assert schirm.get(reverse("core:bildschirm", args=[neu.code])).status_code == 200
    assert schirm.get(reverse("core:bildschirm", args=["gibtsnicht"])).status_code == 410
    # Zeit um: nichts mehr zu sehen
    BildschirmLink.objects.filter(pk=neu.pk).update(bis=timezone.now() - dt.timedelta(seconds=1))
    assert schirm.get(reverse("core:bildschirm", args=[neu.code])).status_code == 410
    assert schirm.get(reverse("core:bildschirm_stand", args=[neu.code])).json()["aktiv"] is False
    # Alte Links werden beim nächsten Start aufgeräumt
    BildschirmLink.objects.filter(pk=alt.pk).update(bis=timezone.now() - dt.timedelta(days=2))
    _starten(admin_client)
    assert not BildschirmLink.objects.filter(pk=alt.pk).exists()
    assert BildschirmLink.objects.filter(pk=neu.pk).exists()


def test_fremde_ruecksprungadresse_wird_nicht_benutzt(admin_client):
    _starten(admin_client)
    b = BildschirmLink.objects.get()
    antwort = admin_client.post(reverse("core:bildschirm_ende", args=[b.pk]),
                                {"zurueck": "https://boese.example/"})  # fmt: skip
    assert antwort["Location"] == _zeigen()


def test_ausgeschaltetes_modul_zeigt_nichts(admin_client):
    _starten(admin_client)
    b = BildschirmLink.objects.get()
    t = TafelEinstellungen.laden()
    t.module = []
    t.save()
    assert Client().get(reverse("core:bildschirm", args=[b.code])).status_code == 410


def test_restzeit_und_datensicherung():
    b = BildschirmLink(bis=timezone.now() + dt.timedelta(minutes=107, seconds=30))
    assert bildschirmlink.rest(b) == "1:47 h"
    b.bis = timezone.now() + dt.timedelta(minutes=12, seconds=30)
    assert bildschirmlink.rest(b) == "12 min"
    assert "core.bildschirmlink" in datensicherung.AUSGENOMMEN
    assert (
        str(BildschirmLink(titel="Finanzbericht")) == "Finanzbericht auf einem anderen Bildschirm"
    )
