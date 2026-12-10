"""Notfall-Kopie (ADR 0270): bleibt still, zeigt ihren Stand und lässt sich aus der Oberfläche
zur echten Installation machen und zurück. Der Dienst „updater“ wird durch Dateien nachgestellt."""

import pytest
from django.core import mail as django_mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.core import mail, push, spiegel, telegram, update, verzeichnis
from apps.konten import rollen

pytestmark = pytest.mark.django_db
URL = reverse("core:spiegel")
SCHALTEN = reverse("core:spiegel_schalten")


@pytest.fixture
def ordner(settings, tmp_path):
    settings.BETRIEB_ORDNER = tmp_path
    zeit = timezone.localtime().strftime("%Y-%m-%dT%H:%M:%S%z")
    (tmp_path / "lebenszeichen.txt").write_text(f"zeit={zeit}\n")
    (tmp_path / "versionen.txt").write_text(f"abgerufen={zeit}\ninstalliert=2026.10.2\nfehler=\n")
    return tmp_path


@pytest.fixture
def kopie(settings):
    settings.SPIEGEL = True
    settings.SPIEGEL_BEREIT = True


def test_normale_installation_merkt_nichts(admin_client, ordner):
    assert not spiegel.aktiv() and not spiegel.bereit()
    assert admin_client.get(URL).status_code == 404
    assert admin_client.post(SCHALTEN, {"geprueft": "ja", "sicher": "ja"}).status_code == 404
    start = admin_client.get(reverse("core:start")).content.decode()
    assert "Notfall-Kopie" not in start and "spiegel-hinweis" not in start
    with pytest.raises(update.UpdateFehler, match="keine Notfall-Kopie eingerichtet"):
        spiegel.schalten(True, "Erika Beispiel")
    assert not (ordner / "dienst_auftrag.txt").exists()


def test_kopie_verschickt_nichts(kopie, monkeypatch):
    with pytest.raises(mail.MailFehler, match="Notfall-Kopie"):
        mail.senden("Betreff", "Text", ["erika@example.org"])
    assert django_mail.outbox == []
    assert push._senden("https://push.example.org/abc", b"", {}) == 0
    with pytest.raises(telegram.TelegramFehler, match="Notfall-Kopie"):
        telegram._aufruf("schluessel", "getMe")
    with pytest.raises(verzeichnis.VerzeichnisFehler, match="Notfall-Kopie"):
        verzeichnis._senden({})


def test_kopie_ruft_nichts_ab(kopie, monkeypatch):
    from apps.bank import dienst
    from apps.kalender import caldav
    from apps.vereinsportal import abruf

    with pytest.raises(dienst.BankFehler, match="Notfall-Kopie"):
        dienst._anfrage("/stand", {})
    with pytest.raises(caldav.CalDavFehler, match="Notfall-Kopie"):
        caldav._anfrage("GET", "https://kalender.example.org/", "erika", "geheim")
    with pytest.raises(abruf.AbrufFehler, match="Notfall-Kopie"):
        abruf._anfrage("/stand")

    # Die Hintergrundläufe tun auf der Kopie gar nichts
    gerufen = []
    monkeypatch.setattr(verzeichnis, "bei_bedarf_melden", lambda: gerufen.append("verzeichnis"))
    monkeypatch.setattr("apps.core.speicherplatz.stand", lambda: gerufen.append("speicher"))
    monkeypatch.setattr("apps.bank.ablauf.nachts", lambda: gerufen.append("bank"))
    call_command("benachrichtigungen_senden")
    call_command("verzeichnis_melden")
    call_command("bank_abrufen")
    assert gerufen == []


def test_stand_und_balken(admin_client, kopie, ordner):
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert "Notfall-Kopie – noch keine Sicherung eingelesen" in seite

    call_command("spiegel_stand", sicherung="2026-12-10_030000")
    s = spiegel.stand()
    assert s.sicherung == "2026-12-10_030000" and s.eingelesen and not s.fehler
    assert timezone.localtime(s.stand_von).strftime("%d.%m.%Y %H:%M") == "10.12.2026 03:00"
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert "Notfall-Kopie – Stand: 10.12.2026 03:00 Uhr" in seite and "Letzter Versuch" not in seite

    # Ein Fehlschlag lässt den Stand stehen und steht daneben
    call_command("spiegel_stand", fehler="Es ist keine vollständige Sicherung angekommen.")
    s = spiegel.stand()
    assert s.sicherung == "2026-12-10_030000" and "keine vollständige" in s.fehler
    seite = admin_client.get(URL).content.decode()
    assert "Stand: 10.12.2026 03:00 Uhr" in seite
    assert "Letzter Versuch: Es ist keine vollständige Sicherung angekommen." in seite
    # Der nächste Erfolg räumt den Fehler weg
    call_command("spiegel_stand", sicherung="2026-12-11_030000")
    assert spiegel.stand().fehler == ""
    assert spiegel.Stand(sicherung="unsinn").stand_von is None


def test_zur_echten_installation_zweimal_bestaetigen(admin_client, kopie, ordner):
    seite = admin_client.get(URL).content.decode()
    assert "Diese Kopie zur echten Installation machen" in seite
    assert "Die Hauptinstallation ist ausgefallen oder wird nicht mehr benutzt." in seite

    # Ohne Häkchen: nichts
    antwort = admin_client.post(SCHALTEN, follow=True)
    assert "Bitte bestätigen Sie zuerst den Satz mit dem Häkchen." in antwort.content.decode()
    # Mit Häkchen: erst die Rückfrage
    antwort = admin_client.post(SCHALTEN, {"geprueft": "ja"})
    assert "Wirklich zur echten Installation machen?" in antwort.content.decode()
    assert not (ordner / "dienst_auftrag.txt").exists()
    # Erst das zweite Ja erteilt den Auftrag
    antwort = admin_client.post(SCHALTEN, {"geprueft": "ja", "sicher": "ja"}, follow=True)
    assert "Der Auftrag ist erteilt." in antwort.content.decode()
    auftrag = (ordner / "dienst_auftrag.txt").read_text()
    assert "dienst=spiegel\n" in auftrag and "aktion=aus\n" in auftrag
    # Solange er läuft, gibt es keinen zweiten Knopf
    seite = admin_client.get(URL).content.decode()
    assert "Der Auftrag läuft." in seite and 'name="geprueft"' not in seite
    antwort = admin_client.post(SCHALTEN, {"geprueft": "ja", "sicher": "ja"}, follow=True)
    assert "Gerade läuft ein Update oder ein anderer Auftrag." in antwort.content.decode()


def test_wieder_zur_kopie(admin_client, settings, ordner):
    settings.SPIEGEL_BEREIT = True  # eingerichtet, läuft aber gerade als echte Installation
    assert not spiegel.aktiv()
    seite = admin_client.get(URL).content.decode()
    assert "läuft jetzt als <strong>echte Installation</strong>" in seite
    assert "Wieder zur Notfall-Kopie machen" in seite
    assert "Was hier inzwischen eingetragen wurde, darf verloren gehen." in seite
    assert "spiegel-hinweis" not in seite  # kein Balken: sie ist gerade keine Kopie
    antwort = admin_client.post(SCHALTEN, {"geprueft": "ja"})
    assert "Wirklich wieder zur Notfall-Kopie machen?" in antwort.content.decode()
    admin_client.post(SCHALTEN, {"geprueft": "ja", "sicher": "ja"})
    auftrag = (ordner / "dienst_auftrag.txt").read_text()
    assert "dienst=spiegel\n" in auftrag and "aktion=an\n" in auftrag
    with pytest.raises(update.UpdateFehler, match="schon so eingestellt"):
        spiegel.schalten(False, "Erika Beispiel")


def test_fehler_und_ohne_dienst(admin_client, kopie, ordner, settings, tmp_path):
    (ordner / "dienst_status.txt").write_text(
        "dienst=spiegel\nzustand=fehler\naktion=aus\nmeldung=Das hat nicht geklappt.\n"
    )
    (ordner / "dienst_protokoll.txt").write_text("FEHLER: Beispiel\n")
    seite = admin_client.get(URL).content.decode()
    assert "Das Umstellen hat zuletzt nicht geklappt." in seite and "FEHLER: Beispiel" in seite
    assert 'name="geprueft"' in seite  # noch einmal versuchen geht

    settings.BETRIEB_ORDNER = tmp_path / "leer"
    seite = admin_client.get(URL).content.decode()
    assert "Der Update-Dienst läuft nicht." in seite and 'name="geprueft"' not in seite
    antwort = admin_client.post(SCHALTEN, {"geprueft": "ja", "sicher": "ja"}, follow=True)
    assert "Der Update-Dienst läuft nicht" in antwort.content.decode()


def test_rechte_menue_und_demo(client, admin_client, benutzer_mit_rolle, anmelden, settings,
                               ordner):  # fmt: skip
    settings.SPIEGEL = settings.SPIEGEL_BEREIT = True
    assert URL in admin_client.get(reverse("core:start")).content.decode()
    settings.DEMO = True
    admin_client.post(SCHALTEN, {"geprueft": "ja", "sicher": "ja"})
    assert not (ordner / "dienst_auftrag.txt").exists()
    settings.DEMO = False

    admin_client.logout()
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    assert client.get(URL).status_code == 403
    assert client.post(SCHALTEN, {"geprueft": "ja", "sicher": "ja"}).status_code == 403
    assert not (ordner / "dienst_auftrag.txt").exists()
    assert URL not in client.get(reverse("core:start")).content.decode()
