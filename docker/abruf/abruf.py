"""Dienst „abruf“: holt Finanzexport und Spenderliste aus WISO MeinVerein (ADR 0127).

bintafeln selbst hat keinen Browser. Dieser kleine Dienst läuft nur bei Tafeln, die ihn
einschalten (Compose-Profil ``abruf``), ist von außen nicht erreichbar und nimmt Aufträge nur mit
dem gemeinsamen Schlüssel an. Er meldet sich in WISO MeinVerein an, wartet auf den 2FA-Code,
lädt die Dateien herunter und hält sie bereit, bis bintafeln sie abgeholt hat. Zugangsdaten und
Dateien liegen nur im Arbeitsspeicher bzw. in einem vorübergehenden Ordner.

Der Ablauf (Schritte, Felder und Knöpfe der Seiten) stammt aus dem bisherigen
Spendenbelege-Programm der Tafel. Ändert WISO MeinVerein seine Seiten, muss ``ablauf()``
angepasst werden; das Hochladen von Hand in bintafeln geht immer.
"""

import hmac
import json
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

PORT = 8700
NUR_HTTPS = True  # Tests gegen eine nachgebaute Seite schalten das ab
DATEIEN = {"spenderliste": "spenderliste.xlsx", "finanzexport": "finanzexport.zip"}

# Wartezeiten in Sekunden; Tests setzen sie herunter
ZEITEN = {
    "code": 300,  # so lange wartet der Dienst auf den 2FA-Code
    "knopf": 5,  # so lange darf der Anmelde-Knopf brauchen, bis er sich anklicken lässt
    "felder": 15,  # so lange dürfen die Felder der Anmeldeseite auf sich warten lassen
    "zwei_faktor": 30,  # … und die Abfrage des 2FA-Codes nach dem Absenden
    "nach_anmeldung": 3,
    "nach_code": 4,
    "liste_laden": 20,
    "export_laden": 5,
    "klick": 1,
    "zeile": 30,  # so lange darf die Zeile des neuen Exports auf sich warten lassen
    "vorschau": 60,  # so lange darf die Tabelle nach „Erstellen“ brauchen (Seite „Auswertungen“)
    "abfangen": 30,  # Antwort mit der Download-Adresse
    "erzeugen": 4 * 3600,  # ein neuer Export kann lange brauchen
    "download": 600,
}


class Abbruch(Exception):
    """Vom Menschen abgebrochen."""


class Hinweis(RuntimeError):
    """Störung mit einer Erklärung, was der Mensch prüfen kann."""


class Auftrag:
    """Der eine laufende Auftrag; alles nur im Arbeitsspeicher."""

    def __init__(self):
        self.sperre = threading.Lock()
        self.ordner: Path | None = None
        self.leeren()

    def leeren(self):
        if self.ordner:
            shutil.rmtree(self.ordner, ignore_errors=True)
        self.ordner = None
        self.stand, self.schritt, self.fehler = "frei", "", ""
        self.code, self.abbrechen, self.nummer = "", False, 0
        self.hinweise: list[str] = []  # was nicht geklappt hat, ohne den Abruf abzubrechen
        self.versand_bau = ""  # Bauplan der Kästchen zum Versand, für die Fehlersuche

    def melden(self, schritt: str, stand: str | None = None):
        print(f"[abruf] {schritt}", flush=True)  # für „docker compose logs abruf“; nie Zugangsdaten
        self.schritt = schritt
        if stand:
            self.stand = stand

    def pruefen(self):
        if self.abbrechen:
            raise Abbruch

    def datei(self, art: str) -> Path:
        return self.ordner / DATEIEN[art]

    def als_json(self) -> dict:
        vorhanden = {a: bool(self.ordner and self.datei(a).exists()) for a in DATEIEN}
        return {"stand": self.stand, "schritt": self.schritt, "fehler": self.fehler,
                "dateien": vorhanden, "nummer": self.nummer,
                "hinweise": list(self.hinweise)}  # fmt: skip


AUFTRAG = Auftrag()


def _warten(auftrag: Auftrag, seite, sekunden: float):
    """Wartet in kleinen Schritten, damit ein Abbruch schnell greift."""
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        auftrag.pruefen()
        seite.wait_for_timeout(min(500, max(1, (ende - time.monotonic()) * 1000)))


def _da(seite, auswahl: str, sekunden: float) -> bool:
    """Erscheint das Element rechtzeitig auf der Seite?"""
    try:
        seite.wait_for_selector(auswahl, timeout=sekunden * 1000)
    except Exception:  # noqa: BLE001 – Zeitüberschreitung oder Seite weg: beides heißt „nein“
        return False
    return True


def _beschreiben(auftrag: Auftrag, seite, fehler: Exception) -> str:
    """Die Störung so, dass man sie weitergeben kann: Schritt, Ursache und Seite (ohne das, was
    hinter dem Fragezeichen steht)."""
    text = str(fehler).splitlines()[0] if str(fehler) else type(fehler).__name__
    if not isinstance(fehler, Hinweis):
        if "Timeout" in text:
            text = f"Die Seite sah anders aus als erwartet oder antwortete zu langsam ({text})"
        text = f"Beim Schritt „{auftrag.schritt}“: {text}"
    try:
        ort, _, zusatz = seite.url.partition("?")
        ort += "?…" if zusatz else ""  # zeigen, dass etwas abgeschnitten wurde
    except Exception:  # noqa: BLE001 – der Browser kann schon weg sein
        ort = ""
    return f"{text} (Seite: {ort})"[:500] if ort else text[:500]


KNOPF = (
    'form:has(input[name="eml-user"]) input[type="submit"], '
    'form:has(input[name="eml-user"]) button[type="submit"]'
)
# Was liegt über der Mitte des Elements? (z. B. ein Cookie-Hinweis über dem Anmelde-Knopf)
DARUEBER = """el => { const r = el.getBoundingClientRect();
    const o = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (!o || o === el || el.contains(o)) return '';
    return (o.tagName + (o.id ? '#' + o.id : '') + (typeof o.className === 'string' && o.className
        ? '.' + o.className.trim().split(/\\s+/).slice(0, 3).join('.') : '')).slice(0, 120); }"""


FORMULAR_ABSENDEN = """() => { const f = document.querySelector('input[name="eml-user"]')?.form;
    if (!f) return false; f.requestSubmit(); return true; }"""


def _absenden(seite):
    """Schickt die Anmeldung ab. Erst der gewöhnliche Klick; lässt sich der Knopf nicht anklicken
    (verdeckt, etwa von einem Cookie-Hinweis), ein Klick direkt auf dem Knopf; gibt es keinen
    passenden Knopf, wird das Formular direkt abgeschickt (ohne Formular: Eingabetaste)."""
    knopf = seite.locator(KNOPF).first
    try:
        knopf.click(timeout=ZEITEN["knopf"] * 1000)
        return
    except Exception as fehler:  # noqa: BLE001 – dann auf anderem Weg absenden
        grund = str(fehler).splitlines()[0]
    if knopf.count():
        darueber = knopf.evaluate(DARUEBER)
        print(f"[abruf] Anmelde-Knopf nicht anklickbar ({grund}); darüber liegt: "
              f"{darueber or 'nichts Erkennbares'}. Klicke direkt.", flush=True)  # fmt: skip
        knopf.evaluate("el => el.click()")
    else:
        print("[abruf] Kein Anmelde-Knopf gefunden; sende das Formular direkt ab.", flush=True)
        # Ohne Knopf schickt die Eingabetaste ein Formular mit zwei Feldern nicht ab
        if not seite.evaluate(FORMULAR_ABSENDEN):
            seite.press('input[name="psw-user"]', "Enter")


def _anmelden(auftrag: Auftrag, seite, d: dict):
    auftrag.melden("Öffne die Anmeldeseite …")
    seite.goto(d["anmeldung_url"], timeout=30000)
    if not _da(seite, 'input[name="eml-user"]', ZEITEN["felder"]):
        raise Hinweis(
            "Auf der Anmeldeseite wurden die Felder für E-Mail und Passwort nicht gefunden. "
            "Stimmt die „Adresse der Anmeldeseite“ in den Einstellungen?"
        )
    auftrag.melden("Gebe die Zugangsdaten ein …")
    seite.fill('input[name="eml-user"]', d["email"])
    seite.fill('input[name="psw-user"]', d["passwort"])
    _absenden(seite)
    seite.wait_for_load_state("domcontentloaded", timeout=15000)
    _warten(auftrag, seite, ZEITEN["nach_anmeldung"])
    # Erst nach dem Code fragen, wenn WISO MeinVerein ihn wirklich haben will. Sonst wartet
    # der Mensch fünf Minuten auf einen Code, den das Portal nie verschickt hat.
    auftrag.melden("Warte auf die Abfrage des 2FA-Codes …")
    if not _da(seite, 'input[name="twoFactorActivate"]', ZEITEN["zwei_faktor"]):
        raise Hinweis(
            "Nach dem Absenden von E-Mail und Passwort hat WISO MeinVerein nicht nach dem "
            "2FA-Code gefragt. Stimmen E-Mail und Passwort in den Einstellungen?"
        )

    auftrag.melden("Bitte den 2FA-Code eingeben", "warte_auf_code")
    ende = time.monotonic() + ZEITEN["code"]
    while not auftrag.code:
        auftrag.pruefen()
        if time.monotonic() > ende:
            raise RuntimeError("Es wurde kein 2FA-Code eingegeben.")
        time.sleep(0.2)
    auftrag.melden("Der 2FA-Code wird eingetragen …", "laeuft")
    # Ziffern einzeln tippen, damit die Seite den Knopf freigibt
    # focus statt Klick: Ein Hinweis über der Seite darf das Feld nicht blockieren
    seite.focus('input[name="twoFactorActivate"]')
    seite.keyboard.type(auftrag.code, delay=150)
    _warten(auftrag, seite, ZEITEN["klick"] * 2)
    seite.evaluate("document.getElementById('ms-two-factor-submit').removeAttribute('disabled')")
    seite.evaluate("document.getElementById('ms-two-factor-submit').click()")
    _warten(auftrag, seite, ZEITEN["nach_code"])


# Die kleinen Knöpfe mit Symbol über der Liste; je nach Stand des Portals heißen sie anders
LISTEN_KNOEPFE = ", ".join(
    f"{k}:not(.disabled):not([disabled])"
    for k in ("button.mat-icon-button", "button.mat-mdc-icon-button", "button[mat-icon-button]")
)
KNOEPFE_ZEIGEN = """() => { const alle = [...document.querySelectorAll('button')];
    return alle.length + ' Knöpfe; ' + alle.slice(0, 12).map(b =>
        (typeof b.className === 'string' ? b.className.trim().split(/\\s+/).slice(0, 3).join('.')
                                         : '') || '-').join(' | '); }"""


def _oeffnen(auftrag: Auftrag, seite, adresse: str, was: str, wartezeit: float) -> None:
    """Öffnet eine Seite von WISO MeinVerein und prüft, dass der Browser auch dort ankommt.
    Leitet das Portal auf einen anderen Server um (etwa auf die Kontoseite des Anbieters), wird
    einmal neu versucht – das kann eine einmalige Zwischenseite sein. Danach gibt es eine
    Erklärung statt einer Zeitüberschreitung beim nächsten Schritt."""
    ziel = urlsplit(adresse).netloc
    for versuch in (1, 2):
        seite.goto(adresse, wait_until="domcontentloaded", timeout=30000)
        _warten(auftrag, seite, wartezeit)
        hier = urlsplit(seite.url)
        if hier.netloc == ziel:
            return
        print(f"[abruf] {was}: statt {ziel} kam {hier.netloc}{hier.path} (Versuch {versuch}).",
              flush=True)  # fmt: skip
    raise Hinweis(
        f"Statt {was} hat WISO MeinVerein die Seite „{hier.netloc}{hier.path}“ gezeigt – die "
        "Anmeldung ist nicht bis zu WISO MeinVerein durchgegangen. Oft zeigt der Anbieter nach "
        "der Anmeldung eine Zwischenseite, die erst bestätigt werden muss. Bitte einmal von "
        "Hand im Browser bei WISO MeinVerein anmelden, die Seite bestätigen und den Abruf neu "
        "starten."
    )


def _spenderliste(auftrag: Auftrag, seite, d: dict):
    auftrag.melden("(1/2) Öffne die Spenderliste …")
    _oeffnen(auftrag, seite, d["liste_url"], "der Spenderliste", ZEITEN["liste_laden"])
    if "login" in seite.url:
        raise Hinweis("Die Anmeldung hat nicht geklappt. War der 2FA-Code richtig?")
    knoepfe = seite.query_selector_all(LISTEN_KNOEPFE)
    if len(knoepfe) <= 3:
        # Für die Fehlersuche: Was für Knöpfe hat die Seite überhaupt?
        print(f"[abruf] Spenderliste: {len(knoepfe)} passende Knöpfe auf "
              f"{seite.url.split('?')[0]}; vorhanden: {seite.evaluate(KNOEPFE_ZEIGEN)}",
              flush=True)  # fmt: skip
        auftrag.hinweise.append(
            "Die Liste „Spender mit E-Mail“ wurde nicht geholt: Auf der Seite fehlt der Knopf "
            "zum Exportieren. Stimmt die „Adresse der Liste“ in den Einstellungen? Die Liste "
            "lässt sich weiterhin von Hand hochladen."
        )
        auftrag.melden("(1/2) Export-Knopf der Spenderliste nicht gefunden")
        return
    with seite.expect_download(timeout=60000) as geladen:
        knoepfe[3].click()
    geladen.value.save_as(str(auftrag.datei("spenderliste")))
    auftrag.melden("(1/2) Spenderliste gespeichert")
    _warten(auftrag, seite, ZEITEN["klick"] * 3)


def _fertige_exporte(seite, von: str, bis: str) -> list:
    """Knöpfe „Herunterladen“ in den Zeilen, deren Zeitraum passt und die fertig erzeugt sind."""
    return [knopf for knopf, _ in _fertige_zeilen(seite, von, bis)]


def _fertige_zeilen(seite, von: str, bis: str) -> list:
    """Wie ``_fertige_exporte``, dazu der Text der Zeile (z. B. mit der Zeit der Erstellung)."""
    knoepfe = []
    for zeile in seite.query_selector_all("table tr"):
        zeitraum = zeile.query_selector("em")
        text = (zeitraum.inner_text() or "") if zeitraum else ""
        if von not in text or bis not in text:
            continue
        knopf = zeile.query_selector('button[pendo-id="tae-download"]')
        if not knopf or "pointer-events: none" in (knopf.get_attribute("style") or ""):
            continue  # fehlt oder wird noch erzeugt
        beschriftung = knopf.query_selector("span")
        if beschriftung and "herunterladen" in (beschriftung.inner_text() or "").lower():
            knoepfe.append((knopf, " ".join((zeile.inner_text() or "").split())))
    return knoepfe


def _vorhandenen_laden(auftrag: Auftrag, kontext, seite, knopf, ziel: Path) -> bool:
    """Die Seite lädt die Datei über eine Anfrage im Hintergrund: Adresse abfangen und mit der
    Sitzung des Browsers holen; sonst auf einen gewöhnlichen Download hoffen."""
    adresse = []

    def antwort(a):
        art = a.headers.get("content-type", "")
        url = a.url.lower()
        passt = any(w in url for w in ("download", "export", "zip"))
        if (
            not adresse
            and passt
            and a.status in (200, 302)
            and ("zip" in art or "octet" in art or "zip" in url)
        ):
            adresse.append(a.url)

    seite.on("response", antwort)
    try:
        knopf.scroll_into_view_if_needed(timeout=5000)
        knopf.evaluate("el => el.click()")
        ende = time.monotonic() + ZEITEN["abfangen"]
        while not adresse and time.monotonic() < ende:
            _warten(auftrag, seite, 0.5)
    finally:
        seite.remove_listener("response", antwort)
    if adresse:
        geholt = kontext.request.get(adresse[0], timeout=300000)
        if geholt.ok:
            ziel.write_bytes(geholt.body())
            return True
    try:
        with seite.expect_download(timeout=ZEITEN["abfangen"] * 1000) as geladen:
            knopf.evaluate("el => el.click()")
        geladen.value.save_as(str(ziel))
        return True
    except Exception:  # noqa: BLE001 – dann wird der Export neu erzeugt
        return False


# Die beiden Datumsfelder finden und markieren. Ihre Nummern (mat-input-0, -1 …) vergibt die
# Seite der Reihe nach, sie hängen davon ab, was vorher geöffnet war – darauf ist kein Verlass.
FELDER_FINDEN = """() => {
    const sichtbar = e => e.offsetParent !== null;
    const alle = [...document.querySelectorAll('input')].filter(sichtbar);
    let f = alle.filter(e => e.classList.contains('mat-datepicker-input')
        || e.hasAttribute('data-mat-calendar') || e.getAttribute('aria-haspopup') === 'dialog');
    if (f.length < 2)
        f = ['mat-input-0', 'mat-input-1'].map(i => document.getElementById(i)).filter(Boolean);
    if (f.length < 2) f = alle.filter(e => e.id.startsWith('mat-input-'));
    f = f.slice(0, 2);
    f.forEach((e, i) => e.setAttribute('data-abruf-datum', i));
    return {gefunden: f.length,
            alle: alle.slice(0, 12).map(e => [e.id, e.type, e.placeholder].join('/')).join(' | ')};
}"""
FELD_SETZEN = """([nummer, wert]) => {
    const feld = document.querySelector('[data-abruf-datum="' + nummer + '"]');
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
        .call(feld, wert);
    for (const art of ['input', 'change', 'blur'])
        feld.dispatchEvent(new Event(art, {bubbles: true}));
}"""
FELD_LESEN = """n => document.querySelector('[data-abruf-datum="' + n + '"]')?.value || ''"""
ZEITRAEUME = """() => [...document.querySelectorAll('table tr em')].map(e => e.innerText.trim())"""

# Spalten, ohne die bintafeln nicht erfährt, was in WISO MeinVerein schon versendet ist. Sie stehen
# unter „Erweiterte Einstellungen → Spalten“ und sind dort anfangs nicht angekreuzt.
VERSANDSPALTEN = ("Versendet am", "SQ-verschickt", "SQ-erstellt Datum")
# Kreuzt die genannten Kästchen an, die es gibt und die noch nicht angekreuzt sind. Ergebnis:
# welche fehlen und welche angeklickt wurden.
SPALTEN_ANKREUZEN = """([namen, klicken]) => {
    // Gesucht wird über die Beschriftung, denn die Kästchen von WISO MeinVerein sind eigene
    // Bausteine. Alle Elemente, auch in offenen Shadow-DOMs.
    const norm = t => (t || '').replace(/\\s+/g, ' ').trim().toLowerCase();
    const alle = [];
    const sammeln = wurzel => {
        for (const e of wurzel.querySelectorAll('*')) {
            alle.push(e);
            if (e.shadowRoot) sammeln(e.shadowRoot);
        }
    };
    sammeln(document);
    const text = e => norm(e.innerText || e.textContent);
    const klasse = e => (typeof e.className === 'string' ? e.className
        : (e.className && e.className.baseVal) || '');
    const STEUER = 'input[type=checkbox], [role=checkbox], [aria-checked], mat-checkbox, '
        + '.mat-mdc-checkbox, .mat-checkbox';
    // das innerste Element mit genau dieser Beschriftung
    const beschriftung = name => {
        const n = norm(name), t = alle.filter(e => text(e) === n);
        return t.length ? t[t.length - 1] : null;
    };
    // eigene Bausteine erkennt man meist an „checkbox“ in der Klasse
    const AEHNLICH = '[class*=checkbox], [class*=check-box], [class*=Checkbox]';
    // das Kästchen dazu: in der Beschriftung oder bis zu vier Ebenen darüber
    const kaestchen = e => {
        for (const sel of [STEUER, AEHNLICH])
            for (let a = e, i = 0; a && i < 5; i++, a = a.parentElement) {
                const k = a.matches(sel) ? a : a.querySelector(sel);
                if (k) return k;
            }
        return null;
    };
    const angekreuzt = (k, e) => {
        if (k) {
            const f = k.matches('input') ? k : k.querySelector('input[type=checkbox]');
            if (f) return f.checked;
            const mit = k.hasAttribute('aria-checked') ? k : k.querySelector('[aria-checked]');
            if (mit) return mit.getAttribute('aria-checked') === 'true';
        }
        for (let a = k || e, i = 0; a && i < 4; i++, a = a.parentElement)
            if (/(^|[-_\\s])(checked|selected)(\\s|$)/i.test(klasse(a))) return true;
        return null;  // nicht zu erkennen
    };
    // Bauplan für die Fehlersuche: nur Bausteine, Klassen und Zustände, keine Inhalte
    const bau = e => {
        const teile = [];
        for (let a = e, i = 0; a && i < 5; i++, a = a.parentElement) {
            const kl = klasse(a).trim().split(/\\s+/).filter(Boolean).slice(0, 3).join('.');
            const at = ['role', 'aria-checked', 'type'].filter(x => a.hasAttribute(x))
                .map(x => '[' + x + '=' + a.getAttribute(x) + ']').join('');
            teile.push(a.tagName.toLowerCase() + (kl ? '.' + kl : '') + at);
        }
        return teile.reverse().join(' > ');
    };
    const fehlen = [], geklickt = [], aus = [], unklar = [], bauplaene = [];
    for (const name of namen) {
        const e = beschriftung(name);
        if (!e) { fehlen.push(name); continue; }
        const k = kaestchen(e), an = angekreuzt(k, e);
        bauplaene.push(name + ': ' + bau(k || e));
        if (an === false) aus.push(name);
        if (an === null) unklar.push(name);
        if (klicken && an !== true) {
            const ziel = k ? (k.matches('input') ? k
                : k.querySelector('input[type=checkbox]') || k) : e;
            ziel.click();
            geklickt.push(name);
        }
    }
    return {fehlen, geklickt, aus, unklar, bauplaene,
            steuer: alle.filter(e => e.matches(STEUER)).length};
}"""
# Klappt „Erweiterte Einstellungen“ auf. Die Überschrift kann ein Symbol als Text enthalten
# (z. B. „expand_more“), deshalb zählt der Anfang; geklickt wird auf das kleinste Element damit
# oder seinen anklickbaren Rahmen.
ERWEITERT_OEFFNEN = """() => {
    const norm = t => (t || '').replace(/\\s+/g, ' ').trim().toLowerCase();
    const treffer = [...document.querySelectorAll('body *')].filter(e => {
        const t = norm(e.innerText);
        return t.startsWith('erweiterte einstellungen') && t.length <= 45;
    });
    if (!treffer.length) return false;
    const kopf = treffer[treffer.length - 1];
    (kopf.closest('button, [role=button], mat-expansion-panel-header, '
        + '.mat-expansion-panel-header') || kopf).click();
    return true;
}"""


def _zeitraum_einstellen(auftrag: Auftrag, seite, von: str, bis: str):
    seite.click("mat-select", timeout=5000)
    _warten(auftrag, seite, ZEITEN["klick"])
    gewaehlt = False
    for wahl in seite.query_selector_all('mat-option, [role="option"]'):
        if "benutzerdefiniert" in (wahl.inner_text() or "").lower():
            wahl.click()
            gewaehlt = True
            break
    if not gewaehlt:
        raise Hinweis("Die Auswahl „Benutzerdefiniert“ für den Zeitraum wurde nicht gefunden.")
    _warten(auftrag, seite, ZEITEN["klick"])
    _datum_setzen(auftrag, seite, von, bis)


def _datum_setzen(auftrag: Auftrag, seite, von: str, bis: str):
    felder = seite.evaluate(FELDER_FINDEN)
    if felder["gefunden"] < 2:
        raise Hinweis(
            "Die beiden Datumsfelder für den Zeitraum wurden nicht gefunden. Felder der Seite: "
            f"{felder['alle'] or 'keine'}"
        )
    seite.evaluate(FELD_SETZEN, [0, von])
    seite.evaluate(FELD_SETZEN, [1, bis])
    _warten(auftrag, seite, ZEITEN["klick"])
    steht = [seite.evaluate(FELD_LESEN, 0), seite.evaluate(FELD_LESEN, 1)]
    if steht != [von, bis]:
        raise Hinweis(
            f"Der Zeitraum ließ sich nicht einstellen: In den Feldern steht „{steht[0]}“ bis "
            f"„{steht[1]}“ statt {von} bis {bis}."
        )


def _versandspalten(auftrag: Auftrag, seite) -> None:
    """Die Spalten „Versendet am“, „SQ-verschickt“ und „SQ-erstellt Datum“ ankreuzen (unter
    „Erweiterte Einstellungen“, die nur aufgeklappt werden, wenn die Spalten nicht zu sehen sind
    – ein Klick auf einen offenen Bereich klappt ihn zu). Klappt das nicht, läuft der Abruf
    weiter, aber mit einem Hinweis samt Bauplan der Seite für die Fehlersuche."""
    namen = list(VERSANDSPALTEN)
    stand = seite.evaluate(SPALTEN_ANKREUZEN, [namen, False])
    aufgeklappt = None
    if stand["fehlen"]:
        aufgeklappt = seite.evaluate(ERWEITERT_OEFFNEN)
        for _ in range(3):  # der Bereich kann sich langsam öffnen
            _warten(auftrag, seite, ZEITEN["klick"])
            stand = seite.evaluate(SPALTEN_ANKREUZEN, [namen, False])
            if not stand["fehlen"]:
                break
    if not stand["fehlen"]:
        stand = seite.evaluate(SPALTEN_ANKREUZEN, [namen, True])
        _warten(auftrag, seite, ZEITEN["klick"])
    danach = seite.evaluate(SPALTEN_ANKREUZEN, [namen, False])
    auftrag.versand_bau = f"Kästchen auf der Seite: {danach['steuer']}; " + " | ".join(
        danach["bauplaene"] or ["keine Beschriftung gefunden"]
    )
    # Für die Fehlersuche ins Protokoll des Dienstes: nur Bausteine der Seite, keine Daten
    print(
        f"[abruf] Spalten: fehlen {danach['fehlen']}, angeklickt {stand['geklickt']}, "
        f"danach aus {danach['aus']}, Stand unklar {danach['unklar']}, „Erweiterte "
        f"Einstellungen“ aufgeklappt: {aufgeklappt}; {auftrag.versand_bau}",
        flush=True,
    )
    nicht = danach["fehlen"] or danach["aus"]
    if nicht:
        auftrag.hinweise.append(
            "Im Finanzexport ließen sich die Spalten „" + "“, „".join(nicht) + "“ nicht "
            "ankreuzen (unter „Erweiterte Einstellungen → Spalten“). Ohne sie erfährt bintafeln "
            "nicht, welche Belege in WISO MeinVerein schon versendet sind. "
            + ("„Erweiterte Einstellungen“ wurde nicht gefunden. " if aufgeklappt is False
               else "")
            + f"Für die Fehlersuche: {auftrag.versand_bau}"
        )  # fmt: skip


def _neu_laden(auftrag: Auftrag, kontext, seite, zeilen: list, alte: Counter, ziel: Path) -> bool:
    """Den neuen unter den fertigen Exporten desselben Zeitraums laden. WISO MeinVerein baut die
    Liste nach „Erstellen“ neu auf; erkannt wird der neue deshalb nicht an einer Markierung,
    sondern am Text seiner Zeile (anders als die alten) – sonst nacheinander alle, bis einer die
    Spalten zum Versand enthält. Ergebnis: ob ein Export mit diesen Spalten geladen ist."""
    rest = Counter(alte)
    neue, andere = [], []
    for knopf, text in zeilen:
        if rest[text]:
            rest[text] -= 1
            andere.append(knopf)
        else:
            neue.append(knopf)
    geladen = False
    for knopf in neue + andere:
        if _vorhandenen_laden(auftrag, kontext, seite, knopf, ziel):
            geladen = True
            if mit_versand(ziel):
                return True
    if not geladen:
        raise Hinweis("Der fertige Export ließ sich nicht herunterladen.")
    return False


def _neu_erzeugen(auftrag: Auftrag, kontext, seite, von: str, bis: str, ziel: Path):
    """Neuen Export für den Zeitraum erzeugen und laden. Schon vorhandene Exporte desselben
    Zeitraums werden gezählt, damit nicht einer von ihnen geladen wird."""
    auftrag.melden(f"(2/2) Stelle den Zeitraum ein: {von} bis {bis} …")
    _zeitraum_einstellen(auftrag, seite, von, bis)
    _versandspalten(auftrag, seite)
    alte = Counter(text for _, text in _fertige_zeilen(seite, von, bis))
    vorher = Counter(seite.evaluate(ZEITRAEUME))
    erstellen = next((k for k in seite.query_selector_all("button")
                      if "erstellen" in (k.inner_text() or "").lower()), None)  # fmt: skip
    if not erstellen:
        raise Hinweis("Der Knopf „Erstellen“ wurde auf der Seite nicht gefunden.")
    erstellen.click()
    beginn = time.monotonic()
    while (vergangen := time.monotonic() - beginn) < ZEITEN["erzeugen"]:
        auftrag.melden(
            f"(2/2) WISO MeinVerein erzeugt den Export {von} bis {bis} … "
            f"({int(vergangen // 60)} min)"
        )
        # Nur der Export mit genau diesem Zeitraum zählt – und erst, wenn einer mehr fertig ist
        # als vorher (es kann ihn für den Zeitraum schon geben)
        zeilen = _fertige_zeilen(seite, von, bis)
        if len(zeilen) > sum(alte.values()):
            auftrag.melden("(2/2) Der Export ist fertig, lade herunter …")
            _neu_laden(auftrag, kontext, seite, zeilen, alte, ziel)
            return
        # Zeilen, die seit „Erstellen“ dazugekommen sind (gezählt, weil es denselben Zeitraum
        # schon geben kann): Ist keine davon unsere, hat das Portal den Zeitraum nicht übernommen
        neue = list((Counter(seite.evaluate(ZEITRAEUME)) - vorher).elements())
        if neue and vergangen > ZEITEN["zeile"] and not any(von in z and bis in z for z in neue):
            raise Hinweis(
                f"WISO MeinVerein hat einen Export für einen anderen Zeitraum angelegt "
                f"{neue[0]} statt {von} bis {bis}. Der Zeitraum wurde dort nicht übernommen."
            )
        _warten(auftrag, seite, 1)
    raise Hinweis("WISO MeinVerein hat den Export nicht rechtzeitig erzeugt.")


def _inhalt_melden(ziel: Path) -> None:
    """Was im geladenen Export steckt – nur Zahlen, keine Dateinamen (für die Fehlersuche)."""
    try:
        with zipfile.ZipFile(ziel) as archiv:
            namen = [i.filename.lower() for i in archiv.infolist() if not i.is_dir()]
    except (OSError, zipfile.BadZipFile):
        print(f"[abruf] Finanzexport: {ziel.stat().st_size} Bytes, kein ZIP-Archiv.", flush=True)
        return
    pdfs = [n for n in namen if n.endswith(".pdf")]
    belege = [n for n in pdfs if "spenden" in n]
    print(f"[abruf] Finanzexport: {len(namen)} Dateien, davon {len(pdfs)} PDF, "
          f"{len(belege)} Spendenbelege, Spalten zum Versand: "
          f"{'ja' if mit_versand(ziel) else 'nein'}.", flush=True)  # fmt: skip


def mit_versand(ziel: Path) -> bool:
    """Steckt im Export eine Excel-Datei mit den Spalten zum Versand? Nur in den Texten der
    Excel-Datei gesucht (eine .xlsx ist selbst ein ZIP), ohne weitere Abhängigkeit."""
    gesucht = [n.encode() for n in VERSANDSPALTEN]
    try:
        with zipfile.ZipFile(ziel) as archiv:
            for eintrag in archiv.infolist():
                if not eintrag.filename.lower().endswith(".xlsx"):
                    continue
                with zipfile.ZipFile(archiv.open(eintrag)) as mappe:
                    for teil in mappe.namelist():
                        if teil.endswith(".xml") and any(g in mappe.read(teil) for g in gesucht):
                            return True
    except (OSError, zipfile.BadZipFile):
        return False
    return False


# --- Seite „Finanzen → Auswertungen“ (seit Ende 2026) -------------------------------------------
# Der Finanzexport steht dort als Auswertung „Finanzexport (mit Belegen)“: links Zeitraum (Start
# und Ende) und „Erstellen“, rechts eine Tabelle je Bereich (Einnahmen … Spenden) mit dem Dialog
# „Spalten anpassen“, oben „Exportieren“. Die fertige ZIP-Datei liegt nicht mehr in einer Liste
# auf der Seite, sondern im Downloadcenter (Pfeile oben rechts).
AUSWERTUNG = 'reporting-export-drawer, [pendo-id^="reporting-export"]'
BERICHT = 'mat-select[pendo-id^="reporting-export-select-report"]'
ERSTELLEN = 'button[pendo-id^="reporting-export_report-finance-export"]'
SPENDEN = '[pendo-id="report-finance-export-toggle-option-donation"]'
EXPORTIEREN = '[pendo-id="reporting-export-download-as-excel"]'
DOWNLOADCENTER = '[pendo-id="global-toolbar-btn-action-center"]'
# Überschriften der Tabelle – daran ist zu sehen, welche Spalten gewählt sind
KOPF = """() => [...document.querySelectorAll('.ag-header-cell-text, th')]
    .map(e => (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim()).filter(Boolean)"""
# Dialog „Spalten anpassen“: Jede Spalte ist dort ein Baustein „column“ mit dem Namen darin;
# ausgeschaltete tragen „column--inactive“ in der Klasse (nicht jedes „disabled“ zählt: der
# Baustein trägt auch „mat-mdc-tooltip-disabled“, ob die Spalte an ist oder nicht). Die
# genannten Spalten werden gesucht und nummeriert. Ergebnis je Spalte: ob es sie gibt, ob sie
# aus ist, und ein Bauplan für die Fehlersuche – nur Bausteine und Klassen, keine Inhalte.
DIALOG_SPALTEN = """namen => {
    const norm = t => (t || '').replace(/\\s+/g, ' ').trim().toLowerCase();
    const rahmen = document.querySelector('.cdk-overlay-container') || document.body;
    const alle = [...rahmen.querySelectorAll('*')];
    const klasse = e => (typeof e.className === 'string' ? e.className : '');
    const bau = e => {
        const teile = [];
        for (let a = e, i = 0; a && i < 4; i++, a = a.parentElement)
            teile.push(a.tagName.toLowerCase() + (klasse(a).trim()
                ? '.' + klasse(a).trim().split(/\\s+/).slice(0, 3).join('.') : ''));
        return teile.reverse().join(' > ');
    };
    return namen.map((name, nr) => {
        const t = alle.filter(e => norm(e.innerText || e.textContent) === norm(name));
        if (!t.length) return {name, nr, da: false, aus: false, bau: ''};
        const zu_sehen = t.filter(e => e.getClientRects().length);
        const innen = (zu_sehen.length ? zu_sehen : t).pop();
        const ziel = innen.closest('.column, [class*="column--"]') || innen.parentElement || innen;
        ziel.setAttribute('data-abruf-spalte', nr);
        const kinder = [...ziel.children].map(k => k.tagName.toLowerCase()
            + (klasse(k).trim() ? '.' + klasse(k).trim().split(/\\s+/)[0] : '')).join(', ');
        const symbol = ziel.querySelector('mat-icon');
        const zeichen = symbol ? ' [Symbol: ' + ((symbol.textContent || '').trim().slice(0, 30)
            || symbol.getAttribute('svgicon') || symbol.getAttribute('fonticon') || '?') + ']' : '';
        return {name, nr, da: true, aus: /(^|\\s|-)inactive(\\s|$)/i.test(klasse(ziel)),
                bau: bau(innen) + ' [im Baustein: ' + kinder + ']' + zeichen
                    + (t.length > 1 ? ' [' + t.length + ' Treffer, ' + zu_sehen.length
                        + ' zu sehen]' : '')};
    });
}"""
# … ist die Spalte (noch) ausgeschaltet?
DIALOG_AUS = """nr => {
    const ziel = document.querySelector('[data-abruf-spalte="' + nr + '"]');
    return !!ziel && /(^|\\s|-)inactive(\\s|$)/i.test(
        typeof ziel.className === 'string' ? ziel.className : '');
}"""
# … den Abschnitt aufklappen, in dem die Spalte steht (Klick auf seine Überschrift)
DIALOG_ABSCHNITT = """nr => {
    const ziel = document.querySelector('[data-abruf-spalte="' + nr + '"]');
    const gruppe = ziel && ziel.closest('.columnGroup, mat-expansion-panel');
    if (!gruppe) return false;
    const kopf = [...gruppe.children].find(k => !k.contains(ziel));
    if (!kopf) return false;
    kopf.click();
    return true;
}"""
# … Klick ohne Maus, wenn sich die Stelle nicht anklicken lässt (z. B. verdeckt): auf das
# Symbol (Auge), den Namen oder – ohne Angabe – den ganzen Baustein
DIALOG_KLICK = """([nr, innen]) => {
    const baustein = document.querySelector('[data-abruf-spalte="' + nr + '"]');
    const ziel = baustein && (innen ? baustein.querySelector(innen) : baustein);
    if (!ziel) return false;
    for (const art of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'])
        ziel.dispatchEvent(new MouseEvent(art, {bubbles: true, cancelable: true, view: window}));
    return true;
}"""
DIALOG_KNOPF = """wort => {
    const rahmen = document.querySelector('.cdk-overlay-container') || document.body;
    const text = e => (e.innerText || '').trim().toLowerCase();
    const k = [...rahmen.querySelectorAll('button, [role=button], a')].find(b => text(b) === wort)
        || [...rahmen.querySelectorAll('*')].filter(e => text(e) === wort).pop();
    if (!k) return false;
    k.click();
    return true;
}"""
# Zeilen des Downloadcenters, die neueste zuerst: Titel, Zusatz (z. B. der Fortschritt) und ob
# sie fertig ist. Die Zeilen werden nummeriert, damit sich eine wiederfinden lässt.
DOWNLOADS = """() => [...document.querySelectorAll('.actioncenter-row')].map((z, i) => {
    z.setAttribute('data-abruf-zeile', i);
    const text = sel => ((z.querySelector(sel) || {}).innerText || '').replace(/\\s+/g, ' ').trim();
    const zusatz = text('.row2');
    return {nr: i, titel: text('.row1'), zusatz,
            fertig: !z.classList.contains('is-progress') && /herunterladen/i.test(zusatz),
            fehler: !!z.querySelector('.fail')};
})"""


def _downloads(auftrag: Auftrag, seite) -> list:
    """Die Zeilen des Downloadcenters; es wird geöffnet, wenn es zu ist."""
    zeilen = seite.evaluate(DOWNLOADS)
    if not zeilen:
        knopf = seite.query_selector(DOWNLOADCENTER)
        if not knopf:
            raise Hinweis(
                "Das Downloadcenter (die zwei Pfeile oben rechts) wurde auf der Seite nicht "
                "gefunden."
            )
        knopf.evaluate("el => el.click()")
        _warten(auftrag, seite, ZEITEN["klick"])
        zeilen = seite.evaluate(DOWNLOADS)
    return zeilen


def _download_laden(auftrag: Auftrag, kontext, seite, nr: int, ziel: Path) -> bool:
    zeile = seite.query_selector(f'.actioncenter-row[data-abruf-zeile="{nr}"]')
    if not zeile:
        return False
    knopf = zeile.query_selector(".row2 span.text, .row2") or zeile
    return _vorhandenen_laden(auftrag, kontext, seite, knopf, ziel)


def _passt(titel: str, von: str, bis: str) -> bool:
    """Trägt der Download genau diesen Zeitraum im Namen? (Ganze Monate und Quartale heißen
    anders, z. B. „Finanzexport November 2026“ – die werden nicht wiederverwendet.)"""
    return von in titel and bis in titel


# Wo eine Spalte im Dialog umgeschaltet wird, verrät die Seite nicht: zuerst das Symbol (Auge),
# dann der Name, zuletzt der ganze Baustein. Nach jedem Klick wird nachgesehen, ob sie an ist.
KLICKSTELLEN = (("Symbol", "mat-icon, svg, img, i"), ("Name", '[class*="name"]'), ("Baustein", ""))


def _spalte_einschalten(auftrag: Auftrag, seite, nr: int) -> str:
    """Schaltet eine ausgeschaltete Spalte ein. Ergebnis: an welcher Stelle der Klick gewirkt
    hat, oder was versucht wurde."""
    ort = seite.locator(f'[data-abruf-spalte="{nr}"]').first
    if not ort.is_visible() and seite.evaluate(DIALOG_ABSCHNITT, nr):  # Abschnitt zugeklappt
        _warten(auftrag, seite, ZEITEN["klick"] * 2)
    weg = []
    for stelle, innen in KLICKSTELLEN:
        ziel = ort.locator(innen).first if innen else ort
        if not ziel.count():
            continue
        for art, mehr in (("Maus", {}), ("erzwungen", {"force": True})):
            try:
                ziel.click(timeout=1500, **mehr)
            except Exception:  # noqa: BLE001 – verdeckt oder nicht zu sehen: nächster Versuch
                weg.append(f"{stelle} {art}: nicht anklickbar")
                continue
            _warten(auftrag, seite, ZEITEN["klick"])
            if not seite.evaluate(DIALOG_AUS, nr):
                return stelle if art == "Maus" else f"{stelle} ({art})"
            weg.append(f"{stelle} {art}: ohne Wirkung")
            break
        if seite.evaluate(DIALOG_KLICK, [nr, innen]):
            _warten(auftrag, seite, ZEITEN["klick"])
            if not seite.evaluate(DIALOG_AUS, nr):
                return f"{stelle} (ohne Maus)"
    return "ohne Wirkung (" + ", ".join(weg) + ")"


def _dialog_bedienen(auftrag: Auftrag, seite, namen: list) -> tuple[str, list]:
    """Im offenen Dialog „Spalten anpassen“ die genannten Spalten einschalten und speichern.
    Geklickt wird wie mit der Maus; ein zugeklappter Abschnitt wird vorher geöffnet. Ergebnis:
    was dabei zu sehen war (für die Fehlersuche), und welche Spalten danach noch aus sind oder im
    Dialog fehlen."""
    spalten = seite.evaluate(DIALOG_SPALTEN, namen)
    wie = [
        f"{s['name']}: {_spalte_einschalten(auftrag, seite, s['nr'])}"
        for s in spalten
        if s["da"] and s["aus"]
    ]
    danach = seite.evaluate(DIALOG_SPALTEN, namen)
    try:
        seite.locator(".cdk-overlay-container").get_by_text(
            re.compile(r"^\s*speichern\s*$", re.IGNORECASE)
        ).last.click(timeout=3000)
        gespeichert = "ja"
    except Exception:  # noqa: BLE001 – dann über den Text suchen
        gespeichert = "ja (ohne Maus)" if seite.evaluate(DIALOG_KNOPF, "speichern") else "nein"
        if gespeichert == "nein":
            seite.keyboard.press("Escape")
    teile = [
        " | ".join(f"{s['name']}: {s['bau']}" for s in spalten if s["da"]) or "",
        "im Dialog nicht gefunden: " + ", ".join(s["name"] for s in spalten if not s["da"]),
        "angeklickt: " + (", ".join(wie) or "nichts"),
        "danach noch aus: " + (", ".join(s["name"] for s in danach if s["aus"]) or "keine"),
        f"„Speichern“ gedrückt: {gespeichert}",
    ]
    offen = [s["name"] for s in danach if s["aus"] or not s["da"]]
    return "; ".join(t for t in teile if t and not t.endswith(": ")), offen


def _bereich_spenden(auftrag: Auftrag, seite) -> bool:
    """Oben den Bereich „Spenden“ wählen – die Seite zeigt zuerst „Einnahmen“, und die Spalten
    gelten je Bereich. Erst wie mit der Maus, dann ohne; es zählt, ob er danach gewählt ist."""
    gewaehlt = "el => el.classList.contains('mat-button-toggle-checked')"
    for weg in ("Maus", "ohne Maus"):
        feld = seite.query_selector(SPENDEN)
        if not feld:
            return False
        if feld.evaluate(gewaehlt):
            return True
        knopf = feld.query_selector("button") or feld
        try:
            if weg == "Maus":
                knopf.click(timeout=3000)
            else:
                knopf.evaluate("el => el.click()")
        except Exception:  # noqa: BLE001, S112 – verdeckt oder weg: nächster Weg
            continue
        ende = time.monotonic() + ZEITEN["klick"] * 5
        while time.monotonic() < ende:
            _warten(auftrag, seite, ZEITEN["klick"])
            feld = seite.query_selector(SPENDEN)
            if feld and feld.evaluate(gewaehlt):
                _warten(auftrag, seite, ZEITEN["klick"] * 2)  # die Tabelle baut sich neu auf
                return True
    return False


def _spalten_waehlen(auftrag: Auftrag, seite) -> None:
    """Die Spalten zum Versand in der Tabelle „Spenden“ einschalten, falls sie fehlen. Was in
    der Tabelle steht, kommt in den Export."""
    if not _bereich_spenden(auftrag, seite):
        auftrag.versand_bau = "Bereich „Spenden“ ließ sich nicht wählen"
        auftrag.hinweise.append(
            "In der Auswertung ließ sich der Bereich „Spenden“ (oben neben „Einnahmen“, "
            "„Ausgaben“, „Rechnungen“) nicht wählen. Deshalb wurden die Spalten zum Versand "
            "nicht geprüft."
        )
        return
    kopf = seite.evaluate(KOPF)
    fehlen = [n for n in VERSANDSPALTEN if n not in kopf]
    if not fehlen:
        return
    oeffner = seite.query_selector("mv-menu-column-header button")
    bau = ""
    if oeffner:
        oeffner.evaluate("el => el.click()")
        _warten(auftrag, seite, ZEITEN["klick"] * 2)
        # Ob es geklappt hat, sagt der Dialog – nicht die Kopfzeile: Die Tabelle zeichnet nur die
        # Spalten, die gerade ins Fenster passen.
        bau, fehlen = _dialog_bedienen(auftrag, seite, fehlen)
        _warten(auftrag, seite, ZEITEN["klick"] * 3)
    auftrag.versand_bau = bau or "Knopf „Spalten anpassen“ nicht gefunden"
    print(f"[abruf] Spalten (Auswertungen): fehlen {fehlen}; {auftrag.versand_bau}", flush=True)
    if fehlen:
        auftrag.hinweise.append(
            "In der Auswertung ließen sich die Spalten „" + "“, „".join(fehlen) + "“ nicht "
            "einschalten (Tabelle „Spenden“ → Symbol „Spalten anpassen“ ganz rechts in der "
            "Kopfzeile → Abschnitte „Zahler“ und „Individuelle Felder“). Ohne sie erfährt "
            "bintafeln nicht, welche Belege in WISO MeinVerein schon versendet sind. Bitte dort "
            "einmal von Hand einschalten und speichern. "
            f"Für die Fehlersuche: {auftrag.versand_bau}"
        )


def _auswertung(auftrag: Auftrag, kontext, seite, d: dict, ziel: Path) -> None:
    """Finanzexport über die Seite „Finanzen → Auswertungen“ holen."""
    von, bis = d["von"], d["bis"]
    seite.set_viewport_size({"width": 2400, "height": 1300})  # alle Spalten der Tabelle im Bild
    # Gibt es den Export für genau diesen Zeitraum schon fertig im Downloadcenter?
    for zeile in _downloads(auftrag, seite):
        if zeile["fertig"] and _passt(zeile["titel"], von, bis):
            auftrag.melden(f"(2/2) Für {von} bis {bis} gibt es schon einen Export, lade …")
            if _download_laden(auftrag, kontext, seite, zeile["nr"], ziel) and mit_versand(ziel):
                return
            auftrag.melden("(2/2) Dem vorhandenen Export fehlen die Spalten zum Versand …")
            break
    seite.keyboard.press("Escape")  # Downloadcenter zu
    _warten(auftrag, seite, ZEITEN["klick"])

    bericht = seite.query_selector(BERICHT)
    if bericht and "finanzexport" not in (bericht.inner_text() or "").lower():
        bericht.click()
        _warten(auftrag, seite, ZEITEN["klick"])
        wahl = next((w for w in seite.query_selector_all('mat-option, [role="option"]')
                     if "finanzexport" in (w.inner_text() or "").lower()), None)  # fmt: skip
        if not wahl:
            raise Hinweis("Die Auswertung „Finanzexport (mit Belegen)“ wurde nicht gefunden.")
        wahl.click()
        _warten(auftrag, seite, ZEITEN["klick"] * 2)

    auftrag.melden(f"(2/2) Stelle den Zeitraum ein: {von} bis {bis} …")
    _datum_setzen(auftrag, seite, von, bis)
    erstellen = seite.query_selector(ERSTELLEN) or next(
        (k for k in seite.query_selector_all("button")
         if (k.inner_text() or "").strip().lower() == "erstellen"), None)  # fmt: skip
    if not erstellen:
        raise Hinweis("Der Knopf „Erstellen“ wurde auf der Seite nicht gefunden.")
    erstellen.evaluate("el => el.click()")
    if not _da(seite, ".ag-header-cell-text, th", ZEITEN["vorschau"]):
        raise Hinweis("Nach „Erstellen“ hat WISO MeinVerein keine Tabelle gezeigt.")
    _warten(auftrag, seite, ZEITEN["klick"] * 2)
    _spalten_waehlen(auftrag, seite)

    zeilen = _downloads(auftrag, seite)
    vorher, oben = len(zeilen), (zeilen[0]["titel"] if zeilen else "")
    seite.keyboard.press("Escape")
    _warten(auftrag, seite, ZEITEN["klick"])
    knopf = seite.query_selector(EXPORTIEREN + " button") or seite.query_selector(EXPORTIEREN)
    if not knopf:
        raise Hinweis("Der Knopf „Exportieren“ wurde auf der Seite nicht gefunden.")
    ende = time.monotonic() + ZEITEN["vorschau"]
    while knopf.is_disabled() and time.monotonic() < ende:
        _warten(auftrag, seite, 1)  # ausgegraut, solange die Tabelle lädt oder ein Export läuft
    if knopf.is_disabled():
        raise Hinweis(
            "Der Knopf „Exportieren“ ist ausgegraut. Läuft in WISO MeinVerein gerade schon ein "
            "Export, oder gibt es im Zeitraum nichts zu exportieren?"
        )
    knopf.evaluate("el => el.click()")

    beginn = time.monotonic()
    while (vergangen := time.monotonic() - beginn) < ZEITEN["erzeugen"]:
        zeilen = _downloads(auftrag, seite)
        # der neue Export steht oben; er zählt erst, wenn eine Zeile dazugekommen ist
        erste = zeilen[0] if zeilen else None
        dazu = erste and (len(zeilen) > vorher or not erste["fertig"] or erste["titel"] != oben)
        neu = erste if dazu else None
        stand = f" – {neu['zusatz']}" if neu and neu["zusatz"] and not neu["fertig"] else ""
        auftrag.melden(
            f"(2/2) WISO MeinVerein erzeugt den Export {von} bis {bis} … "
            f"({int(vergangen // 60)} min){stand}"
        )
        if neu and neu["fehler"]:
            raise Hinweis(f"WISO MeinVerein meldet beim Export einen Fehler: {neu['zusatz']}")
        if neu and neu["fertig"]:
            auftrag.melden("(2/2) Der Export ist fertig, lade herunter …")
            if not _download_laden(auftrag, kontext, seite, neu["nr"], ziel):
                raise Hinweis("Der fertige Export ließ sich nicht herunterladen.")
            return
        if not neu and vergangen > ZEITEN["zeile"]:
            raise Hinweis(
                "Nach „Exportieren“ ist im Downloadcenter von WISO MeinVerein kein neuer Export "
                "erschienen."
            )
        _warten(auftrag, seite, 1)
    raise Hinweis("WISO MeinVerein hat den Export nicht rechtzeitig erzeugt.")


def _finanzexport(auftrag: Auftrag, kontext, seite, d: dict):
    auftrag.melden("(2/2) Öffne den Finanzexport …")
    _oeffnen(auftrag, seite, d["export_url"], "des Finanzexports", ZEITEN["export_laden"])
    if "login" in seite.url:
        raise RuntimeError("Die Anmeldung ist abgelaufen oder hat nicht geklappt.")
    ziel = auftrag.datei("finanzexport")
    if seite.query_selector(AUSWERTUNG):
        _auswertung(auftrag, kontext, seite, d, ziel)
        _inhalt_melden(ziel)
        if not mit_versand(ziel) and not any("einschalten" in h for h in auftrag.hinweise):
            auftrag.hinweise.append(
                "Der Export enthält die Spalten „Versendet am“, „SQ-verschickt“ und "
                "„SQ-erstellt Datum“ nicht, obwohl sie in der Tabelle „Spenden“ zu sehen waren. "
                f"Für die Fehlersuche: {auftrag.versand_bau}"
            )
        return
    fertige = _fertige_exporte(seite, d["von"], d["bis"])
    if fertige:
        auftrag.melden(
            f"(2/2) Für {d['von']} bis {d['bis']} gibt es schon einen Export, lade herunter …"
        )
        if _vorhandenen_laden(auftrag, kontext, seite, fertige[-1], ziel) and mit_versand(ziel):
            _inhalt_melden(ziel)
            return
        # ohne die Spalten zum Versand neu erzeugen, sonst bliebe „versendet“ leer
        auftrag.melden("(2/2) Dem vorhandenen Export fehlen die Spalten zum Versand, erzeuge neu …")
        _oeffnen(auftrag, seite, d["export_url"], "des Finanzexports", ZEITEN["export_laden"])
    _neu_erzeugen(auftrag, kontext, seite, d["von"], d["bis"], ziel)
    _inhalt_melden(ziel)
    if not mit_versand(ziel) and not any("ankreuzen" in h for h in auftrag.hinweise):
        auftrag.hinweise.append(
            "Die Kästchen für „Versendet am“, „SQ-verschickt“ und „SQ-erstellt Datum“ wurden "
            "angeklickt, der Export enthält die Spalten aber trotzdem nicht. Für die "
            f"Fehlersuche: {auftrag.versand_bau}"
        )


def ablauf(auftrag: Auftrag, d: dict, browser_pfad: str | None = None):
    """Der ganze Abruf; läuft in einem eigenen Faden."""
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True, executable_path=browser_pfad or None,
                args=["--disable-download-notification", "--disable-popup-blocking"],
            )  # fmt: skip
            try:
                kontext = browser.new_context(accept_downloads=True)
                seite = kontext.new_page()
                try:
                    _anmelden(auftrag, seite, d)
                    if d.get("mit_liste"):
                        _spenderliste(auftrag, seite, d)
                    _finanzexport(auftrag, kontext, seite, d)
                except Abbruch:
                    raise
                except Exception as fehler:  # noqa: BLE001 – mit Schritt und Seite weitergeben
                    raise Hinweis(_beschreiben(auftrag, seite, fehler)) from fehler
            finally:
                browser.close()
        auftrag.melden("Die Dateien sind geladen.", "fertig")
    except Abbruch:
        auftrag.fehler = "Der Abruf wurde abgebrochen."
        auftrag.melden("Abgebrochen", "fehler")
    except Exception as fehler:  # noqa: BLE001 – jede Störung soll in bintafeln lesbar ankommen
        auftrag.fehler = str(fehler).splitlines()[0][:500] if str(fehler) else type(fehler).__name__
        auftrag.melden(f"Fehlgeschlagen: {auftrag.fehler}", "fehler")
    finally:
        auftrag.code = ""
        d.clear()  # Zugangsdaten nicht länger halten als nötig


PFLICHT = ("anmeldung_url", "export_url", "email", "passwort", "von", "bis")


def starten(auftrag: Auftrag, d: dict, browser_pfad: str | None = None) -> str:
    """Nimmt einen Auftrag an; liefert eine Fehlermeldung oder ''."""
    fehlt = [f for f in PFLICHT if not d.get(f)]
    if d.get("mit_liste") and not d.get("liste_url"):
        fehlt.append("liste_url")
    if fehlt:
        return f"Es fehlt: {', '.join(fehlt)}"
    if NUR_HTTPS and any(not str(d.get(f) or "https://").startswith("https://")
           for f in ("anmeldung_url", "liste_url", "export_url")):  # fmt: skip
        return "Die Adressen müssen mit https:// beginnen."
    with auftrag.sperre:
        if auftrag.stand in ("laeuft", "warte_auf_code"):
            return "Es läuft schon ein Abruf."
        nummer = auftrag.nummer + 1
        auftrag.leeren()
        auftrag.nummer = nummer
        auftrag.ordner = Path(tempfile.mkdtemp(prefix="abruf-"))
        auftrag.melden("Starte …", "laeuft")
    threading.Thread(target=ablauf, args=(auftrag, dict(d), browser_pfad), daemon=True).start()
    return ""


class Anfrage(BaseHTTPRequestHandler):
    schluessel = ""
    auftrag = AUFTRAG
    browser_pfad = None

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
        gesendet = self.headers.get("X-Abruf-Schluessel", "")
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
        if not self._erlaubt():
            return
        a = self.auftrag
        if self.path == "/stand":
            return self._antwort(200, a.als_json())
        art = self.path.removeprefix("/datei/")
        if art in DATEIEN and a.stand == "fertig" and a.datei(art).exists():
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(a.datei(art).stat().st_size))
            self.end_headers()
            with a.datei(art).open("rb") as quelle:
                shutil.copyfileobj(quelle, self.wfile)
            return None
        return self._antwort(404, {"fehler": "Nicht vorhanden."})

    def do_POST(self):
        if not self._erlaubt():
            return None
        a, d = self.auftrag, self._daten()
        if self.path == "/start":
            fehler = starten(a, d, self.browser_pfad)
            return self._antwort(
                409 if fehler else 200, a.als_json() | ({"fehler": fehler} if fehler else {})
            )
        if self.path == "/code":
            code = str(d.get("code") or "").strip()
            if a.stand != "warte_auf_code" or not (code.isdigit() and len(code) == 6):
                return self._antwort(400, {"fehler": "Bitte den 6-stelligen Code eingeben."})
            a.code = code
            a.melden("2FA-Code übermittelt …", "laeuft")
            return self._antwort(200, a.als_json())
        if self.path == "/abbrechen":
            a.abbrechen = True
            return self._antwort(200, a.als_json())
        if self.path == "/fertig":
            with a.sperre:
                if a.stand in ("fertig", "fehler"):
                    a.leeren()
            return self._antwort(200, a.als_json())
        return self._antwort(404, {"fehler": "Unbekannt."})


def main():
    Anfrage.schluessel = os.environ.get("ABRUF_SCHLUESSEL", "")
    if len(Anfrage.schluessel) < 20:
        raise SystemExit(
            "BINTAFELN_ABRUF_SCHLUESSEL fehlt in der .env oder ist kürzer als 20 Zeichen."
        )
    ThreadingHTTPServer(("0.0.0.0", PORT), Anfrage).serve_forever()  # noqa: S104 – nur im Compose-Netz


if __name__ == "__main__":
    main()
