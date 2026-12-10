"""Ein kleiner CalDAV-Client (RFC 4791) nur mit der Standardbibliothek (ADR 0250).

Er kann genau, was der Kalender braucht: Kalender eines Kontos finden, Termine eines Zeitraums
holen, einen Termin speichern und löschen. Sicherheit:

- nur ``https`` und nur öffentliche Adressen – nie ein Rechner im eigenen Netz (``pruefen()``,
  auch bei jeder Weiterleitung);
- Antworten höchstens ``GRENZE`` Bytes, Wartezeit ``ZEIT`` Sekunden;
- das Passwort geht nur im Kopf ``Authorization`` an genau diesen Server.

In Tests ``_anfrage`` ersetzen.
"""

import base64
import datetime as dt
import ipaddress
import re
import socket
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from django.conf import settings

from apps.core import spiegel

ZEIT = 20
GRENZE = 10 * 1024 * 1024
DAV = "{DAV:}"
CAL = "{urn:ietf:params:xml:ns:caldav}"


class CalDavFehler(Exception):
    """Verständliche Meldung für die Oberfläche."""


class Konflikt(CalDavFehler):
    """Der Eintrag sieht auf dem Server anders aus als zuletzt gesehen (412)."""


class Abgelehnt(CalDavFehler):
    """Anmeldung abgelehnt oder Verweis zu einem fremden Anbieter: nicht weiter probieren."""


@dataclass
class Antwort:
    status: int
    kopf: dict
    text: str


@dataclass
class Gefunden:
    adresse: str
    name: str


@dataclass
class Eintrag:
    href: str
    etag: str
    daten: str


def pruefen(adresse: str) -> str:
    """Nur https und nur Server im Internet; liefert die Adresse oder wirft ``CalDavFehler``."""
    teile = urlparse(adresse.strip())
    if teile.scheme != "https" or not teile.hostname:
        raise CalDavFehler("Die Adresse muss mit https:// beginnen.")
    if teile.username or teile.password:
        raise CalDavFehler("Benutzername und Passwort bitte in die eigenen Felder, nicht in die "
                           "Adresse.")  # fmt: skip
    if teile.hostname.lower() in settings.KALENDER_SERVER:
        return adresse.strip()  # vom Betreiber in der .env freigegeben (z. B. Nextcloud im Haus)
    try:
        ips = {a[4][0] for a in socket.getaddrinfo(teile.hostname, teile.port or 443)}
    except OSError as fehler:
        raise CalDavFehler(f"Den Server „{teile.hostname}“ gibt es nicht.") from fehler
    for ip in ips:
        if not ipaddress.ip_address(ip.split("%")[0]).is_global:
            raise CalDavFehler(f"„{teile.hostname}“ liegt nicht im Internet; das lässt bintafeln "
                               "aus Sicherheitsgründen nur zu, wenn es in der .env unter "
                               "BINTAFELN_KALENDER_SERVER steht.")  # fmt: skip
    return adresse.strip()


def _anbieter(host: str | None) -> str:
    """Die Domain des Anbieters (die letzten zwei Teile, z. B. icloud.com, gmx.net)."""
    return ".".join((host or "").lower().rstrip(".").split(".")[-2:])


def gleicher_anbieter(adresse: str, andere: str) -> bool:
    """Gehört ``andere`` zum selben Anbieter wie ``adresse``? Manche Anbieter verteilen die Konten
    auf mehrere Server (iCloud: caldav.icloud.com → p23-caldav.icloud.com); das Passwort darf dahin,
    aber nie zu einem fremden Anbieter."""
    return _anbieter(urlparse(adresse).hostname) == _anbieter(urlparse(andere).hostname)


class _Weiterleitung(urllib.request.HTTPRedirectHandler):
    """Weiterleitungen nur zu erlaubten Adressen beim selben Anbieter – das Passwort soll nie bei
    einem fremden Rechner landen."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = urljoin(req.full_url, newurl)
        if not gleicher_anbieter(req.full_url, newurl):
            raise Abgelehnt(
                "Der Server leitet zu einem anderen Anbieter weiter – bitte die Adresse prüfen."
            )
        pruefen(newurl)
        # Selbst gebaut: urllib leitet nur GET/HEAD/POST weiter. Methode, Inhalt und Anmeldung
        # bleiben (PROPFIND/REPORT/PUT); die Zahl der Sprünge begrenzt http_error_302.
        return urllib.request.Request(  # noqa: S310 – oben geprüft: nur https
            newurl, data=req.data, headers=dict(req.header_items()), method=req.get_method()
        )


def _anfrage(methode, adresse, benutzer, passwort, daten=None, kopf=None) -> Antwort:
    if spiegel.aktiv():  # Notfall-Kopie (ADR 0270): nichts in fremde Kalender schreiben
        raise CalDavFehler(spiegel.STILL)
    pruefen(adresse)
    zugang = base64.b64encode(f"{benutzer}:{passwort}".encode()).decode()
    alle = {
        "Authorization": f"Basic {zugang}",
        "User-Agent": "bintafeln-kalender",
        "Accept-Encoding": "identity",  # unverpackt – manche Server packen trotzdem, s. _entpacken
    }
    alle.update(kopf or {})
    if daten is not None:
        daten = daten.encode()
    anfrage = urllib.request.Request(  # noqa: S310 – pruefen(): nur https
        adresse, data=daten, headers=alle, method=methode
    )
    oeffner = urllib.request.build_opener(_Weiterleitung)
    try:
        with oeffner.open(anfrage, timeout=ZEIT) as antwort:
            inhalt = antwort.read(GRENZE + 1)
            status, kopf_aus = antwort.status, dict(antwort.headers)
    except urllib.error.HTTPError as fehler:
        inhalt, status, kopf_aus = fehler.read(GRENZE + 1), fehler.code, dict(fehler.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as fehler:
        raise CalDavFehler(f"Der Server antwortet nicht ({fehler}).") from fehler
    kopf_aus = {k.lower(): v for k, v in kopf_aus.items()}
    inhalt = _entpacken(inhalt, kopf_aus.get("content-encoding", ""))
    if len(inhalt) > GRENZE:
        raise CalDavFehler("Die Antwort des Servers ist zu groß.")
    zeichensatz = re.search(r"charset=\"?([\w-]+)", kopf_aus.get("content-type", ""))
    try:
        text = inhalt.decode(zeichensatz.group(1) if zeichensatz else "utf-8", "replace")
    except LookupError:
        text = inhalt.decode("utf-8", "replace")
    return Antwort(status, kopf_aus, text.lstrip("\ufeff"))


def _entpacken(inhalt: bytes, verpackung: str) -> bytes:
    """Gepackte Antworten (gzip/deflate) auspacken – höchstens ``GRENZE`` Bytes."""
    verpackung = verpackung.strip().lower()
    if verpackung not in ("gzip", "x-gzip", "deflate") or not inhalt:
        return inhalt
    fenster = 16 + zlib.MAX_WBITS if "gzip" in verpackung else zlib.MAX_WBITS
    try:
        entpacker = zlib.decompressobj(fenster)
        try:
            return entpacker.decompress(inhalt, GRENZE + 1)
        except zlib.error:
            if verpackung != "deflate":
                raise
            return zlib.decompressobj(-zlib.MAX_WBITS).decompress(inhalt, GRENZE + 1)
    except zlib.error as fehler:
        raise CalDavFehler(
            "Die Antwort des Servers ist beschädigt (nicht zu entpacken)."
        ) from fehler


def _pruefe_status(antwort: Antwort, *gut: int) -> None:
    if antwort.status in gut:
        return
    if antwort.status in (401, 403):
        raise Abgelehnt("Anmeldung abgelehnt – Benutzername oder Passwort stimmt nicht (bei "
                           "Zwei-Faktor-Anmeldung ein eigenes App-Passwort nehmen).")  # fmt: skip
    if antwort.status == 404:
        raise CalDavFehler("Diesen Kalender gibt es auf dem Server nicht (mehr).")
    if antwort.status == 412:
        raise Konflikt("Der Termin wurde inzwischen anderswo geändert. Bitte die Seite neu "
                           "laden und noch einmal versuchen.")  # fmt: skip
    raise CalDavFehler(f"Der Server meldet einen Fehler ({antwort.status}).")


# Zeichen, die XML 1.0 nicht erlaubt (Steuerzeichen), auch als Zeichenreferenz – manche Server
# liefern sie in Beschreibungen mit
_UNGUELTIG = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f]|&#(?:0*(?:[0-8]|1[124-9]|2\d|3[01])|x0*(?:[0-8bcef]|1[\da-f]));",
    re.IGNORECASE,
)
# Vorspann vor dem ersten Element: XML-Deklaration, Kommentare, Verarbeitungsanweisungen, DOCTYPE
_VORSPANN = re.compile(r"\s*(?:<\?.*?\?>|<!--.*?-->|<!(?!\[CDATA\[)[^>]*>\s*)*", re.DOTALL)


def _xml(text: str) -> ET.Element:
    """Antwort des Servers lesen. CalDAV braucht keine DTD; Antworten mit DOCTYPE oder ENTITY
    (z. B. „Billion Laughs“) werden deshalb gar nicht erst gelesen. Geprüft wird nur der Vorspann
    vor dem ersten Element – nur dort kann eine DTD stehen; „<!DOCTYPE html>“ in einer
    Terminbeschreibung (Einladungen aus Outlook) ist harmloser Text."""
    vorspann = _VORSPANN.match(text).group(0)
    if "<!DOCTYPE" in vorspann.upper() or "<!ENTITY" in vorspann.upper():
        raise CalDavFehler("Die Antwort des Servers ist kein CalDAV.")
    text = _UNGUELTIG.sub("", text)
    if not text.strip():
        raise CalDavFehler("Der Server hat eine leere Antwort geschickt.")
    try:
        return ET.fromstring(text)  # noqa: S314 – ohne DTD/Entities, siehe oben
    except ET.ParseError as fehler:
        zeile, spalte = fehler.position
        raise CalDavFehler(f"Die Antwort des Servers ist kein CalDAV (nicht lesbar in Zeile "
                           f"{zeile}, Spalte {spalte}).") from fehler  # fmt: skip


PROPFIND = """<?xml version="1.0" encoding="utf-8"?>
<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>{}</d:prop>
</d:propfind>"""


def _propfind(adresse, benutzer, passwort, eigenschaften, tiefe="0"):
    antwort = _anfrage(
        "PROPFIND",
        adresse,
        benutzer,
        passwort,
        PROPFIND.format(eigenschaften),
        {"Depth": tiefe, "Content-Type": "application/xml; charset=utf-8"},
    )
    _pruefe_status(antwort, 207)
    return _xml(antwort.text)


def _href(wurzel, pfad) -> str | None:
    knoten = wurzel.find(f".//{pfad}/{DAV}href")
    return knoten.text.strip() if knoten is not None and knoten.text else None


# Wo Server ihren Einstieg haben, wenn die Adresse selbst keiner ist: der Standard (RFC 6764) und
# die übliche Adresse von Nextcloud/ownCloud
EINSTIEGE = ("/.well-known/caldav", "/remote.php/dav/")


def _einstieg(server, benutzer, passwort):
    """(Adresse, Antwort) der ersten Adresse, die CalDAV spricht: erst die angegebene, dann die
    üblichen Einstiege des Servers. Abgelehnte Anmeldung bricht gleich ab."""
    adressen = [server, *(urljoin(server, e) for e in EINSTIEGE)]
    eigenschaften = "<d:resourcetype/><d:displayname/><d:current-user-principal/>"
    for adresse in dict.fromkeys(adressen):
        try:
            wurzel = _propfind(adresse, benutzer, passwort, eigenschaften)
        except Abgelehnt:
            raise
        except CalDavFehler:
            continue
        kalender = wurzel.find(f".//{DAV}resourcetype/{CAL}calendar") is not None
        if kalender or _href(wurzel, f"{DAV}current-user-principal"):
            return adresse, wurzel
    raise CalDavFehler("Unter dieser Adresse ist kein CalDAV-Kalender zu finden – bitte die "
                       "Adresse prüfen (siehe Handbuch: Adressen der Anbieter).")  # fmt: skip


def _folgen(basis: str, href: str) -> str:
    """Adresse aus einer Antwort des Servers – nur beim selben Anbieter."""
    adresse = urljoin(basis, href)
    if not gleicher_anbieter(basis, adresse):
        raise Abgelehnt("Der Server verweist auf einen anderen Anbieter – bitte die Adresse "
                           "prüfen.")  # fmt: skip
    return pruefen(adresse)


def kalender_suchen(server: str, benutzer: str, passwort: str) -> list[Gefunden]:
    """Alle Kalender mit Terminen, die das Konto auf dem Server hat. ``server`` darf die
    Adresse des Servers (z. B. https://caldav.gmx.net, https://cloud.example.org) oder schon
    eines Kalenders sein."""
    server, wurzel = _einstieg(pruefen(server), benutzer, passwort)
    if wurzel.find(f".//{DAV}resourcetype/{CAL}calendar") is not None:
        name = wurzel.findtext(f".//{DAV}displayname") or "Kalender"
        return [Gefunden(server, name.strip())]
    person = _folgen(server, _href(wurzel, f"{DAV}current-user-principal"))
    heim = _href(_propfind(person, benutzer, passwort, "<c:calendar-home-set/>"),
                 f"{CAL}calendar-home-set")  # fmt: skip
    if not heim:
        raise CalDavFehler("Auf dem Server sind keine Kalender zu finden – bitte die Adresse "
                           "prüfen.")  # fmt: skip
    heim = _folgen(person, heim)
    liste = _propfind(heim, benutzer, passwort, "<d:resourcetype/><d:displayname/>"
                      "<c:supported-calendar-component-set/>", tiefe="1")  # fmt: skip
    gefunden = []
    for antwort in liste.findall(f"{DAV}response"):
        if antwort.find(f".//{DAV}resourcetype/{CAL}calendar") is None:
            continue
        arten = {k.get("name") for k in antwort.iter(f"{CAL}comp")}
        if arten and "VEVENT" not in arten:
            continue  # nur Aufgaben o. ä.
        href = antwort.findtext(f"{DAV}href", "").strip()
        name = (antwort.findtext(f".//{DAV}displayname") or "").strip() or href.rstrip("/")
        gefunden.append(Gefunden(_folgen(heim, href), name.rsplit("/", 1)[-1] or name))
    if not gefunden:
        raise CalDavFehler("Das Konto hat auf dem Server keinen Kalender für Termine.")
    return gefunden


ABFRAGE = """<?xml version="1.0" encoding="utf-8"?>
<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
 <d:prop><d:getetag/><c:calendar-data/></d:prop>
 <c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">
  <c:time-range start="{von}" end="{bis}"/>
 </c:comp-filter></c:comp-filter></c:filter>
</c:calendar-query>"""


def _utc(zeit: dt.datetime) -> str:
    return zeit.astimezone(dt.UTC).strftime("%Y%m%dT%H%M%SZ")


MEHRERE = """<?xml version="1.0" encoding="utf-8"?>
<c:calendar-multiget xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
 <d:prop><d:getetag/><c:calendar-data/></d:prop>
{}
</c:calendar-multiget>"""
PORTION = 100  # so viele Einträge holt der Ausweg auf einmal


def _eintraege(adresse: str, text: str) -> list[Eintrag]:
    ergebnis = []
    for teil in _xml(text).findall(f"{DAV}response"):
        daten = teil.findtext(f".//{CAL}calendar-data")
        if not daten:
            continue
        ergebnis.append(
            Eintrag(
                urljoin(adresse, teil.findtext(f"{DAV}href", "").strip()),
                (teil.findtext(f".//{DAV}getetag") or "").strip(),
                daten,
            )
        )
    return ergebnis


def termine_holen(adresse, benutzer, passwort, von: dt.datetime, bis: dt.datetime):
    """Alle Einträge mit Terminen im Zeitraum (Serien, die hineinreichen, ganz). Beantwortet der
    Server die Abfrage nach dem Zeitraum leer, holt ``_alle_holen()`` alle Einträge."""
    antwort = _anfrage(
        "REPORT",
        adresse,
        benutzer,
        passwort,
        ABFRAGE.format(von=_utc(von), bis=_utc(bis)),
        {"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
    )
    _pruefe_status(antwort, 207)
    if not antwort.text.strip():
        return _alle_holen(adresse, benutzer, passwort)
    return _eintraege(adresse, antwort.text)


def _alle_holen(adresse, benutzer, passwort) -> list[Eintrag]:
    """Ausweg für Kalender, bei denen der Server (GMX) die Abfrage nach dem Zeitraum ohne Inhalt
    beantwortet: alle Einträge auflisten, dann in Portionen holen – geht auch das nicht, einzeln.
    Liefert der Server nichts, obwohl Einträge da sind, ist das ein Fehler: sonst verschwänden
    die Termine in bintafeln."""
    liste = _propfind(adresse, benutzer, passwort, "<d:resourcetype/><d:getetag/>", tiefe="1")
    hrefs = []
    for teil in liste.findall(f"{DAV}response"):
        href = teil.findtext(f"{DAV}href", "").strip()
        if not href or teil.find(f".//{DAV}resourcetype/{DAV}collection") is not None:
            continue
        if urljoin(adresse, href).rstrip("/") != adresse.rstrip("/"):
            hrefs.append(href)
    ergebnis = []
    for start in range(0, len(hrefs), PORTION):
        portion = hrefs[start : start + PORTION]
        antwort = _anfrage(
            "REPORT",
            adresse,
            benutzer,
            passwort,
            MEHRERE.format("\n".join(f" <d:href>{escape(h)}</d:href>" for h in portion)),
            {"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        )
        gefunden = []
        if antwort.status == 207 and antwort.text.strip():
            gefunden = _eintraege(adresse, antwort.text)
        if not gefunden:
            gefunden = [_einzeln(_folgen(adresse, h), benutzer, passwort) for h in portion]
        ergebnis += gefunden
    return ergebnis


def _einzeln(adresse, benutzer, passwort) -> Eintrag:
    antwort = _anfrage("GET", adresse, benutzer, passwort)
    _pruefe_status(antwort, 200)
    if "BEGIN:VCALENDAR" not in antwort.text:
        raise CalDavFehler("Der Server liefert die Termine dieses Kalenders nicht aus.")
    return Eintrag(adresse, antwort.kopf.get("etag", "").strip(), antwort.text)


def holen(adresse_eintrag, benutzer, passwort) -> Eintrag:
    """Den aktuellen Stand eines Eintrags vom Server."""
    return _einzeln(adresse_eintrag, benutzer, passwort)


def speichern(adresse_eintrag, benutzer, passwort, daten: str, etag: str = "",
              neu: bool = False) -> str:  # fmt: skip
    """Legt den Eintrag an (``neu``) oder ersetzt ihn – mit ``etag`` nur, wenn er auf dem Server
    noch so aussieht wie zuletzt gesehen. Manche Server (z. B. GMX) nennen nach dem Speichern
    keinen neuen Stand; dann wird ohne Bedingung ersetzt. Liefert den neuen Stand (kann leer
    sein)."""
    kopf = {"Content-Type": "text/calendar; charset=utf-8"}
    if neu:
        kopf["If-None-Match"] = "*"
    elif etag:
        kopf["If-Match"] = etag
    antwort = _anfrage("PUT", adresse_eintrag, benutzer, passwort, daten, kopf)
    _pruefe_status(antwort, 200, 201, 204)
    return antwort.kopf.get("etag", "")


def loeschen(adresse_eintrag, benutzer, passwort, etag: str = "") -> None:
    antwort = _anfrage("DELETE", adresse_eintrag, benutzer, passwort,
                       kopf={"If-Match": etag} if etag else None)  # fmt: skip
    if antwort.status == 404:
        return  # schon weg
    _pruefe_status(antwort, 200, 204)
