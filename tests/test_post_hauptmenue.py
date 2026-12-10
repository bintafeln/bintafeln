"""Hauptbereich „Post und Formulare“ (ADR 0216): Antworten der Ausgabestellen direkt an der Post der
Verwaltung, Posteingang der Verwaltung zum Nachlesen. Alle Daten sind erfunden."""

import pytest
from django.core import mail as django_mail
from django.test import Client, RequestFactory
from django.urls import reverse

from apps.core.menue import menue
from apps.konten import rollen
from apps.kunden import eulenpost
from apps.kunden.models import Ausgabestelle, StellenNachricht

pytestmark = pytest.mark.django_db
EINGANG = reverse("kunden:post_eingang")
POSTFACH = reverse("kunden:postfach")
SCHREIBEN = POSTFACH  # „Post von uns“ (ADR 0226)


@pytest.fixture
def lage(admin, benutzer_mit_rolle, anmelden, settings):
    from apps.core.models import MailEinstellungen, TafelEinstellungen

    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    e = MailEinstellungen.laden()
    e.server, e.absender = "smtp.example.org", "absender@example.org"
    e.save()
    t = TafelEinstellungen.laden()
    t.email = "verwaltung@example.org"
    t.save()
    mitte = Ausgabestelle.objects.create(name="Mitte")
    nord = Ausgabestelle.objects.create(name="Nord")
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    anton.ausgabestellen.set([mitte])
    nora = benutzer_mit_rolle("nora", rollen.AUSGABESTELLE)
    nora.ausgabestellen.set([nord])
    return anmelden(Client(), anton), anmelden(Client(), nora), mitte, nord


def _bereiche(benutzer):
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    return {b["titel"]: [e["titel"] for e in b["eintraege"]] for b in menue(anfrage)
            if "eintraege" in b}  # fmt: skip


def test_menue_post_fuer_verwaltung_und_ausgabestelle(lage, admin):
    c, *_ = lage
    # Die Verwaltung liest die Post an die Ausgabestellen nur einmal (ADR 0226)
    verwaltung = ["Post an uns", "Post von uns", "Nachricht an die Verwaltung",
                  # Serienbriefe und Formulare stehen mit unter der Post (ADR 0267)
                  "Serienbrief erstellen", "Vorlagen und Versände", "Formulare",
                  # darunter „Einstellungen“ mit allem zu Mails
                  "E-Mail", "Mail-Empfänger", "Gesendete Mails"]  # fmt: skip
    assert _bereiche(admin)["Post und Formulare"] == verwaltung
    anton = c.get("/").wsgi_request.user
    assert _bereiche(anton)["Post und Formulare"] == [
        "Post der Verwaltung",
        "Nachricht an die Verwaltung",
        "Formulare",
    ]


def test_ausgabestelle_antwortet_auf_post(lage, admin, admin_client,
                                          django_capture_on_commit_callbacks):  # fmt: skip
    c, n_client, mitte, nord = lage
    r = eulenpost.schreiben([mitte, nord], admin, "Kühlware", "Morgen keine Kühlware.", True)
    empfang = r.empfaenge.get(stelle=mitte)
    # der Hinweis der Eule und das Postfach bieten die Antwort an
    antworten = reverse("kunden:post_antworten", args=[empfang.pk])
    ziel = f"{POSTFACH}?antworten={empfang.pk}#post-{empfang.pk}"
    assert ziel in c.get("/").content.decode()
    seite = c.get(POSTFACH, {"antworten": empfang.pk}).content.decode()
    assert antworten in seite and '<details class="nachricht-antwort" open>' in seite
    assert '<details class="nachricht-antwort" open>' not in c.get(POSTFACH).content.decode()
    # ohne Text: nichts gespeichert
    assert c.post(antworten, {"text": "  "}).url == ziel
    assert not StellenNachricht.objects.exists()
    with django_capture_on_commit_callbacks(execute=True):
        assert c.post(antworten, {"text": "Verstanden, wir sagen es an."}).url == (
            f"{POSTFACH}#post-{empfang.pk}")  # fmt: skip
    n = StellenNachricht.objects.get()
    assert (n.rundschreiben, n.stelle, n.von) == (r, mitte, "anton")
    assert n.betreff == "Antwort: Kühlware"
    empfang.refresh_from_db()
    assert empfang.gelesen_am and empfang.gelesen_von == "anton"  # wer antwortet, hat gelesen
    # die Mail an die Verwaltung bleibt, mit Link in den Posteingang
    gesendet = django_mail.outbox[-1]
    assert gesendet.to == ["verwaltung@example.org"]
    assert "Antwort auf Ihre Post" in gesendet.body and EINGANG in gesendet.body
    # die Ausgabestelle sieht ihre Antwort unter der Post, die andere Ausgabestelle nicht
    assert "Verstanden, wir sagen es an." in c.get(POSTFACH).content.decode()
    assert "Verstanden, wir sagen es an." not in n_client.get(POSTFACH).content.decode()
    # fremde Post lässt sich nicht beantworten
    fremd = reverse("kunden:post_antworten", args=[r.empfaenge.get(stelle=nord).pk])
    assert c.post(fremd, {"text": "x"}).status_code == 404
    assert c.get(antworten).status_code == 405
    # Verwaltung: im Posteingang und unter der gesendeten Post
    eingang = admin_client.get(EINGANG).content.decode()
    assert (
        "Verstanden, wir sagen es an." in eingang and "Antwort auf Ihre Post „Kühlware“" in eingang
    )
    gesendet_seite = admin_client.get(SCHREIBEN).content.decode()
    assert "Antwort von Mitte" in gesendet_seite
    assert "Unter „Post an uns“ beantworten" in gesendet_seite
    # die Verwaltung antwortet zurück: steht bei der Ausgabestelle unter der Post und auf der
    # Startseite; im Posteingang bleibt alles zum Nachlesen unter „Erledigt“
    admin_client.post(EINGANG, {"stellen_nachricht": n.pk, "antwort": "Danke!"})
    assert "Danke!" in c.get(POSTFACH).content.decode() and "Danke!" in c.get("/").content.decode()
    nachher = admin_client.get(EINGANG).content.decode()
    assert "Offen (0)" in nachher and "Erledigt (1)" in nachher and "Danke!" in nachher
    assert "Ihre Antwort" in admin_client.get(SCHREIBEN).content.decode()


def test_posteingang_nur_fuer_die_verwaltung_und_zahl_im_menue(lage, admin, admin_client):
    c, _, mitte, _ = lage
    assert c.get(EINGANG).status_code == 403
    assert c.post(EINGANG, {"stellen_nachricht": 1}).status_code == 403
    StellenNachricht.objects.create(stelle=mitte, von="anton", betreff="Schlüssel", text="Wo?")
    anfrage = RequestFactory().get("/")
    anfrage.user = admin
    post = next(b for b in menue(anfrage) if b["titel"] == "Post und Formulare")
    assert post["zahl"] == 1 and post["eintraege"][0]["zahl"] == 1
    # Nachrichten ohne Kunden stehen nicht mehr bei den Nachrichten zu Kunden; alte Links aus
    # Mails führen in den Posteingang
    nachrichten = reverse("kunden:nachrichten")
    assert "Schlüssel" not in admin_client.get(nachrichten).content.decode()
    assert admin_client.get(nachrichten, {"anliegen": "allgemein"}).url == EINGANG
    assert "ohne Kunde" not in admin_client.get("/").content.decode()


def test_antwort_bleibt_wenn_die_post_geloescht_wird(lage, admin):
    c, _, mitte, _ = lage
    r = eulenpost.schreiben([mitte], admin, "Betreff", "Text")
    n = eulenpost.antworten(r.empfaenge.get(), admin, "Antwort")
    r.delete()
    n.refresh_from_db()
    assert n.rundschreiben is None and n.text == "Antwort"
    assert eulenpost.postfach(mitte) == []
