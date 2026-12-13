"""Dienst „bank“: holt Kontoumsätze mit AqBanking (FinTS/HBCI, PIN/TAN) bei der Bank ab (ADR 0186),
PayPal über dessen REST-API (Client-ID und Secret, nur lesen; ADR 0207).

bintafeln selbst spricht nie mit einer Bank. Dieser kleine Dienst läuft nur bei Tafeln, die ihn
einschalten (Compose-Profil ``bank``), ist von außen nicht erreichbar und nimmt Aufträge nur mit
dem gemeinsamen Schlüssel an. Er bedient das freie Programm AqBanking über dessen Befehle.

Je Zugang (ein Konto in bintafeln) gibt es einen eigenen Ordner mit den Einstellungen von
AqBanking (Bank, Anmeldename, Kennung dieses Geräts bei der Bank). Die PIN liegt dort nie: Sie
kommt mit jedem Auftrag, steht nur für dessen Dauer in einer Datei im Arbeitsspeicher und wird
danach gelöscht. Abgeholte Umsätze liegen nur im Arbeitsspeicher, bis bintafeln sie abgeholt hat.

Verlangt die Bank eine Freigabe in der Banking-App, wartet der Auftrag, bis bintafeln meldet,
dass freigegeben wurde. Ein Auftrag „allein“ (nachts, niemand ist da) bricht dann ab und meldet,
dass eine Freigabe nötig ist – er fragt die Bank nicht in einer Schleife.
"""

import base64
import contextlib
import datetime as dt
import hmac
import json
import os
import pty
import re
import select
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zoneinfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8701
DATEN = Path(os.environ.get("BANK_DATEN", "/daten"))
# Namen der Programme; Tests ersetzen sie durch nachgebaute
PROGRAMME = {"tool": "aqhbci-tool4", "cli": "aqbanking-cli"}
# Die beiden Adressen der REST-API von PayPal; Tests ersetzen sie durch eine nachgebaute
PAYPAL_ADRESSEN = {
    "live": "https://api-m.paypal.com",
    "sandbox": "https://api-m.sandbox.paypal.com",
}
PAYPAL_KONTO = "1"  # ein PayPal-Zugang hat genau ein Konto
PAYPAL_TAGE = 31  # so viele Tage liefert PayPal höchstens je Anfrage
NUR_HTTPS = True  # Tests schalten das ab

# Wartezeiten in Sekunden; Tests setzen sie herunter
ZEITEN = {
    "freigabe": 300,  # so lange wartet der Dienst auf die Freigabe in der Banking-App
    "stille": 180,  # so lange darf ein Befehl nichts ausgeben, bevor er als hängend gilt
    # so lange darf ein Auftrag insgesamt dauern (ohne das Warten auf die Freigabe in der App);
    # sonst hängt er für immer, wenn das Banking-Programm weiter etwas ausgibt, aber nie fertig
    # wird. Nicht für Lastschriften: deren Auftrag kann schon bei der Bank angekommen sein.
    "gesamt": 600,
}

KENNUNG = re.compile(r"[a-z0-9]{16,64}")
FRAGE = "Please enter your choice:"
AKTIV = ("laeuft", "warte_auf_freigabe")


class Abbruch(Exception):
    """Vom Menschen abgebrochen."""


class Hinweis(RuntimeError):
    """Störung mit einer Erklärung für die Oberfläche."""


class FreigabeNoetig(RuntimeError):
    """Die Bank verlangt eine Freigabe, aber niemand ist da, der sie geben könnte."""


VERLAUF_ZEILEN = 40


def ohne_nummern(text: str) -> str:
    """Längere Ziffernfolgen (Kontonummern, Kennungen) unkenntlich machen."""
    return re.sub(r"[0-9]{6,}", "…", text)


class Auftrag:
    """Der laufende oder letzte Auftrag eines Zugangs; alles nur im Arbeitsspeicher."""

    def __init__(self, kennung: str):
        self.kennung = kennung
        self.sperre = threading.Lock()
        self.stand, self.schritt, self.fehler, self.art = "frei", "", "", ""
        self.ergebnis: dict = {}
        self.freigabe = threading.Event()
        self.abbrechen = False
        self.allein = False
        self.verlauf: list[str] = []  # die Schritte dieses Auftrags mit Uhrzeit, für die Anzeige
        self.beginn = time.monotonic()
        self.gewartet = 0.0  # Sekunden, die der Auftrag auf die Freigabe in der App gewartet hat

    @property
    def ordner(self) -> Path:
        return DATEN / self.kennung

    def melden(self, schritt: str, stand: str | None = None):
        print(f"[bank] {schritt}", flush=True)  # für „docker compose logs bank“; nie Zugangsdaten
        self.schritt = schritt
        self.verlauf = [*self.verlauf, f"{time.strftime('%H:%M:%S')}  {schritt}"][-VERLAUF_ZEILEN:]
        if stand:
            self.stand = stand

    def pruefen(self):
        if self.abbrechen:
            raise Abbruch

    def zu_lange(self) -> bool:
        """Dauert der Auftrag länger als ``ZEITEN["gesamt"]`` (Warten auf die Freigabe zählt
        nicht mit)? Lastschriften brechen nie deswegen ab (siehe ``ZEITEN``)."""
        dauer = time.monotonic() - self.beginn - self.gewartet
        return self.art != "lastschriften" and dauer > ZEITEN["gesamt"]

    def als_json(self) -> dict:
        return {
            "stand": self.stand,
            "schritt": self.schritt,
            "fehler": self.fehler,
            "art": self.art,
            "verlauf": list(self.verlauf),
            "ergebnis": self.ergebnis if self.stand == "fertig" else {},
        }


AUFTRAEGE: dict[str, Auftrag] = {}
AUFTRAEGE_SPERRE = threading.Lock()


def auftrag_fuer(kennung: str) -> Auftrag:
    with AUFTRAEGE_SPERRE:
        return AUFTRAEGE.setdefault(kennung, Auftrag(kennung))


def _titel(text: str) -> str:
    """Überschrift der letzten Rückfrage („===== Titel =====“)."""
    treffer = re.findall(r"=====\s*(.*?)\s*=====", text)
    return treffer[-1] if treffer else ""


def _befehl(
    auftrag: Auftrag,
    programm: str,
    *argumente: str,
    pinfile: Path | None = None,
) -> str:
    """Führt einen Befehl von AqBanking aus und liefert seine Ausgabe.

    Der Befehl läuft an einem Pseudo-Terminal, damit Rückfragen sichtbar werden: Die Frage nach
    der Freigabe in der App wird erst beantwortet, wenn bintafeln die Freigabe meldet. Jede
    andere Rückfrage beendet den Befehl mit einer Störung."""
    auftrag.pruefen()
    befehl = [PROGRAMME[programm], "-D", str(auftrag.ordner), "-A"]
    if pinfile:
        befehl += ["-P", str(pinfile)]
    befehl += list(argumente)
    haupt, neben = pty.openpty()
    prozess = subprocess.Popen(  # noqa: S603 – feste Programme, Argumente geprüft
        befehl, stdin=neben, stdout=neben, stderr=neben, close_fds=True,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(auftrag.ordner), "LANG": "C"},
    )  # fmt: skip
    os.close(neben)
    text, beantwortet, zuletzt = "", 0, time.monotonic()
    try:
        while True:
            if auftrag.abbrechen:
                raise Abbruch
            bereit, _, _ = select.select([haupt], [], [], 0.2)
            if bereit:
                try:
                    stueck = os.read(haupt, 4096)
                except OSError:  # Terminal geschlossen: der Befehl ist zu Ende
                    stueck = b""
                if not stueck:
                    break
                text += stueck.decode("utf-8", "replace")
                zuletzt = time.monotonic()
            elif prozess.poll() is not None:
                break
            elif time.monotonic() - zuletzt > ZEITEN["stille"]:
                raise Hinweis("Die Bank antwortet nicht (Zeit abgelaufen).")
            if auftrag.zu_lange():
                zeilen = [z.strip() for z in text.splitlines() if z.strip()]
                zuletzt_text = ohne_nummern(" ".join(zeilen[-3:]))[:300]
                raise Hinweis(
                    f"Die Bank ist nach {ZEITEN['gesamt'] // 60} Minuten nicht fertig geworden; "
                    "bintafeln hat den Vorgang beendet. Bitte später noch einmal versuchen."
                    + (f" Zuletzt meldete das Banking-Programm: {zuletzt_text}"
                       if zuletzt_text else "")
                )  # fmt: skip
            offen = text[beantwortet:]
            if offen.rstrip().endswith(FRAGE):
                beantwortet = len(text)
                titel = _titel(offen)
                if "ertificate" in titel:
                    # Erste Verbindung zu dieser Bank: AqBanking zeigt das Zertifikat und fragt.
                    # Angenommen wird nur eines, das AqBanking selbst für gültig erklärt („-A“
                    # täte dasselbe, wirkt aber nur ohne Rückfragen).
                    if "The certificate is valid" not in offen:
                        os.write(haupt, b"2\n")
                        raise Hinweis("Das Zertifikat der Bank ist nicht gültig; nicht verbunden.")
                    os.write(haupt, b"1\n")
                    auftrag.melden("Zertifikat der Bank geprüft: gültig.")
                    zuletzt = time.monotonic()
                    continue
                if "Approval" not in titel and "Approval" not in offen and "approval" not in offen:
                    raise Hinweis(f"Unerwartete Rückfrage des Banking-Programms: {titel or '?'}")
                if auftrag.allein:
                    os.write(haupt, b"2\n")
                    raise FreigabeNoetig
                auftrag.freigabe.clear()
                auftrag.melden("Bitte in der Banking-App freigeben.", "warte_auf_freigabe")
                warten_ab = time.monotonic()
                ende = warten_ab + ZEITEN["freigabe"]
                while not auftrag.freigabe.wait(0.2):
                    if auftrag.abbrechen or time.monotonic() > ende:
                        os.write(haupt, b"2\n")
                        if auftrag.abbrechen:
                            raise Abbruch
                        raise Hinweis("Die Freigabe in der Banking-App kam nicht rechtzeitig.")
                auftrag.gewartet += time.monotonic() - warten_ab
                auftrag.melden("Freigabe gemeldet, weiter …", "laeuft")
                os.write(haupt, b"1\n")
                zuletzt = time.monotonic()
        code = prozess.wait(timeout=30)
    finally:
        if prozess.poll() is None:
            prozess.kill()
            prozess.wait()
        os.close(haupt)
    if code != 0:
        ende = "\n".join(text.strip().splitlines()[-6:])
        raise Hinweis(ohne_nummern(ende) or f"Der Befehl endete mit Fehler {code}.")
    return text


def _pinfile(auftrag: Auftrag, pin: str) -> Path:
    """Legt die PIN für die Dauer des Auftrags in einer Datei im Arbeitsspeicher ab."""
    ordner = Path("/dev/shm") if Path("/dev/shm").is_dir() else None  # noqa: S108 – Arbeitsspeicher
    fd, name = tempfile.mkstemp(prefix="bank-", dir=ordner)
    os.close(fd)
    pfad = Path(name)
    pfad.chmod(0o600)
    try:
        _befehl(auftrag, "tool", "mkpinlist", "-o", str(pfad))
        # In der Vorlage steht je Zugang eine Zeile „PIN_… = ""“; Sonderzeichen als %XX
        sicher = urllib.parse.quote(pin, safe="")
        inhalt = re.sub(r'^(PIN_[^=]*=\s*)""', lambda m: f'{m.group(1)}"{sicher}"',
                        pfad.read_text(), flags=re.M)  # fmt: skip
        pfad.write_text(inhalt)
    except BaseException:
        pfad.unlink(missing_ok=True)
        raise
    return pfad


def _zugangsnummer(auftrag: Auftrag) -> str:
    text = _befehl(auftrag, "tool", "listusers")
    treffer = re.search(r"Unique Id:\s*(\d+)", text)
    if not treffer:
        raise Hinweis("Der Zugang ist nicht eingerichtet.")
    return treffer.group(1)


def verfahren_lesen(text: str) -> list[dict]:
    """Liest die Ausgabe von ``listitanmodes``."""
    liste = []
    for zeile in text.splitlines():
        treffer = re.match(
            r"\s*-\s*(\d+)\s*\([^)]*\):\s*(.*?)\s*\[(not available|available)\]", zeile
        )
        if treffer:
            liste.append({"nummer": treffer.group(1), "name": treffer.group(2),
                          "verfuegbar": treffer.group(3) == "available"})  # fmt: skip
    return liste


KONTO_VORLAGE = "Konto\t$(uniqueId)\t$(bankcode)\t$(accountnumber)\t$(iban)\t$(typeAsString)"
UMSATZ_VORLAGE = ("$(dateOrValutaDateAsString)\t$(valueAsString)\t$(remoteName)\t$(remoteIban)\t"
                  "$(purposeInOneLine)")  # fmt: skip


def konten_lesen(text: str) -> list[dict]:
    """Liest die Ausgabe von ``listaccs`` mit ``KONTO_VORLAGE``."""
    liste = []
    for zeile in text.splitlines():
        teile = zeile.rstrip("\r\n").split("\t")
        if len(teile) >= 6 and teile[0] == "Konto" and teile[1].isdigit():
            liste.append({"id": teile[1], "blz": teile[2], "nummer": teile[3], "iban": teile[4],
                          "art": teile[5]})  # fmt: skip
    return liste


def umsaetze_lesen(text: str) -> list[dict]:
    """Liest die Ausgabe von ``listtrans`` mit ``UMSATZ_VORLAGE``."""
    liste = []
    for zeile in text.splitlines():
        teile = zeile.rstrip("\r\n").split("\t")
        if len(teile) >= 5 and re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", teile[0]):
            liste.append({"datum": teile[0], "betrag": teile[1], "name": teile[2],
                          "iban": teile[3], "zweck": "\t".join(teile[4:]).strip()})  # fmt: skip
    return liste


def _einrichten(auftrag: Auftrag, d: dict) -> dict:
    """Schritt 1: Zugang anlegen, Bank fragen, welche TAN-Verfahren sie anbietet."""
    shutil.rmtree(auftrag.ordner, ignore_errors=True)
    auftrag.ordner.mkdir(parents=True, mode=0o700)
    auftrag.melden("Lege den Zugang an …")
    argumente = ["adduser", "-t", "pintan", "--context=1", "-b", d["blz"], "-u", d["anmeldename"],
                 "-N", "bintafeln", "--hbciversion=300", "-s", d["adresse"]]  # fmt: skip
    if d.get("kunde"):
        argumente += ["-c", str(d["kunde"])]
    _befehl(auftrag, "tool", *argumente)
    nummer = _zugangsnummer(auftrag)
    pinfile = _pinfile(auftrag, d["pin"])
    try:
        auftrag.melden("Frage die Bank …")
        _befehl(auftrag, "tool", "getbankinfo", "-u", nummer, pinfile=pinfile)
        _befehl(auftrag, "tool", "getitanmodes", "-u", nummer, pinfile=pinfile)
    finally:
        pinfile.unlink(missing_ok=True)
    verfahren = verfahren_lesen(_befehl(auftrag, "tool", "listitanmodes", "-u", nummer))
    if not verfahren:
        raise Hinweis("Die Bank hat kein TAN-Verfahren genannt.")
    return {"verfahren": verfahren}


# --- PayPal über die REST-API (ADR 0207) ----------------------------------------------------
# Kein AqBanking: PayPal bietet die alte Schnittstelle (NVP/SOAP) nicht mehr für neue Zugänge an.
# Client-ID und Secret kommen wie die PIN mit jedem Auftrag und liegen hier nie auf der Platte.
# Es wird nur gelesen (Anmelden, Umsätze, Kontostand).


def _paypal_anfrage(d: dict, pfad: str, token: str = "", daten: bytes | None = None) -> dict:
    """Eine Anfrage an PayPal; Störungen als ``Hinweis`` mit dem, was PayPal dazu sagt – nie mit
    Zugangsdaten."""
    anfrage = urllib.request.Request(  # noqa: S310 – feste Adresse von PayPal
        PAYPAL_ADRESSEN[d["umgebung"]] + pfad, data=daten,
        headers={"Accept": "application/json"}, method="POST" if daten else "GET",
    )  # fmt: skip
    if token:
        anfrage.add_header("Authorization", f"Bearer {token}")
    else:
        roh = f"{d['client_id']}:{d['pin']}".encode()
        anfrage.add_header("Authorization", "Basic " + base64.b64encode(roh).decode())
        anfrage.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(anfrage, timeout=60) as antwort:  # noqa: S310
            return json.loads(antwort.read() or b"{}")
    except urllib.error.HTTPError as fehler:
        try:
            antwort = json.loads(fehler.read() or b"{}")
        except ValueError:
            antwort = {}
        if fehler.code == 401:
            raise Hinweis("PayPal lehnt Client-ID oder Secret ab. Bitte beide prüfen – und ob "
                          "„Live“ oder „Sandbox“ richtig gewählt ist.") from None  # fmt: skip
        if fehler.code == 403:
            raise Hinweis("PayPal erlaubt dieser App den Abruf der Umsätze nicht. Bitte in der "
                          "App bei PayPal „Transaction Search“ einschalten; das kann einige "
                          "Stunden dauern, bis es gilt.") from None  # fmt: skip
        text = antwort.get("message") or antwort.get("error_description") or ""
        raise Hinweis(f"PayPal meldet einen Fehler ({fehler.code}). {str(text)[:200]}".strip()) \
            from None  # fmt: skip
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise Hinweis("PayPal ist nicht erreichbar oder antwortet unverständlich.") from None


def _paypal_token(auftrag: Auftrag, d: dict) -> str:
    auftrag.pruefen()
    antwort = _paypal_anfrage(d, "/v1/oauth2/token", daten=b"grant_type=client_credentials")
    token = antwort.get("access_token")
    if not isinstance(token, str) or not token:
        raise Hinweis("PayPal hat die Anmeldung nicht bestätigt.")
    return token


def _paypal_zeit(tag: dt.date) -> str:
    return f"{tag:%Y-%m-%d}T00:00:00Z"


def _paypal_tag(text: str) -> str:
    """Tag einer Buchung in deutscher Zeit als TT.MM.JJJJ (PayPal nennt Datum mit Zeitzone)."""
    try:
        zeit = dt.datetime.strptime(text[:19] + text[19:].replace(":", ""), "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        try:
            zeit = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return ""
    with contextlib.suppress(Exception):  # ohne Zeitzonendaten bleibt es bei der Zeit von PayPal
        zeit = zeit.astimezone(zoneinfo.ZoneInfo("Europe/Berlin"))
    return f"{zeit:%d.%m.%Y}"


def _paypal_name(zahler: dict) -> str:
    name = zahler.get("payer_name") or {}
    voll = name.get("alternate_full_name") or " ".join(
        t for t in (name.get("given_name"), name.get("surname")) if t
    )
    return str(voll or zahler.get("email_address") or "")[:200]


def _paypal_anschrift(lieferung: dict) -> str:
    """Empfänger und Anschrift der Lieferung in einer Zeile."""
    a = lieferung.get("address") or {}
    ort = " ".join(str(t).strip() for t in (a.get("postal_code"), a.get("city")) if t)
    teile = (lieferung.get("name"), a.get("line1"), a.get("line2"), ort)
    return ", ".join(str(t).strip() for t in teile if t and str(t).strip())[:300]


def _paypal_artikel(warenkorb: dict) -> list[str]:
    """Was gekauft wurde: je Artikel „2 × Name“ (höchstens zehn)."""
    liste = []
    for artikel in (warenkorb.get("item_details") or [])[:10]:
        name = str(artikel.get("item_name") or artikel.get("item_description") or "").strip()
        menge = str(artikel.get("item_quantity") or "").strip()
        if name:
            liste.append(
                (f"{menge} × {name}" if menge and menge not in ("1", "1.0") else name)[:200]
            )
    return liste


def _paypal_angaben(z: dict, info: dict, ausgang: bool) -> dict:
    """Was PayPal sonst noch zur Buchung sagt – als eigene Angaben, nie im Verwendungszweck (an
    ihm erkennt bintafeln eine Buchung wieder): Rechnungsnummer des Händlers und die Buchung, auf
    die sich diese bezieht (so findet die Gegenbuchung ihre Zahlung); bei eigenen Zahlungen dazu
    Lieferanschrift und Artikel. Bei Eingängen bleiben Anschrift und Artikel weg – sie beträfen
    die zahlende Person."""
    angaben = {
        "rechnung": str(info.get("invoice_id") or "").strip()[:100],
        "bezug": str(info.get("paypal_reference_id") or "").strip()[:40],
    }
    if ausgang:
        angaben["lieferung"] = _paypal_anschrift(z.get("shipping_info") or {})
        angaben["artikel"] = _paypal_artikel(z.get("cart_info") or {})
    return {k: v for k, v in angaben.items() if v}


def paypal_umsaetze(zeilen: list) -> list[dict]:
    """Macht aus den Buchungen von PayPal Umsätze: nur abgeschlossene, der Betrag wie gezahlt; die
    Gebühr von PayPal als eigene Zeile, damit der Kontostand stimmt."""
    liste = []
    for z in zeilen:
        info = z.get("transaction_info") or {}
        betrag = (info.get("transaction_amount") or {}).get("value")
        tag = _paypal_tag(str(info.get("transaction_initiation_date") or ""))
        nummer = str(info.get("transaction_id") or "")
        if info.get("transaction_status") != "S" or not betrag or not tag or not nummer:
            continue
        waehrung = (info.get("transaction_amount") or {}).get("currency_code") or "EUR"
        texte = [info.get("transaction_subject"), info.get("transaction_note"),
                 info.get("invoice_id")]  # fmt: skip
        zweck = " · ".join(dict.fromkeys(str(t).strip() for t in texte if t))
        zweck = " · ".join(t for t in (zweck, "" if waehrung == "EUR" else waehrung,
                                       f"PayPal {nummer}") if t)  # fmt: skip
        zahler = z.get("payer_info") or {}
        # Die E-Mail-Adresse als eigene Angabe (für den Vorschlag bei einem neuen Spender) – nicht
        # im Verwendungszweck: An dem erkennt bintafeln eine Buchung wieder.
        liste.append({"datum": tag, "betrag": str(betrag), "iban": "", "zweck": zweck,
                      "name": _paypal_name(zahler),
                      "email": str(zahler.get("email_address") or "")[:254],
                      # Art der Buchung laut PayPal („T0300“): sagt, was eine Gegenbuchung ist
                      "art": str(info.get("transaction_event_code") or "")[:20],
                      "angaben": _paypal_angaben(z, info, str(betrag).startswith("-")),
                      })  # fmt: skip
        gebuehr = (info.get("fee_amount") or {}).get("value")
        if gebuehr and float(gebuehr):
            liste.append({"datum": tag, "betrag": str(gebuehr), "name": "PayPal", "iban": "",
                          "zweck": f"Gebühr zu PayPal {nummer}"})  # fmt: skip
    return liste


def _paypal_abrufen(auftrag: Auftrag, d: dict) -> dict:
    """Umsätze ab einem Tag in Abschnitten von höchstens 31 Tagen, dazu der Kontostand."""
    token = _paypal_token(auftrag, d)
    von, heute = dt.datetime.strptime(d["ab"], "%Y%m%d").date(), dt.date.today()
    zeilen: list = []
    while von <= heute:
        bis = min(von + dt.timedelta(days=PAYPAL_TAGE - 1), heute)
        auftrag.melden(f"Hole Umsätze vom {von:%d.%m.%Y} bis {bis:%d.%m.%Y} …")
        seite, seiten = 1, 1
        while seite <= seiten:
            auftrag.pruefen()
            frage = urllib.parse.urlencode({
                "start_date": _paypal_zeit(von), "end_date": _paypal_zeit(bis + dt.timedelta(1)),
                "fields": "transaction_info,payer_info,shipping_info,cart_info",
                "page_size": 500, "page": seite,
            })  # fmt: skip
            antwort = _paypal_anfrage(d, f"/v1/reporting/transactions?{frage}", token)
            zeilen += antwort.get("transaction_details") or []
            seiten = min(int(antwort.get("total_pages") or 1), 200)
            seite += 1
        von = bis + dt.timedelta(days=1)
    umsaetze = paypal_umsaetze(zeilen)
    auftrag.melden(f"{len(umsaetze)} Umsätze von PayPal erhalten.")
    salden = {}
    try:
        antwort = _paypal_anfrage(d, "/v1/reporting/balances?currency_code=EUR", token)
        stand = (antwort.get("balances") or [{}])[0].get("total_balance", {}).get("value")
        if stand:
            salden[d["konten"][0]] = {"datum": f"{heute:%d.%m.%Y}", "betrag": str(stand)}
    except Hinweis:
        auftrag.melden("Kontostand von PayPal nicht erhalten.")
    return {"umsaetze": {d["konten"][0]: umsaetze}, "salden": salden}


def _paypal(auftrag: Auftrag, d: dict) -> dict:
    """PayPal-Zugang verbinden = Verbindung testen: anmelden und prüfen, ob die App die Umsätze
    lesen darf. Gespeichert wird hier nichts; ein alter Ordner dieses Zugangs wird entfernt."""
    shutil.rmtree(auftrag.ordner, ignore_errors=True)
    auftrag.melden("Melde mich bei PayPal an …")
    token = _paypal_token(auftrag, d)
    auftrag.melden("Anmeldung bestätigt. Prüfe, ob die Umsätze lesbar sind …")
    heute = dt.date.today()
    frage = urllib.parse.urlencode({
        "start_date": _paypal_zeit(heute - dt.timedelta(days=1)),
        "end_date": _paypal_zeit(heute + dt.timedelta(days=1)),
        "fields": "transaction_info", "page_size": 1,
    })  # fmt: skip
    _paypal_anfrage(d, f"/v1/reporting/transactions?{frage}", token)
    auftrag.melden("PayPal erlaubt den Abruf der Umsätze.")
    return {"konten": [{"id": PAYPAL_KONTO, "blz": "PAYPAL", "nummer": "PayPal", "iban": "",
                        "art": "paypal"}]}  # fmt: skip


def _konten(auftrag: Auftrag, d: dict) -> dict:
    """Schritt 2: TAN-Verfahren setzen, anmelden (Freigabe in der App), Konten holen."""
    nummer = _zugangsnummer(auftrag)
    _befehl(auftrag, "tool", "setitanmode", "-u", nummer, "-m", d["verfahren"])
    pinfile = _pinfile(auftrag, d["pin"])
    try:
        auftrag.melden("Melde das Gerät bei der Bank an …")
        _befehl(auftrag, "tool", "getsysid", "-u", nummer, pinfile=pinfile)
        auftrag.melden("Hole die Konten …")
        _befehl(auftrag, "tool", "getaccounts", "-u", nummer, pinfile=pinfile)
        with contextlib.suppress(Hinweis):  # die IBAN je Konto; nicht jede Bank bietet das an
            _befehl(auftrag, "tool", "getaccsepa", "-u", nummer, pinfile=pinfile)
        konten = konten_lesen(_befehl(auftrag, "cli", "listaccs", "-T", KONTO_VORLAGE))
        # Umsätze im neueren Format (CAMT) anfragen, wo die Bank es anbietet; sonst nimmt
        # AqBanking von selbst das ältere. Wirksam wird das erst nach erneutem Holen der Konten.
        for konto in konten:
            _befehl(
                auftrag, "tool", "addaccountflags", "-a", konto["id"], "-f", "preferCamtDownload"
            )
        _befehl(auftrag, "tool", "getaccounts", "-u", nummer, pinfile=pinfile)
    finally:
        pinfile.unlink(missing_ok=True)
    if not konten:
        raise Hinweis("Die Bank hat kein Konto genannt.")
    return {"konten": konten}


SALDO_VORLAGE = "$(dateAsString)\t$(valueAsString)"


def saldo_lesen(text: str) -> dict | None:
    """Liest die Ausgabe von ``listbal`` mit ``SALDO_VORLAGE``; der letzte Stand gilt."""
    zeilen = [z.split("\t") for z in text.splitlines() if "\t" in z]
    return {"datum": zeilen[-1][0].strip(), "betrag": zeilen[-1][1].strip()} if zeilen else None


def _saldo(auftrag: Auftrag, konto: str, ordner: Path, pinfile: Path) -> dict | None:
    """Fragt den Kontostand ab. Liefert die Bank ihn nicht (oder nur gegen eine Freigabe, die
    gerade niemand geben kann), geht es ohne weiter – die Umsätze sind schon da."""
    datei = ordner / f"{konto}-saldo.ctx"
    try:
        _befehl(auftrag, "cli", "request", "--balance", f"--aid={konto}", "-c", str(datei),
                pinfile=pinfile)  # fmt: skip
        saldo = saldo_lesen(_befehl(auftrag, "cli", "listbal", "-c", str(datei), "-T",
                                    SALDO_VORLAGE))  # fmt: skip
    except (Hinweis, FreigabeNoetig):
        saldo = None
    auftrag.melden("Kontostand erhalten." if saldo else "Kontostand von der Bank nicht erhalten.",
                   "laeuft")  # fmt: skip
    return saldo


def _abrufen(auftrag: Auftrag, d: dict) -> dict:
    """Holt die Umsätze der gewählten Konten ab einem Tag."""
    if d.get("paypal"):
        return _paypal_abrufen(auftrag, d)
    _zugangsnummer(auftrag)
    bekannt = {
        k["id"] for k in konten_lesen(_befehl(auftrag, "cli", "listaccs", "-T", KONTO_VORLAGE))
    }
    umsaetze, salden = {}, {}
    pinfile = _pinfile(auftrag, d["pin"])
    ordner = Path(tempfile.mkdtemp(prefix="bank-"))
    try:
        for konto in d["konten"]:
            if konto not in bekannt:
                raise Hinweis("Ein gewähltes Konto gibt es bei diesem Zugang nicht mehr.")
            nr = d["konten"].index(konto) + 1
            auftrag.melden(f"Hole Umsätze (Konto {nr} von {len(d['konten'])}) …")
            datei = ordner / f"{konto}.ctx"
            _befehl(auftrag, "cli", "request", "--transactions", f"--aid={konto}",
                    f"--fromdate={d['ab']}", "-c", str(datei), pinfile=pinfile)  # fmt: skip
            # nur gebuchte Umsätze: Vorgemerkte kämen sonst nach der Buchung ein zweites Mal
            text = _befehl(auftrag, "cli", "listtrans", "-tt", "statement", "-c", str(datei),
                           "-T", UMSATZ_VORLAGE)  # fmt: skip
            umsaetze[konto] = umsaetze_lesen(text)
            auftrag.melden(f"{len(umsaetze[konto])} Umsätze von der Bank erhalten.")
            saldo = _saldo(auftrag, konto, ordner, pinfile)
            if saldo:
                salden[konto] = saldo
    finally:
        pinfile.unlink(missing_ok=True)
        shutil.rmtree(ordner, ignore_errors=True)
    return {"umsaetze": umsaetze, "salden": salden}


LASTSCHRIFT_KOPF = ["localBic", "localIban", "remoteBic", "remoteIban", "date", "value/value",
                   "value/currency", "localName", "remoteName", "creditorSchemeId", "mandateId",
                   "mandateDate", "mandateDebitorName", "sequence", "purpose[0]", "purpose[1]",
                   "purpose[2]", "purpose[3]"]  # fmt: skip


def _lastschriften(auftrag: Auftrag, d: dict) -> dict:
    """Reicht die Lastschriften als eine Sammellastschrift ein (aqbanking-cli sepadebitnotes,
    Profil „sepadebitnotes“)."""
    _zugangsnummer(auftrag)
    bekannt = {
        k["id"] for k in konten_lesen(_befehl(auftrag, "cli", "listaccs", "-T", KONTO_VORLAGE))
    }
    if d["konto"] not in bekannt:
        raise Hinweis("Das gewählte Konto gibt es bei diesem Zugang nicht mehr.")
    faellig = f"{d['faellig'][:4]}/{d['faellig'][4:6]}/{d['faellig'][6:]}"
    zeilen = [LASTSCHRIFT_KOPF]
    for p in d["posten"]:
        datum = f"{p['mandat_datum'][:4]}/{p['mandat_datum'][4:6]}/{p['mandat_datum'][6:]}"
        zeilen.append(["", "", "", p["iban"], faellig, p["betrag"], "EUR", d["name"], p["name"],
                       d["glaeubiger"], p["mandat"], datum, p["name"], p["folge"],
                       p["zweck"][:35], p["zweck"][35:70], p["zweck"][70:105],
                       p["zweck"][105:140]])  # fmt: skip
    pinfile = _pinfile(auftrag, d["pin"])
    ordner = Path(tempfile.mkdtemp(prefix="bank-"))
    try:
        datei = ordner / "lastschriften.csv"
        datei.write_text("\n".join(";".join(f'"{w}"' for w in z) for z in zeilen) + "\n")
        auftrag.melden(f"Reiche {len(d['posten'])} Lastschriften ein …")
        ausgabe = _befehl(auftrag, "cli", "sepadebitnotes", f"--aid={d['konto']}", "-f",
                          str(datei), "--importer=csv", "--profile=sepadebitnotes", "-c",
                          str(ordner / "ergebnis.ctx"), pinfile=pinfile)  # fmt: skip
        stand = _lastschrift_stand(auftrag, ausgabe, ordner / "ergebnis.ctx")
    finally:
        pinfile.unlink(missing_ok=True)
        shutil.rmtree(ordner, ignore_errors=True)
    return {"eingereicht": len(d["posten"])} | stand


# Meldungen der Bank, wie AqBanking sie ausgibt („HBCI: 9210 - …“); 9xxx heißt abgelehnt
BANKMELDUNG = re.compile(r"HBCI:\s*(\d{4})\s*-\s*([^\r\n]+)")
# Fehler, die AqBanking selbst meldet, bevor es den Auftrag schickt („ERROR: Job not supported
# with this account.“) – das Programm endet dabei nicht immer mit einem Fehler
PROGRAMMFEHLER = re.compile(r"^ERROR:\s*([^\r\n]+)", re.MULTILINE)
# AqBanking prüft die Vorlaufzeit der Bank selbst und schickt sonst nichts
VORLAUF = re.compile(r"Minimum setup time violated.*?(?:at least|min=)\s*(\d+)", re.DOTALL)
NACHLAUF = re.compile(r"Maximum setup time violated.*?(?:at most|max=)\s*(\d+)", re.DOTALL)


def _nicht_gesendet(ausgabe: str) -> str:
    """Warum AqBanking den Auftrag nicht geschickt hat – verständlich, sonst die letzten Zeilen."""
    if treffer := VORLAUF.search(ausgabe):
        return (f"Fälligkeit zu nah: die Bank braucht mindestens {treffer.group(1)} Tage Vorlauf. "
                "Bitte einen neuen Lauf mit einem späteren Fälligkeitstag anlegen")  # fmt: skip
    if treffer := NACHLAUF.search(ausgabe):
        return (f"Fälligkeit zu weit entfernt: höchstens {treffer.group(1)} Tage im Voraus. Bitte "
                "einen neuen Lauf mit einem früheren Fälligkeitstag anlegen")  # fmt: skip
    if "not supported" in ausgabe:
        return "Lastschriften sind mit diesem Konto laut Bank nicht möglich"
    if "violates limits" in ausgabe:
        return "die Angaben passen nicht zu den Vorgaben der Bank (Namen, Zweck oder Betrag)"
    zeilen = [z.strip() for z in ausgabe.splitlines() if z.strip()]
    return ohne_nummern(" ".join(zeilen[-3:]))[:300] or "ohne Begründung"


ANGENOMMEN = {"accepted", "pending", "sending", "autoReconciled", "manuallyReconciled"}


def _lastschrift_stand(auftrag: Auftrag, ausgabe: str, ctx: Path) -> dict:
    """Was die Bank zur eingereichten Lastschrift sagt. AqBanking endet auch ohne Fehler, wenn die
    Bank den Auftrag selbst ablehnt – entscheidend ist der Stand des Auftrags in der Ergebnisdatei
    und die Meldung der Bank. Abgelehnt → ``Hinweis``; nicht zu erkennen → ``bestaetigt`` falsch
    (nie ein Fehler: der Auftrag kann angekommen sein, ein zweites Einreichen zöge doppelt ein)."""
    meldungen = [(code, text.strip()) for code, text in BANKMELDUNG.findall(ausgabe)]
    fehler = [f"{code} {text}" for code, text in meldungen if code.startswith("9")]
    staende = []
    gelesen = False  # die Ergebnisdatei ließ sich lesen
    if ctx.exists():
        try:
            liste = _befehl(auftrag, "cli", "listtrans", "-tt", "debitnote", "-c", str(ctx),
                            "-T", "Auftrag\t$(status)")  # fmt: skip
            staende = [z.split("\t", 1)[1].strip() for z in liste.splitlines()
                       if z.startswith("Auftrag\t")]  # fmt: skip
            gelesen = True
        except Hinweis:
            staende = []
    grund = ohne_nummern("; ".join(fehler))
    programm = [t.strip() for t in PROGRAMMFEHLER.findall(ausgabe)]
    if programm and not any(s in ANGENOMMEN for s in staende):
        text = ohne_nummern("; ".join(programm))
        raise Hinweis(f"Die Lastschrift ging nicht an die Bank ({text}).")
    if gelesen and not staende and not meldungen:
        # AqBanking hat den Auftrag schon vor dem Senden verworfen (z. B. Fälligkeit zu nah): Er
        # steht nicht in der Ergebnisdatei, und die Bank hat nichts geantwortet – es gab keine
        # Verbindung, also auch keine Freigabe in der App.
        raise Hinweis(f"Die Lastschrift ging nicht an die Bank ({_nicht_gesendet(ausgabe)}).")
    if "rejected" in staende:
        raise Hinweis(f"Die Bank hat die Lastschrift abgelehnt ({grund or 'ohne Begründung'}).")
    if staende and all(s in ANGENOMMEN for s in staende):
        return {"bestaetigt": True, "hinweis": ""}
    hinweis = ("Die Bank hat den Eingang nicht ausdrücklich bestätigt – bitte im Online-Banking "
               "nachsehen, bevor der Lauf noch einmal eingereicht wird.")  # fmt: skip
    if grund:
        hinweis += f" Meldung der Bank: {grund}"
    return {"bestaetigt": False, "hinweis": hinweis}


ARTEN = {"einrichten": _einrichten, "konten": _konten, "abrufen": _abrufen, "paypal": _paypal,
         "lastschriften": _lastschriften}  # fmt: skip


def ablauf(auftrag: Auftrag, d: dict):
    try:
        ergebnis = ARTEN[auftrag.art](auftrag, d)
        auftrag.ergebnis = ergebnis
        auftrag.melden("Fertig.", "fertig")
    except Abbruch:
        auftrag.melden("Abgebrochen.", "frei")
    except FreigabeNoetig:
        auftrag.fehler = "Die Bank verlangt eine Freigabe in der Banking-App."
        auftrag.melden("Freigabe nötig.", "freigabe_noetig")
    except Hinweis as fehler:
        auftrag.fehler = str(fehler)
        auftrag.melden("Fehlgeschlagen.", "fehler")
    except Exception as fehler:  # nie Zugangsdaten in der Meldung
        auftrag.fehler = f"Unerwarteter Fehler ({type(fehler).__name__})."
        auftrag.melden("Fehlgeschlagen.", "fehler")
    finally:
        d.clear()


PFLICHT = {
    "einrichten": ("blz", "adresse", "anmeldename", "pin"),
    "konten": ("verfahren", "pin"),
    "abrufen": ("konten", "ab", "pin"),
    "paypal": ("client_id", "umgebung", "pin"),
    "lastschriften": ("konto", "posten", "glaeubiger", "faellig", "name", "pin"),
}
# Client-ID und Secret von PayPal: Buchstaben, Ziffern, Binde- und Unterstrich
API_ANGABE = re.compile(r"[A-Za-z0-9_-]{10,200}")


def _paypal_pruefen(d: dict) -> str:
    if d.get("umgebung") not in PAYPAL_ADRESSEN:
        return "Bitte „Live“ oder „Sandbox“ wählen."
    if not all(isinstance(d.get(f), str) and API_ANGABE.fullmatch(d[f])
               for f in ("client_id", "pin")):  # fmt: skip
        return "Client-ID oder Secret von PayPal sind ungültig."
    return ""


# Was in eine Lastschrift darf: nur SEPA-Zeichen, keine Anführungszeichen oder Semikolons (die
# Datei für AqBanking ist eine CSV mit „;“ und „"“)
SEPA_TEXT = re.compile(r"[A-Za-z0-9+?/\-:().,' ]*")


def _lastschriften_pruefen(d: dict) -> str:
    d["konto"] = str(d["konto"])
    if not re.fullmatch(r"\d{1,9}", d["konto"]):
        return "Das Konto ist ungültig."
    if not re.fullmatch(r"\d{8}", str(d["faellig"])):
        return "Das Fälligkeitsdatum ist ungültig."
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{3}[A-Z0-9]{1,28}", str(d["glaeubiger"])):
        return "Die Gläubiger-ID ist ungültig."
    if not SEPA_TEXT.fullmatch(str(d["name"])) or len(str(d["name"])) > 70:
        return "Der Name des Kontos ist ungültig."
    posten = d["posten"]
    if not isinstance(posten, list) or not 1 <= len(posten) <= 1000:
        return "Die Lastschriften sind ungültig."
    for p in posten:
        if not isinstance(p, dict):
            return "Die Lastschriften sind ungültig."
        p = {k: str(p.get(k, "")) for k in ("name", "iban", "betrag", "mandat", "mandat_datum",
                                            "zweck", "folge")}  # fmt: skip
        if not (re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", p["iban"])
                and re.fullmatch(r"\d{1,7}\.\d{2}", p["betrag"]) and p["betrag"] != "0.00"
                and re.fullmatch(r"\d{8}", p["mandat_datum"])
                and p["folge"] in ("first", "following", "once")
                and p["name"] and len(p["name"]) <= 70 and SEPA_TEXT.fullmatch(p["name"])
                and p["mandat"] and len(p["mandat"]) <= 35 and SEPA_TEXT.fullmatch(p["mandat"])
                and len(p["zweck"]) <= 140 and SEPA_TEXT.fullmatch(p["zweck"])):  # fmt: skip
            return "Eine Lastschrift ist ungültig (IBAN, Betrag, Mandat oder Text)."
    d["posten"] = [{k: str(p.get(k, "")) for k in ("name", "iban", "betrag", "mandat",
                                                   "mandat_datum", "zweck", "folge")}
                   for p in posten]  # fmt: skip
    return ""


def _pruefen(art: str, d: dict) -> str:
    """Prüft die Angaben eines Auftrags; liefert eine Fehlermeldung oder ''."""
    fehlt = [f for f in PFLICHT[art] if not d.get(f)]
    if fehlt:
        return f"Es fehlt: {', '.join(fehlt)}"
    # Alles, was als Argument an AqBanking geht, darf nicht wie eine Option aussehen
    if art == "einrichten":
        if not re.fullmatch(r"\d{8}", str(d["blz"])):
            return "Die Bankleitzahl hat acht Ziffern."
        adresse = str(d["adresse"])
        if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?", adresse) or (
            NUR_HTTPS and not adresse.startswith("https://")
        ):
            return "Die Adresse der Bank muss mit https:// beginnen."
        if not re.fullmatch(r"[^\s-][^\s]{0,63}", str(d["anmeldename"])):
            return "Der Anmeldename ist ungültig."
        if d.get("kunde") and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", str(d["kunde"])):
            return "Die Kundennummer ist ungültig."
    if art == "paypal" or (art == "abrufen" and d.get("paypal")):
        fehler = _paypal_pruefen(d)
        if fehler:
            return fehler
    if art == "konten" and not re.fullmatch(r"\d{1,6}", str(d["verfahren"])):
        return "Das TAN-Verfahren ist ungültig."
    if art == "abrufen":
        konten = d["konten"]
        if not isinstance(konten, list) or not all(
            re.fullmatch(r"\d{1,9}", str(k)) for k in konten
        ):
            return "Die Konten sind ungültig."
        d["konten"] = [str(k) for k in konten]
        if not re.fullmatch(r"\d{8}", str(d["ab"])):
            return "Das Datum ist ungültig."
    if art == "lastschriften":
        fehler = _lastschriften_pruefen(d)
        if fehler:
            return fehler
    if not isinstance(d["pin"], str) or len(d["pin"]) > 100 or "\n" in d["pin"]:
        return "Die PIN ist ungültig."
    return ""


def starten(art: str, d: dict) -> tuple[Auftrag | None, str]:
    """Nimmt einen Auftrag an; liefert den Auftrag oder eine Fehlermeldung."""
    kennung = str(d.pop("kennung", ""))
    if not KENNUNG.fullmatch(kennung):
        return None, "Die Kennung des Zugangs fehlt oder ist ungültig."
    fehler = _pruefen(art, d)
    if fehler:
        return None, fehler
    auftrag = auftrag_fuer(kennung)
    with auftrag.sperre:
        if auftrag.stand in AKTIV:
            return None, "Für diesen Zugang läuft schon ein Auftrag."
        auftrag.art, auftrag.fehler, auftrag.ergebnis = art, "", {}
        auftrag.abbrechen, auftrag.allein = False, bool(d.pop("allein", False))
        auftrag.freigabe.clear()
        auftrag.verlauf = []
        auftrag.beginn, auftrag.gewartet = time.monotonic(), 0.0
        auftrag.melden("Starte …", "laeuft")
    threading.Thread(target=ablauf, args=(auftrag, dict(d)), daemon=True).start()
    return auftrag, ""


class Anfrage(BaseHTTPRequestHandler):
    schluessel = ""

    def log_message(self, *args):  # keine Zugriffe protokollieren
        pass

    def _antwort(self, status: int, daten: dict):
        inhalt = json.dumps(daten).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(inhalt)))
        self.end_headers()
        self.wfile.write(inhalt)

    def _erlaubt(self) -> bool:
        gesendet = self.headers.get("X-Bank-Schluessel", "")
        if self.schluessel and hmac.compare_digest(gesendet.encode(), self.schluessel.encode()):
            return True
        self._antwort(403, {"fehler": "Schlüssel fehlt oder ist falsch."})
        return False

    def _daten(self) -> dict:
        laenge = int(self.headers.get("Content-Length") or 0)
        try:
            daten = json.loads(self.rfile.read(laenge) or b"{}") if laenge <= 65536 else {}
        except ValueError:
            daten = {}
        return daten if isinstance(daten, dict) else {}

    def do_GET(self):
        self._antwort(404, {"fehler": "Unbekannt."})

    def do_POST(self):
        if not self._erlaubt():
            return None
        d = self._daten()
        art = self.path.strip("/")
        if art in ARTEN:
            auftrag, fehler = starten(art, d)
            if fehler:
                return self._antwort(409, {"fehler": fehler})
            return self._antwort(200, auftrag.als_json())
        kennung = str(d.get("kennung", ""))
        if not KENNUNG.fullmatch(kennung):
            return self._antwort(
                400, {"fehler": "Die Kennung des Zugangs fehlt oder ist ungültig."}
            )
        a = auftrag_fuer(kennung)
        if art == "stand":
            return self._antwort(200, a.als_json())
        if art == "freigegeben":
            if a.stand != "warte_auf_freigabe":
                return self._antwort(400, {"fehler": "Es wird gerade keine Freigabe erwartet."})
            a.freigabe.set()
            return self._antwort(200, a.als_json())
        if art == "abbrechen":
            if a.stand in AKTIV:
                a.abbrechen = True
            return self._antwort(200, a.als_json())
        if art == "fertig":  # Ergebnis abgeholt: aus dem Arbeitsspeicher nehmen
            with a.sperre:
                if a.stand not in AKTIV:
                    a.stand, a.schritt, a.fehler, a.ergebnis = "frei", "", "", {}
                    a.verlauf = []
            return self._antwort(200, a.als_json())
        if art == "loeschen":  # Zugang entfernen: Einstellungen von AqBanking löschen
            with a.sperre:
                if a.stand in AKTIV:
                    return self._antwort(409, {"fehler": "Für diesen Zugang läuft ein Auftrag."})
                shutil.rmtree(a.ordner, ignore_errors=True)
                a.stand, a.schritt, a.fehler, a.ergebnis = "frei", "", "", {}
                a.verlauf = []
            return self._antwort(200, a.als_json())
        return self._antwort(404, {"fehler": "Unbekannt."})


def main():
    Anfrage.schluessel = os.environ.get("BANK_SCHLUESSEL", "")
    if len(Anfrage.schluessel) < 20:
        raise SystemExit(
            "BINTAFELN_BANK_SCHLUESSEL fehlt in der .env oder ist kürzer als 20 Zeichen."
        )
    DATEN.mkdir(parents=True, exist_ok=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Anfrage).serve_forever()  # noqa: S104 – nur im Compose-Netz


if __name__ == "__main__":
    main()
