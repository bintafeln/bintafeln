"""Probe der Ausweisprüfung mit fastmrz (ADR 0107): nur Anzahlen, nichts wird geändert."""

import io
import os
import signal
import sys
import time
import types

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from PIL import Image

from apps.antraege import ausweis_pruefung, ausweis_scan, ausweis_vergleich
from apps.antraege.models import ANHANG_ORDNER, Antrag, AntragAnhang
from apps.core import privatdateien

pytestmark = pytest.mark.django_db


def _roh(code, gueltig=True):
    return {"dokument": "Dokument", "country": code, "nationality": code, "name": "GEHEIM",
            "gueltig": gueltig}  # fmt: skip


def _antrag(staat):
    puffer = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(puffer, "PNG")
    antrag = Antrag.objects.create(
        vorname="Erfunden", nachname="Muster", staatsangehoerigkeit=staat
    )
    datei = privatdateien.speichern(
        ANHANG_ORDNER, SimpleUploadedFile("a.png", puffer.getvalue(), content_type="image/png"),
        typen={"image/png"})  # fmt: skip
    AntragAnhang.objects.create(antrag=antrag, name="a.png", datei=datei, typ="image/png")
    return antrag


@pytest.fixture
def ohne_ocr(monkeypatch):
    monkeypatch.setattr(ausweis_pruefung, "tesseract_vorhanden", lambda: True)
    monkeypatch.setattr(ausweis_pruefung, "_passporteye", lambda b: None)
    monkeypatch.setattr(ausweis_pruefung, "_rueckfall", lambda b: None)
    monkeypatch.setattr(ausweis_pruefung, "_staat_aus_text", lambda b: None)


def _fastmrz(monkeypatch, leser):
    monkeypatch.setattr(ausweis_vergleich, "fastmrz_leser", lambda: leser)


def test_zaehlt_und_aendert_nichts(ohne_ocr, monkeypatch):
    antrag = _antrag("Ukraine")
    _antrag("Syrien")  # fastmrz liest hier ein Land, das nicht im Antrag steht
    _antrag("")  # ohne Angabe lässt sich nichts vergleichen
    _fastmrz(monkeypatch, lambda b: _roh("UKR"))
    vorher = ausweis_pruefung._passporteye
    z = ausweis_vergleich.vergleichen(10)
    assert z["geprueft"] == 2 and z["ausgelassen"] == 1
    assert z["heute_nichts"] == 2 and z["fastmrz_passt"] == 1 and z["fastmrz_anders"] == 1
    assert z["nur_fastmrz"] == 1 and "nur_heute" not in z and z["fastmrz_pruefziffern"] == 2
    assert ausweis_pruefung._passporteye is vorher
    antrag.refresh_from_db()
    assert antrag.ausweis_geprueft_am is None and antrag.ausweis_staat == ""
    assert not antrag.ausweis_befund


def test_anzahl_begrenzt(ohne_ocr, monkeypatch):
    for _ in range(3):
        _antrag("Ukraine")
    _fastmrz(monkeypatch, lambda b: None)
    assert ausweis_vergleich.vergleichen(2)["geprueft"] == 2


def _abschiessen(bild_bytes):
    os.kill(os.getpid(), signal.SIGKILL)  # wie das Betriebssystem bei zu wenig Arbeitsspeicher


def test_abbruch_wegen_speicher_zaehlt_und_laeuft_weiter(ohne_ocr, monkeypatch):
    _antrag("Ukraine")
    _antrag("Ukraine")
    _fastmrz(monkeypatch, lambda b: _roh("UKR"))
    monkeypatch.setattr(ausweis_pruefung, "_passporteye", _abschiessen)
    z = ausweis_vergleich.vergleichen(5)
    assert z["geprueft"] == 2 and z["heute_speicher"] == 2
    assert z["fastmrz_passt"] == 2 and z["nur_fastmrz"] == 2
    # Umgekehrt: Bricht fastmrz ab, wird mit dem heutigen Programm trotzdem gelesen
    _fastmrz(monkeypatch, _abschiessen)
    monkeypatch.setattr(ausweis_pruefung, "_passporteye", lambda b: _roh("UKR"))
    z = ausweis_vergleich.vergleichen(5)
    assert z["fastmrz_speicher"] == 2 and z["heute_passt"] == 2


def test_zeitlimit_haelt_nicht_auf(ohne_ocr, monkeypatch):
    _antrag("Ukraine")
    monkeypatch.setattr(ausweis_vergleich, "ZEIT_JE_LESER", 1)
    _fastmrz(monkeypatch, lambda b: time.sleep(30))
    z = ausweis_vergleich.vergleichen(5)
    assert z["fastmrz_zeit"] == 1 and z["heute_nichts"] == 1


def test_befehl_zeigt_nur_anzahlen(ohne_ocr, monkeypatch, capsys):
    _antrag("Ukraine")
    monkeypatch.setattr(ausweis_scan, "aktiv", lambda: True)
    monkeypatch.setattr(ausweis_scan, "ressourcen_begrenzen", lambda: None)

    class FastMRZ:
        def get_details(self, daten, art):
            assert art == "bytes"
            return {"nationality_code": "UKR", "issuer_code": "UKR", "surname": "GEHEIM",
                    "document_code": "P", "status": "SUCCESS"}  # fmt: skip

    monkeypatch.setitem(sys.modules, "fastmrz", types.SimpleNamespace(FastMRZ=FastMRZ))
    call_command("ausweise_vergleichen", anzahl=5)
    text = capsys.readouterr().out
    assert "Passend nur mit fastmrz: 1" in text
    assert not any(wort in text for wort in ("GEHEIM", "Muster", "UKR", "Ukraine"))


def test_befehl_ohne_fastmrz_oder_abgeschaltet(monkeypatch):
    monkeypatch.setattr(ausweis_scan, "aktiv", lambda: False)
    with pytest.raises(CommandError, match="nicht eingeschaltet"):
        call_command("ausweise_vergleichen")
    monkeypatch.setattr(ausweis_scan, "aktiv", lambda: True)
    monkeypatch.setitem(sys.modules, "fastmrz", None)
    with pytest.raises(CommandError, match="nicht installiert"):
        call_command("ausweise_vergleichen")
