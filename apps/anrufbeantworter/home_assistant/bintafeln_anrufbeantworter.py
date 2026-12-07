"""bintafeln – Nachrichten vom Anrufbeantworter der Fritzbox an bintafeln schicken (ADR 0261).

Läuft in Home Assistant (shell_command), nur mit der Standardbibliothek von Python. Die Angaben
stehen in der Datei bintafeln_anrufbeantworter.ini daneben (Vorlage in bintafeln unter
„Post → Einstellungen → Anrufbeantworter einrichten“). Die Verbindung geht nur von hier nach
außen: bintafeln ruft die Fritzbox nie auf.

Ablauf: Liste der Nachrichten über TR-064 (X_AVM-DE_TAM, GetMessageList) holen, an bintafeln
melden; bintafeln antwortet mit den Nachrichten, deren Aufnahme noch fehlt, die werden einzeln
von der Fritzbox geladen und hochgeladen.
"""

import configparser
import json
import sys
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

DIENST = "urn:dslforum-org:service:X_AVM-DE_TAM:1"
STEUERUNG = "/upnp/control/x_tam"
KOPF = "X-Bintafeln-Schluessel"
WARTEN = 30  # Sekunden je Anfrage


def _soap(cfg, aktion, argumente):
    koerper = "".join(f"<{k}>{v}</{k}>" for k, v in argumente.items())
    daten = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
        f'<u:{aktion} xmlns:u="{DIENST}">{koerper}</u:{aktion}></s:Body></s:Envelope>'
    ).encode()
    adresse = cfg["fritzbox"]["adresse"].rstrip("/")
    passwoerter = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    passwoerter.add_password(
        None, adresse, cfg["fritzbox"]["benutzer"], cfg["fritzbox"]["passwort"]
    )
    oeffner = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(passwoerter))
    anfrage = urllib.request.Request(  # noqa: S310 – Adresse aus der eigenen .ini
        adresse + STEUERUNG,
        data=daten,
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": f"{DIENST}#{aktion}",
        },
    )
    with oeffner.open(anfrage, timeout=WARTEN) as antwort:
        return ET.fromstring(antwort.read())  # noqa: S314 – Antwort der eigenen Fritzbox


def _wert(element, name):
    for e in element.iter():
        if e.tag.split("}")[-1] == name:
            return (e.text or "").strip()
    return ""


def nachrichten(cfg):
    """Alle Nachrichten der eingestellten Anrufbeantworter: (Angaben, Adresse der Aufnahme)."""
    ergebnis = []
    for ab in cfg["fritzbox"].get("anrufbeantworter", "0").split(","):
        liste_url = _wert(_soap(cfg, "GetMessageList", {"NewIndex": ab.strip()}), "NewURL")
        if not liste_url:
            continue
        teile = urllib.parse.urlsplit(liste_url)
        sid = urllib.parse.parse_qs(teile.query).get("sid", [""])[0]
        with urllib.request.urlopen(liste_url, timeout=WARTEN) as antwort:  # noqa: S310
            wurzel = ET.fromstring(antwort.read())  # noqa: S314 – von der eigenen Fritzbox
        for m in wurzel.iter("Message"):
            pfad = _wert(m, "Path")
            aufnahme = ""
            if pfad:
                trenner = "&" if "?" in pfad else "?"
                aufnahme = f"{teile.scheme}://{teile.netloc}{pfad}{trenner}sid={sid}"
            ergebnis.append(
                (
                    {
                        "anrufbeantworter": _wert(m, "Tam") or ab.strip(),
                        "datum": _wert(m, "Date"),
                        "nummer": _wert(m, "Number"),
                        "name": _wert(m, "Name"),
                        "angerufen": _wert(m, "Called"),
                        "dauer": _wert(m, "Duration"),
                    },
                    aufnahme,
                )
            )
    return ergebnis


def _bintafeln(cfg, pfad, daten, art):
    adresse = cfg["bintafeln"]["adresse"].rstrip("/") + pfad
    anfrage = urllib.request.Request(  # noqa: S310 – Adresse aus der eigenen .ini
        adresse,
        data=daten,
        headers={
            "Content-Type": art,
            KOPF: cfg["bintafeln"]["schluessel"],
        },
    )
    with urllib.request.urlopen(anfrage, timeout=WARTEN) as antwort:  # noqa: S310
        return json.loads(antwort.read() or b"{}")


def _mehrteilig(felder, datei):
    grenze = uuid.uuid4().hex
    teile = []
    for name, wert in felder.items():
        teile.append(
            f'--{grenze}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{wert}\r\n".encode()
        )
    teile.append(
        f'--{grenze}\r\nContent-Disposition: form-data; name="aufnahme"; '
        'filename="aufnahme"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
        + datei
        + b"\r\n"
    )
    teile.append(f"--{grenze}--\r\n".encode())
    return b"".join(teile), f"multipart/form-data; boundary={grenze}"


def main(ini):
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read(ini, encoding="utf-8"):
        sys.exit(f"Datei {ini} fehlt.")
    liste = nachrichten(cfg)
    melden = json.dumps({"nachrichten": [angaben for angaben, _ in liste]}).encode()
    antwort = _bintafeln(cfg, "/anrufbeantworter/melden/", melden, "application/json")
    fehlen = antwort.get("fehlen", [])
    for eintrag in fehlen:
        nr = eintrag.get("nr")
        if not isinstance(nr, int) or not 0 <= nr < len(liste) or not liste[nr][1]:
            continue
        aufnahme, kennung = liste[nr][1], str(eintrag.get("kennung", ""))
        with urllib.request.urlopen(aufnahme, timeout=WARTEN) as geladen:  # noqa: S310
            daten = geladen.read()
        koerper, art = _mehrteilig({"kennung": kennung}, daten)
        _bintafeln(cfg, "/anrufbeantworter/aufnahme/", koerper, art)
    print(f"{len(liste)} Nachrichten gemeldet, {len(fehlen)} Aufnahmen angefordert.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).with_suffix(".ini")))
