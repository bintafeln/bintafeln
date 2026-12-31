"""Bild für das Handbuch: Empfängerliste des Newsletters (Werkzeug und Anleitung in
``hilfe_bilder.py``). Alle Adressen sind erfunden."""

from django.urls import reverse

from apps.core.models import MailEinstellungen, TafelEinstellungen
from apps.newsletter import liste
from apps.newsletter.models import Empfaenger
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def test_hilfe_bild_newsletter_liste(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["newsletter"]
    t.save()
    zeilen = [
        ("erika.muster@example.org", "Erika Muster", {"kunde": True}, ""),
        ("olena.beispiel@example.org", "Olena Beispiel", {"kunde": True}, "uk"),
        ("max.probe@example.org", "Max Probe", {"spender": True, "mitglied": True}, ""),
        ("info@musterhandel.example", "Musterhandel GmbH", {"spender": True}, ""),
        ("theo.technik@example.org", "Theo Technik", {"ehrenamt": True}, ""),
        ("eva.muster@example.org", "Eva Muster", {"selbst": True}, ""),
    ]
    for email, name, gruppen, sprache in zeilen:
        Empfaenger.objects.create(email=email, name=name, sprache=sprache, **gruppen)
    liste.abbestellen(Empfaenger.objects.get(email="eva.muster@example.org"))
    seite = oeffnen(angemeldet, admin, reverse("newsletter:liste") + "?stand=alle")
    karte = seite.locator("section.karte").first
    # Pfeile kommen von außen, damit sie keinen Text der Seite verdecken
    aufnehmen(seite, "newsletter-liste", karte,
              Marke(karte.locator("p strong").first, nummer=1, laenge=40),
              Marke(seite.get_by_role("link", name="Adressen einlesen"), nummer=2, laenge=40),
              Marke(seite.locator("form.filter-kompakt").get_by_text("Zurücksetzen"), nummer=3,
                    von="rechts"),
              Marke(seite.get_by_role("link", name="erika.muster@example.org"), nummer=4,
                    laenge=40))  # fmt: skip


def test_hilfe_bild_newsletter_entwurf(angemeldet, admin, muster):
    from playwright.sync_api import expect

    from apps.newsletter.models import Rundbrief

    t = TafelEinstellungen.laden()
    t.module = ["newsletter"]
    t.save()
    Empfaenger.objects.create(email="erika.muster@example.org", name="Erika Muster", kunde=True)
    Empfaenger.objects.create(email="olena.beispiel@example.org", name="Olena Beispiel",
                              kunde=True, sprache="uk")  # fmt: skip
    Empfaenger.objects.create(email="max.probe@example.org", name="Max Probe", spender=True)
    m = MailEinstellungen.laden()
    m.server, m.absender = "mail.example.org", "post@example.org"
    m.save()
    admin.email = "clara.beispiel@example.org"
    admin.save()
    # der Editor lädt ohne Fehler, der Entwurf entsteht über das Formular
    seite = oeffnen(angemeldet, admin, reverse("newsletter:schreiben_neu"))
    expect(seite.locator(".html-editor, [contenteditable]").first).to_be_visible()
    seite.get_by_label("Betreff").fill("Neues aus der Tafel Musterstadt")
    seite.locator("[contenteditable]").first.click()
    seite.keyboard.type("Liebe Leserinnen und Leser, im Januar öffnen wir eine weitere Ausgabe.")
    # einzelne Empfänger: aufklappen, suchen, anhaken
    wahl = seite.locator("#id_einzelne")
    wahl.locator("summary").click()
    wahl.locator("[data-mehrfach-suche]").fill("olena")
    expect(wahl.get_by_label("Erika Muster")).to_be_hidden()
    wahl.get_by_label("Olena Beispiel").check()
    wahl.locator("[data-mehrfach-suche]").fill("")
    wahl.get_by_label("Olena Beispiel").uncheck()
    seite.keyboard.press("Escape")  # klappt das Menü wieder zu
    seite.get_by_role("button", name="Entwurf anlegen").click()
    expect(seite.get_by_text("Noch nichts gesendet.")).to_be_visible()
    r = Rundbrief.objects.get()
    assert "im Januar öffnen wir" in r.text
    karte = seite.locator("section.karte").first
    aufnehmen(seite, "newsletter-entwurf", karte,
              Marke(seite.get_by_role("link", name="Text ändern"), nummer=1, laenge=40),
              Marke(seite.locator("iframe.einladung-vorschau"), "rahmen", 2),
              Marke(seite.get_by_role("button", name="In die fehlenden Sprachen übersetzen",
                                      exact=True), nummer=3, von="rechts"),
              Marke(seite.get_by_role("button", name="Testmail an mich senden", exact=True),
                    nummer=4, laenge=40),
              Marke(seite.get_by_role("button", name="Newsletter an 3 Adressen senden",
                                      exact=True), nummer=5, laenge=40))  # fmt: skip


def test_hilfe_bild_newsletter_bestellen(seite, live_server, admin, muster):
    from playwright.sync_api import expect

    t = TafelEinstellungen.laden()
    t.module = ["newsletter"]
    t.save()
    seite.goto(live_server.url + reverse("newsletter:anmelden"))
    seite.get_by_label("Ihre E-Mail-Adresse").fill("erika.muster@example.org")
    expect(seite.locator(".newsletter-falle input")).not_to_be_in_viewport()
    knopf = seite.get_by_role("button", name="Newsletter bestellen")
    aufnehmen(seite, "newsletter-bestellen", seite.locator("section.karte"),
              Marke(seite.get_by_label("Ihre E-Mail-Adresse"), nummer=1, laenge=40),
              Marke(seite.get_by_label("Ihr Name (freiwillig)"), nummer=2, laenge=40),
              Marke(knopf, nummer=3, laenge=40))  # fmt: skip
