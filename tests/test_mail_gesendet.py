"""Kopie gesendeter Mails im Ordner „Gesendet“ beim Anbieter (IMAP, ADR 0277). Der IMAP-Server
ist nachgebaut; alle Namen und Adressen sind erfunden."""

import imaplib
import socket

import pytest
from django.core import mail as django_mail
from django.urls import reverse

from apps.core import geheimnis, mail
from apps.core.models import GesendeteMail, MailEinstellungen

pytestmark = pytest.mark.django_db

MAIL_SEITE = reverse("core:mail_einstellungen")


class FalscherImap:
    """Merkt sich, was abgelegt wird. ``ordner`` wie die Antwort auf LIST."""

    abgelegt: list = []
    angemeldet: list = []

    def __init__(self, ordner=None, fehler=None):
        self.ordner = (
            ordner
            if ordner is not None
            else [
                b'(\\HasNoChildren) "/" "INBOX"',
                b'(\\HasNoChildren \\Sent) "/" "Gesendete Objekte"',
                b'(\\HasNoChildren) "/" "Entw&APw-rfe"',
            ]
        )
        self.fehler = fehler

    def login(self, benutzer, passwort):
        if self.fehler:
            raise self.fehler
        FalscherImap.angemeldet.append((benutzer, passwort))

    def list(self):
        return "OK", self.ordner

    def append(self, ordner, merkmale, zeit, roh):
        FalscherImap.abgelegt.append((ordner, merkmale, roh))
        return "OK", [b"APPEND completed"]

    def logout(self):
        pass


@pytest.fixture
def imap(monkeypatch):
    FalscherImap.abgelegt, FalscherImap.angemeldet = [], []
    stand = {"server": FalscherImap()}

    def verbinden(e):
        stand["server"].login(e.benutzer, mail._passwort(e))
        return stand["server"]

    monkeypatch.setattr(mail, "_imap", verbinden)
    return stand


@pytest.fixture
def mailserver():
    e = MailEinstellungen.laden()
    e.server, e.benutzer, e.absender = "smtp.example.org", "tafel", "tafel@example.org"
    e.passwort_verschluesselt = geheimnis.verschluesseln("nur-test")
    e.gesendet_ablegen, e.imap_server = True, "imap.example.org"
    e.save()
    return e


def test_gesendete_mail_wird_abgelegt(mailserver, imap):
    mail.senden("Dank", "Vielen Dank, Erika Beispiel", ["erika@example.org"], art="spenden")
    assert len(django_mail.outbox) == 1
    ((ordner, merkmale, roh),) = FalscherImap.abgelegt
    assert ordner == '"Gesendete Objekte"' and merkmale == r"(\Seen)"
    assert FalscherImap.angemeldet == [("tafel", "nur-test")]  # dieselben Zugangsdaten
    # Die Kopie ist genau die verschickte Mail (gleiche Kennung)
    gesendet = django_mail.outbox[0].message()
    assert gesendet["Message-ID"].encode() in roh and b"Dank" in roh
    assert GesendeteMail.objects.get().ablage_fehler == ""


def test_zugangsdaten_werden_nie_abgelegt(mailserver, imap):
    mail.senden("Ihr Zugang", "Link zum Passwort", ["max@example.org"], art="zugang",
                vertraulich=True)  # fmt: skip
    assert len(django_mail.outbox) == 1 and not FalscherImap.abgelegt


def test_link_eines_kunden_steht_in_gesendet(mailserver, imap):
    """Nur fürs Archiv im Programm vertraulich (Angebot eines Platzes): im Postfach wie jede Mail."""
    mail.senden("Ihr Platz", "Link zur Zusage", ["erika@example.org"], art="kunde",
                vertraulich=True, ins_postfach=True)  # fmt: skip
    assert len(FalscherImap.abgelegt) == 1 and b"Link zur Zusage" in FalscherImap.abgelegt[0][2]
    archiv = GesendeteMail.objects.get()
    assert archiv.vertraulich and archiv.text == ""


def test_ohne_schalter_keine_ablage(mailserver, imap):
    mailserver.gesendet_ablegen = False
    mailserver.save()
    mail.senden("Dank", "x", ["erika@example.org"])
    assert not FalscherImap.abgelegt and not FalscherImap.angemeldet


def test_eigener_ordner_mit_umlaut(mailserver, imap):
    mailserver.gesendet_ordner = "Entwürfe"
    mailserver.save()
    mail.senden("Dank", "x", ["erika@example.org"])
    assert FalscherImap.abgelegt[0][0] == '"Entw&APw-rfe"'


def test_ueblicher_name_ohne_kennzeichnung(mailserver, imap):
    imap["server"] = FalscherImap(ordner=[b'(\\HasNoChildren) "." INBOX',
                                          b'(\\HasNoChildren) "." INBOX.Sent'])  # fmt: skip
    mail.senden("Dank", "x", ["erika@example.org"])
    assert FalscherImap.abgelegt[0][0] == '"INBOX.Sent"'


def test_kein_ordner_gefunden(mailserver, imap):
    imap["server"] = FalscherImap(ordner=[b'(\\HasNoChildren) "/" "INBOX"'])
    mail.senden("Dank", "x", ["erika@example.org"])  # die Mail geht trotzdem raus
    assert len(django_mail.outbox) == 1
    assert "Kein Ordner „Gesendet“ gefunden" in GesendeteMail.objects.get().ablage_fehler


@pytest.mark.parametrize("fehler, text", [
    (imaplib.IMAP4.error("AUTHENTICATIONFAILED"), "Anmeldung oder Ablage am IMAP-Server"),
    (socket.gaierror("unbekannt"), "IMAP-Server nicht erreichbar"),
])  # fmt: skip
def test_fehlgeschlagene_ablage_haelt_das_senden_nicht_auf(mailserver, imap, fehler, text):
    imap["server"] = FalscherImap(fehler=fehler)
    mail.senden("Dank", "x", ["erika@example.org"])
    assert len(django_mail.outbox) == 1
    archiv = GesendeteMail.objects.get()
    assert archiv.fehler == "" and text in archiv.ablage_fehler


def test_archiv_zeigt_fehlende_ablage(admin_client, mailserver, imap):
    imap["server"] = FalscherImap(fehler=socket.gaierror("unbekannt"))
    mail.senden("Dank", "x", ["erika@example.org"])
    liste = admin_client.get(reverse("core:mails")).content.decode()
    assert "nicht in „Gesendet“" in liste
    seite = admin_client.get(reverse("core:mail", args=[GesendeteMail.objects.get().pk]))
    assert "Gesendet, aber nicht in „Gesendet“ abgelegt" in seite.content.decode()


def test_ordnernamen_hin_und_zurueck():
    for name in ("Gesendet", "Gesendete Objekte", "Entwürfe", "A&B", 'Ordner "x"'):
        kodiert = mail._ordner_schreiben(name)
        assert kodiert.startswith('"') and kodiert.isascii()
        inhalt = kodiert[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        assert mail._ordner_lesen(inhalt.encode()) == name


def test_einstellungen_speichern(admin_client):
    daten = {"server": "smtp.example.org", "port": "587", "verschluesselung": "starttls",
             "benutzer": "tafel", "absender": "tafel@example.org"}  # fmt: skip
    admin_client.post(MAIL_SEITE, {**daten, "gesendet_ablegen": "on"})
    assert not MailEinstellungen.laden().gesendet_ablegen  # ohne IMAP-Server nicht gespeichert
    falsch = {**daten, "gesendet_ablegen": "on", "imap_server": "smtp.example.org"}
    seite = admin_client.post(MAIL_SEITE, falsch).content.decode()
    assert "ist ein Server zum Senden" in seite
    richtig = {**daten, "gesendet_ablegen": "on", "imap_server": "imap.example.org"}
    admin_client.post(MAIL_SEITE, {**richtig, "imap_port": "143"})
    e = MailEinstellungen.laden()
    assert e.gesendet_ablegen and e.imap_server == "imap.example.org" and e.imap_port == 143
    admin_client.post(MAIL_SEITE, daten)  # fehlt der Port, bleibt er
    assert MailEinstellungen.laden().imap_port == 143


def test_verbindung_pruefen_zeigt_ordner(admin_client, mailserver, imap, monkeypatch):
    monkeypatch.setattr(mail, "verbindung_pruefen", lambda: None)
    seite = admin_client.post(MAIL_SEITE, {"pruefen": "1"}, follow=True).content.decode()
    assert "im Ordner „Gesendete Objekte“ abgelegt" in seite and "sicherung-ok" in seite
    assert '<option value="Entwürfe">' in seite  # Ordner als Vorschläge
    imap["server"] = FalscherImap(ordner=[b'(\\HasNoChildren) "/" "INBOX"'])
    seite = admin_client.post(MAIL_SEITE, {"pruefen": "1"}, follow=True).content.decode()
    assert "kein Ordner als „Gesendet“ gekennzeichnet" in seite and "sicherung-fehler" in seite
    imap["server"] = FalscherImap(fehler=imaplib.IMAP4.error("AUTHENTICATIONFAILED"))
    seite = admin_client.post(MAIL_SEITE, {"pruefen": "1"}, follow=True).content.decode()
    assert "Ablage in „Gesendet“ fehlgeschlagen" in seite


def test_gewaehlter_ordner_fehlt_im_postfach(mailserver, imap):
    mailserver.gesendet_ordner = "Gibt es nicht"
    mailserver.save()
    with pytest.raises(mail.MailFehler, match="gibt es im Postfach nicht"):
        mail.ablage_pruefen()
