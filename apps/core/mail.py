"""Mails über den in bintafeln eingerichteten Mailserver senden (ADR 0016)."""

import base64
import imaplib
import logging
import re
import smtplib
import socket
import ssl
import time
from email.mime.image import MIMEImage
from email.utils import formatdate, make_msgid

from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.mail.message import SafeMIMEMultipart
from django.core.mail.utils import DNS_NAME

from apps.core import geheimnis, spiegel
from apps.core.models import MailEinstellungen

logger = logging.getLogger(__name__)


class MailFehler(Exception):
    """Senden war nicht möglich. Der Text ist für Menschen ohne Technikwissen gedacht."""


def eingerichtet() -> bool:
    return MailEinstellungen.laden().eingerichtet


def _verstaendlich(fehler: Exception) -> str:
    if isinstance(fehler, smtplib.SMTPAuthenticationError):
        return "Anmeldung am Mailserver fehlgeschlagen. Benutzername und Passwort prüfen."
    if isinstance(fehler, smtplib.SMTPRecipientsRefused):
        return "Der Mailserver hat die Empfängeradresse abgelehnt."
    if isinstance(fehler, ssl.SSLError):
        return "Verschlüsselung passt nicht zum Server. Port und Verschlüsselung prüfen."
    if isinstance(fehler, (socket.gaierror, ConnectionError, TimeoutError, socket.timeout)):
        return "Mailserver nicht erreichbar. Adresse und Port prüfen."
    if isinstance(fehler, OSError) and fehler.strerror:
        return (
            f"Verbindung zum Mailserver fehlgeschlagen ({fehler.strerror}). Adresse, Port und "
            "Verschlüsselung prüfen."
        )
    return f"Senden fehlgeschlagen ({type(fehler).__name__}: {fehler})."


def _passwort(e: MailEinstellungen) -> str:
    passwort = geheimnis.entschluesseln(e.passwort_verschluesselt)
    if passwort is None:
        raise MailFehler(
            "Das gespeicherte Passwort des Mailservers ist nicht mehr lesbar (der geheime "
            "Schlüssel der Installation wurde geändert). Bitte neu eingeben."
        )
    return passwort


def _verbindung(e: MailEinstellungen):
    if not e.eingerichtet:
        raise MailFehler("Es ist kein Mailserver eingerichtet.")
    passwort = _passwort(e)
    return get_connection(
        host=e.server,
        port=e.port,
        username=e.benutzer,
        password=passwort,
        use_tls=e.verschluesselung == MailEinstellungen.Verschluesselung.STARTTLS,
        use_ssl=e.verschluesselung == MailEinstellungen.Verschluesselung.SSL,
        timeout=20,
    )


def verbindung_pruefen() -> None:
    """Verbindet sich mit dem Mailserver und meldet sich an, ohne eine Mail zu senden."""
    verbindung = _verbindung(MailEinstellungen.laden())
    try:
        verbindung.open()
    except (smtplib.SMTPException, OSError) as fehler:
        raise MailFehler(_verstaendlich(fehler)) from fehler
    finally:
        verbindung.close()


# --- Kopie im Ordner „Gesendet“ beim Anbieter (IMAP, ADR 0277) --------------------------

# Übliche Namen des Ordners, falls der Anbieter ihn nicht als „Gesendet“ kennzeichnet (RFC 6154)
UEBLICHE_ORDNER = ("Gesendet", "Gesendete Objekte", "Gesendete Elemente", "Sent", "Sent Items",
                   "Sent Messages", "INBOX.Sent", "INBOX.Gesendet")  # fmt: skip
_LISTE = re.compile(rb'\((?P<merkmale>[^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (?P<name>.+)$')


def _ordner_lesen(roh: bytes) -> str:
    """Ordnername aus IMAP (modifiziertes UTF-7, RFC 3501) in lesbaren Text."""
    text = roh.decode("ascii", "replace")

    def teil(m):
        inhalt = m.group(1)
        if not inhalt:
            return "&"
        inhalt = inhalt.replace(",", "/")
        inhalt += "=" * (-len(inhalt) % 4)
        return base64.b64decode(inhalt).decode("utf-16-be", "replace")

    return re.sub(r"&([^-]*)-", teil, text)


def _ordner_schreiben(name: str) -> str:
    """Lesbarer Ordnername in modifiziertes UTF-7, in Anführungszeichen für IMAP."""
    teile, fremd = [], ""

    def fremd_abschliessen():
        if fremd:
            kodiert = base64.b64encode(fremd.encode("utf-16-be")).decode().rstrip("=")
            teile.append("&" + kodiert.replace("/", ",") + "-")

    for zeichen in name:
        if " " <= zeichen <= "~":
            fremd_abschliessen()
            fremd = ""
            teile.append("&-" if zeichen == "&" else zeichen)
        else:
            fremd += zeichen
    fremd_abschliessen()
    text = "".join(teile).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def _imap_verstaendlich(fehler: Exception) -> str:
    if isinstance(fehler, imaplib.IMAP4.error):
        return (
            "Anmeldung oder Ablage am IMAP-Server fehlgeschlagen. Benutzername, Passwort und "
            f"Ordner prüfen ({fehler})."
        )
    if isinstance(fehler, ssl.SSLError):
        return "Verschlüsselung passt nicht zum IMAP-Server. Port prüfen (993 oder 143)."
    if isinstance(fehler, (socket.gaierror, ConnectionError, TimeoutError, socket.timeout)):
        return "IMAP-Server nicht erreichbar. Adresse und Port prüfen."
    return f"Ablage fehlgeschlagen ({type(fehler).__name__}: {fehler})."


def _imap(e: MailEinstellungen):
    """Angemeldete Verbindung zum IMAP-Server; 143 mit STARTTLS, sonst SSL/TLS."""
    if not e.imap_server:
        raise MailFehler("Es ist kein IMAP-Server eingetragen.")
    passwort = _passwort(e)
    kontext = ssl.create_default_context()
    if e.imap_port == 143:
        verbindung = imaplib.IMAP4(e.imap_server, e.imap_port, timeout=20)
        verbindung.starttls(ssl_context=kontext)
    else:
        verbindung = imaplib.IMAP4_SSL(e.imap_server, e.imap_port, ssl_context=kontext,
                                       timeout=20)  # fmt: skip
    verbindung.login(e.benutzer, passwort)
    return verbindung


def _ordner(verbindung) -> list[tuple[str, bool]]:
    """Alle Ordner des Postfachs: (lesbarer Name, vom Anbieter als „Gesendet“ gekennzeichnet)."""
    _typ, zeilen = verbindung.list()
    ordner = []
    for zeile in zeilen or ():
        if isinstance(zeile, tuple):  # Name als Literal
            zeile = zeile[0] + zeile[1]
        m = _LISTE.match(zeile or b"")
        if not m:
            continue
        name = m.group("name").strip()
        if name.startswith(b'"') and name.endswith(b'"'):
            name = name[1:-1].replace(b'\\"', b'"').replace(b"\\\\", b"\\")
        ordner.append((_ordner_lesen(name), b"\\sent" in m.group("merkmale").lower()))
    return ordner


def _gesendet_ordner(e: MailEinstellungen, ordner: list[tuple[str, bool]]) -> str | None:
    if e.gesendet_ordner:
        return e.gesendet_ordner
    gekennzeichnet = [name for name, gesendet in ordner if gesendet]
    if gekennzeichnet:
        return gekennzeichnet[0]
    namen = {name.lower(): name for name, _ in ordner}
    return next((namen[u.lower()] for u in UEBLICHE_ORDNER if u.lower() in namen), None)


def ablage_pruefen() -> tuple[str | None, list[str]]:
    """Meldet sich am IMAP-Server an: (Ordner, in den abgelegt würde, alle Ordner)."""
    e = MailEinstellungen.laden()
    try:
        verbindung = _imap(e)
        try:
            ordner = _ordner(verbindung)
        finally:
            verbindung.logout()
    except (imaplib.IMAP4.error, OSError) as fehler:
        raise MailFehler(_imap_verstaendlich(fehler)) from fehler
    namen = [name for name, _ in ordner]
    ziel = _gesendet_ordner(e, ordner)
    if ziel and e.gesendet_ordner and ziel not in namen:
        raise MailFehler(f"Den Ordner „{ziel}“ gibt es im Postfach nicht.")
    return ziel, namen


def _ablegen(e: MailEinstellungen, roh: bytes) -> str:
    """Legt die gesendete Mail im Ordner „Gesendet“ ab. Gibt den Fehler als Text zurück
    (leer = abgelegt); die Mail ist dann trotzdem verschickt."""
    try:
        verbindung = _imap(e)
        try:
            ziel = e.gesendet_ordner or _gesendet_ordner(e, _ordner(verbindung))
            if not ziel:
                return "Kein Ordner „Gesendet“ gefunden. Bitte in den E-Mail-Einstellungen wählen."
            typ, antwort = verbindung.append(
                _ordner_schreiben(ziel), r"(\Seen)", imaplib.Time2Internaldate(time.time()), roh
            )
            if typ != "OK":
                return f"Der IMAP-Server hat die Ablage abgelehnt ({antwort})."[:300]
        finally:
            verbindung.logout()
    except MailFehler as fehler:
        return str(fehler)[:300]
    except (imaplib.IMAP4.error, OSError) as fehler:
        logger.warning("Mail nicht in „Gesendet“ abgelegt: %s", fehler)
        return _imap_verstaendlich(fehler)[:300]
    return ""


# Wofür eine Mail gesendet wurde – im Archiv „Gesendete Mails“ zum Filtern (ADR 0124)
ARTEN = {
    "zugang": "Zugang und Passwort",
    "benachrichtigung": "Benachrichtigung",
    "antrag": "Antrag",
    "warteliste": "Warteliste",
    "spenden": "Spenden",
    "serienbrief": "Serienbrief",
    "aufruf": "Aufruf",
    "export": "Listen-Export",
    "druck": "PDF aus der Druckansicht",
    "lieferschein": "Lieferschein",
    "kunde": "Nachricht an einen Kunden",
    "einladung": "Einladung an Kunden",
    "newsletter": "Newsletter",
    "gaeste": "Einladung mit Antwort",
    "test": "Testmail",
}
OHNE_INHALT = "(Inhalt nicht gespeichert: Die Mail enthält Zugangsdaten.)"


def _archivieren(betreff, text, an, anhaenge, art, vertraulich, fehler="", ablage="") -> None:
    """Hält die Mail im Archiv fest, wenn die Tafel eines führt: Anhänge nur mit Name und
    Größe, Mails mit Zugangsdaten ohne Inhalt."""
    from apps.core.models import GesendeteMail

    if not MailEinstellungen.laden().archiv_tage:
        return
    GesendeteMail.objects.create(
        an=", ".join(an), betreff=betreff[:300], art=art if art in ARTEN else "",
        text="" if vertraulich else text, vertraulich=vertraulich, fehler=fehler[:300],
        ablage_fehler=ablage[:300],
        anhaenge=[{"name": name, "groesse": len(inhalt), "typ": typ}
                  for name, inhalt, typ in anhaenge],
    )  # fmt: skip


def fristen_anwenden(jetzt=None) -> int:
    """Löscht archivierte Mails, die älter als die eingestellte Frist sind (ADR 0124)."""
    import datetime as dt

    from django.utils import timezone

    from apps.core.models import GesendeteMail

    tage = MailEinstellungen.laden().archiv_tage
    grenze = (jetzt or timezone.now()) - dt.timedelta(days=tage)
    return GesendeteMail.objects.filter(gesendet_am__lt=grenze).delete()[0]


class _MitBildern(EmailMultiAlternatives):
    """HTML-Mail mit eingebetteten Bildern: Text und HTML (alternative) liegen zusammen mit den
    Bildern in einem multipart/related, Anhänge wie PDFs daneben (mixed)."""

    def __init__(self, *args, bilder=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.bilder = list(bilder)

    def _create_alternatives(self, msg):
        msg = super()._create_alternatives(msg)
        if not self.bilder:
            return msg
        verwandt = SafeMIMEMultipart(_subtype="related", encoding=self.encoding)
        verwandt.attach(msg)
        for cid, inhalt, typ in self.bilder:
            bild = MIMEImage(inhalt, _subtype=typ.split("/", 1)[1])
            bild.add_header("Content-ID", f"<{cid}>")
            bild.add_header("Content-Disposition", "inline", filename=cid.split("@", 1)[0])
            verwandt.attach(bild)
        return verwandt


def senden(betreff: str, text: str, an: list[str], html: str | None = None,
           anhaenge=(), art: str = "", vertraulich: bool = False, bilder=(),
           ins_postfach: bool = False) -> None:  # fmt: skip
    """Sendet ``text``; mit ``html`` zusätzlich eine gestaltete Fassung (Mailprogramme wählen).

    ``bilder`` = [(Content-ID, Inhalt, Medientyp)]: im HTML über ``cid:<Content-ID>`` eingebettet.
    ``anhaenge`` = [(Dateiname, Inhalt, Medientyp)], z. B. ein PDF. ``art`` (Schlüssel aus
    ``ARTEN``) ordnet die Mail im Archiv ein; ``vertraulich`` bei Zugangsdaten (Link zum
    Passwort): Dann steht sie ohne Inhalt im Archiv und wird nicht in „Gesendet“ abgelegt.
    ``ins_postfach``: Die Mail ist nur für das Archiv im Programm vertraulich (Link eines Kunden,
    kein Zugang zum Programm) und kommt wie jede andere Mail in „Gesendet“ beim Anbieter.
    Auch ein Fehlschlag wird festgehalten. Scheitert nur die Ablage in „Gesendet“ (ADR 0277),
    gilt die Mail als gesendet; der Grund steht im Archiv.
    """
    if spiegel.aktiv():  # Notfall-Kopie (ADR 0270): sonst bekäme jeder alles doppelt
        raise MailFehler(spiegel.STILL)
    anhaenge = list(anhaenge)
    e = MailEinstellungen.laden()
    try:
        verbindung = _verbindung(e)
    except MailFehler as fehler:
        _archivieren(betreff, text, an, anhaenge, art, vertraulich, str(fehler))
        raise
    nachricht = _MitBildern(betreff, text, e.absenderadresse, an, connection=verbindung,
                            bilder=bilder if html else ())  # fmt: skip
    if html:
        nachricht.attach_alternative(html, "text/html")
    for name, inhalt, typ in anhaenge:
        nachricht.attach(name, inhalt, typ)
    # Feste Kennung und Zeit, damit die Kopie in „Gesendet“ genau der verschickten Mail gleicht
    nachricht.extra_headers.setdefault("Message-ID", make_msgid(domain=DNS_NAME))
    nachricht.extra_headers.setdefault("Date", formatdate(localtime=True))
    try:
        nachricht.send()
    except (smtplib.SMTPException, OSError) as fehler:
        verstaendlich = _verstaendlich(fehler)
        _archivieren(betreff, text, an, anhaenge, art, vertraulich, verstaendlich)
        raise MailFehler(verstaendlich) from fehler
    ablage = ""
    # Zugangsdaten nie ins Postfach (ADR 0277)
    if e.gesendet_ablegen and (ins_postfach or not vertraulich):
        ablage = _ablegen(e, nachricht.message().as_bytes(linesep="\r\n"))
    _archivieren(betreff, text, an, anhaenge, art, vertraulich, ablage=ablage)


LOGO_CID = "tafel-logo"


def gestaltet(inhalt, betreff: str, sprache: str = "de", rtl: bool = False, zusatz: str = ""):
    """HTML-Mail im Rahmen der Tafel (``templates/mail/rahmen.html``): Balken in der Farbe der
    Tafel mit Logo und Namen, darunter ``inhalt`` (bereits maskiertes HTML), unten die Anschrift.
    Liefert ``(html, bilder)`` für ``senden(..., html=html, bilder=bilder)``; das Logo hängt als
    eingebettetes Bild an der Mail und wird nie aus dem Internet geladen. Mit ``zusatz`` ist der
    Kopf zweizeilig: der Name der Tafel klein, darunter groß der Zusatz (z. B. „Newsletter“)."""
    import mimetypes
    from types import SimpleNamespace

    from django.template.loader import render_to_string
    from django.utils.safestring import mark_safe

    from apps.core.models import TafelEinstellungen

    tafel = TafelEinstellungen.laden()
    bilder = []
    if tafel.logo:
        try:
            with tafel.logo.open("rb") as datei:
                inhalt_logo = datei.read()
        except OSError:  # Datei fehlt: Mail ohne Logo statt gar keine
            inhalt_logo = b""
        typ = mimetypes.guess_type(tafel.logo.name)[0] or "image/png"
        if inhalt_logo and typ.startswith("image/"):
            bilder.append((LOGO_CID, inhalt_logo, typ))
    html = render_to_string("mail/rahmen.html", {
        "s": SimpleNamespace(code=sprache, rtl=rtl), "tafel": tafel,
        "tafel_name": tafel.name or "Tafel", "betreff": betreff, "inhalt": mark_safe(inhalt),  # noqa: S308 – vom Aufrufer maskiert
        "logo_url": f"cid:{LOGO_CID}" if bilder else "", "zusatz": zusatz,
    })  # fmt: skip
    return html, bilder
