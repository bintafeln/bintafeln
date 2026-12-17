"""Kunden einladen (ADR 0280): Suche, Haken und Rückfrage in der Vorschau (``einladung.js``) und
das Bild für das Handbuch. Werkzeug und Anleitung in ``hilfe_bilder.py``."""

import datetime as dt
import re

from django.core import mail as django_mail
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.ausgabe import einladung
from apps.ausgabe.models import Einladung
from apps.kunden.models import Ausgabestelle, Haushalt, Kundengruppe, Person
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

NAMEN = [("Eva", "Muster", ""), ("Paula", "Probe", "Ukraine"), ("Max", "Beispiel", ""),
         ("Olena", "Muster", "Ukraine"), ("Samir", "Probe", "Syrien")]  # fmt: skip


def _entwurf(admin):
    from apps.core import geheimnis
    from apps.core.models import MailEinstellungen

    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    heute = timezone.localdate()
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    gruppe = Kundengruppe.objects.get(kuerzel="A")
    for n, (vorname, nachname, land) in enumerate(NAMEN):
        h = Haushalt.objects.create(
            kundennummer=f"{500 + n:05d}", kundengruppe=gruppe,
            email=f"{vorname.lower()}.{nachname.lower()}@example.org",
            ausweis_gueltig_bis=heute + dt.timedelta(days=90),
        )  # fmt: skip
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname=vorname,
                              nachname=nachname, staatsangehoerigkeit=land,
                              geburtsdatum=dt.date(1980, 1, 1))  # fmt: skip
    e = Einladung(produkt="Fleisch", datum=heute + dt.timedelta(days=1), uhrzeit=dt.time(14, 0),
                  ausgabestelle=mitte)  # fmt: skip
    return einladung.entwurf(e, admin, [einladung.AKTIV])


def test_empfaenger_suchen_abhaken_und_senden(angemeldet, admin, muster):
    e = _entwurf(admin)
    seite = oeffnen(angemeldet, admin, reverse("ausgabe:einladung", args=[e.pk]))
    zeilen = seite.locator("#einladung-empfaenger tbody tr")
    expect(zeilen).to_have_count(5)
    expect(seite.locator("#einladung-anzahl")).to_have_text("5 von 5 angehakt")

    # Suche blendet nur aus; „Keinen“ gilt dann nur für die Gezeigten
    seite.fill("#einladung-suche", "probe")
    expect(seite.locator("#einladung-empfaenger tbody tr:visible")).to_have_count(2)
    seite.click("[data-einladung-alle='0']")
    expect(seite.locator("#einladung-anzahl")).to_have_text("3 von 5 angehakt")
    seite.fill("#einladung-suche", "")
    expect(seite.locator("#einladung-empfaenger tbody tr:visible")).to_have_count(5)

    # Abbrechen der Rückfrage sendet nichts
    fragen = []

    def nein(dialog):
        fragen.append(dialog.message)
        dialog.dismiss()

    seite.once("dialog", nein)
    seite.click("#einladung-senden")
    assert "3 angehakten Kunden" in fragen[0]
    e.refresh_from_db()
    assert e.stand == Einladung.Stand.ENTWURF and not django_mail.outbox

    seite.once("dialog", lambda dialog: dialog.accept())
    seite.click("#einladung-senden")
    expect(seite.locator("#einladung-stand")).to_be_visible()
    e.refresh_from_db()
    assert e.stand != Einladung.Stand.ENTWURF
    assert e.empfaenger.filter(an=True).count() == 3
    assert not e.empfaenger.filter(an=True, name__contains="Probe").exists()


def test_hilfe_bild_einladung_vorschau(angemeldet, admin, muster):
    e = _entwurf(admin)
    seite = oeffnen(angemeldet, admin, reverse("ausgabe:einladung", args=[e.pk]))
    expect(seite.locator("#einladung-anzahl")).to_have_text("5 von 5 angehakt")
    mail = seite.frame_locator(".einladung-vorschau")
    expect(mail.get_by_text("Fleisch").first).to_be_visible()
    marken = [
        Marke(seite.locator(".einladung-vorschau"), nummer=1, von="rechts", laenge=40),
        Marke(seite.locator(".einladung-zahlen"), nummer=2, von="rechts", laenge=40),
        Marke(seite.locator("#einladung-suche"), nummer=3, von="oben", laenge=30),
        Marke(seite.locator("#einladung-senden"), nummer=4, von="unten", laenge=30),
    ]
    aufnehmen(seite, "einladung-vorschau", [seite.locator("section.karte").first], *marken)


def test_text_aendern_und_als_fassung_speichern(angemeldet, admin, muster):
    """Der Text lässt sich im Entwurf ändern; die Vorschau zeigt ihn, die Fassung ist wählbar."""
    e = _entwurf(admin)
    seite = oeffnen(angemeldet, admin, reverse("ausgabe:einladung", args=[e.pk]))
    seite.locator("details.einladung-text > summary").click()
    feld = seite.get_by_label("Text der Mail (deutsch)")
    expect(feld).to_have_value(re.compile(r"\{datum\}"))
    feld.fill("Am {datum} ab {uhrzeit} Uhr verteilen wir {produkt}. Kommen Sie gern vorbei.")
    seite.get_by_label("Als Fassung zum Wiederverwenden speichern").fill("Kurz und freundlich")
    seite.get_by_role("button", name="Als Fassung speichern").click()
    expect(seite.locator(".marke-ok", has_text="eigener Text")).to_be_visible()
    mail = seite.frame_locator(".einladung-vorschau")
    expect(mail.get_by_text("Kommen Sie gern vorbei.")).to_be_visible()
    expect(seite.get_by_label("Gespeicherte Fassung")).to_contain_text("Kurz und freundlich")
    e.refresh_from_db()
    assert e.eigener_text.startswith("Am {datum}") and e.stand == Einladung.Stand.ENTWURF
