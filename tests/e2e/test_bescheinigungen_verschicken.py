"""Bescheinigungen verschicken (ADR 0284): auswählen, ansehen, senden – die Seite arbeitet in
Portionen von selbst weiter."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core import mail as postfach
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import geheimnis
from apps.core.models import MailEinstellungen
from apps.serienbriefe.models import SPENDENDANK_MAIL, Vorlage
from apps.spenden import sammelversand
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_emails_auswaehlen_ansehen_senden(angemeldet, admin, monkeypatch):
    """Alle der Gruppe „Per E-Mail“ anhaken, durch die Vorschau blättern, senden: Die Seite
    schickt Portion für Portion selbst ab und endet beim Ergebnis. Daten erfunden."""
    monkeypatch.setattr(sammelversand, "PORTION_SEKUNDEN", 0)  # ein Spender je Anfrage
    jahr = dt.date.today().year
    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(jahr - 1, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von = "Erika Muster, Kassenwartin"
    e.save()
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    Vorlage.objects.create(name="Dank Mail", betreff="Danke", verwendung=SPENDENDANK_MAIL,
                           text="<p>{anrede}</p><p>vielen Dank für Ihre Spende.</p>")  # fmt: skip
    for n in ("Beispiel", "Muster", "Probe"):
        a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname=n,
                                   strasse="Weg 1", plz="12345", ort="Musterstadt",
                                   email=f"{n.lower()}@example.org")  # fmt: skip
        Spende.objects.create(adresse=a, datum=dt.date(jahr, 2, 1), betrag=Decimal("50"))
    seite = angemeldet(admin)
    seite.goto(reverse("spenden:verschicken"))
    assert seite.locator("#tabelle-email tbody input:checked").count() == 0
    # Suche in der Gruppe: blendet nur aus, „alle“ hakt nur die gezeigten an
    namen = seite.locator("#tabelle-email tbody tr:visible td:nth-child(2)")
    suche = seite.locator('input[data-tabellen-suche="tabelle-email"]')
    suche.fill("probe")
    seite.get_by_text("1 Treffer").wait_for()
    seite.locator("#tabelle-email thead input[type=checkbox]").check()
    assert seite.locator("#tabelle-email tbody input:checked").count() == 1
    seite.locator("#tabelle-email thead input[type=checkbox]").uncheck()
    suche.fill("")
    assert namen.count() == 3
    # Spalten sortieren: ein Klick aufsteigend, der nächste absteigend
    kopf = seite.locator("#tabelle-email").get_by_role("button", name="Nachname / Organisation")
    kopf.click()
    assert namen.all_inner_texts() == ["Beispiel", "Muster", "Probe"]
    kopf.click()
    assert namen.all_inner_texts() == ["Probe", "Muster", "Beispiel"]
    seite.locator("#tabelle-email thead input[type=checkbox]").check()
    assert seite.locator("#tabelle-email tbody input:checked").count() == 3
    seite.get_by_role("button", name="Weiter: angehakte E-Mails ansehen").click()
    seite.get_by_text("Spender 1 von 3").wait_for()
    seite.get_by_role("link", name="Nächster →").click()
    seite.get_by_text("Spender 2 von 3").wait_for()
    assert seite.locator(".versand-seite-bild img").count() >= 1
    assert Zuwendungsbestaetigung.objects.count() == 0
    seite.once("dialog", lambda d: d.accept())
    seite.get_by_role("button", name="3 E-Mails jetzt senden").click()
    seite.get_by_text("3 E-Mails mit Zuwendungsbestätigung sind gesendet").wait_for(timeout=30000)
    assert len(postfach.outbox) == 3 and Zuwendungsbestaetigung.objects.count() == 3
    seite.get_by_role("link", name="Zurück zur Übersicht").click()
    seite.get_by_text(f"für {jahr} ist per E-Mail nichts mehr zu verschicken").wait_for()
