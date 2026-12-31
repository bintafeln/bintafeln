"""Bild für das Handbuch: Empfängerliste des Newsletters (Werkzeug und Anleitung in
``hilfe_bilder.py``). Alle Adressen sind erfunden."""

from django.urls import reverse

from apps.core.models import TafelEinstellungen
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
