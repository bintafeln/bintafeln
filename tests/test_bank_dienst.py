"""Dienst „bank“ (ADR 0186) gegen ein nachgebautes AqBanking (``tests/bank/nachbau.py``):
Einrichten, Freigabe in der App, Konten, Umsätze – und was nicht geht."""

import base64
import importlib.util
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PFAD = Path(__file__).resolve().parents[1] / "docker" / "bank" / "bank.py"
NACHBAU = Path(__file__).resolve().parent / "bank" / "nachbau.py"
SCHLUESSEL = "ein-langer-schluessel-nur-im-test"
KENNUNG = "abcdefgh12345678"
PIN = "geheim 1"


@pytest.fixture
def dienst(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("bank_dienst", PFAD)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    for name in ("aqhbci-tool4", "aqbanking-cli"):
        (tmp_path / name).write_text(f'#!/bin/sh\nexec "{sys.executable}" "{NACHBAU}" "$@"\n')
        (tmp_path / name).chmod(0o755)
    monkeypatch.setattr(modul, "PROGRAMME", {
        name: str(tmp_path / datei) for name, datei in
        (("tool", "aqhbci-tool4"), ("cli", "aqbanking-cli"))
    })  # fmt: skip
    monkeypatch.setattr(modul, "DATEN", tmp_path / "daten")
    monkeypatch.setattr(modul, "ZEITEN", {"freigabe": 3, "stille": 10, "gesamt": 60})
    modul.Anfrage.schluessel = SCHLUESSEL
    server = ThreadingHTTPServer(("127.0.0.1", 0), modul.Anfrage)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    modul.adresse = f"http://127.0.0.1:{server.server_port}"
    yield modul
    server.shutdown()
    server.server_close()


def _post(dienst, pfad, schluessel=SCHLUESSEL, **daten):
    anfrage = urllib.request.Request(  # noqa: S310
        dienst.adresse + pfad, data=json.dumps(daten).encode(),
        headers={"X-Bank-Schluessel": schluessel}, method="POST",
    )  # fmt: skip
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:  # noqa: S310
            return antwort.status, json.loads(antwort.read())
    except urllib.error.HTTPError as fehler:
        return fehler.code, json.loads(fehler.read())


def _warten(dienst, *staende, kennung=KENNUNG):
    ende = time.monotonic() + 20
    while time.monotonic() < ende:
        _, stand = _post(dienst, "/stand", kennung=kennung)
        if stand["stand"] in staende:
            return stand
        time.sleep(0.05)
    raise AssertionError(f"Stand {staende} nicht erreicht: {stand}")


def _einrichten(dienst, pin=PIN, **mehr):
    daten = {"kennung": KENNUNG, "blz": "12345678", "adresse": "https://bank.example/fints",
             "anmeldename": "muster", "pin": pin} | mehr  # fmt: skip
    return _post(dienst, "/einrichten", **daten)


def _eingerichtet(dienst):
    assert _einrichten(dienst)[0] == 200
    _warten(dienst, "fertig")
    assert _post(dienst, "/konten", kennung=KENNUNG, verfahren="7946", pin=PIN)[0] == 200
    _warten(dienst, "warte_auf_freigabe")
    assert _post(dienst, "/freigegeben", kennung=KENNUNG)[0] == 200
    return _warten(dienst, "fertig")


def test_ohne_schluessel_geht_nichts(dienst):
    assert _post(dienst, "/stand", schluessel="falsch", kennung=KENNUNG)[0] == 403
    assert _post(dienst, "/einrichten", schluessel="", kennung=KENNUNG)[0] == 403


def test_einrichten_nennt_die_tan_verfahren(dienst):
    status, stand = _einrichten(dienst)
    assert status == 200 and stand["stand"] == "laeuft"
    stand = _warten(dienst, "fertig")
    assert stand["ergebnis"]["verfahren"] == [
        {"nummer": "6942", "name": "MTAN2 (mobile TAN) ZKA-ID=mobileTAN", "verfuegbar": False},
        {"nummer": "7946", "name": "DECOUPLED (App-Freigabe) ZKA-ID=Decoupled", "verfuegbar": True},
    ]
    # Die PIN liegt nirgends: weder im Ordner des Zugangs noch in einer liegengebliebenen Datei
    ordner = dienst.DATEN / KENNUNG
    assert not any(
        "geheim" in p.read_text(errors="ignore") for p in ordner.rglob("*") if p.is_file()
    )
    assert not list(Path("/dev/shm").glob("bank-*"))  # noqa: S108


def test_gueltiges_zertifikat_wird_angenommen_ungueltiges_nicht(dienst):
    _einrichten(dienst)
    _warten(dienst, "fertig")  # die Frage nach dem gültigen Zertifikat ist beantwortet
    (dienst.DATEN / "zertifikat-ungueltig").touch()
    _einrichten(dienst)  # neu verbinden: der Ordner wird neu angelegt, die Bank zeigt es wieder
    stand = _warten(dienst, "fehler")
    assert "Zertifikat der Bank ist nicht gültig" in stand["fehler"]


def test_falsche_pin_meldet_fehler_ohne_nummern(dienst):
    _einrichten(dienst, pin="falsch")
    stand = _warten(dienst, "fehler")
    assert "PIN falsch" in stand["fehler"] and "1234567890" not in stand["fehler"]
    assert stand["ergebnis"] == {}


def test_konten_erst_nach_der_freigabe(dienst):
    stand = _eingerichtet(dienst)
    assert [k["id"] for k in stand["ergebnis"]["konten"]] == ["2", "3"]
    assert stand["ergebnis"]["konten"][0] == {
        "id": "2", "blz": "12345678", "nummer": "1111111",
        "iban": "DE02120300000000202051", "art": "bank",
    }  # fmt: skip
    befehle = (dienst.DATEN / KENNUNG / "befehle.txt").read_text()
    assert "setitanmode -u 1 -m 7946" in befehle
    # das neuere Umsatzformat für jedes Konto, danach die Konten noch einmal
    assert "addaccountflags -a 2 -f preferCamtDownload" in befehle
    assert befehle.count("getaccounts -u 1") == 2


def test_freigabe_bleibt_aus(dienst):
    _einrichten(dienst)
    _warten(dienst, "fertig")
    _post(dienst, "/konten", kennung=KENNUNG, verfahren="7946", pin=PIN)
    _warten(dienst, "warte_auf_freigabe")
    stand = _warten(dienst, "fehler")  # ZEITEN["freigabe"] läuft ab
    assert "nicht rechtzeitig" in stand["fehler"]


def test_abbrechen_waehrend_der_freigabe(dienst):
    _einrichten(dienst)
    _warten(dienst, "fertig")
    _post(dienst, "/konten", kennung=KENNUNG, verfahren="7946", pin=PIN)
    _warten(dienst, "warte_auf_freigabe")
    assert _post(dienst, "/freigegeben", kennung="zzzzzzzzzzzzzzzz")[0] == 400  # fremder Zugang
    _post(dienst, "/abbrechen", kennung=KENNUNG)
    assert _warten(dienst, "frei")["ergebnis"] == {}


def test_umsaetze_nur_fuer_gewaehlte_konten(dienst):
    _eingerichtet(dienst)
    status, _ = _post(dienst, "/abrufen", kennung=KENNUNG, konten=["2"], ab="20261101", pin=PIN)
    assert status == 200
    stand = _warten(dienst, "fertig")
    assert stand["ergebnis"]["umsaetze"] == {"2": [
        {"datum": "12.11.2026", "betrag": "50.00", "name": "Erika Beispiel",
         "iban": "DE89370400440532013000", "zweck": "Spende ab 20261101"},
        {"datum": "13.11.2026", "betrag": "-12.50", "name": "Stadtwerke Musterstadt",
         "iban": "", "zweck": "Abschlag November"},
    ]}  # fmt: skip
    befehle = (dienst.DATEN / KENNUNG / "befehle.txt").read_text()
    assert "--aid=2" in befehle and "--aid=3" not in befehle
    # nur gebuchte Umsätze – vorgemerkte kämen nach der Buchung ein zweites Mal
    assert "listtrans -tt statement" in befehle
    # die Bank meldet auch den Kontostand; der letzte genannte gilt
    assert stand["ergebnis"]["salden"] == {"2": {"datum": "30.11.2026", "betrag": "1234.56"}}
    # der Verlauf nennt die Schritte mit Uhrzeit – und nichts vom Zugang
    schritte = [z.split("  ", 1)[1] for z in stand["verlauf"]]
    assert schritte[0] == "Starte …" and schritte[-1] == "Fertig."
    assert "Kontostand erhalten." in schritte
    assert "Hole Umsätze (Konto 1 von 1) …" in schritte
    assert "2 Umsätze von der Bank erhalten." in schritte
    assert PIN not in " ".join(stand["verlauf"])
    # abgeholt: Der Dienst vergisst die Umsätze
    _post(dienst, "/fertig", kennung=KENNUNG)
    assert _post(dienst, "/stand", kennung=KENNUNG)[1] == {
        "stand": "frei", "schritt": "", "fehler": "", "art": "abrufen", "ergebnis": {},
        "verlauf": [],
    }  # fmt: skip


def test_unbekanntes_konto_wird_nicht_abgerufen(dienst):
    _eingerichtet(dienst)
    _post(dienst, "/abrufen", kennung=KENNUNG, konten=["9"], ab="20261101", pin=PIN)
    assert "gibt es bei diesem Zugang nicht" in _warten(dienst, "fehler")["fehler"]


def test_allein_wartet_nicht_auf_die_freigabe(dienst):
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "freigabe").touch()
    _post(dienst, "/abrufen", kennung=KENNUNG, konten=["2"], ab="20261101", pin=PIN, allein=True)
    stand = _warten(dienst, "freigabe_noetig", "fertig", "fehler")
    assert stand["stand"] == "freigabe_noetig" and "Freigabe" in stand["fehler"]
    # mit jemandem am Bildschirm: warten, freigeben, Umsätze
    _post(dienst, "/abrufen", kennung=KENNUNG, konten=["2"], ab="20261101", pin=PIN)
    _warten(dienst, "warte_auf_freigabe")
    _post(dienst, "/freigegeben", kennung=KENNUNG)
    assert len(_warten(dienst, "fertig")["ergebnis"]["umsaetze"]["2"]) == 2


def test_andere_rueckfrage_bricht_ab(dienst):
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "rueckfrage").touch()
    _post(dienst, "/abrufen", kennung=KENNUNG, konten=["2"], ab="20261101", pin=PIN)
    assert "Unerwartete Rückfrage" in _warten(dienst, "fehler")["fehler"]


def test_endlose_ausgabe_endet_nach_der_gesamtzeit(dienst):
    """Gibt das Banking-Programm immer weiter etwas aus, ohne fertig zu werden, endet der Abruf
    nach ``ZEITEN["gesamt"]`` mit einer Meldung – das Warten auf die Freigabe zählt nicht mit."""
    _eingerichtet(dienst)
    _post(dienst, "/freigegeben", kennung=KENNUNG)
    _warten(dienst, "fertig")
    dienst.ZEITEN["gesamt"] = 2
    (dienst.DATEN / KENNUNG / "freigabe").touch()
    (dienst.DATEN / KENNUNG / "endlos").touch()
    _post(dienst, "/abrufen", kennung=KENNUNG, konten=["2"], ab="20261101", pin=PIN)
    _warten(dienst, "warte_auf_freigabe")
    time.sleep(2.5)  # länger als die Gesamtzeit, zählt aber nicht
    _post(dienst, "/freigegeben", kennung=KENNUNG)
    time.sleep(0.5)
    assert _post(dienst, "/stand", kennung=KENNUNG)[1]["stand"] == "laeuft"
    stand = _warten(dienst, "fehler")
    assert "nicht fertig geworden" in stand["fehler"]
    assert "Waiting for response" in stand["fehler"] and "1234567890" not in stand["fehler"]


def test_lastschriften_enden_nie_wegen_der_gesamtzeit(dienst):
    auftrag = dienst.Auftrag(KENNUNG)
    auftrag.beginn -= dienst.ZEITEN["gesamt"] + 1
    auftrag.art = "abrufen"
    assert auftrag.zu_lange()
    auftrag.art = "lastschriften"
    assert not auftrag.zu_lange()


def test_nur_ein_auftrag_je_zugang_und_zugaenge_getrennt(dienst):
    _einrichten(dienst)
    _warten(dienst, "fertig")
    _post(dienst, "/konten", kennung=KENNUNG, verfahren="7946", pin=PIN)
    _warten(dienst, "warte_auf_freigabe")
    status, antwort = _post(
        dienst, "/abrufen", kennung=KENNUNG, konten=["2"], ab="20261101", pin=PIN
    )
    assert status == 409 and "läuft schon" in antwort["fehler"]
    # ein anderer Zugang ist davon unberührt und kennt die Konten des ersten nicht
    andere = "zzzzzzzzzzzzzzzz"
    assert _post(dienst, "/stand", kennung=andere)[1]["stand"] == "frei"
    _post(dienst, "/abrufen", kennung=andere, konten=["2"], ab="20261101", pin=PIN)
    assert _warten(dienst, "fehler", kennung=andere)["fehler"]
    _post(dienst, "/abbrechen", kennung=KENNUNG)
    _warten(dienst, "frei")


def test_loeschen_entfernt_die_einstellungen(dienst):
    _eingerichtet(dienst)
    assert (dienst.DATEN / KENNUNG).is_dir()
    assert _post(dienst, "/loeschen", kennung=KENNUNG)[0] == 200
    assert not (dienst.DATEN / KENNUNG).exists()


@pytest.mark.parametrize(("daten", "meldung"), [
    ({"kennung": "../etc"}, "Kennung"),
    ({"blz": "1234"}, "Bankleitzahl"),
    ({"adresse": "http://bank.example/fints"}, "https://"),
    ({"adresse": "https://bank.example/fints --pinfile=/etc/passwd"}, "https://"),
    ({"anmeldename": "-n"}, "Anmeldename"),
    ({"kunde": "--cfgdir=/tmp"}, "Kundennummer"),
    ({"pin": ""}, "Es fehlt"),
    ({"pin": "a\nb"}, "PIN"),
])  # fmt: skip
def test_einrichten_prueft_die_angaben(dienst, daten, meldung):
    status, antwort = _einrichten(dienst, **daten)
    assert status == 409 and meldung in antwort["fehler"]


@pytest.mark.parametrize(("pfad", "daten", "meldung"), [
    ("/konten", {"verfahren": "-m", "pin": PIN}, "TAN-Verfahren"),
    ("/abrufen", {"konten": ["2; rm"], "ab": "20261101", "pin": PIN}, "Konten"),
    ("/abrufen", {"konten": "2", "ab": "20261101", "pin": PIN}, "Konten"),
    ("/abrufen", {"konten": ["2"], "ab": "gestern", "pin": PIN}, "Datum"),
])  # fmt: skip
def test_auftraege_pruefen_die_angaben(dienst, pfad, daten, meldung):
    status, antwort = _post(dienst, pfad, kennung=KENNUNG, **daten)
    assert status == 409 and meldung in antwort["fehler"]


def test_ausgaben_lesen(dienst):
    assert dienst.ohne_nummern("Konto 1234567 und 12345") == "Konto … und 12345"
    assert dienst.konten_lesen("       \tBankcode\nKonto\tx\t1\t2\t3\t4\n") == []
    assert dienst.umsaetze_lesen("kein Umsatz\n01.02.2026\t1.00\tA\tB\tZweck\tmit Tab\n") == [
        {
            "datum": "01.02.2026",
            "betrag": "1.00",
            "name": "A",
            "iban": "B",
            "zweck": "Zweck\tmit Tab",
        }
    ]


def test_ohne_kontostand_gibt_es_trotzdem_die_umsaetze(dienst):
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "ohne_saldo").touch()
    _post(dienst, "/abrufen", kennung=KENNUNG, konten=["2"], ab="20261101", pin=PIN)
    stand = _warten(dienst, "fertig")
    assert len(stand["ergebnis"]["umsaetze"]["2"]) == 2 and stand["ergebnis"]["salden"] == {}
    assert "Kontostand von der Bank nicht erhalten." in " ".join(stand["verlauf"])


# --- PayPal über die REST-API (ADR 0207), gegen ein nachgebautes PayPal ----------------------

PAYPAL = {"client_id": "AbCdEf-erfundene_Client-ID-0123456789", "umgebung": "sandbox",
          "pin": "EfGh_erfundenes-Secret-0123456789"}  # fmt: skip


class _Paypal(BaseHTTPRequestHandler):
    """Die drei Adressen, die der Dienst bei PayPal aufruft."""

    anfragen: list = []
    darf_lesen = True
    saldo = True

    def log_message(self, *args):
        pass

    def _antwort(self, status, daten):
        inhalt = json.dumps(daten).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(inhalt)))
        self.end_headers()
        self.wfile.write(inhalt)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        erwartet = base64.b64encode(f"{PAYPAL['client_id']}:{PAYPAL['pin']}".encode()).decode()
        if self.headers.get("Authorization") != f"Basic {erwartet}":
            return self._antwort(401, {"error": "invalid_client"})
        return self._antwort(200, {"access_token": "marke-erfunden", "expires_in": 32400})

    def do_GET(self):
        pfad, _, frage = self.path.partition("?")
        werte = dict(urllib.parse.parse_qsl(frage))
        type(self).anfragen.append((pfad, werte))
        if self.headers.get("Authorization") != "Bearer marke-erfunden":
            return self._antwort(401, {})
        if not self.darf_lesen:
            return self._antwort(403, {"message": "Authorization failed"})
        if pfad == "/v1/reporting/balances":
            if not self.saldo:
                return self._antwort(500, {"message": "kaputt"})
            return self._antwort(200, {"balances": [{"total_balance": {"value": "321.09"}}]})
        seite = int(werte.get("page", 1))
        zeilen = []
        if werte["start_date"].startswith("2026-11-01") and werte["fields"].endswith(
            "payer_info,shipping_info,cart_info"
        ):
            zeilen = [[
                {"transaction_info": {
                    "transaction_id": "ERFUNDEN0001", "transaction_status": "S",
                    "transaction_initiation_date": "2026-11-20T23:30:00+0000",
                    "transaction_amount": {"currency_code": "EUR", "value": "15.00"},
                    "fee_amount": {"currency_code": "EUR", "value": "-0.67"},
                    "transaction_subject": "Spende", "transaction_note": "Spende"},
                 "payer_info": {"email_address": "max@example.org",
                                "payer_name": {"given_name": "Max", "surname": "Probe"}}},
                {"transaction_info": {
                    "transaction_id": "ERFUNDEN0002", "transaction_status": "P",
                    "transaction_initiation_date": "2026-11-21T10:00:00+0000",
                    "transaction_amount": {"currency_code": "EUR", "value": "99.00"}}},
            ], [
                {"transaction_info": {
                    "transaction_id": "ERFUNDEN0003", "transaction_status": "S",
                    "transaction_initiation_date": "2026-11-22T10:00:00Z",
                    "transaction_amount": {"currency_code": "USD", "value": "-20.00"},
                    "fee_amount": {"value": "0.00"}},
                 "payer_info": {"email_address": "laden@example.org"}},
            ]][seite - 1]  # fmt: skip
        return self._antwort(200, {"transaction_details": zeilen, "total_pages": 2 if zeilen
                                   or seite == 2 else 1})  # fmt: skip


@pytest.fixture
def paypal(dienst, monkeypatch):
    _Paypal.anfragen, _Paypal.darf_lesen, _Paypal.saldo = [], True, True
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Paypal)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(dienst, "PAYPAL_ADRESSEN", {"live": adresse, "sandbox": adresse})
    yield _Paypal
    server.shutdown()
    server.server_close()


def test_paypal_verbinden_und_abrufen(dienst, paypal):
    """Verbinden prüft Anmeldung und Leserecht; der Abruf holt in Abschnitten von 31 Tagen, nimmt
    nur abgeschlossene Buchungen, die Gebühr als eigene Zeile und den Kontostand."""
    assert _post(dienst, "/paypal", kennung=KENNUNG, **PAYPAL)[0] == 200
    stand = _warten(dienst, "fertig")
    assert stand["ergebnis"]["konten"] == [
        {"id": "1", "blz": "PAYPAL", "nummer": "PayPal", "iban": "", "art": "paypal"}
    ]
    assert not (dienst.DATEN / KENNUNG).exists()  # nichts auf der Platte, auch kein Secret
    _post(dienst, "/fertig", kennung=KENNUNG)
    paypal.anfragen.clear()
    status, _ = _post(dienst, "/abrufen", kennung=KENNUNG, konten=["7"], ab="20261101",
                      paypal=True, **PAYPAL)  # fmt: skip
    assert status == 200
    stand = _warten(dienst, "fertig")
    assert stand["ergebnis"]["umsaetze"]["7"] == [
        # 23:30 Uhr Weltzeit ist in Deutschland schon der nächste Tag
        {"datum": "21.11.2026", "betrag": "15.00", "name": "Max Probe", "iban": "",
         "zweck": "Spende · PayPal ERFUNDEN0001", "email": "max@example.org", "art": "",
         "angaben": {}},
        {"datum": "21.11.2026", "betrag": "-0.67", "name": "PayPal", "iban": "",
         "zweck": "Gebühr zu PayPal ERFUNDEN0001"},
        {"datum": "22.11.2026", "betrag": "-20.00", "name": "laden@example.org", "iban": "",
         "zweck": "USD · PayPal ERFUNDEN0003", "email": "laden@example.org", "art": "",
         "angaben": {}},
    ]  # fmt: skip
    assert stand["ergebnis"]["salden"]["7"]["betrag"] == "321.09"
    abschnitte = sorted({w["start_date"][:10] for p, w in paypal.anfragen if "transactions" in p})
    assert abschnitte[:2] == ["2026-11-01", "2026-12-02"]  # je 31 Tage
    assert PAYPAL["pin"] not in json.dumps(stand)


def test_paypal_lehnt_ab_und_prueft_die_angaben(dienst, paypal):
    _post(dienst, "/paypal", kennung=KENNUNG, **(PAYPAL | {"pin": "Falsches-Secret-0123456789"}))
    fehler = _warten(dienst, "fehler")["fehler"]
    assert "lehnt Client-ID oder Secret ab" in fehler and "Falsches" not in fehler
    _post(dienst, "/fertig", kennung=KENNUNG)
    paypal.darf_lesen = False  # „Transaction Search“ ist in der App nicht eingeschaltet
    _post(dienst, "/paypal", kennung=KENNUNG, **PAYPAL)
    assert "Transaction Search" in _warten(dienst, "fehler")["fehler"]
    _post(dienst, "/fertig", kennung=KENNUNG)
    for aenderung in ({"client_id": "-x"}, {"pin": "kurz"}, {"umgebung": "anders"}):
        status, antwort = _post(dienst, "/paypal", kennung=KENNUNG, **(PAYPAL | aenderung))
        assert status == 409, aenderung
    status, antwort = _post(dienst, "/paypal", kennung=KENNUNG, client_id=PAYPAL["client_id"],
                            pin=PAYPAL["pin"])  # fmt: skip
    assert status == 409 and "umgebung" in antwort["fehler"]
    status, _ = _post(dienst, "/abrufen", kennung=KENNUNG, konten=["1"], ab="20261101",
                      paypal=True, pin=PAYPAL["pin"])  # fmt: skip
    assert status == 409


def test_paypal_ohne_kontostand_und_nicht_erreichbar(dienst, paypal, monkeypatch):
    paypal.saldo = False
    heute = time.strftime("%Y%m%d")
    _post(dienst, "/abrufen", kennung=KENNUNG, konten=["1"], ab=heute, paypal=True, **PAYPAL)
    stand = _warten(dienst, "fertig")
    assert stand["ergebnis"] == {"umsaetze": {"1": []}, "salden": {}}
    assert "Kontostand von PayPal nicht erhalten." in " ".join(stand["verlauf"])
    _post(dienst, "/fertig", kennung=KENNUNG)
    monkeypatch.setattr(dienst, "PAYPAL_ADRESSEN", {"live": "http://127.0.0.1:9",
                                                    "sandbox": "http://127.0.0.1:9"})  # fmt: skip
    _post(dienst, "/paypal", kennung=KENNUNG, **PAYPAL)
    assert "nicht erreichbar" in _warten(dienst, "fehler")["fehler"]


def test_paypal_umsaetze_lesen(dienst):
    lesen = dienst.paypal_umsaetze
    assert lesen([{}, {"transaction_info": {"transaction_status": "S"}}]) == []
    zeile = {"transaction_info": {
        "transaction_id": "X1", "transaction_status": "S",
        "transaction_initiation_date": "unlesbar",
        "transaction_amount": {"value": "5.00"}}}  # fmt: skip
    assert lesen([zeile]) == []
    zeile["transaction_info"]["transaction_initiation_date"] = "2026-11-20T10:00:00.000Z"
    zeile["payer_info"] = {"payer_name": {"alternate_full_name": "Erika Beispiel"}}
    assert lesen([zeile]) == [{"datum": "20.11.2026", "betrag": "5.00", "iban": "",
                               "zweck": "PayPal X1", "name": "Erika Beispiel",
                               "email": "", "art": "", "angaben": {}}]  # fmt: skip
    # die E-Mail-Adresse der zahlenden Person kommt als eigene Angabe mit, nicht im Zweck
    zeile["payer_info"]["email_address"] = "erika@example.org"
    (mit,) = lesen([zeile])
    assert mit["email"] == "erika@example.org" and mit["zweck"] == "PayPal X1"


def test_paypal_weitere_angaben(dienst):
    """Rechnungsnummer, Bezug, Lieferanschrift und Artikel kommen als eigene Angaben mit – der
    Verwendungszweck bleibt, wie er ist. Anschrift und Artikel nur bei eigenen Zahlungen."""
    zeile = {
        "transaction_info": {
            "transaction_id": "ERFUNDEN0001", "transaction_status": "S",
            "transaction_initiation_date": "2026-11-20T10:00:00Z",
            "transaction_amount": {"value": "-119.00"}, "invoice_id": "565001",
            "paypal_reference_id": "ERFUNDEN0009", "transaction_note": "Kundennr.: 10042"},
        "payer_info": {"payer_name": {"alternate_full_name": "Musterhandel GmbH"}},
        "shipping_info": {"name": "Tafel Musterstadt", "address": {
            "line1": "Beispielweg 1", "city": "Musterstadt", "postal_code": "12345"}},
        "cart_info": {"item_details": [
            {"item_name": "Kiste", "item_quantity": "2"},
            {"item_description": "Versand", "item_quantity": "1"}, {}]},
    }  # fmt: skip
    (aus,) = dienst.paypal_umsaetze([zeile])
    assert aus["name"] == "Musterhandel GmbH"
    assert aus["zweck"] == "Kundennr.: 10042 · 565001 · PayPal ERFUNDEN0001"
    assert aus["angaben"] == {
        "rechnung": "565001", "bezug": "ERFUNDEN0009",
        "lieferung": "Tafel Musterstadt, Beispielweg 1, 12345 Musterstadt",
        "artikel": ["2 × Kiste", "Versand"],
    }  # fmt: skip
    # ein Eingang: Anschrift und Artikel beträfen die zahlende Person und bleiben weg
    zeile["transaction_info"]["transaction_amount"] = {"value": "119.00"}
    (ein,) = dienst.paypal_umsaetze([zeile])
    assert ein["angaben"] == {"rechnung": "565001", "bezug": "ERFUNDEN0009"}


# --- Lastschriften (ADR 0199) ---------------------------------------------------------------

POSTEN = [{"name": "Erika Beispiel", "iban": "DE89370400440532013000", "betrag": "12.50",
           "mandat": "BT-2045", "mandat_datum": "20250203", "zweck": "Spende Januar 2027",
           "folge": "following"}]  # fmt: skip


def _lastschriften(dienst, **mehr):
    daten = {"kennung": KENNUNG, "konto": "2", "posten": POSTEN, "glaeubiger": "DE98ZZZ09999999999",
             "faellig": "20270101", "name": "Tafel Muster e.V.", "pin": PIN} | mehr  # fmt: skip
    return _post(dienst, "/lastschriften", **daten)


def test_lastschriften_einreichen(dienst):
    _eingerichtet(dienst)
    status, _ = _lastschriften(dienst)
    assert status == 200
    _warten(dienst, "warte_auf_freigabe")
    assert _post(dienst, "/freigegeben", kennung=KENNUNG)[0] == 200
    stand = _warten(dienst, "fertig")
    assert stand["ergebnis"] == {"eingereicht": 1, "bestaetigt": True, "hinweis": ""}
    befehle = (dienst.DATEN / KENNUNG / "befehle.txt").read_text()
    assert "sepadebitnotes --aid=2" in befehle and "--profile=sepadebitnotes" in befehle
    datei = (dienst.DATEN / KENNUNG / "lastschriften.csv").read_text().splitlines()
    assert datei[0].startswith('"localBic";"localIban";"remoteBic";"remoteIban";"date"')
    assert datei[1] == (
        '"";"";"";"DE89370400440532013000";"2027/01/01";"12.50";"EUR";"Tafel Muster e.V.";'
        '"Erika Beispiel";"DE98ZZZ09999999999";"BT-2045";"2025/02/03";"Erika Beispiel";'
        '"following";"Spende Januar 2027";"";"";""'
    )
    # die PIN liegt nirgends, die Datei ist wieder weg
    assert not list(Path("/dev/shm").glob("bank-*"))  # noqa: S108


def test_lastschriften_angaben_werden_geprueft(dienst):
    _eingerichtet(dienst)
    for falsch in (
        {"konto": "--zwei"},
        {"faellig": "2027-01-01"},
        {"glaeubiger": "DE98 ZZZ"},
        {"posten": []},
        {"posten": [POSTEN[0] | {"name": 'Erika"; rm'}]},
        {"posten": [POSTEN[0] | {"betrag": "0.00"}]},
        {"posten": [POSTEN[0] | {"iban": "x"}]},
        {"posten": [POSTEN[0] | {"folge": "--dryRun"}]},
    ):
        status, antwort = _lastschriften(dienst, **falsch)
        assert status == 409 and "läuft schon" not in antwort["fehler"], falsch


def test_lastschrift_abgelehnt_meldet_fehler(dienst):
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "lastschrift_abgelehnt").touch()
    _lastschriften(dienst)
    _warten(dienst, "warte_auf_freigabe")
    _post(dienst, "/freigegeben", kennung=KENNUNG)
    stand = _warten(dienst, "fehler")
    assert "abgelehnt" in stand["fehler"]


def _einreichen_bis(dienst, ziel):
    _lastschriften(dienst)
    _warten(dienst, "warte_auf_freigabe")
    _post(dienst, "/freigegeben", kennung=KENNUNG)
    return _warten(dienst, ziel)


def test_lastschrift_von_der_bank_abgelehnt_obwohl_programm_ohne_fehler(dienst):
    """AqBanking endet ohne Fehler, die Bank lehnt den Auftrag aber ab: kein „eingereicht“."""
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "bank_lehnt_ab").touch()
    stand = _einreichen_bis(dienst, "fehler")
    assert "Bank hat die Lastschrift abgelehnt" in stand["fehler"]
    assert "Inkasso-Vereinbarung" in stand["fehler"] and "1234567890" not in stand["fehler"]


def test_lastschrift_ohne_bestaetigung_der_bank(dienst):
    """Sagt die Bank nichts zum Auftrag, ist er eingereicht, aber nicht bestätigt – kein Fehler,
    sonst würde womöglich doppelt eingezogen."""
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "bank_schweigt").touch()
    stand = _einreichen_bis(dienst, "fertig")
    assert stand["ergebnis"]["bestaetigt"] is False
    assert "Online-Banking" in stand["ergebnis"]["hinweis"]
    assert "9800 Dialog abgebrochen" in stand["ergebnis"]["hinweis"]


def test_lastschrift_vom_programm_nicht_geschickt(dienst):
    """Meldet AqBanking selbst einen Fehler (Auftrag mit diesem Konto nicht möglich), ist nichts
    eingereicht – auch wenn das Programm ohne Fehler endet."""
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "nicht_moeglich").touch()
    stand = _einreichen_bis(dienst, "fehler")
    assert "ging nicht an die Bank" in stand["fehler"] and "not supported" in stand["fehler"]


def test_lastschrift_vor_dem_senden_verworfen_ist_ein_fehler(dienst):
    """Verwirft AqBanking den Auftrag vor dem Senden (Fälligkeit zu nah), fragt es nicht nach der
    Freigabe und endet ohne Fehler. Die Bank hat nichts bekommen: also Fehler, nicht
    „eingereicht“ – der Lauf lässt sich danach neu anlegen."""
    _eingerichtet(dienst)
    (dienst.DATEN / KENNUNG / "vorlauf_zu_kurz").touch()
    _lastschriften(dienst)
    stand = _warten(dienst, "fehler")
    assert "ging nicht an die Bank" in stand["fehler"]
    assert "mindestens 1 Tage Vorlauf" in stand["fehler"]


def test_nicht_gesendet_gruende(dienst):
    bank = dienst
    assert "zu weit" in bank._nicht_gesendet("Maximum setup time violated. at most 90 days")
    assert "nicht möglich" in bank._nicht_gesendet("Job SepaDebitNote not supported, in line 0")
    assert "Vorgaben der Bank" in bank._nicht_gesendet("Job SepaDebitNote violates limits")
    assert bank._nicht_gesendet("") == "ohne Begründung"
    assert bank._nicht_gesendet("eins\nzwei\ndrei\nvier") == "zwei drei vier"
