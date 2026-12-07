"""Modul Anrufbeantworter (ADR 0261): Home Assistant schickt die Nachrichten der Fritzbox,
bintafeln speichert die Aufnahmen verschlüsselt und spielt sie ab. Nur erfundene Daten."""

import datetime as dt
import json
import runpy

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.anrufbeantworter import ablauf
from apps.anrufbeantworter.models import AnrufbeantworterEinstellungen, Geloescht, Nachricht
from apps.core import privatdateien
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
MELDEN = reverse("anrufbeantworter:melden")
HOCHLADEN = reverse("anrufbeantworter:aufnahme_hochladen")
LISTE = reverse("anrufbeantworter:liste")
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(40)


def _datum(tage=1):
    return (timezone.localtime() - dt.timedelta(days=tage)).strftime("%d.%m.%y %H:%M")


def _zeile(**mehr):
    z = {"anrufbeantworter": "0", "datum": _datum(), "nummer": "0301234567",
         "name": "Erika Beispiel", "angerufen": "0309876543", "dauer": "0:01"}  # fmt: skip
    return {**z, **mehr}


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["anrufbeantworter"]
    t.save()


@pytest.fixture
def schluessel():
    return ablauf.schluessel_neu()


def _melden(client, schluessel, zeilen):
    return client.post(MELDEN, json.dumps({"nachrichten": zeilen}),
                       content_type="application/json",
                       headers={"X-Bintafeln-Schluessel": schluessel})  # fmt: skip


def _hochladen(client, schluessel, kennung, daten=WAV):
    datei = SimpleUploadedFile("aufnahme", daten, content_type="application/octet-stream")
    return client.post(HOCHLADEN, {"kennung": kennung, "aufnahme": datei},
                       headers={"X-Bintafeln-Schluessel": schluessel})  # fmt: skip


def test_ohne_oder_mit_falschem_schluessel_nichts(client, schluessel):
    assert _melden(client, "falsch", [_zeile()]).status_code == 403
    assert _melden(client, "", [_zeile()]).status_code == 403
    assert _hochladen(client, "falsch", "x").status_code == 403
    assert not Nachricht.objects.exists()


def test_melden_und_aufnahme_hochladen(client, schluessel):
    antwort = _melden(client, schluessel, [_zeile(), _zeile(nummer="", name="")])
    assert antwort.status_code == 200
    fehlen = antwort.json()["fehlen"]
    assert sorted(f["nr"] for f in fehlen) == [0, 1]
    assert Nachricht.objects.count() == 2
    assert AnrufbeantworterEinstellungen.laden().letzter_kontakt is not None
    n = Nachricht.objects.get(nummer="0301234567")
    assert n.name == "Erika Beispiel" and n.dauer == "0:01" and n.empfangen_am

    kennung = next(f["kennung"] for f in fehlen if f["nr"] == 0)
    assert _hochladen(client, schluessel, kennung).json() == {"ok": True}
    n.refresh_from_db()
    assert n.datei_typ == "audio/wav" and n.abspielbar
    # verschlüsselt abgelegt, nicht im Klartext
    roh = privatdateien.pfad("anrufbeantworter", n.datei).read_bytes()
    assert b"WAVE" not in roh and ablauf.aufnahme(n) == WAV

    # beim nächsten Melden fehlt nur noch die andere, nichts wird doppelt angelegt
    wieder = _melden(client, schluessel, [_zeile(), _zeile(nummer="", name="")]).json()
    assert [f["nr"] for f in wieder["fehlen"]] == [1]
    assert Nachricht.objects.count() == 2


def test_falsche_meldungen(client, schluessel):
    assert _melden(client, schluessel, "kaputt").status_code == 400
    antwort = client.post(MELDEN, b"{", content_type="application/json",
                          headers={"X-Bintafeln-Schluessel": schluessel})  # fmt: skip
    assert antwort.status_code == 400
    # ohne lesbares Datum, zu alt oder kein Eintrag: übergangen
    _melden(client, schluessel, [_zeile(datum="gestern"), _zeile(datum=_datum(400)), "x"])
    assert not Nachricht.objects.exists()
    assert _hochladen(client, schluessel, "unbekannt").status_code == 400
    antwort = client.post(
        HOCHLADEN, {"kennung": "x"}, headers={"X-Bintafeln-Schluessel": schluessel}
    )
    assert antwort.status_code == 400


def test_dateityp_nach_inhalt():
    assert ablauf.dateityp(WAV) == "audio/wav"
    assert ablauf.dateityp(b"ID3\x04rest") == "audio/mpeg"
    assert ablauf.dateityp(b"\xff\xfb\x90\x00") == "audio/mpeg"
    assert ablauf.dateityp(b"OggS\x00") == "audio/ogg"
    assert ablauf.dateityp(b"<html>") == "application/octet-stream"


def test_unbekannte_art_nur_zum_herunterladen(client, schluessel, anmelden, admin_user):
    k = _melden(client, schluessel, [_zeile()]).json()["fehlen"][0]["kennung"]
    _hochladen(client, schluessel, k, b"<html>nicht abspielen</html>")
    n = Nachricht.objects.get()
    assert not n.abspielbar
    anmelden(client, admin_user)
    antwort = client.get(reverse("anrufbeantworter:aufnahme", args=[n.pk]))
    assert antwort["Content-Type"] == "application/octet-stream"
    assert antwort["Content-Disposition"].startswith("attachment")
    assert "Aufnahme herunterladen" in client.get(LISTE).content.decode()


@pytest.fixture
def nachricht(client, schluessel):
    k = _melden(client, schluessel, [_zeile()]).json()["fehlen"][0]["kennung"]
    _hochladen(client, schluessel, k)
    return Nachricht.objects.get()


def test_liste_abspielen_und_abgehoert(client, anmelden, admin_user, nachricht):
    anmelden(client, admin_user)
    seite = client.get(LISTE).content.decode()
    assert "Erika Beispiel" in seite and "<audio" in seite and "ab-neu" in seite
    adresse = reverse("anrufbeantworter:aufnahme", args=[nachricht.pk])
    antwort = client.get(adresse)
    assert antwort.status_code == 200 and antwort.content == WAV
    assert antwort["Content-Type"] == "audio/wav" and antwort["Accept-Ranges"] == "bytes"
    # Teilabruf für Safari
    teil = client.get(adresse, headers={"Range": "bytes=0-3"})
    assert teil.status_code == 206 and teil.content == b"RIFF"
    assert teil["Content-Range"] == f"bytes 0-3/{len(WAV)}"
    ende = client.get(adresse, headers={"Range": "bytes=-4"})
    assert ende.status_code == 206 and ende.content == WAV[-4:]
    ab = client.get(adresse, headers={"Range": "bytes=4-"})
    assert ab.content == WAV[4:]
    assert client.get(adresse, headers={"Range": "bytes=999-"}).status_code == 416

    client.post(reverse("anrufbeantworter:gehoert", args=[nachricht.pk]))
    nachricht.refresh_from_db()
    assert nachricht.gehoert_am is not None
    assert "Alle Nachrichten sind abgehört" in client.get(LISTE + "?nur=neu").content.decode()
    client.post(reverse("anrufbeantworter:gehoert", args=[nachricht.pk]))
    nachricht.refresh_from_db()
    assert nachricht.gehoert_am is None and ablauf.neue() == 1


def test_aufnahme_fehlt_noch(client, schluessel, anmelden, admin_user):
    _melden(client, schluessel, [_zeile(nummer="")])
    anmelden(client, admin_user)
    seite = client.get(LISTE).content.decode()
    assert "Aufnahme kommt noch" in seite and "Rufnummer unterdrückt" in seite
    n = Nachricht.objects.get()
    assert client.get(reverse("anrufbeantworter:aufnahme", args=[n.pk])).status_code == 404


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, nachricht):
    konto = benutzer_mit_rolle("buero1", rollen.BUERO)
    anmelden(client, konto)
    assert client.get(LISTE).status_code == 403
    assert client.get(reverse("anrufbeantworter:aufnahme", args=[nachricht.pk])).status_code == 403
    recht_geben(rollen.BUERO, "anrufbeantworter.hoeren")
    seite = client.get(LISTE).content.decode()
    assert "Erika Beispiel" in seite and "Löschen" not in seite
    loeschen = reverse("anrufbeantworter:loeschen", args=[nachricht.pk])
    assert client.post(loeschen).status_code == 403
    assert client.get(reverse("anrufbeantworter:einrichten")).status_code == 403


def test_loeschen_in_den_papierkorb_und_nicht_wieder(client, schluessel, anmelden, admin_user,
                                                     nachricht):  # fmt: skip
    from apps.core.models import PapierkorbEintrag

    anmelden(client, admin_user)
    client.post(reverse("anrufbeantworter:loeschen", args=[nachricht.pk]))
    assert not Nachricht.objects.exists() and PapierkorbEintrag.objects.count() == 1
    assert _melden(client, schluessel, [_zeile()]).json() == {"fehlen": []}
    assert not Nachricht.objects.exists()


def test_frist_loescht_mit_aufnahme(client, schluessel, nachricht):
    datei = privatdateien.pfad("anrufbeantworter", nachricht.datei)
    assert datei.exists()
    Geloescht.objects.create(kennung="alt", empfangen_am=timezone.now() - dt.timedelta(days=100))
    ablauf.fristen()
    assert Nachricht.objects.exists()  # noch in der Frist
    Nachricht.objects.update(empfangen_am=timezone.now() - dt.timedelta(days=91))
    ablauf.fristen()
    assert not Nachricht.objects.exists() and not datei.exists()
    assert not Geloescht.objects.exists()


def test_einrichten_schluessel_und_aufbewahrung(client, anmelden, admin_user):
    anmelden(client, admin_user)
    adresse = reverse("anrufbeantworter:einrichten")
    assert "kein Schlüssel" in client.get(adresse).content.decode()
    client.post(adresse, {"schluessel": "neu"})
    seite = client.get(adresse).content.decode()
    assert "nur dieses eine Mal" in seite and ablauf.verbunden() is None
    assert "nur dieses eine Mal" not in client.get(adresse).content.decode()
    client.post(adresse, {"aufbewahrung_tage": "30"})
    assert AnrufbeantworterEinstellungen.laden().aufbewahrung_tage == 30
    antwort = client.post(adresse, {"aufbewahrung_tage": "0"})
    assert "zwischen 1 und 3650" in antwort.content.decode()
    client.post(adresse, {"schluessel": "sperren"})
    assert not AnrufbeantworterEinstellungen.laden().schluessel_hash


def test_verbunden():
    assert ablauf.verbunden() is None
    e = AnrufbeantworterEinstellungen.laden()
    e.letzter_kontakt = timezone.now()
    e.save()
    assert ablauf.verbunden() is True
    e.letzter_kontakt = timezone.now() - dt.timedelta(hours=2)
    e.save()
    assert ablauf.verbunden() is False


def test_dateien_fuer_home_assistant(client, anmelden, admin_user):
    anmelden(client, admin_user)
    yaml = client.get(reverse("anrufbeantworter:vorlage_yaml")).content.decode()
    assert "shell_command.bintafeln_anrufbeantworter" in yaml
    ini = client.get(reverse("anrufbeantworter:vorlage_ini")).content.decode()
    assert "adresse = http://testserver" in ini and "schluessel =\n" in ini
    programm = client.get(reverse("anrufbeantworter:programm")).content.decode()
    assert "GetMessageList" in programm


def test_hilfsprogramm_gegen_nachgebaute_fritzbox(client, schluessel, monkeypatch, tmp_path):
    """Das Hilfsprogramm aus Home Assistant – Fritzbox und bintafeln nachgebaut."""
    import io
    import urllib.request

    modul = runpy.run_path(str(__import__("apps.anrufbeantworter.views", fromlist=["x"]).PROGRAMM))
    liste_xml = (
        "<Root><Message><Index>0</Index><Tam>0</Tam><Called>0309876543</Called>"
        f"<Date>{_datum()}</Date><Duration>0:01</Duration><Name>Max Probe</Name>"
        "<Number>0401112222</Number><Path>/download.lua?path=/data/tam/rec/rec.0.000</Path>"
        "</Message></Root>"
    ).encode()
    soap = (b'<s:Envelope xmlns:s="x"><s:Body><u:GetMessageListResponse xmlns:u="y">'
            b"<NewURL>http://fritz.test:49000/tamcalllist.lua?sid=abc&amp;tamindex=0</NewURL>"
            b"</u:GetMessageListResponse></s:Body></s:Envelope>")  # fmt: skip
    geladen = []

    class Antwort(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def an_bintafeln(anfrage):
        pfad = anfrage.full_url.split("testserver", 1)[1]
        kopf = {"headers": {"X-Bintafeln-Schluessel": anfrage.get_header("X-bintafeln-schluessel")}}
        r = client.generic("POST", pfad, anfrage.data,
                           content_type=anfrage.get_header("Content-type"), **kopf)  # fmt: skip
        return Antwort(r.content)

    def urlopen(anfrage, timeout=None):
        if isinstance(anfrage, str):
            geladen.append(anfrage)
            return Antwort(WAV if "download.lua" in anfrage else liste_xml)
        return an_bintafeln(anfrage)

    class Oeffner:
        def open(self, anfrage, timeout=None):
            assert "GetMessageList" in anfrage.data.decode()
            return Antwort(soap)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: Oeffner())
    ini = tmp_path / "a.ini"
    ini.write_text(
        "[fritzbox]\nadresse = http://fritz.test:49000\nbenutzer = b\npasswort = p\n"
        f"[bintafeln]\nadresse = http://testserver\nschluessel = {schluessel}\n"
    )
    modul["main"](str(ini))
    n = Nachricht.objects.get()
    assert n.name == "Max Probe" and ablauf.aufnahme(n) == WAV
    assert geladen[-1].endswith("rec.0.000&sid=abc")
