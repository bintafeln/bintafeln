"""Dienst „bank“: holt Kontoumsätze mit AqBanking (FinTS/HBCI, PIN/TAN) bei der Bank ab (ADR 0186),
PayPal über den PayPal-Zugang von AqBanking (AqPaypal, API-Zugangsdaten; ADR 0200).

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

import contextlib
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

PORT = 8701
DATEN = Path(os.environ.get("BANK_DATEN", "/daten"))
# Namen der Programme; Tests ersetzen sie durch nachgebaute
PROGRAMME = {"tool": "aqhbci-tool4", "cli": "aqbanking-cli", "paypal": "aqpaypal-tool"}
PAYPAL_NUTZER = "bintafeln"  # Name des Zugangs in AqPaypal (je Ordner nur einer)
NUR_HTTPS = True  # Tests schalten das ab

# Wartezeiten in Sekunden; Tests setzen sie herunter
ZEITEN = {
    "freigabe": 300,  # so lange wartet der Dienst auf die Freigabe in der Banking-App
    "stille": 180,  # so lange darf ein Befehl nichts ausgeben, bevor er als hängend gilt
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
    kennwort: str = "",
) -> str:
    """Führt einen Befehl von AqBanking aus und liefert seine Ausgabe.

    Der Befehl läuft an einem Pseudo-Terminal, damit Rückfragen sichtbar werden: Die Frage nach
    der Freigabe in der App wird erst beantwortet, wenn bintafeln die Freigabe meldet. Jede
    andere Rückfrage beendet den Befehl mit einer Störung. ``kennwort`` beantwortet die Frage nach
    dem Kennwort, mit dem AqPaypal die API-Zugangsdaten verschlüsselt (beim Anlegen zweimal)."""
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
    text, beantwortet, zuletzt, kennwortfrage = "", 0, time.monotonic(), False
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
            offen = text[beantwortet:]
            kennwortfrage = kennwortfrage or "Enter Password" in offen
            if kennwortfrage and re.search(r"(Input|Again):\s*$", offen):
                if not kennwort:
                    raise Hinweis("Unerwartete Frage nach einem Kennwort.")
                beantwortet = len(text)
                os.write(haupt, kennwort.encode() + b"\n")
                zuletzt = time.monotonic()
                continue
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
                ende = time.monotonic() + ZEITEN["freigabe"]
                while not auftrag.freigabe.wait(0.2):
                    if auftrag.abbrechen or time.monotonic() > ende:
                        os.write(haupt, b"2\n")
                        if auftrag.abbrechen:
                            raise Abbruch
                        raise Hinweis("Die Freigabe in der Banking-App kam nicht rechtzeitig.")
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
        if kennwort:  # falls das Terminal die Eingabe zeigt
            text = text.replace(kennwort, "…")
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
        sicher = quote(pin, safe="")
        inhalt = re.sub(r'^(PIN_[^=]*=\s*)""', lambda m: f'{m.group(1)}"{sicher}"',
                        pfad.read_text(), flags=re.M)  # fmt: skip
        pfad.write_text(inhalt)
    except BaseException:
        pfad.unlink(missing_ok=True)
        raise
    return pfad


def _paypal_pinfile(auftrag: Auftrag, schluessel: str) -> Path:
    """Das Kennwort für die verschlüsselten API-Zugangsdaten, so wie AqPaypal es erfragt."""
    ordner = Path("/dev/shm") if Path("/dev/shm").is_dir() else None  # noqa: S108 – Arbeitsspeicher
    fd, name = tempfile.mkstemp(prefix="bank-", dir=ordner)
    os.close(fd)
    pfad = Path(name)
    pfad.chmod(0o600)
    datei = auftrag.ordner.resolve() / "backends" / "aqpaypal" / "data" / f"{PAYPAL_NUTZER}.sec"
    pfad.write_text(f'PASSWORD_{quote(str(datei), safe="")} = "{quote(schluessel, safe="")}"\n')
    return pfad


def _zugangsnummer(auftrag: Auftrag, programm: str = "tool") -> str:
    text = _befehl(auftrag, programm, "listusers")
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


def _paypal(auftrag: Auftrag, d: dict) -> dict:
    """PayPal-Zugang anlegen: API-Zugangsdaten verschlüsselt (mit dem Schlüssel, den bintafeln
    mitschickt) bei AqPaypal ablegen und das PayPal-Konto nennen."""
    shutil.rmtree(auftrag.ordner, ignore_errors=True)
    auftrag.ordner.mkdir(parents=True, mode=0o700)
    auftrag.melden("Lege den PayPal-Zugang an …")
    _befehl(auftrag, "paypal", "adduser", "-u", PAYPAL_NUTZER, "-N", "bintafeln",
            "-U", d["api_benutzer"], "-P", d["api_passwort"], "-S", d["signatur"],
            kennwort=d["pin"])  # fmt: skip
    _zugangsnummer(auftrag, "paypal")
    konten = konten_lesen(_befehl(auftrag, "cli", "listaccs", "-T", KONTO_VORLAGE))
    if not konten:
        raise Hinweis("AqBanking hat kein PayPal-Konto angelegt.")
    return {"konten": konten[:1]}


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
    paypal = bool(d.get("paypal"))
    _zugangsnummer(auftrag, "paypal" if paypal else "tool")
    bekannt = {
        k["id"] for k in konten_lesen(_befehl(auftrag, "cli", "listaccs", "-T", KONTO_VORLAGE))
    }
    umsaetze, salden = {}, {}
    pinfile = _paypal_pinfile(auftrag, d["pin"]) if paypal else _pinfile(auftrag, d["pin"])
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
        _befehl(auftrag, "cli", "sepadebitnotes", f"--aid={d['konto']}", "-f", str(datei),
                "--importer=csv", "--profile=sepadebitnotes", "-c", str(ordner / "ergebnis.ctx"),
                pinfile=pinfile)  # fmt: skip
    finally:
        pinfile.unlink(missing_ok=True)
        shutil.rmtree(ordner, ignore_errors=True)
    return {"eingereicht": len(d["posten"])}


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
    "paypal": ("api_benutzer", "api_passwort", "signatur", "pin"),
    "lastschriften": ("konto", "posten", "glaeubiger", "faellig", "name", "pin"),
}
# API-Zugangsdaten von PayPal: Benutzername wie „name_api1.example.org“, Passwort und Signatur aus
# Buchstaben, Ziffern und wenigen Zeichen; nie etwas, das wie eine Option aussieht
API_ANGABE = re.compile(r"[A-Za-z0-9_.@+][A-Za-z0-9_.@+=/-]{0,199}")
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
    if art == "paypal" and not all(
        isinstance(d[f], str) and API_ANGABE.fullmatch(d[f])
        for f in ("api_benutzer", "api_passwort", "signatur")
    ):
        return "Die API-Zugangsdaten von PayPal sind ungültig."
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
