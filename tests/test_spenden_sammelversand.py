"""Bescheinigungen für viele Spender verschicken – geführter Ablauf (ADR 0284). Daten erfunden."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core import mail as postfach
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import geheimnis, mail
from apps.core.models import MailEinstellungen
from apps.serienbriefe.models import SPENDENDANK, SPENDENDANK_MAIL, Vorlage
from apps.spenden import sammelversand as sv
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
def vorlagen():
    brief = Vorlage.objects.create(name="Dank Brief", betreff="Danke", verwendung=SPENDENDANK,
                                   text="{anrede}\n\nBrieftext für die Post.")  # fmt: skip
    per_mail = Vorlage.objects.create(name="Dank Mail", betreff="Danke per Mail",
                                      verwendung=SPENDENDANK_MAIL,
                                      text="{anrede}\n\nMailtext mit Anhang.")  # fmt: skip
    return brief, per_mail


def spender(nachname, email="", strasse="Weg 1", **mehr):
    ort = {"plz": "12345", "ort": "Musterstadt"} if strasse else {}
    return Adresse.objects.create(art="person", anrede="Frau", vorname="Eva", nachname=nachname,
                                  strasse=strasse, email=email, **ort, **mehr)  # fmt: skip


def geld(a, betrag="50", tag=None, **mehr):
    return Spende.objects.create(adresse=a, datum=tag or dt.date(JAHR, 3, 1),
                                 betrag=Decimal(betrag), **mehr)  # fmt: skip


@pytest.fixture
def daten(einstellungen, mailserver, vorlagen):
    """Vier Spender: zwei mit E-Mail (einer mit zwei Spenden), einer nur mit Anschrift, einer
    ohne Anschrift; dazu einer, dessen Spende keine Bescheinigung bekommt."""
    mit_mail = spender("Alpha", "alpha@example.org")
    sammel = spender("Beta", "beta@example.org")
    post = spender("Gamma")
    ohne = spender("Delta", "delta@example.org", strasse="")
    nie = spender("Epsilon", "eps@example.org")
    s = {
        "alpha": geld(mit_mail),
        "beta": geld(sammel, "20"),
        "gamma": geld(post, "70"),
        "delta": geld(ohne, "15"),
    }
    geld(sammel, "30", dt.date(JAHR, 6, 1))
    geld(nie, "99", ohne_bescheinigung=True)
    return s


def test_gruppen_sortieren_nach_dem_weg(daten):
    g = sv.gruppen(JAHR)
    assert [z.adresse.nachname for z in g[sv.EMAIL]] == ["Alpha", "Beta"]
    assert [z.adresse.nachname for z in g[sv.BRIEF]] == ["Gamma"]
    assert [z.adresse.nachname for z in g[sv.FEHLT]] == ["Delta"]
    beta = g[sv.EMAIL][1]
    assert beta.anzahl == 2 and beta.summe == Decimal("50") and beta.pk == daten["beta"].pk
    assert sv.gruppen(JAHR - 1) == {sv.EMAIL: [], sv.BRIEF: [], sv.FEHLT: []}


def test_ohne_mailserver_geht_alles_per_post(daten):
    MailEinstellungen.objects.update(server="")
    g = sv.gruppen(JAHR)
    assert g[sv.EMAIL] == [] and len(g[sv.BRIEF]) == 3 and len(g[sv.FEHLT]) == 1


def test_ausgestellt_aber_nicht_verschickt_steht_mit_nummer_da(daten, admin_user):
    b = versand.ausstellen(versand.planen(daten["gamma"]), admin_user)
    zeile = sv.gruppen(JAHR)[sv.BRIEF][0]
    assert zeile.nummer == b.nummer and zeile.pk == daten["gamma"].pk
    # verschickt: fertig, steht nicht mehr da
    versand.drucken(versand.planen(Spende.objects.get(pk=daten["gamma"].pk)), None, admin_user)
    assert sv.gruppen(JAHR)[sv.BRIEF] == []


def test_vorlage_je_weg(vorlagen):
    brief, per_mail = vorlagen
    assert sv.standard_vorlage(sv.EMAIL) == per_mail and sv.standard_vorlage(sv.BRIEF) == brief
    per_mail.delete()
    assert sv.standard_vorlage(sv.EMAIL) == brief  # ohne eigene Mail-Vorlage die des Briefs


def test_uebersicht_zeigt_drei_gruppen_und_nichts_ist_angehakt(admin_client, daten):
    seite = admin_client.get(reverse("spenden:verschicken"), {"jahr": JAHR}).content.decode()
    assert "Per E-Mail – 2 Spender, 100,00 €" in seite
    assert "Per Post – 1 Spender, 70,00 €" in seite
    assert "Geht noch nicht – 1 Spender, 15,00 €" in seite
    assert "Sammelbestätigung, wird ausgestellt" in seite and "Epsilon" not in seite
    assert " checked" not in seite
    assert reverse("spenden:anschrift") in seite


def test_gewaehltes_jahr_bleibt_bis_zum_umstellen(admin_client, daten):
    url = reverse("spenden:verschicken")
    heute = dt.date.today().year
    assert admin_client.get(url).context["jahr"] == heute  # noch nichts gewählt
    for jahr in (heute - 1, heute):  # auch das laufende Jahr gilt erst wieder nach dem Umstellen
        admin_client.get(url, {"jahr": jahr})
        for _ in range(2):
            assert admin_client.get(url, follow=True).context["jahr"] == jahr


def test_ohne_haken_geht_es_nicht_weiter(admin_client, daten):
    antwort = admin_client.post(reverse("spenden:verschicken") + f"?jahr={JAHR}", {"weg": "email"})
    assert antwort.status_code == 302 and antwort.url.endswith("#email")
    # fremde Zeilen (anderer Weg, unbekannt) zählen nicht
    fremd = {"weg": "email", "spende": [daten["gamma"].pk, 999999]}
    antwort = admin_client.post(reverse("spenden:verschicken") + f"?jahr={JAHR}", fremd)
    assert antwort.url.endswith("#email")
    assert admin_client.post(reverse("spenden:verschicken"), {"weg": "x"}).status_code == 404


def test_emails_vorschau_dann_senden(admin_client, daten, vorlagen):
    url = reverse("spenden:verschicken") + f"?jahr={JAHR}"
    antwort = admin_client.post(url, {"weg": "email",
                                      "spende": [daten["alpha"].pk, daten["beta"].pk]})  # fmt: skip
    assert antwort.url == reverse("spenden:verschicken_pruefen")
    seite = admin_client.get(antwort.url).content.decode()
    assert "Spender 1 von 2" in seite and "alpha@example.org" in seite
    assert "Mailtext mit Anhang" in seite and "Dank Mail (Vorgabe)" in seite
    assert "nichts ausgestellt und nichts gesendet" in seite
    zwei = admin_client.get(antwort.url, {"zeige": 1}).content.decode()
    assert "Spender 2 von 2" in zwei and "Sammelbestätigung über 2 Spenden" in zwei
    # die Vorschau stellt nichts aus und sendet nichts
    assert not Zuwendungsbestaetigung.objects.exists() and not postfach.outbox
    # senden: in einer Portion fertig → Ergebnis
    antwort = admin_client.post(reverse("spenden:verschicken_lauf"))
    assert antwort.url == reverse("spenden:verschicken_ergebnis")
    assert len(postfach.outbox) == 2
    erste = postfach.outbox[0]
    assert erste.to == ["alpha@example.org"] and erste.subject == "Danke per Mail"
    assert len(erste.attachments) == 1 and erste.attachments[0][0].startswith("Zuwendungsbest")
    bestaetigungen = Zuwendungsbestaetigung.objects.order_by("nummer")
    assert [b.versandt_weg for b in bestaetigungen] == ["email", "email"]
    assert bestaetigungen[1].art == Zuwendungsbestaetigung.Art.SAMMEL
    assert bestaetigungen[1].betrag == Decimal("50")
    seite = admin_client.get(antwort.url).content.decode()
    assert "2 E-Mails mit Zuwendungsbestätigung sind gesendet" in seite
    # der Lauf steht als eine Zeile in der Liste „Versände“ der Serienbriefe
    from apps.serienbriefe.models import Versand

    (versand,) = Versand.objects.all()
    assert versand.anzahl == 2 and versand.art == "email" and versand.mail_art == "spenden"
    assert versand.empfaenger == [f"a:{daten[n].adresse_id}" for n in ("alpha", "beta")]
    assert versand.auswahl == "Zuwendungsbestätigung mit Dankesbrief" and versand.text
    # die Übersicht ist für E-Mail leer; ein zweiter Lauf fände nichts mehr
    assert sv.gruppen(JAHR)[sv.EMAIL] == []


def test_anderer_dankesbrief_gilt_fuer_den_ganzen_lauf(admin_client, daten, vorlagen):
    brief, _ = vorlagen
    admin_client.post(reverse("spenden:verschicken") + f"?jahr={JAHR}",
                      {"weg": "email", "spende": [daten["alpha"].pk]})  # fmt: skip
    pruefen = reverse("spenden:verschicken_pruefen")
    antwort = admin_client.post(pruefen, {"vorlage": brief.pk, "zeige": "0"})
    assert "Brieftext für die Post" in admin_client.get(antwort.url).content.decode()
    admin_client.post(pruefen, {"vorlage": "0"})  # ohne Dankesbrief
    assert "anbei erhalten Sie Ihre Zuwendungsbestätigung" in (
        admin_client.get(pruefen).content.decode())  # fmt: skip
    admin_client.post(reverse("spenden:verschicken_lauf"))
    assert postfach.outbox[0].subject == "Ihre Zuwendungsbestätigung"


def test_briefe_ausstellen_und_pdf_zum_drucken(admin_client, daten, pdf_text):
    admin_client.post(reverse("spenden:verschicken") + f"?jahr={JAHR}",
                      {"weg": "brief", "spende": [daten["gamma"].pk]})  # fmt: skip
    seite = admin_client.get(reverse("spenden:verschicken_pruefen")).content.decode()
    assert "1 Brief ansehen" in seite and "Im Umschlag" in seite and "Dankesbrief" in seite
    antwort = admin_client.post(reverse("spenden:verschicken_lauf"))
    assert antwort.url == reverse("spenden:verschicken_ergebnis") and not postfach.outbox
    b = Zuwendungsbestaetigung.objects.get()
    assert b.versandt_weg == "brief" and b.versandt_am
    seite = admin_client.get(antwort.url).content.decode()
    assert "1 Bestätigung ist ausgestellt und als Brief vermerkt" in seite
    pdf = admin_client.get(reverse("spenden:verschicken_briefe", args=[1]))
    assert pdf["Content-Type"] == "application/pdf"
    text = pdf_text(pdf)
    assert "Brieftext für die Post" in text and "Gamma" in text
    assert admin_client.get(reverse("spenden:verschicken_briefe", args=[2])).status_code == 404


def test_fehler_bei_einem_haelt_die_anderen_nicht_auf(daten, admin_user):
    lauf = sv.neuer_lauf(JAHR, sv.EMAIL, [daten["alpha"].pk, daten["beta"].pk],
                         sv.standard_vorlage(sv.EMAIL))  # fmt: skip
    Adresse.objects.filter(nachname="Alpha").update(email="")  # seit der Auswahl geändert
    lauf = sv.portion(lauf, admin_user)
    assert not lauf["offen"] and len(lauf["fertig"]) == 1
    assert lauf["fehler"][0][0] == daten["alpha"].pk and "E-Mail-Adresse" in lauf["fehler"][0][1]
    # schon verschickt: nie ein zweites Mal
    with pytest.raises(versand.VersandFehler, match="schon verschickt"):
        sv.ausfuehren(daten["beta"].pk, sv.EMAIL, None, admin_user)
    with pytest.raises(versand.VersandFehler, match="gibt es nicht"):
        sv.ausfuehren(999999, sv.EMAIL, None, admin_user)


def test_mailfehler_haelt_an_und_beim_zweiten_mal_geht_es_weiter(daten, admin_user, monkeypatch):
    lauf = sv.neuer_lauf(JAHR, sv.EMAIL, [daten["alpha"].pk, daten["beta"].pk], None)
    echt = mail.senden

    def kaputt(betreff, text, an, **mehr):
        if an == ["alpha@example.org"]:
            raise mail.MailFehler("Der Mailserver nimmt die Adresse nicht an.")
        return echt(betreff, text, an, **mehr)

    monkeypatch.setattr(mail, "senden", kaputt)
    lauf = sv.portion(lauf, admin_user)
    assert "nimmt die Adresse nicht an" in lauf["angehalten"] and len(lauf["offen"]) == 2
    # die Bestätigung ist ausgestellt, aber nicht verschickt
    b = Zuwendungsbestaetigung.objects.get()
    assert b.versandt_am is None
    lauf = sv.portion(lauf, admin_user)  # zweiter Versuch scheitert wieder: weiter mit dem Nächsten
    assert "angehalten" not in lauf and not lauf["offen"]
    assert len(lauf["fertig"]) == 1 and "nicht verschickt" in lauf["fehler"][0][1]
    assert Zuwendungsbestaetigung.objects.count() == 2  # keine doppelt ausgestellt


def test_lauf_in_portionen_und_anhalten(admin_client, daten, monkeypatch):
    monkeypatch.setattr(sv, "PORTION_SEKUNDEN", 0)  # jede Anfrage schafft genau einen Spender
    beide = {"weg": "email", "spende": [daten["alpha"].pk, daten["beta"].pk]}
    admin_client.post(reverse("spenden:verschicken") + f"?jahr={JAHR}", beide)
    lauf = reverse("spenden:verschicken_lauf")
    antwort = admin_client.post(lauf)
    assert antwort.url == lauf  # noch offen: Die Seite arbeitet von selbst weiter
    seite = admin_client.get(lauf).content.decode()
    assert "1 von 2" in seite and "data-von-selbst" in seite
    antwort = admin_client.post(lauf, {"aktion": "abbrechen"})
    seite = admin_client.get(antwort.url).content.decode()
    assert "1 E-Mail mit Zuwendungsbestätigung ist gesendet" in seite and "Noch offen (1)" in seite
    assert len(postfach.outbox) == 1


def test_seiten_ohne_lauf_fuehren_zur_uebersicht(admin_client, daten):
    for name in ("verschicken_pruefen", "verschicken_lauf", "verschicken_ergebnis"):
        assert admin_client.get(reverse(f"spenden:{name}")).url == reverse("spenden:verschicken")
    assert admin_client.get(reverse("spenden:verschicken_briefe", args=[1])).status_code == 404


def test_menue(admin_client, daten):
    assert "Bescheinigungen verschicken" in admin_client.get(reverse("core:start")).content.decode()
