"""Newsletter selbst bestellen (ADR 0294). Alle Daten sind erfunden."""

import pytest
from django.core import mail as django_mail
from django.core import signing
from django.core.cache import cache
from django.urls import reverse

from apps.core import geheimnis
from apps.core.models import MailEinstellungen, TafelEinstellungen
from apps.newsletter import anmeldung, liste
from apps.newsletter.models import Empfaenger

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def lage(admin):
    cache.clear()
    t = TafelEinstellungen.laden()
    t.module, t.name = ["newsletter"], "Tafel Musterstadt"
    t.save()
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()


def bestellen(client, email="Eva.Muster@example.org", **mehr):
    return client.post(reverse("newsletter:anmelden"), {"email": email, **mehr})


def link_aus(nachricht) -> str:
    zeile = next(z for z in nachricht.body.splitlines() if "/newsletter/bestaetigen/" in z)
    return zeile.strip().replace("http://testserver", "")


def test_erst_der_link_traegt_ein(client):
    assert "Newsletter bestellen" in client.get(reverse("newsletter:anmelden")).content.decode()
    seite = bestellen(client, name="Eva Muster").content.decode()
    assert "Bitte sehen Sie in Ihr Postfach" in seite
    assert not Empfaenger.objects.exists()  # vor der Bestätigung wird nichts gespeichert
    nachricht = django_mail.outbox[0]
    assert nachricht.to == ["eva.muster@example.org"]
    assert nachricht.subject == "Newsletter der Tafel Musterstadt: bitte bestätigen"
    adresse = link_aus(nachricht)
    # das Öffnen allein (Mailprogramme tun das von selbst) trägt nicht ein
    assert "Ja, Newsletter bestellen" in client.get(adresse).content.decode()
    assert not Empfaenger.objects.exists()
    assert "Vielen Dank" in client.post(adresse).content.decode()
    e = Empfaenger.objects.get()
    assert (e.email, e.name, e.selbst, e.angemeldet) == ("eva.muster@example.org", "Eva Muster",
                                                         True, True)  # fmt: skip
    client.post(adresse)  # zweimal bestätigen legt nichts doppelt an
    assert Empfaenger.objects.count() == 1


def test_eigene_anmeldung_hebt_die_abbestellung_auf(client):
    e = Empfaenger.objects.create(email="max@example.org", name="Max Probe", spender=True)
    liste.abbestellen(e)
    bestellen(client, "max@example.org", name="Jemand anders")
    client.post(link_aus(django_mail.outbox[0]))
    e.refresh_from_db()
    assert e.angemeldet and e.selbst and e.spender and e.name == "Max Probe"
    assert e.abbestellt_am is None


def test_seite_verraet_nichts_und_schuettet_niemanden_zu(client):
    Empfaenger.objects.create(email="max@example.org")
    erste = bestellen(client, "max@example.org").content.decode()
    zweite = bestellen(client, "max@example.org").content.decode()
    assert (
        "Bitte sehen Sie in Ihr Postfach" in erste and "Bitte sehen Sie in Ihr Postfach" in zweite
    )
    assert len(django_mail.outbox) == 1  # je Adresse höchstens eine Mail am Tag
    # die Falle für Programme: gleiche Antwort, keine Mail
    assert "Postfach" in bestellen(client, "bot@example.org", website="x").content.decode()
    assert len(django_mail.outbox) == 1
    # zu viele Anfragen eines Besuchers
    for n in range(anmeldung.JE_BESUCHER_JE_STUNDE):
        bestellen(client, f"p{n}@example.org")
    seite = bestellen(client, "noch@example.org").content.decode()
    assert "zu viele Anmeldungen" in seite
    assert "noch@example.org" not in [m.to[0] for m in django_mail.outbox]
    assert "gültige E-Mail" in bestellen(client, "keine-adresse").content.decode()


def test_falscher_oder_alter_link(client, monkeypatch):
    assert client.get(reverse("newsletter:bestaetigen", args=["falsch"])).status_code == 404
    gut = anmeldung.marke("eva@example.org")
    echt = signing.loads

    def alt(wert, **k):
        k["max_age"] = -1
        return echt(wert, **k)

    monkeypatch.setattr(signing, "loads", alt)
    antwort = client.post(reverse("newsletter:bestaetigen", args=[gut]))
    assert antwort.status_code == 404 and "gilt nicht mehr" in antwort.content.decode()
    assert not Empfaenger.objects.exists()


def test_notfall_kopie_und_ausgeschaltetes_modul(client, monkeypatch):
    from apps.core import spiegel

    monkeypatch.setattr(spiegel, "aktiv", lambda: True)
    assert "gerade nicht möglich" in bestellen(client).content.decode()
    assert not django_mail.outbox
    t = TafelEinstellungen.laden()
    t.module = []
    t.save()
    assert client.get(reverse("newsletter:anmelden")).status_code in (302, 403, 404)


def test_liste_nennt_die_adresse_fuer_die_homepage(admin_client):
    seite = admin_client.get(reverse("newsletter:liste")).content.decode()
    assert "http://testserver/newsletter/" in seite
