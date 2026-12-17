"""Aufrufe des Antragsformulars aus dem Ausland (ADR 0281): Länderliste, Sperre, Markierung.
Die Zuordnung Adresse → Land in diesen Tests ist erfunden."""

import datetime as dt
import io

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.antraege import herkunftsland
from apps.antraege.models import Antrag, AntragEinstellungen, AuslandAbweisung
from tests.test_antraege import daten

pytestmark = pytest.mark.django_db

V4 = """11.0.0.0,11.0.0.255,DE
11.0.1.0,11.0.1.127,UA
11.0.1.128,11.0.1.255,UA
11.0.3.0,11.0.3.255,JP
kaputt,zeile,XX
11.0.2.0,11.0.2.255,BR
"""
V6 = """2a00:1::,2a00:1:ffff:ffff:ffff:ffff:ffff:ffff,UA
2a00:2::,2a00:2:ffff:ffff:ffff:ffff:ffff:ffff,DE
"""
INLAND, UKRAINE, BRASILIEN, JAPAN, UNBEKANNT = (
    "11.0.0.7", "11.0.1.200", "11.0.2.9", "11.0.3.1", "11.9.9.9"
)  # fmt: skip


@pytest.fixture
def liste():
    herkunftsland.bauen(io.StringIO(V4), io.StringIO(V6))
    cache.delete(herkunftsland.FEHLER_SCHLUESSEL)


@pytest.fixture
def e(admin):
    e = AntragEinstellungen.laden()
    e.aktiv = True
    e.save()
    return e


def _stufe(e, stufe):
    e.ausland = stufe
    e.save()


def _auf(client, ip, sprache="de", **post):
    adresse = reverse("antrag:formular", args=[sprache])
    kopf = {"HTTP_X_REAL_IP": ip}
    return client.post(adresse, post, **kopf) if post else client.get(adresse, **kopf)


def test_land_aus_der_liste(liste):
    assert herkunftsland.land(INLAND) == "DE"
    assert herkunftsland.land("11.0.1.5") == "UA" and herkunftsland.land(UKRAINE) == "UA"
    assert herkunftsland.land(BRASILIEN) == "BR"
    assert herkunftsland.land("2a00:1:5::1") == "UA" and herkunftsland.land("2a00:2::9") == "DE"
    assert herkunftsland.land("::ffff:11.0.1.5") == "UA"  # IPv4 in IPv6 verpackt
    # im Zweifel kein Land: Lücke in der Liste, eigenes Netz, Unsinn
    for ip in (UNBEKANNT, "10.0.0.0", "192.168.1.5", "127.0.0.1", "2a00:3::1", "", "quatsch"):
        assert herkunftsland.land(ip) == ""
    assert herkunftsland.ausland(UKRAINE) == "UA"
    assert herkunftsland.ausland(INLAND) == "" and herkunftsland.ausland(UNBEKANNT) == ""


def test_ohne_liste_kein_land():
    assert herkunftsland.stand() is None
    assert herkunftsland.land(UKRAINE) == ""


def test_leere_liste_ersetzt_die_alte_nicht(liste):
    with pytest.raises(ValueError):
        herkunftsland.bauen(io.StringIO("<html>Fehler</html>"), io.StringIO(""))
    assert herkunftsland.land(UKRAINE) == "UA"


def test_aus_prueft_nichts(client, e, liste):
    assert "<form" in _auf(client, UKRAINE).content.decode()
    _auf(client, UKRAINE, **daten())
    assert Antrag.objects.get().gesendet_aus == ""
    assert not AuslandAbweisung.objects.exists()


def test_sperren_zeigt_hinweis_deutsch_und_in_der_sprache_des_landes(client, e, liste):
    _stufe(e, e.Gebiet.SPERREN)
    antwort = _auf(client, UKRAINE)
    seite = antwort.content.decode()
    assert antwort.status_code == 403
    assert "Wir nehmen nur Anmeldungen aus Deutschland an" in seite and "(Ukraine)" in seite
    assert "Ми приймаємо реєстрації лише з Німеччини" in seite
    assert "WLAN" in seite and "Wi-Fi" in seite
    assert 'name="vorname"' not in seite
    # absenden geht auch nicht
    assert _auf(client, UKRAINE, **daten()).status_code == 403
    assert not Antrag.objects.exists()


def test_sprache_des_hinweises():
    assert herkunftsland.hinweis_sprachen("UA", "de") == ["de", "uk"]
    assert herkunftsland.hinweis_sprachen("AT", "de") == ["de"]
    assert herkunftsland.hinweis_sprachen("JP", "de") == ["de", "en"]  # keine eigene Sprache
    assert herkunftsland.hinweis_sprachen("JP", "tr") == ["de", "tr"]  # die des Formulars


def test_sperren_laesst_inland_und_unbekannte_durch(client, e, liste):
    _stufe(e, e.Gebiet.SPERREN)
    for ip in (INLAND, UNBEKANNT, "192.168.0.4"):
        assert 'name="vorname"' in _auf(client, ip).content.decode()
    _auf(client, INLAND, **daten())
    assert Antrag.objects.get().gesendet_aus == ""


def test_sperren_ohne_liste_weist_niemanden_ab(client, e):
    _stufe(e, e.Gebiet.SPERREN)
    assert _auf(client, UKRAINE).status_code == 200


def test_abgewiesene_zaehlen_je_besuch_einmal_am_tag(client, e, liste, django_user_model):
    _stufe(e, e.Gebiet.SPERREN)
    _auf(client, UKRAINE)
    _auf(client, UKRAINE)  # derselbe Besuch
    from django.test import Client

    _auf(Client(), UKRAINE)
    _auf(Client(), BRASILIEN)
    assert herkunftsland.abgewiesen() == [("Ukraine", 2), ("Brasilien", 1)]
    heute = timezone.localdate()
    AuslandAbweisung.objects.create(tag=heute - dt.timedelta(days=400), land="UA", anzahl=5)
    herkunftsland.fristen_anwenden(heute)
    assert AuslandAbweisung.objects.count() == 2


def test_markieren_nimmt_an_und_vermerkt_das_land(client, admin_client, e, liste, pdf_text):
    _stufe(e, e.Gebiet.HINWEIS)
    assert 'name="vorname"' in _auf(client, UKRAINE).content.decode()
    _auf(client, UKRAINE, **daten())
    a = Antrag.objects.get()
    assert a.gesendet_aus == "UA" and not AuslandAbweisung.objects.exists()
    assert "aus Ukraine gesendet" in admin_client.get(reverse("antraege:liste")).content.decode()
    seite = admin_client.get(reverse("antraege:antrag", args=[a.pk])).content.decode()
    assert "Gesendet aus" in seite and "Ukraine" in seite
    assert "Gesendet aus" in pdf_text(admin_client.get(reverse("antraege:auskunft", args=[a.pk])))


def test_liste_wird_woechentlich_geholt(e, monkeypatch, settings):
    geholt = []

    def laden(adresse):
        geholt.append(adresse)
        return V6 if adresse == settings.LAENDERLISTE_V6 else V4

    monkeypatch.setattr(herkunftsland, "_laden", laden)
    assert herkunftsland.faellig_aktualisieren() is False and not geholt  # Prüfung ist aus
    _stufe(e, e.Gebiet.SPERREN)
    assert herkunftsland.faellig_aktualisieren() is True
    assert geholt == [settings.LAENDERLISTE_V4, settings.LAENDERLISTE_V6]
    assert herkunftsland.land(UKRAINE) == "UA" and herkunftsland.land("2a00:1::1") == "UA"
    assert herkunftsland.faellig_aktualisieren() is False  # frisch
    in_acht_tagen = timezone.now() + dt.timedelta(days=8)
    assert herkunftsland.faellig_aktualisieren(in_acht_tagen) is True


def test_fehler_beim_holen_bleibt_ohne_folgen(e, liste, monkeypatch):
    _stufe(e, e.Gebiet.SPERREN)
    versuche = []

    def laden(adresse):
        versuche.append(adresse)
        raise OSError("Netz nicht erreichbar")

    monkeypatch.setattr(herkunftsland, "_laden", laden)
    spaeter = timezone.now() + dt.timedelta(days=8)
    assert herkunftsland.faellig_aktualisieren(spaeter) is False
    assert "Netz nicht erreichbar" in herkunftsland.fehler()
    assert herkunftsland.land(UKRAINE) == "UA"  # die alte Liste gilt weiter
    herkunftsland.faellig_aktualisieren(spaeter)
    assert len(versuche) == 1  # nicht alle fünf Minuten wieder


def test_notfall_kopie_holt_nichts(e, monkeypatch):
    from apps.core import spiegel

    _stufe(e, e.Gebiet.SPERREN)
    monkeypatch.setattr(spiegel, "aktiv", lambda: True)
    monkeypatch.setattr(herkunftsland, "_laden", lambda adresse: pytest.fail("geholt"))
    assert herkunftsland.faellig_aktualisieren() is False


def test_nur_https():
    with pytest.raises(ValueError):
        herkunftsland._laden("http://example.org/liste.csv")


def test_einstellungsseite_zeigt_stand_und_zahlen(admin_client, e, liste):
    adresse = reverse("antraege:einstellungen")
    assert 'id="ausland"' not in admin_client.get(adresse).content.decode()
    _stufe(e, e.Gebiet.SPERREN)
    herkunftsland.zaehlen("UA")
    seite = admin_client.get(adresse).content.decode()
    assert "Länderliste vom" in seite and "Ukraine" in seite
