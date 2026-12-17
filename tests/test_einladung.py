"""Kunden per E-Mail zu einer zusätzlichen Ausgabe einladen (ADR 0280)."""

import datetime as dt
import json
import re
from pathlib import Path

import pytest
from django.core import mail as django_mail
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe import einladung
from apps.ausgabe.models import Einladung, EinladungAbmeldung, EinladungEmpfaenger
from apps.core import mail
from apps.kunden.models import Ausgabestelle, Haushalt, Kundengruppe, Person, Sperre

pytestmark = pytest.mark.django_db

HEUTE = dt.date(2026, 12, 17)


@pytest.fixture
def heute(monkeypatch):
    monkeypatch.setattr("django.utils.timezone.localdate", lambda *a: HEUTE)
    return HEUTE


@pytest.fixture(autouse=True)
def mailserver():
    from apps.core import geheimnis
    from apps.core.models import MailEinstellungen

    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()


@pytest.fixture
def stelle():
    return Ausgabestelle.objects.create(
        name="Ausgabestelle Mitte", strasse="Musterweg 1", plz="12345", ort="Musterstadt"
    )


@pytest.fixture
def gruppe(stelle):
    return Kundengruppe.objects.create(name="Gruppe A", ausgabestelle=stelle, wochentage="Mi")


def _kunde(nummer, gruppe=None, email=None, bis=dt.date(2027, 6, 30), status="aktiv",
           land="", vorname="Eva"):  # fmt: skip
    h = Haushalt.objects.create(
        kundennummer=str(nummer), kundengruppe=gruppe, ausweis_gueltig_bis=bis, status=status,
        email=f"kunde{nummer}@example.org" if email is None else email,
    )  # fmt: skip
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname=vorname, nachname="Muster",
                          staatsangehoerigkeit=land)  # fmt: skip
    return h


def _einladung(stelle):
    return Einladung(produkt="Fleisch", datum=dt.date(2026, 12, 23), uhrzeit=dt.time(13, 0),
                     ausgabestelle=stelle, zusatz="Bitte Taschen mitbringen.")  # fmt: skip


def test_wer_eingeladen_wird(heute, stelle, gruppe):
    _kunde(1, gruppe)  # aktiv
    _kunde(2, gruppe, email="")  # ohne E-Mail-Adresse
    _kunde(3, gruppe, status="gesperrt")
    _kunde(4, gruppe, status="verstorben")
    Sperre.objects.create(haushalt=_kunde(5, gruppe), von=dt.date(2026, 12, 1))
    _kunde(6, gruppe)
    EinladungAbmeldung.objects.create(kundennummer="6")
    _kunde(7, None, bis=dt.date(2026, 3, 31), status="pausiert")  # dieses Jahr abgelaufen
    _kunde(8, None, bis=dt.date(2024, 5, 1), status="beendet")  # vor zwei Jahren
    _kunde(9, None, bis=dt.date(2020, 5, 1), status="beendet")  # zu lange her
    _kunde(10, None, bis=None, status="beendet")
    _kunde(11, gruppe, email="KUNDE1@example.org")  # dieselbe Adresse wie Kunde 1
    gefunden = {k.kundennummer: k.gruppe for k in einladung.kandidaten()}
    assert gefunden == {"1": "aktiv", "7": "j2026", "8": "j2024", "10": "unbekannt"}
    assert einladung.anzahlen()["aktiv"] == 1


def test_aktive_nur_von_gewaehlten_ausgabestellen(heute, stelle, gruppe):
    nord = Ausgabestelle.objects.create(name="Ausgabestelle Nord")
    g_nord = Kundengruppe.objects.create(name="Nord", ausgabestelle=nord, wochentage="Do")
    _kunde(1, gruppe)
    _kunde(2, g_nord)
    _kunde(3, None, bis=dt.date(2026, 1, 31), status="pausiert")
    nummern = {k.kundennummer for k in einladung.kandidaten(stellen=[nord])}
    assert nummern == {"2", "3"}  # frühere Kunden hängen an keiner Ausgabestelle


def test_mail_deutsch_und_in_der_sprache_des_kunden(heute, stelle):
    e = _einladung(stelle)
    e.ort = einladung.ort_text(stelle)
    text, html = einladung.mail_texte(e, "ar")
    deutsch, arabisch = text.split("–" * 20)
    assert "Am Mittwoch, 23.12.2026 ab 13:00 Uhr" in deutsch and "Fleisch" in deutsch
    assert "Ausgabestelle Mitte, Musterweg 1, 12345 Musterstadt" in deutsch
    assert "außer der Reihe" in deutsch and "Tafelausweis" in deutsch
    assert "Bitte Taschen mitbringen." in deutsch and "Taschen" not in arabisch
    assert "23.12.2026" in arabisch and "13:00" in arabisch and "Fleisch" in arabisch
    assert 'dir="rtl"' in html and 'lang="ar"' in html
    e.mit_ausweis = False
    assert "Tafelausweis" not in einladung.mail_texte(e)[0]
    assert "–" * 20 not in einladung.mail_texte(e)[0]  # ohne zweite Sprache nur Deutsch


def test_texte_in_allen_sprachen_vollstaendig():
    ordner = Path(einladung.TEXTE)
    deutsch = json.loads((ordner / "de.json").read_text(encoding="utf-8"))
    wechsel = Path(einladung.TEXTE).parents[1] / "kunden" / "wechsel_texte"
    assert {p.name for p in ordner.glob("*.json")} == {p.name for p in wechsel.glob("*.json")}
    for datei in ordner.glob("*.json"):
        t = json.loads(datei.read_text(encoding="utf-8"))
        assert t.keys() == deutsch.keys(), datei.name
        for schluessel, wert in deutsch.items():
            platzhalter = set(re.findall(r"\{\w+\}", wert))
            assert set(re.findall(r"\{\w+\}", t[schluessel])) == platzhalter, (
                datei.name,
                schluessel,
            )


def test_versand_in_portionen(heute, stelle, gruppe, admin):
    for n in range(1, 6):
        _kunde(n, gruppe, land="Syrien" if n == 1 else "")
    e = einladung.entwurf(_einladung(stelle), admin, ["aktiv"])
    e.je_stunde = 24  # zwei je Lauf
    e.save()
    assert einladung.zahlen(e) == {"gesamt": 5, "gesendet": 0, "fehler": 0, "offen": 5}
    alle = list(e.empfaenger.values_list("pk", flat=True))
    assert einladung.starten(e, alle[:4]) == 2  # einer abgehakt, erste Portion sofort
    assert len(django_mail.outbox) == 2
    post = django_mail.outbox[0]
    assert post.to == ["kunde1@example.org"] and "Fleisch" in post.subject
    assert len({m.to[0] for m in django_mail.outbox}) == 2  # jede Mail einzeln an einen Kunden
    assert einladung.faellige_senden() == 2
    e.refresh_from_db()
    assert e.stand == Einladung.Stand.FERTIG and len(django_mail.outbox) == 4
    assert einladung.zahlen(e) == {"gesamt": 4, "gesendet": 4, "fehler": 0, "offen": 0}
    assert einladung.faellige_senden() == 0
    with pytest.raises(ValueError):
        einladung.starten(e, alle)


def test_haelt_nach_fehlern_an_und_laesst_sich_fortsetzen(heute, stelle, gruppe, admin,
                                                         monkeypatch):  # fmt: skip
    for n in range(1, 7):
        _kunde(n, gruppe)
    e = einladung.entwurf(_einladung(stelle), admin, ["aktiv"])
    e.je_stunde = 120
    e.save()

    def kaputt(*a, **k):
        raise mail.MailFehler("Der Mailserver nimmt nichts an.")

    echt = mail.senden
    monkeypatch.setattr(mail, "senden", kaputt)
    einladung.starten(e, list(e.empfaenger.values_list("pk", flat=True)))
    e.refresh_from_db()
    assert e.stand == Einladung.Stand.ANGEHALTEN and "Mailserver" in e.hinweis
    assert einladung.zahlen(e)["fehler"] == einladung.FEHLER_HINTEREINANDER
    assert einladung.faellige_senden() == 0  # angehalten: nichts von selbst
    monkeypatch.setattr(mail, "senden", echt)
    einladung.fortsetzen(e, fehler_erneut=True)
    assert einladung.faellige_senden() == 6
    e.refresh_from_db()
    assert e.stand == Einladung.Stand.FERTIG


def test_nach_dem_tag_wird_nichts_mehr_gesendet(stelle, gruppe, admin, monkeypatch):
    monkeypatch.setattr("django.utils.timezone.localdate", lambda *a: HEUTE)
    _kunde(1, gruppe)
    e = einladung.entwurf(_einladung(stelle), admin, ["aktiv"])
    Einladung.objects.filter(pk=e.pk).update(stand=Einladung.Stand.LAEUFT)
    monkeypatch.setattr("django.utils.timezone.localdate", lambda *a: dt.date(2026, 12, 24))
    assert einladung.faellige_senden() == 0 and not django_mail.outbox
    e.refresh_from_db()
    assert e.stand == Einladung.Stand.FERTIG and einladung.zahlen(e)["fehler"] == 1


def test_empfaenger_werden_nach_der_frist_geloescht(heute, stelle, gruppe, admin):
    _kunde(1, gruppe)
    e = einladung.entwurf(_einladung(stelle), admin, ["aktiv"])
    einladung.starten(e, list(e.empfaenger.values_list("pk", flat=True)))
    spaeter = timezone.make_aware(dt.datetime(2027, 1, 20, 9, 0))
    assert einladung.fristen_anwenden(spaeter) == 0
    assert einladung.fristen_anwenden(spaeter + dt.timedelta(days=10)) == 1
    e.refresh_from_db()
    assert (e.anzahl_gesendet, e.anzahl_fehler) == (1, 0) and not e.empfaenger.exists()
    # ein liegen gebliebener Entwurf verschwindet nach einem Tag samt Empfängern
    entwurf = einladung.entwurf(_einladung(stelle), admin, ["aktiv"])
    Einladung.objects.filter(pk=entwurf.pk).update(
        erstellt_am=timezone.now() - dt.timedelta(hours=einladung.ENTWURF_STUNDEN + 1)
    )
    einladung.fristen_anwenden()
    entwurf.refresh_from_db()
    assert entwurf.stand == Einladung.Stand.VERWORFEN and not entwurf.empfaenger.exists()


def test_seiten_von_der_eingabe_bis_zum_versand(heute, stelle, gruppe, admin_client):
    _kunde(1, gruppe)
    _kunde(2, gruppe, land="Ukraine")
    _kunde(3, None, bis=dt.date(2026, 2, 1), status="pausiert")
    assert "Kunden einladen" in admin_client.get(reverse("ausgabe:einladungen")).content.decode()
    seite = admin_client.get(reverse("ausgabe:einladung_neu")).content.decode()
    assert "Aktive Kunden" in seite and "2 mit E-Mail-Adresse" in seite
    antwort = admin_client.post(reverse("ausgabe:einladung_neu"), {
        "produkt": "Fleisch", "datum": "23.12.2026", "uhrzeit": "13:00",
        "ausgabestelle": stelle.pk, "zusatz": "", "mit_ausweis": "on", "je_stunde": "100",
        "gruppen": ["aktiv"],
    })  # fmt: skip
    e = Einladung.objects.get()
    assert antwort.status_code == 302 and antwort.url == reverse("ausgabe:einladung", args=[e.pk])
    vorschau = admin_client.get(antwort.url).content.decode()
    assert "Noch nichts gesendet" in vorschau and "kunde1@example.org" in vorschau
    assert "Deutsch und Ukrainisch" in vorschau and not django_mail.outbox
    eins = EinladungEmpfaenger.objects.get(kundennummer="1")
    admin_client.post(reverse("ausgabe:einladung_senden", args=[e.pk]), {"an": [eins.pk]})
    assert [m.to for m in django_mail.outbox] == [["kunde1@example.org"]]
    danach = admin_client.get(reverse("ausgabe:einladung", args=[e.pk])).content.decode()
    assert "1 von 1 gesendet" in danach
    assert admin_client.get(reverse("ausgabe:einladung_stand", args=[e.pk])).status_code == 200


def test_entwurf_verwerfen_sendet_nichts(heute, stelle, gruppe, admin_client, admin):
    _kunde(1, gruppe)
    e = einladung.entwurf(_einladung(stelle), admin, ["aktiv"])
    admin_client.post(reverse("ausgabe:einladung_aendern", args=[e.pk]), {"aktion": "verwerfen"})
    e.refresh_from_db()
    assert e.stand == Einladung.Stand.VERWORFEN and not django_mail.outbox
    assert "Fleisch" not in admin_client.get(reverse("ausgabe:einladungen")).content.decode()


def test_nur_mit_recht(heute, client, anmelden, benutzer_mit_rolle, recht_geben):
    from apps.konten.rollen import BUERO

    anmelden(client, benutzer_mit_rolle("buero", BUERO))
    assert client.get(reverse("ausgabe:einladungen")).status_code == 403
    recht_geben(BUERO, "ausgabe.einladen")
    assert client.get(reverse("ausgabe:einladungen")).status_code == 200


def test_kunde_moechte_keine_einladungen(heute, stelle, gruppe, admin_client):
    _kunde(1, gruppe)
    seite = admin_client.get(reverse("kunden:haushalt", args=["1"])).content.decode()
    assert "Möchte keine Einladungen" in seite
    adresse = reverse("ausgabe:einladung_abmelden", args=["1"])
    admin_client.post(adresse, {"einladungen": "nein"})
    assert einladung.abgemeldet("1") and not einladung.kandidaten()
    assert (
        "Doch wieder einladen"
        in admin_client.get(reverse("kunden:haushalt", args=["1"])).content.decode()
    )
    admin_client.post(adresse, {"einladungen": "ja"})
    assert not einladung.abgemeldet("1") and len(einladung.kandidaten()) == 1


def test_auskunft_nennt_einladung_und_abmeldung(
    heute, stelle, gruppe, admin, admin_client, pdf_text
):
    _kunde(1, gruppe)
    e = einladung.entwurf(_einladung(stelle), admin, [einladung.AKTIV])
    einladung.starten(e, list(e.empfaenger.values_list("pk", flat=True)))
    einladung.abmelden("1", admin)
    text = pdf_text(admin_client.get(reverse("kunden:auskunft", args=["1"])))
    assert "Einladungen per E-Mail" in text and "Fleisch am 23.12.2026" in text
    assert "Möchte keine Einladungen" in text


def test_vorschau_steht_maskiert_im_rahmen(heute, stelle, gruppe, admin, admin_client):
    """Unmaskiert bräche das HTML der Mail das Attribut – der Rahmen bliebe leer."""
    _kunde(1, gruppe)
    e = einladung.entwurf(_einladung(stelle), admin, [einladung.AKTIV])
    seite = admin_client.get(reverse("ausgabe:einladung", args=[e.pk])).content.decode()
    rahmen = seite.split('class="einladung-vorschau"')[1].split("</iframe>")[0]
    assert "&lt;" in rahmen and "<p" not in rahmen and "Fleisch" in rahmen
