"""Einladungen mit Zu- und Absage (ADR 0298). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.core import mail as django_mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse, AdressKategorie
from apps.adressen.zusammenfuehren import zusammenfuehren
from apps.aushang import anzeige, pin
from apps.aushang.models import Aushang, AushangSeite
from apps.core import geheimnis, mail
from apps.core.models import MailEinstellungen, PapierkorbEintrag, TafelEinstellungen
from apps.einladungen import gaeste, versand
from apps.einladungen.models import Einladung, Gast
from apps.konten import rollen
from apps.kunden.models import Haushalt, Person
from apps.serienbriefe.models import Versand

pytestmark = pytest.mark.django_db
BASIS = "https://tafel.example.org/"
RECHT = "einladungen.verwalten"


@pytest.fixture(autouse=True)
def lage(admin):
    t = TafelEinstellungen.laden()
    t.module, t.name = ["einladungen", "aushang"], "Tafel Musterstadt"
    t.save()
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()


def person(**werte):
    return Adresse.objects.create(art=Adresse.Art.PERSON, **werte)


def in_tagen(n):
    return timezone.localdate() + dt.timedelta(days=n)


def fest(**mehr):
    werte = {
        "anlass": "Sommerfest", "datum": in_tagen(20), "beginn": dt.time(15), "ort": "Gemeindesaal",
        "antwort_bis": in_tagen(10), "betreff": "Einladung: {anlass}",
        "text": "<p>{anrede}</p><p>wir feiern am {datum}.</p>",
    } | mehr  # fmt: skip
    return Einladung.objects.create(**werte)


def mit_gaesten(*namen, **mehr):
    e = fest(**mehr)
    gaeste.von_hand(e, [(n, f"{n.split()[0].lower()}@example.org") for n in namen])
    return e


def link(g):
    return reverse("einladungen:antwort", args=[gaeste.marke(g)])


def test_zeilen_von_hand():
    gelesen, falsch = gaeste.zeilen_lesen(
        "Erika Beispiel; Erika@Example.org\nMax Probe <max@example.org>\n\nolaf@example.org\n"
        "Frau Ohne Mail\nKaputt; kaputt@\nProbe, Eva; eva@example.org"
    )
    assert gelesen == [
        ("Erika Beispiel", "erika@example.org"), ("Max Probe", "max@example.org"),
        ("olaf@example.org", "olaf@example.org"), ("Frau Ohne Mail", ""),
        ("Probe, Eva", "eva@example.org"),
    ]  # fmt: skip
    assert falsch == ["Kaputt; kaputt@"]


def test_gaeste_aus_gruppen_ohne_doppelte(admin):
    k = AdressKategorie.objects.create(name="Nachbarschaft")
    a = person(anrede="Frau", vorname="Erika", nachname="Beispiel",
                               email="paar@example.org")  # fmt: skip
    b = person(vorname="Max", nachname="Beispiel", email="paar@example.org")
    a.kategorien.add(k)
    b.kategorien.add(k)
    e = fest()
    d = {"jahr": 2026, "einzelne": [a]}
    # gemeinsame E-Mail-Adresse: zwei Gäste, jeder antwortet für sich
    assert gaeste.aus_auswahl(e, [f"kat:{k.pk}"], d, admin) == 2
    assert gaeste.aus_auswahl(e, [f"kat:{k.pk}"], d, admin) == 0
    assert gaeste.von_hand(e, [("erika beispiel", "paar@example.org")]) == 0
    g = e.gaeste.get(adresse=a)
    assert g.werte["anrede"] == "Sehr geehrte Frau Beispiel,"


def test_senden_mit_eigenem_link_und_portionen():
    e = mit_gaesten("Eva Muster", "Max Probe", "Olaf Test", je_stunde=24)
    gaeste.von_hand(e, [("Ohne Mail", "")])
    assert versand.einladen(e, "Clara Beispiel", BASIS) == 2  # zwei je Lauf
    e.refresh_from_db()
    assert e.stand == "laeuft" and gaeste.zahlen(e)["wartet"] == 1
    eva, max_ = e.gaeste.get(name="Eva Muster"), e.gaeste.get(name="Max Probe")
    erste = django_mail.outbox[0]
    html = erste.alternatives[0][0]
    assert erste.to == ["eva@example.org"] and erste.subject == "Einladung: Sommerfest"
    eigen = BASIS.rstrip("/") + link(eva)
    assert eigen in erste.body and f"{eigen}?antwort=ja" in html and f"{eigen}?antwort=nein" in html
    assert "Guten Tag Eva Muster," in erste.body and "Gemeindesaal" in html and "15:00 Uhr" in html
    assert link(max_) not in html and link(max_) in django_mail.outbox[1].body
    assert versand.faellige_senden() == 1
    e.refresh_from_db()
    assert e.stand == "fertig" and len(django_mail.outbox) == 3
    assert Versand.objects.get(kennung=f"einladung-antwort:{e.pk}").anzahl == 3
    with pytest.raises(versand.VersandFehler):  # niemand bekommt sie ein zweites Mal
        versand.einladen(e, "Clara", BASIS)
    gaeste.von_hand(e, [("Nach Zügler", "nach@example.org")])
    assert versand.einladen(e, "Clara", BASIS) == 1


def test_erinnern_nur_ohne_antwort():
    e = mit_gaesten("Eva Muster", "Max Probe", "Olaf Test", "Uwe Spät", je_stunde=24)
    versand.einladen(e, "Clara", BASIS)
    versand.faellige_senden()
    gaeste.antworten(e.gaeste.get(name="Eva Muster"), "ja")
    django_mail.outbox.clear()
    assert versand.erinnern(e, "Clara", BASIS) == 2
    assert [m.to[0] for m in django_mail.outbox] == ["max@example.org", "olaf@example.org"]
    assert django_mail.outbox[0].subject == "Erinnerung: Einladung: Sommerfest"
    assert versand.ERINNERUNG in django_mail.outbox[0].body
    # antwortet zwischen zwei Portionen: keine Erinnerung mehr
    gaeste.antworten(e.gaeste.get(name="Uwe Spät"), "nein")
    assert versand.faellige_senden() == 0 and len(django_mail.outbox) == 2
    e.refresh_from_db()
    assert e.stand == "fertig"


def test_fehler_halten_an_und_noch_einmal(monkeypatch):
    e = mit_gaesten("Eva Muster", "Max Probe", "Olaf Test", "Uwe Spät", "Ina Fünf")
    echt = mail.senden

    def kaputt(*a, **k):
        raise mail.MailFehler("Server weg")

    monkeypatch.setattr(mail, "senden", kaputt)
    assert versand.einladen(e, "Clara", BASIS) == 0
    e.refresh_from_db()
    assert e.stand == "angehalten" and "Server weg" in e.hinweis
    z = gaeste.zahlen(e)
    assert (z["fehler"], z["wartet"], z["neu"]) == (3, 2, 3)
    monkeypatch.setattr(mail, "senden", echt)
    assert versand.einladen(e, "Clara", BASIS) == 5  # derselbe Knopf versucht alle noch einmal
    assert gaeste.zahlen(e)["fehler"] == 0


def test_antwort_ueber_den_link():
    e = mit_gaesten("Eva Muster", begleitung_max=2)
    g = e.gaeste.get()
    c = Client()
    html = c.get(link(g) + "?antwort=ja").content.decode()
    assert "Sommerfest" in html and "Ich komme nicht" in html
    g.refresh_from_db()
    assert g.antwort == ""  # Ansehen allein trägt nichts ein
    c.post(link(g), {"antwort": "ja", "begleitung": "2", "nachricht": "Bringe <b>Kuchen</b> mit"})
    g.refresh_from_db()
    assert (g.antwort, g.begleitung, g.geantwortet_durch) == ("ja", 2, gaeste.UEBER_LINK)
    assert gaeste.zahlen(e)["personen"] == 3
    assert "Vielen Dank für die Zusage" in c.get(link(g)).content.decode()
    # mehr Begleitung als erlaubt wird abgelehnt, Umentscheiden geht
    c.post(link(g), {"antwort": "ja", "begleitung": "9"})
    g.refresh_from_db()
    assert g.begleitung == 2
    c.post(link(g), {"antwort": "nein", "begleitung": "2"})
    g.refresh_from_db()
    assert (g.antwort, g.begleitung, g.personen) == ("nein", 0, 0)
    assert c.get(reverse("einladungen:antwort", args=["falsch"])).status_code == 404


def test_du_oder_sie(admin):
    a = person(anrede="Frau", vorname="Erika", nachname="Beispiel", email="erika@example.org")
    for ansprache, drin, nicht in (
        ("sie", ["Sehr geehrte Frau Beispiel,", "Bitte antworten Sie bis", "Antwort von Ihnen"],
         ["Liebe Erika", "antworte bis", " dich "]),
        ("du", ["Liebe Erika,", "Bitte antworte bis", "Antwort von dir"],
         ["Sehr geehrte", " Sie ", " Ihre ", "Ihnen"]),
    ):  # fmt: skip
        e = fest(ansprache=ansprache, antwort_bis=in_tagen(5))
        gaeste.aus_auswahl(e, [], {"jahr": 2026, "einzelne": [a]}, admin)
        g = e.gaeste.get()
        _, text, html, _ = versand.mail_fuer(e, g, BASIS, erinnerung=True)
        for t in drin:
            assert t in text and t in html, t
        for t in nicht:
            assert t not in text and t not in html, t
        seiten = []
        for antwort in ("", "ja", "nein"):
            if antwort:
                gaeste.antworten(g, antwort)
            seiten.append(Client().get(link(g)).content.decode())
        Einladung.objects.filter(pk=e.pk).update(antwort_bis=in_tagen(-1))
        seiten.append(Client().get(link(g)).content.decode())
        for seite in seiten:
            assert "<strong>Erika Beispiel</strong>" in seite
            assert not (ansprache == "du" and (" Sie " in seite or "Ihre " in seite))
        assert ("Kommst du?" if ansprache == "du" else "Kommen Sie?") in seiten[0]
    # von Hand eingetragen, ohne bekannte Anrede
    gaeste.von_hand(e, [("Max Probe", "max@example.org")])
    _, text, _, _ = versand.mail_fuer(e, e.gaeste.get(name="Max Probe"), BASIS)
    assert text.startswith("Hallo Max Probe,")


def test_weitergeleitete_mail_nennt_den_gast():
    """Der Name steht in Mail und Text, maskiert; die Antwort zählt für den ursprünglichen Gast."""
    e = mit_gaesten("Eva <Muster>")
    _, text, html, _ = versand.mail_fuer(e, e.gaeste.get(), BASIS)
    assert "Einladung für: Eva <Muster>" in text and "antwortet für Eva <Muster>" in text
    assert "Eva &lt;Muster&gt;</p>" in html and "<Muster>" not in html


def test_nach_der_frist_keine_antwort():
    e = mit_gaesten("Eva Muster", antwort_bis=in_tagen(-1))
    g = e.gaeste.get()
    assert "Frist für die Antwort ist abgelaufen" in Client().get(link(g)).content.decode()
    Client().post(link(g), {"antwort": "ja"})
    g.refresh_from_db()
    assert g.antwort == ""
    with pytest.raises(versand.VersandFehler):
        versand.einladen(e, "Clara", BASIS)


def test_ablauf_in_der_oberflaeche(admin_client, admin):
    a = admin_client.post(reverse("einladungen:neu"), {
        "anlass": "Helferfest", "datum": f"{in_tagen(30):%d.%m.%Y}", "beginn": "18:00",
        "betreff": "Einladung: {anlass}", "text": "<p>{anrede}</p><p>Kommt alle!</p>",
        "begleitung_max": "1", "je_stunde": "100", "ansprache": "du", "loeschen_nach_tagen": "90",
    })  # fmt: skip
    e = Einladung.objects.get()
    assert a.url == reverse("einladungen:gaeste", args=[e.pk]) and e.entwurf
    wahl = a.url
    assert admin_client.get(wahl).status_code == 200
    assert "Bitte eine Gruppe anhaken" in admin_client.post(wahl, {"jahr": "2026"}).content.decode()
    admin_client.post(wahl, {"weitere": "Eva Muster; eva@example.org\nUwe Telefon", "jahr": "2026"})
    assert e.gaeste.count() == 2
    seite = reverse("einladungen:einladung", args=[e.pk])
    html = admin_client.get(seite).content.decode()
    assert "Einladung an 1 Gast senden" in html and "Noch nichts gesendet" in html
    admin_client.post(reverse("einladungen:aktion", args=[e.pk]), {"aktion": "einladen"})
    assert len(django_mail.outbox) == 1
    # Antwort am Telefon
    uwe = e.gaeste.get(name="Uwe Telefon")
    am_telefon = {"name": "Uwe Telefon", "email": "", "antwort": "ja", "begleitung": "1"}
    admin_client.post(reverse("einladungen:gast", args=[uwe.pk]), am_telefon)
    uwe.refresh_from_db()
    assert uwe.antwort == "ja" and uwe.geantwortet_durch == str(admin)
    html = admin_client.get(seite + "?antwort=ja").content.decode()
    assert "Uwe Telefon" in html and "Eva Muster" not in html and "ohne Antwort erinnern" in html
    csv = admin_client.get(reverse("einladungen:herunterladen", args=[e.pk]) + "?antwort=ja")
    assert "Uwe Telefon;;kommt;2" in csv.content.decode() and b"Eva" not in csv.content
    pdf = admin_client.get(reverse("einladungen:herunterladen", args=[e.pk]) + "?aktion=pdf")
    assert pdf["Content-Type"] == "application/pdf"
    # falscher Platzhalter fällt beim Speichern auf
    text = reverse("einladungen:bearbeiten", args=[e.pk])
    falsch = {"anlass": "x", "datum": f"{in_tagen(30):%d.%m.%Y}", "betreff": "{kaputt}",
              "text": "<p>a</p>", "begleitung_max": 0, "ansprache": "sie", "je_stunde": 100,
              "loeschen_nach_tagen": 90}  # fmt: skip
    assert "gibt es hier nicht: {kaputt}" in admin_client.post(text, falsch).content.decode()
    assert admin_client.post(text, falsch | {"betreff": "Neu"}).status_code == 302
    e.refresh_from_db()
    assert e.betreff == "Neu" and e.stand == "fertig"
    admin_client.post(reverse("einladungen:entfernen", args=[e.pk]), {"id": [uwe.pk]})
    assert e.gaeste.count() == 1
    admin_client.post(reverse("einladungen:aktion", args=[e.pk]), {"aktion": "loeschen"})
    assert not Gast.objects.exists() and PapierkorbEintrag.objects.count() == 2
    assert admin_client.get(reverse("einladungen:liste")).status_code == 200


def test_rechte_kunden_nur_mit_eigenem_recht(client, admin, benutzer_mit_rolle, anmelden,
                                             recht_geben):  # fmt: skip
    b = benutzer_mit_rolle("bea", rollen.VERTEILUNG)
    e = fest()
    anmelden(client, b)
    seite = reverse("einladungen:gaeste", args=[e.pk])
    assert client.get(seite).status_code == 403
    recht_geben(rollen.VERTEILUNG, RECHT)
    html = client.get(seite).content.decode()
    assert 'value="mitglieder"' in html and 'value="kunden"' not in html
    assert "sb-einzeln-suche" not in html
    assert client.get(reverse("einladungen:suchen") + "?q=mus").status_code == 403
    client.post(seite, {"gruppen": "kunden", "jahr": timezone.localdate().year})
    assert not e.gaeste.exists()


def test_frist_loescht_gaeste_und_behaelt_zahlen(admin_client):
    e = mit_gaesten("Eva Muster", "Max Probe", loeschen_nach_tagen=30)
    gaeste.antworten(e.gaeste.get(name="Eva Muster"), "ja")
    Einladung.objects.filter(pk=e.pk).update(datum=in_tagen(-30), antwort_bis=None)
    assert gaeste.fristen_anwenden() == 0
    assert gaeste.fristen_anwenden(in_tagen(1)) == 2
    e.refresh_from_db()
    z = gaeste.zahlen(e)
    assert (z["gesamt"], z["ja"], z["offen"]) == (2, 1, 1) and not e.gaeste.exists()
    html = admin_client.get(reverse("einladungen:einladung", args=[e.pk])).content.decode()
    assert "nach der Veranstaltung gelöscht" in html


def test_adressen_zusammenfuehren_nimmt_gast_mit(admin):
    a = person(nachname="Beispiel", vorname="Erika")
    b = person(nachname="Beispiel", vorname="Erika", email="e@example.org")
    e = fest()
    gaeste.aus_auswahl(e, [], {"jahr": 2026, "einzelne": [b]}, admin)
    zusammenfuehren(admin, [a, b], a.pk, {}, set())
    assert e.gaeste.get().adresse_id == a.pk


# --- Aushang-Monitor -----------------------------------------------------------------------------


@pytest.fixture
def monitor(benutzer_mit_rolle, admin):
    """Ein Monitor mit der Seite „Einladungen“, zwei Helfer mit Konto, ein Kunde als Gast."""
    ole, ida = benutzer_mit_rolle("ole", rollen.VERTEILUNG), benutzer_mit_rolle("ida")
    e = fest(am_monitor=True, begleitung_max=3)
    for b, name in ((ole, "Ole"), (ida, "Ida")):
        adresse = Adresse.objects.filter(konto=b).first() or Adresse(art="person", konto=b)
        adresse.vorname, adresse.nachname = name, "Helfer"
        adresse.save()
        gaeste.aus_auswahl(e, [], {"jahr": 2026, "einzelne": [adresse]}, admin)
        pin.setzen(b, "482915")
    h = Haushalt.objects.create(kundennummer="00042", email="kunde@example.org")
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Karla", nachname="Kundin")
    gaeste.aus_auswahl(e, ["kunden"], {"jahr": 2026}, None)
    aushang = Aushang.objects.create(name="Monitor Flur")
    AushangSeite.objects.create(aushang=aushang, art="einladungen")
    return aushang, e, ole


def test_monitor_zeigt_namen_aber_keine_kunden(monitor):
    aushang, e, _ = monitor
    assert e.gaeste.count() == 3
    Gast.objects.filter(name="Ole Helfer").update(nachricht="geheime Notiz")
    url = reverse("aushang:anzeige", args=[aushang.schluessel])
    html = Client().get(url).content.decode()
    assert "Ole Helfer" in html and "Ida Helfer" in html and "Sommerfest" in html
    assert "Karla" not in html and "example.org" not in html and "geheime Notiz" not in html
    assert "(hier ohne Namen): 1" in html
    e.am_monitor = False
    e.save()
    assert "Sommerfest" not in Client().get(url).content.decode()


def test_am_monitor_zu_und_absagen_nur_mit_pin(monitor, admin):
    aushang, e, ole = monitor
    url = reverse("aushang:platz", args=[aushang.schluessel])
    g = e.gaeste.get(name="Ole Helfer")
    platz = f"einladungen|{g.pk}"
    html = Client().get(url, {"platz": platz}).content.decode()
    assert "Ich bin Ole Helfer" in html and "Ich komme nicht" in html
    daten = {"platz": platz, "aktion": "zusagen", "person": ole.pk, "begleitung": "2"}
    assert Client().post(url, daten | {"pin": "000000"}).json()["ok"] is False
    g.refresh_from_db()
    assert g.antwort == ""
    assert Client().post(url, daten | {"pin": "482915"}).json()["ok"] is True
    g.refresh_from_db()
    assert (g.antwort, g.begleitung) == ("ja", 2) and "Monitor Flur" in g.geantwortet_durch
    # für andere nur mit dem Recht
    ida = e.gaeste.get(name="Ida Helfer")
    fremd = {"platz": f"einladungen|{ida.pk}", "aktion": "absagen", "pin": "482915"}
    assert (
        "nur die Person selbst" in Client().post(url, fremd | {"person": ole.pk}).json()["fehler"]
    )
    pin.setzen(admin, "482915")
    assert Client().post(url, fremd | {"person": admin.pk}).json()["ok"] is True
    ida.refresh_from_db()
    assert ida.antwort == "nein"
    # Kunden gibt es dort auch über eine geratene Nummer nicht, abgeschaltete Einladungen ebenso
    kunde = e.gaeste.get(kundennummer="00042")
    assert Client().get(url, {"platz": f"einladungen|{kunde.pk}"}).status_code == 404
    e.am_monitor = False
    e.save()
    assert anzeige.platz_dialog(platz) is None


def test_monitor_schalter_und_hinweis(admin_client):
    e = mit_gaesten("Eva Muster")
    seite = reverse("einladungen:einladung", args=[e.pk])
    assert "Auf dem Monitor zeigen" in admin_client.get(seite).content.decode()
    tun = reverse("einladungen:aktion", args=[e.pk])
    admin_client.post(tun, {"aktion": "monitor", "an": "1"})
    html = admin_client.get(seite).content.decode()
    assert "noch keinem Monitor" in html
    aushang = Aushang.objects.create(name="Monitor Flur")
    admin_client.post(reverse("aushang:bearbeiten", args=[aushang.pk]), {
        "aktion": "seite", "seite": "einladungen:", "zeitraum": "m1"})  # fmt: skip
    assert "<strong>Monitor Flur</strong>" in admin_client.get(seite).content.decode()
    admin_client.post(tun, {"aktion": "monitor", "an": "0"})
    e.refresh_from_db()
    assert not e.am_monitor


def test_auskunft_nennt_einladungen(monitor):
    _, e, ole = monitor
    h = Haushalt.objects.get(kundennummer="00042")
    from apps.einladungen import modul

    class Pdf:
        def __init__(self):
            self.zeilen = []

        def ueberschrift(self, t): ...

        def tabelle(self, kopf, zeilen, breiten):
            self.zeilen += zeilen

    adresse = e.gaeste.get(name="Ole Helfer").adresse
    for ruf, wen in (
        (modul.auskunft_haushalt, h),
        (modul.auskunft_mitarbeiter, ole),
        (modul.auskunft_adresse, adresse),
    ):
        pdf = Pdf()
        ruf(wen, pdf)
        assert len(pdf.zeilen) == 1 and pdf.zeilen[0][2] == "noch keine Antwort"
