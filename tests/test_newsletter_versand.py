"""Newsletter schreiben und senden (ADR 0293). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.core import mail as django_mail
from django.urls import reverse
from django.utils import timezone

from apps.core import geheimnis
from apps.core.models import MailEinstellungen, PapierkorbEintrag, TafelEinstellungen
from apps.newsletter import liste, versand
from apps.newsletter.models import Empfaenger, Rundbrief, Zustellung
from apps.serienbriefe.models import Versand

pytestmark = pytest.mark.django_db
BASIS = "https://tafel.example.org/"


@pytest.fixture(autouse=True)
def lage():
    t = TafelEinstellungen.laden()
    t.module, t.name = ["newsletter"], "Tafel Musterstadt"
    t.save()
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    Empfaenger.objects.create(email="eva@example.org", name="Eva Muster", kunde=True)
    Empfaenger.objects.create(email="olena@example.org", name="Olena Beispiel", kunde=True,
                              sprache="uk")  # fmt: skip
    Empfaenger.objects.create(email="max@example.org", name="Max Probe", spender=True)
    weg = Empfaenger.objects.create(email="weg@example.org", kunde=True)
    liste.abbestellen(weg)


def brief(**mehr):
    return Rundbrief.objects.create(betreff="Neues aus der Tafel",
                                    text="<p>Liebe Leserinnen und Leser,</p><p>es gibt Neues.</p>",
                                    **mehr)  # fmt: skip


def test_wer_bekommt_ihn():
    assert versand.empfaenger_fuer(brief()).count() == 3  # nie, wer abbestellt hat
    nur = brief(gruppen=["spender", "mitglied"])
    assert [e.email for e in versand.empfaenger_fuer(nur)] == ["max@example.org"]
    assert nur.gruppen_text == "Spender, Mitglieder" and brief().gruppen_text == "alle Angemeldeten"


def test_senden_in_portionen_mit_eigenem_link():
    r = brief(je_stunde=24)  # zwei Mails je Lauf
    assert versand.zahlen(r)["gesamt"] == 3
    assert versand.starten(r, "Clara Beispiel", BASIS) == 2
    r.refresh_from_db()
    assert r.stand == "laeuft" and r.erstellt_von == "Clara Beispiel"
    erste = django_mail.outbox[0]
    assert erste.to == ["eva@example.org"] and erste.subject == "Neues aus der Tafel"
    eva = Empfaenger.objects.get(email="eva@example.org")
    eigen = BASIS.rstrip("/") + reverse("newsletter:abbestellen", args=[liste.marke(eva)])
    html = erste.alternatives[0][0]
    assert eigen in erste.body and eigen.replace("&", "&amp;") in html
    assert "es gibt Neues." in erste.body and versand.ABBESTELLEN in erste.body
    assert "Newsletter abbestellen</a>" in html and "Tafel Musterstadt" in html
    # Kopf: Name der Tafel klein und schwarz, darunter „Newsletter“
    kopf = html[: html.index("es gibt Neues.")]
    assert kopf.index("Tafel Musterstadt</div>") < kopf.index(">Newsletter</div>")
    assert "font-size:14px;line-height:1.3;color:#000000;" in kopf
    assert "%%" not in erste.body + html
    # jede Person bekommt ihren eigenen Link
    assert eigen not in django_mail.outbox[1].body
    # wer inzwischen abbestellt, bekommt die nächste Portion nicht mehr
    liste.abbestellen(Empfaenger.objects.get(email="olena@example.org"))
    assert versand.faellige_senden() == 0
    r.refresh_from_db()
    assert r.stand == "fertig" and len(django_mail.outbox) == 2
    assert versand.zahlen(r) == {"gesamt": 3, "gesendet": 2, "fehler": 0, "offen": 0,
                                 "entfaellt": 1}  # fmt: skip
    v = Versand.objects.get(kennung=f"newsletter:{r.pk}")
    assert v.anzahl == 2 and v.mail_art == "newsletter" and v.empfaenger == []
    with pytest.raises(versand.VersandFehler):
        versand.starten(r, "x", BASIS)  # nicht zweimal


def test_zweite_sprache_nur_mit_passender_uebersetzung(monkeypatch):
    from apps.antraege import uebersetzen as ki

    r = brief()
    assert versand.sprachen(r) == [("uk", "Ukrainisch", 1, False)]
    anfragen = []

    def falsch(texte, code, zweck=""):
        anfragen.append((sorted(texte), code))
        return {k: f"[{code}] {v}" for k, v in texte.items()}

    monkeypatch.setattr(ki, "uebersetzen", falsch)
    assert versand.uebersetzen(r) == (["Ukrainisch"], [])
    assert anfragen == [(["abbestellen", "abbestellen_link", "betreff", "text"], "uk")]
    r.refresh_from_db()
    assert versand.sprachen(r) == [("uk", "Ukrainisch", 1, True)]
    assert versand.uebersetzen(r) == ([], [])  # nichts doppelt
    betreff, html = versand.vorschau(r, "uk", BASIS)
    assert betreff == "Neues aus der Tafel / [uk] Neues aus der Tafel"
    assert 'lang="uk"' in html and "[uk] Newsletter abbestellen" in html
    versand.starten(r, "Clara", BASIS)
    nach = {m.to[0]: m for m in django_mail.outbox}
    assert "[uk] <p>" not in nach["olena@example.org"].body  # Klartext ohne HTML
    assert "[uk]" in nach["olena@example.org"].body and "[uk]" not in nach["eva@example.org"].body
    # ein geänderter Text macht die Übersetzung ungültig: dann nur Deutsch
    neu = brief(uebersetzungen=r.uebersetzungen)
    neu.text = "<p>Anderer Text.</p>"
    neu.save()
    assert versand.sprachen(neu) == [("uk", "Ukrainisch", 1, False)]
    assert "[uk]" not in versand.vorschau(neu, "uk", BASIS)[1]


def test_unvollstaendige_uebersetzung_wird_nicht_uebernommen(monkeypatch):
    from apps.antraege import uebersetzen as ki

    monkeypatch.setattr(ki, "uebersetzen", lambda texte, code, zweck="": {"betreff": "x"})
    r = brief()
    assert versand.uebersetzen(r) == ([], ["Ukrainisch"])
    r.refresh_from_db()
    assert r.uebersetzungen == {}


def test_haelt_nach_drei_fehlern_an_und_laesst_sich_fortsetzen(monkeypatch):
    from apps.core import mail

    def kaputt(*a, **k):
        raise mail.MailFehler("Postfach voll")

    echt = mail.senden
    monkeypatch.setattr(mail, "senden", kaputt)
    r = brief()
    assert versand.starten(r, "Clara", BASIS) == 0
    r.refresh_from_db()
    assert r.stand == "angehalten" and "Postfach voll" in r.hinweis
    assert versand.zahlen(r)["fehler"] == 3 and versand.faellige_senden() == 0
    monkeypatch.setattr(mail, "senden", echt)
    versand.fortsetzen(r, fehler_erneut=True)
    assert r.stand == "laeuft" and versand.faellige_senden() == 3
    versand.anhalten(r)  # fertig bleibt fertig
    r.refresh_from_db()
    assert r.stand == "fertig"


def test_zustellungen_gehen_nach_der_frist_die_zahlen_bleiben():
    r = brief()
    versand.starten(r, "Clara", BASIS)
    assert versand.fristen_anwenden() == 0
    spaeter = timezone.now() + dt.timedelta(days=versand.ZUSTELLUNG_TAGE + 1)
    assert versand.fristen_anwenden(spaeter) == 3
    r.refresh_from_db()
    assert not Zustellung.objects.exists() and r.anzahl_gesendet == 3
    assert versand.zahlen(r)["gesendet"] == 3


def test_seiten_entwurf_test_senden(admin_client, admin):
    admin.email = "clara@example.org"
    admin.save()
    assert "Noch kein Newsletter" in admin_client.get(reverse("newsletter:briefe")).content.decode()
    daten = {"betreff": "Frohes neues Jahr", "gruppen": ["kunde"], "je_stunde": 120,
             "text": "<p>Hallo!</p><script>alert(1)</script>"}  # fmt: skip
    antwort = admin_client.post(reverse("newsletter:schreiben_neu"), daten)
    r = Rundbrief.objects.get()
    assert antwort["Location"] == reverse("newsletter:brief", args=[r.pk])
    assert "<script" not in r.text and r.gruppen == ["kunde"] and r.erstellt_von == str(admin)
    seite = admin_client.get(reverse("newsletter:brief", args=[r.pk])).content.decode()
    assert "Noch nichts gesendet" in seite and "Newsletter an 2 Adressen senden" in seite
    assert "fehlt – diese Empfänger bekommen nur Deutsch" in seite
    aktion = reverse("newsletter:aktion", args=[r.pk])
    admin_client.post(aktion, {"aktion": "test"})
    test = django_mail.outbox[-1]
    assert test.to == ["clara@example.org"] and test.subject == "[Test] Frohes neues Jahr"
    assert not Zustellung.objects.exists()
    # ändern nur im Entwurf
    assert admin_client.get(reverse("newsletter:schreiben", args=[r.pk])).status_code == 200
    admin_client.post(aktion, {"aktion": "senden"})
    r.refresh_from_db()
    assert r.stand == "fertig" and r.basis == "http://testserver/"
    assert {m.to[0] for m in django_mail.outbox[1:]} == {"eva@example.org", "olena@example.org"}
    assert admin_client.get(reverse("newsletter:schreiben", args=[r.pk])).status_code == 302
    seite = admin_client.get(reverse("newsletter:brief", args=[r.pk])).content.decode()
    assert "2 von 2 gesendet" in seite and "Newsletter an" not in seite
    assert "2 von 2 gesendet" in admin_client.get(
        reverse("newsletter:versand_stand", args=[r.pk])).content.decode()  # fmt: skip
    # löschen geht nur im Entwurf
    admin_client.post(aktion, {"aktion": "loeschen"})
    assert Rundbrief.objects.filter(pk=r.pk).exists()
    entwurf = brief()
    admin_client.post(reverse("newsletter:aktion", args=[entwurf.pk]), {"aktion": "loeschen"})
    assert not Rundbrief.objects.filter(pk=entwurf.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Newsletter (Entwurf)").count() == 1


def test_senden_braucht_das_eigene_recht(anmelden, benutzer_mit_rolle, recht_geben):
    from django.test import Client

    from apps.konten import rollen

    c = anmelden(Client(), benutzer_mit_rolle("bea", rollen.BUERO))
    recht_geben(rollen.BUERO, "newsletter.verwalten")
    assert c.get(reverse("newsletter:briefe")).status_code == 403
    recht_geben(rollen.BUERO, "newsletter.senden")
    assert c.get(reverse("newsletter:briefe")).status_code == 200


def test_nur_an_einzelne_empfaenger(admin_client, anmelden, benutzer_mit_rolle, recht_geben):
    from django.test import Client

    from apps.konten import rollen

    eva = Empfaenger.objects.get(email="eva@example.org")
    weg = Empfaenger.objects.get(email="weg@example.org")
    neu = reverse("newsletter:schreiben_neu")
    seite = admin_client.get(neu).content.decode()
    assert "Eva Muster · eva@example.org" in seite and "weg@example.org" not in seite
    daten = {"betreff": "Nur für Sie", "text": "<p>Hallo!</p>", "je_stunde": 100,
             "gruppen": ["spender"], "einzelne": [eva.pk]}  # fmt: skip
    admin_client.post(neu, daten)
    r = Rundbrief.objects.get()
    assert r.an_einzelne and r.gruppen_text == "1 einzelner Empfänger"
    assert [e.email for e in versand.empfaenger_fuer(r)] == ["eva@example.org"]  # nicht die Spender
    seite = admin_client.get(reverse("newsletter:brief", args=[r.pk])).content.decode()
    assert "Einzeln gewählt: Eva Muster (eva@example.org)" in seite
    assert "Newsletter an 1 Adresse senden" in seite
    # wer abbestellt hat, lässt sich nicht wählen
    assert admin_client.post(neu, {**daten, "einzelne": [weg.pk]}).status_code == 200
    assert Rundbrief.objects.count() == 1
    # ohne das Recht für die Liste: kein Feld, keine Namen, die Auswahl bleibt
    c = anmelden(Client(), benutzer_mit_rolle("bea", rollen.BUERO))
    recht_geben(rollen.BUERO, "newsletter.senden")
    aendern = reverse("newsletter:schreiben", args=[r.pk])
    assert "eva@example.org" not in c.get(aendern).content.decode()
    c.post(aendern, {"betreff": "Nur für Sie", "text": "<p>Guten Tag!</p>", "je_stunde": 100})
    r.refresh_from_db()
    assert r.an_einzelne and list(r.einzelne.all()) == [eva] and "Guten Tag" in r.text
    assert "eva@example.org" not in c.get(
        reverse("newsletter:brief", args=[r.pk])).content.decode()  # fmt: skip
    # fällt die letzte gewählte Person weg, geht der Newsletter nie stattdessen an alle
    liste.abbestellen(eva)
    assert not versand.empfaenger_fuer(r).exists()
    with pytest.raises(versand.VersandFehler):
        versand.starten(r, "Clara", BASIS)
    eva.delete()
    assert not versand.empfaenger_fuer(r).exists()
    # Auswahl leeren: wieder die Gruppen
    admin_client.post(aendern, {**daten, "einzelne": []})
    r.refresh_from_db()
    assert not r.an_einzelne and [e.email for e in versand.empfaenger_fuer(r)] == [
        "max@example.org"
    ]
