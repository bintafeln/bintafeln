"""Zuwendungsbestätigung zu einer Spende erstellen und verschicken (ADR 0236). Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core import mail as postfach
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import geheimnis
from apps.core.models import MailEinstellungen
from apps.serienbriefe.models import SPENDENDANK, SPENDENDANK_SACH, Vorlage
from apps.spenden import versand
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
JAHR = 2026


@pytest.fixture
def einstellungen():
    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von = "Erika Muster, Kassenwartin"
    e.save()
    return e


@pytest.fixture
def mailserver():
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()


@pytest.fixture
def vorlage():
    return Vorlage.objects.create(name="Dank für Spende", betreff="Danke für Ihre Spende",
                                  verwendung=SPENDENDANK,
                                  text="{anrede}\n\nvielen Dank für Ihre Spende über "
                                       "{spendensumme}.")  # fmt: skip


@pytest.fixture
def spende():
    a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Muster",
                               strasse="Weg 3", plz="12345", ort="Musterstadt",
                               email="erika@example.org")  # fmt: skip
    return Spende.objects.create(adresse=a, datum=dt.date(JAHR, 3, 1), betrag=Decimal("50"))


def test_planen_einzeln_und_sammel(einstellungen, spende):
    p = versand.planen(spende)
    assert not p.hindernis and p.spenden == [spende] and not p.sammel
    Spende.objects.create(adresse=spende.adresse, datum=dt.date(JAHR, 5, 1), betrag=Decimal("20"))
    p = versand.planen(spende)
    assert p.sammel and p.summe == Decimal("70")


def test_planen_hindernisse(spende, einstellungen):
    spende.verschickt_von_hand = True
    spende.save()
    assert "anderem Weg" in versand.planen(spende).hindernis
    spende.verschickt_von_hand = False
    spende.save()
    SpendenEinstellungen.objects.update(finanzamt="")
    assert "Finanzamt" in versand.planen(spende).hindernis


def test_vorschau_stellt_nichts_aus(admin_client, einstellungen, mailserver, vorlage, spende):
    seite = admin_client.get(reverse("spenden:versenden", args=[spende.pk])).content.decode()
    assert "Weiter zur Vorschau" in seite and "Dank für Spende (Vorgabe)" in seite
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    seite = admin_client.get(url, {"weg": "email", "vorlage": ""}).content.decode()
    assert "erika@example.org" in seite and "Danke für Ihre Spende" in seite
    assert "Zuwendungsbestaetigung-1.pdf" in seite and "data:image/png;base64," in seite
    assert "Jetzt per E-Mail senden" in seite
    assert not Zuwendungsbestaetigung.objects.exists()
    seite = admin_client.get(url, {"weg": "brief", "vorlage": vorlage.pk}).content.decode()
    assert "Dankesbrief" in seite and seite.count("data:image/png;base64,") >= 2
    assert not Zuwendungsbestaetigung.objects.exists()


def test_senden_per_mail(admin_client, einstellungen, mailserver, vorlage, spende):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    antwort = admin_client.post(url, {"weg": "email", "vorlage": vorlage.pk, "aktion": "senden"})
    b = Zuwendungsbestaetigung.objects.get()
    assert antwort.url.endswith(f"?stand=email&nummer={b.nummer}")
    nachricht = postfach.outbox[0]
    assert nachricht.to == ["erika@example.org"] and "Sehr geehrte Frau Muster" in nachricht.body
    assert nachricht.attachments[0][0] == f"Zuwendungsbestaetigung-{b.nummer}.pdf"
    assert b.versandt_weg == "email" and b.versandt_an == "erika@example.org"
    spende.refresh_from_db()
    assert spende.bestaetigt and spende.bedankt_am
    seite = admin_client.get(antwort.url).content.decode()
    assert "Verschickt: Zuwendungsbestätigung Nr." in seite
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "Erneut drucken oder senden" in seite and "per E-Mail an erika@example.org" in seite


def test_ohne_vorlage_kurzer_text(admin_client, einstellungen, mailserver, spende):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    admin_client.post(url, {"weg": "email", "vorlage": "0", "aktion": "senden"})
    assert "anbei erhalten Sie Ihre Zuwendungsbestätigung" in postfach.outbox[0].body
    # steht in der Liste „Versände“ – ohne Dankesbrief ohne Beispiel
    from apps.serienbriefe.models import Versand

    (versand,) = Versand.objects.all()
    assert versand.anzahl == 1 and versand.auswahl == "Zuwendungsbestätigung"
    assert not versand.text and not versand.kennung
    seite = admin_client.get(reverse("serienbriefe:vorlagen")).content.decode()
    assert "?art=spenden" in seite and ">Beispiel<" not in seite
    assert not Spende.objects.get().bedankt_am  # ohne Dankesbrief kein Dank vermerkt


def test_mail_gestaltet_ohne_dankes_pdf(admin_client, einstellungen, mailserver, vorlage, spende):
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.name, t.telefon = "Tafel Musterstadt", "01234 5678"
    t.save()
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    admin_client.post(url, {"weg": "email", "vorlage": vorlage.pk, "aktion": "senden"})
    nachricht = postfach.outbox[0]
    html = nachricht.alternatives[0][0]
    assert "Tafel Musterstadt" in html and "01234 5678" in html and "max-width:620px" in html
    assert [a[0] for a in nachricht.attachments] == ["Zuwendungsbestaetigung-1.pdf"]


def test_text_in_der_vorschau_aendern(admin_client, einstellungen, mailserver, vorlage, spende):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    seite = admin_client.get(url, {"weg": "email", "vorlage": vorlage.pk}).content.decode()
    assert "Text der E-Mail ändern" in seite and "vielen Dank für Ihre Spende" in seite
    daten = {
        "weg": "email",
        "vorlage": vorlage.pk,
        "betreff": "Herzlichen Dank, Frau Muster",
        "text": "<p>Liebe Frau Muster, Ihre Spende hilft sehr.</p><script>x()</script>",
    }
    seite = admin_client.post(url, {**daten, "aktion": "aktualisieren"}).content.decode()
    assert "Ihre Spende hilft sehr" in seite and "Herzlichen Dank, Frau Muster" in seite
    assert "x()" not in seite and not Zuwendungsbestaetigung.objects.exists()
    assert not postfach.outbox
    admin_client.post(url, {**daten, "aktion": "senden"})
    nachricht = postfach.outbox[0]
    assert nachricht.subject == "Herzlichen Dank, Frau Muster"
    assert "Ihre Spende hilft sehr" in nachricht.body and "x()" not in nachricht.alternatives[0][0]
    assert Vorlage.objects.get(pk=vorlage.pk).text.startswith("{anrede}")  # Vorlage bleibt


def test_leerer_text_nimmt_die_vorlage(einstellungen, vorlage, spende, admin_user):
    p = versand.planen(spende)
    b = versand.ausstellen(p, admin_user)
    betreff, text, _html, _bilder = versand.mail_inhalt(p, b, vorlage, "  ", " ")
    assert betreff == "Danke für Ihre Spende" and "vielen Dank für Ihre Spende" in text
    betreff, text, html, logo = versand.mail_inhalt(p, b, None, "Anbei", "<p>Kurz</p>")
    assert betreff == "Anbei" and "Kurz" in text and "Kurz" in html and logo == []


def test_vorlage_fuer_sachspende(vorlage, spende):
    sach = Spende.objects.create(adresse=spende.adresse, datum=dt.date(JAHR, 4, 1),
                                 art=Spende.Art.SACH, betrag=Decimal("30"),
                                 beschreibung="Kinderkleidung")  # fmt: skip
    assert versand.standard_vorlage(sach) == vorlage  # ohne eigene: die für Geldspenden
    eigene = Vorlage.objects.create(name="Dank Sachspende", betreff="Danke für die Sachspende",
                                    verwendung=SPENDENDANK_SACH, text="Danke!")  # fmt: skip
    assert versand.standard_vorlage(sach) == eigene
    assert versand.standard_vorlage(spende) == vorlage
    assert Vorlage.objects.get(pk=vorlage.pk).verwendung == SPENDENDANK  # bleibt


def test_mail_logo(einstellungen, settings, tmp_path):
    import io

    from django.core.files.base import ContentFile
    from PIL import Image

    from apps.core.models import TafelEinstellungen
    from apps.serienbriefe import gestaltung

    settings.MEDIA_ROOT = tmp_path
    assert gestaltung.mail_logo() == []
    puffer = io.BytesIO()
    Image.new("RGB", (900, 300), "green").save(puffer, "PNG")
    t = TafelEinstellungen.laden()
    t.logo.save("logo.png", ContentFile(puffer.getvalue()))
    [(cid, inhalt, typ)] = gestaltung.mail_logo()
    assert cid == gestaltung.LOGO_CID and typ == "image/png"
    assert Image.open(io.BytesIO(inhalt)).size[0] <= 480
    assert 'src="cid:tafel-logo"' in gestaltung.mail_html("<p>x</p>", logo=True)
    t.logo.save("kaputt.png", ContentFile(b"kein bild"))
    assert gestaltung.mail_logo() == []


def test_drucken(admin_client, einstellungen, vorlage, spende, pdf_text):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    # ohne Mailserver geht nur der Brief, auch wenn E-Mail gewählt war
    antwort = admin_client.post(url, {"weg": "email", "vorlage": vorlage.pk, "aktion": "drucken"})
    b = Zuwendungsbestaetigung.objects.get()
    assert b.versandt_weg == "brief" and not postfach.outbox
    seite = admin_client.get(antwort.url).content.decode()
    assert "PDF zum Drucken öffnen" in seite
    pdf = admin_client.get(reverse("spenden:versand_brief", args=[b.nummer]),
                           {"vorlage": vorlage.pk})  # fmt: skip
    assert pdf["Content-Type"] == "application/pdf"
    text = pdf_text(pdf)
    assert "vielen Dank für Ihre Spende" in text and "Zuwendungen" in text


def test_abbrechen(admin_client, einstellungen, spende):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    antwort = admin_client.post(url, {"weg": "brief", "vorlage": "0", "aktion": "abbrechen"})
    seite = admin_client.get(antwort.url).content.decode()
    assert "Es wurde nichts ausgestellt" in seite
    assert not Zuwendungsbestaetigung.objects.exists()


def test_mailfehler(admin_client, einstellungen, mailserver, spende, monkeypatch):
    from apps.core import mail

    def kaputt(*a, **k):
        raise mail.MailFehler("Mailserver nicht erreichbar.")

    monkeypatch.setattr(mail, "senden", kaputt)
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    seite = admin_client.post(url, {"weg": "email", "vorlage": "0", "aktion": "senden"})
    seite = seite.content.decode()
    assert "Mailserver nicht erreichbar" in seite and "Stattdessen ausdrucken" in seite
    b = Zuwendungsbestaetigung.objects.get()
    assert b.versandt_am is None  # ausgestellt, aber nicht verschickt


def test_hindernis_ohne_knopf(admin_client, spende):
    seite = admin_client.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "Zuwendungsbestätigung erstellen<" not in seite  # Angaben für Bestätigungen fehlen
    antwort = admin_client.get(reverse("spenden:versand_vorschau", args=[spende.pk]))
    assert antwort.status_code == 302


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, spende):
    from apps.konten import rollen

    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    for name in ("spenden:versenden", "spenden:versand_vorschau", "spenden:versand_ergebnis"):
        assert client.get(reverse(name, args=[spende.pk])).status_code == 403


def test_auskunft_nennt_versand(admin_client, einstellungen, mailserver, spende, pdf_text):
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    admin_client.post(url, {"weg": "email", "vorlage": "0", "aktion": "senden"})
    text = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[spende.adresse_id])))
    assert "Zuwendungsbestätigung Nr. 1 verschickt am" in " ".join(text.split())
    assert "erika@example.org" in text


def test_serien_dankesbriefe_nehmen_dieselbe_vorlage(vorlage):
    from apps.spenden.forms import DankForm

    Vorlage.objects.create(name="Anderer Brief", betreff="x", text="y")
    assert DankForm(jahre=[JAHR]).fields["vorlage"].initial == vorlage


def test_dankesbrief_in_der_vorschau_waehlen(admin_client, einstellungen, mailserver, vorlage,
                                             spende):  # fmt: skip
    andere = Vorlage.objects.create(name="Kurzer Dank", betreff="Kurz danke", text="{anrede}")
    url = reverse("spenden:versand_vorschau", args=[spende.pk])
    seite = admin_client.get(url, {"weg": "email", "vorlage": ""}).content.decode()
    wahl = seite.split('class="versand-vorlage-wahl"')[1].split("</form>")[0]
    assert "data-sofort" in wahl and 'name="weg" value="email"' in wahl
    assert f'<option value="{vorlage.pk}" selected>Dank für Spende (Vorgabe)' in wahl
    assert f'<option value="{andere.pk}">Kurzer Dank' in wahl and 'value="0"' in wahl
    seite = admin_client.get(url, {"weg": "email", "vorlage": andere.pk}).content.decode()
    assert "Kurz danke" in seite and f'<option value="{andere.pk}" selected>' in seite
    assert f'name="vorlage" value="{andere.pk}"' in seite  # Senden nimmt den gewählten Brief


def test_knopf_auf_der_adressseite(admin_client, admin_user, einstellungen, mailserver, spende):
    """Vom Spender aus: eine Box für alle Jahre; angeboten wird, was links angehakt ist (die
    Knöpfe baut ``bestaetigung_wahl.js``); eine ausgestellte, noch nicht verschickte Bestätigung
    lässt sich von dort verschicken."""
    a = spende.adresse
    seite = reverse("adressen:adresse", args=[a.pk])
    inhalt = admin_client.get(seite).content.decode()
    box = inhalt.split('id="bescheinigungen"')[1].split("</script>")[0]
    assert "Haken Sie links die Spenden an" in box and "bestaetigung_wahl.js" in box
    assert f'value="{spende.pk}"' in inhalt and f'data-jahr="{JAHR}"' in inhalt
    assert f"{JAHR} erstellen und verschicken" not in box  # kein fester Knopf je Jahr mehr
    zweite = Spende.objects.create(adresse=a, art=Spende.Art.GELD, datum=dt.date(JAHR, 6, 1),
                                   betrag=Decimal("20"))  # fmt: skip
    (eintrag,) = versand.fuer_adresse(a)
    assert eintrag["anzahl"] == 2 and eintrag["spende"] in (spende, zweite)
    assert eintrag["summe"] == spende.betrag + zweite.betrag and eintrag["nummer"] is None
    assert sorted(eintrag["pks"]) == sorted([spende.pk, zweite.pk])
    assert admin_client.get(seite).content.decode().count("data-bestaetigbar") == 2
    # ausgestellt, aber noch nicht verschickt
    b = versand.ausstellen(versand.planen(spende), admin_user)
    (eintrag,) = versand.fuer_adresse(a)
    assert eintrag["nummer"] == b.nummer and eintrag["anzahl"] == 2
    assert f"Bestätigung Nr. {b.nummer} verschicken" in admin_client.get(seite).content.decode()
    # verschickt: nichts mehr zu tun
    Zuwendungsbestaetigung.objects.filter(pk=b.pk).update(
        versandt_am=dt.datetime(JAHR, 7, 1, 12, tzinfo=dt.UTC)
    )
    assert versand.fuer_adresse(a) == []
    inhalt = admin_client.get(seite).content.decode()
    assert 'id="bescheinigungen"' not in inhalt and "verschickt 01.07." in inhalt
    # ohne vollständige Anschrift gibt es keinen Knopf für Neues
    Spende.objects.create(adresse=a, art=Spende.Art.GELD, datum=dt.date(JAHR, 8, 1),
                          betrag=Decimal("5"))  # fmt: skip
    Adresse.objects.filter(pk=a.pk).update(plz="")
    a.refresh_from_db()
    assert versand.fuer_adresse(a) == []


def test_nur_die_angehakten_spenden(admin_client, admin_user, einstellungen, mailserver, spende):
    """Mit ``?nur=`` kommt nur auf die Bestätigung, was auf der Adressseite angehakt war; die
    übrigen offenen Spenden des Jahres bleiben offen. Die Auswahl geht durch alle Schritte."""
    a = spende.adresse
    zweite = Spende.objects.create(adresse=a, art=Spende.Art.GELD, datum=dt.date(JAHR, 6, 1),
                                   betrag=Decimal("20"))  # fmt: skip
    dritte = Spende.objects.create(adresse=a, art=Spende.Art.GELD, datum=dt.date(JAHR, 7, 1),
                                   betrag=Decimal("30"))  # fmt: skip
    fremd = Spende.objects.create(adresse=a, art=Spende.Art.GELD, datum=dt.date(JAHR - 1, 7, 1),
                                  betrag=Decimal("40"))  # fmt: skip
    # ohne Auswahl wie bisher alle des Jahres
    assert len(versand.planen(spende).spenden) == 3 and versand.planen(spende).nur is None
    # die Auswahl: nur dieses Jahr zählt, die Spende selbst gehört immer dazu
    plan = versand.planen(spende, versand.nur_lesen(f"{zweite.pk},{fremd.pk},x"))
    assert plan.spenden == [spende, zweite] or plan.spenden == [zweite, spende]
    assert plan.nur == {spende.pk, zweite.pk} and plan.sammel
    # alles angehakt ist keine Auswahl mehr
    assert versand.planen(spende, frozenset({zweite.pk, dritte.pk})).nur is None
    nur = plan.nur_wert
    eins = admin_client.get(reverse("spenden:versenden", args=[spende.pk]), {"nur": nur})
    text = eins.content.decode()
    assert "über die 2 angehakten Spenden" in text and f'name="nur" value="{nur}"' in text
    zwei = admin_client.get(reverse("spenden:versand_vorschau", args=[spende.pk]),
                            {"nur": nur, "weg": "brief", "vorlage": "0"})  # fmt: skip
    assert zwei.content.decode().count(f'name="nur" value="{nur}"') == 2
    antwort = admin_client.post(reverse("spenden:versand_vorschau", args=[spende.pk]),
                                {"nur": nur, "weg": "brief", "vorlage": "0",
                                 "aktion": "drucken"})  # fmt: skip
    assert antwort.status_code == 302
    b = Zuwendungsbestaetigung.objects.get()
    assert set(b.spenden.all()) == {spende, zweite} and b.betrag == spende.betrag + 20
    dritte.refresh_from_db()
    assert dritte.bestaetigung_id is None
    # die dritte allein: Einzelbestätigung
    einzeln = versand.planen(dritte, frozenset({dritte.pk}))
    assert einzeln.spenden == [dritte] and not einzeln.sammel
