"""Finanzbericht als Präsentation (ADR 0263): Schritt für Schritt mit Tasten und Klick, dazu das
Bild fürs Handbuch. Alle Daten erfunden."""

import datetime as dt
from decimal import Decimal

from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen

JAHR = 2025


def _daten():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    konto = Bankkonto.objects.create(bezeichnung="Girokonto Beispiel",
                                     stand_von_hand=Decimal("8400.00"),
                                     stand_von_hand_am=dt.date(JAHR - 1, 12, 31))  # fmt: skip
    personal = Kategorie.objects.create(name="Personal Beispiel")
    kategorien = {
        "lohn": Kategorie.objects.create(name="Löhne Beispiel", ober=personal),
        "sv": Kategorie.objects.create(name="Sozialabgaben Beispiel", ober=personal),
        "miete": Kategorie.objects.create(name="Miete Beispiel"),
        "strom": Kategorie.objects.create(name="Strom Beispiel"),
        "zuschuss": Kategorie.objects.create(name="Zuschüsse Beispiel"),
    }
    for nr, (betrag, kat, stand) in enumerate([
        ("-21000.00", "lohn", None), ("-4200.00", "sv", None), ("-6000.00", "miete", None),
        ("-1800.00", "strom", None), ("15000.00", "zuschuss", None),
        ("19500.00", None, Umsatz.Stand.SPENDE),
    ]):  # fmt: skip
        Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"fb-{nr}",
                              datum=dt.date(JAHR, 3, 1 + nr), betrag=Decimal(betrag),
                              name="Musterfirma", zweck="Beispiel",
                              kategorie=kategorien.get(kat),
                              stand=stand or Umsatz.Stand.UEBERGANGEN)  # fmt: skip


def test_folien_schritt_fuer_schritt(angemeldet, admin):
    _daten()
    # auch das Folgejahr steht zur Wahl – unabhängig davon, welches Jahr gerade ist
    konto = Bankkonto.objects.get()
    Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel="fb-folgejahr",
                          datum=dt.date(JAHR + 1, 1, 15), betrag=Decimal("-10.00"),
                          name="Musterfirma", zweck="Beispiel")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("bank:finanzbericht_zeigen") + f"?jahr={JAHR}")
    stand = seite.locator("#fb-stand")
    expect(stand).to_have_text("Folie 1 von 8")
    expect(seite.locator("#folie-titel")).to_be_visible()
    expect(seite.locator("#folie-ueberblick")).to_be_hidden()
    seite.keyboard.press("ArrowRight")
    expect(stand).to_have_text("Folie 2 von 8")
    schritte = seite.locator("#folie-ueberblick [data-schritt]")
    expect(schritte.nth(0)).not_to_have_class("da")
    seite.keyboard.press("Space")
    expect(schritte.nth(0)).to_have_class("fb-balken da")
    seite.locator("#fb-folien").click()  # ein Klick zeigt den nächsten Wert
    expect(schritte.nth(1)).to_have_class("fb-balken da")
    seite.keyboard.press("ArrowLeft")
    expect(schritte.nth(1)).to_have_class("fb-balken")
    seite.keyboard.press("End")
    expect(stand).to_have_text("Folie 8 von 8")
    expect(seite.locator("#folie-dank")).to_be_visible()
    seite.keyboard.press("Home")
    expect(stand).to_have_text("Folie 1 von 8")
    # Die Personalkosten haben eine eigene Folie mit den Unterkategorien
    expect(seite.locator(".folie").filter(has_text="Löhne Beispiel")).to_have_count(1)
    seite.select_option("#fb-jahr", str(JAHR + 1))
    expect(seite.locator("#folie-titel h1")).to_have_text(f"Finanzbericht {JAHR + 1}")


def test_budget_folie(angemeldet, admin):
    _daten()
    seite = oeffnen(angemeldet, admin, reverse("bank:finanzbericht_zeigen") + f"?jahr={JAHR}#7")
    folie = seite.locator("#folie-budget")
    expect(folie).to_be_visible()
    expect(folie.locator("h2")).to_have_text(f"Ausblick: Budget {JAHR + 1}")
    schritte = folie.locator("[data-schritt]")
    expect(schritte).to_have_count(3)  # Einnahmen, Ausgaben, Ergebnis
    for _ in range(3):
        if "da" not in (schritte.nth(2).get_attribute("class") or ""):
            seite.keyboard.press("Space")
    expect(schritte.nth(2)).to_have_class("da")
    expect(seite.locator("#fb-stand")).to_have_text("Folie 7 von 8")
    # 21.000 + 4.200 = 25.200 € Personal, plus 3 % = 25.956 € → aufgerundet 26.000 €
    expect(folie).to_contain_text("26.000 €")
    import os

    if os.environ.get("BINTAFELN_BILD_ABLAGE"):
        seite.screenshot(path=os.path.join(os.environ["BINTAFELN_BILD_ABLAGE"], "budget.png"))


def test_hilfe_bild_finanzbericht(angemeldet, admin, muster):
    _daten()
    # „#3“: die Kontostände, ganz aufgebaut – weiter geht es mit den Einnahmen
    seite = oeffnen(angemeldet, admin, reverse("bank:finanzbericht_zeigen") + f"?jahr={JAHR}#3")
    expect(seite.locator("#fb-stand")).to_have_text("Folie 3 von 8")
    folie = seite.locator("#folie-ein")
    for _ in range(3):
        seite.keyboard.press("ArrowRight")
    expect(folie).to_be_visible()
    zweiter = folie.locator("[data-schritt]").nth(1)
    expect(zweiter).to_have_class("fb-balken da")
    seite.wait_for_timeout(1200)  # Balken fertig gewachsen
    seite.locator(".fb-leiste").hover()
    aufnehmen(
        seite, "finanzbericht", [folie, seite.locator(".fb-leiste")],
        Marke(zweiter, "rahmen", 1),
        Marke(seite.locator("#fb-weiter"), nummer=2, von="oben"),
    )  # fmt: skip


def test_hilfe_bild_finanzbericht_vorbereiten(angemeldet, admin, muster):
    from apps.bank.models import FinanzberichtEinstellungen

    _daten()
    seite = oeffnen(angemeldet, admin, reverse("bank:finanzbericht") + f"?jahr={JAHR}")
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    # Sofort gespeichert: Folie „Vergleich“ abwählen
    seite.locator("#finanzbericht-form input[value='vergleich']").uncheck()
    seite.wait_for_timeout(1500)
    assert "vergleich" in FinanzberichtEinstellungen.laden().folien_aus
    aufnehmen(
        seite, "finanzbericht-vorbereiten", seite.locator("section.karte"),
        Marke(seite.locator("#finanzbericht-jahr"), "rahmen", 1),
        Marke(seite.locator("#finanzbericht-knoepfe"), "rahmen", 2),
        Marke(seite.locator("#finanzbericht-form"), "rahmen", 3),
    )  # fmt: skip


def test_auf_monitor_zeigen_und_steuern(angemeldet, admin, browser, live_server):
    """Laptop steuert, der Kundenmonitor folgt unter seiner gewohnten Adresse (ADR 0269)."""
    from apps.aufruf.models import AufrufEinstellungen
    from apps.kunden.models import Ausgabestelle

    _daten()
    t = TafelEinstellungen.laden()
    t.module = ["aufruf", "bank"]
    t.save()
    stelle = Ausgabestelle.objects.create(name="Mitte Beispiel")
    adresse = reverse("aufruf:monitor", args=[AufrufEinstellungen.laden(stelle).schluessel])

    # Der Monitor läuft schon (ohne Anmeldung) und wartet auf den Aufruf
    kontext = browser.new_context(base_url=live_server.url, viewport={"width": 1280, "height": 720})
    monitor = kontext.new_page()
    fehler = []
    monitor.on("pageerror", lambda e: fehler.append(str(e)))
    monitor.goto(adresse)

    laptop = oeffnen(angemeldet, admin, reverse("bank:finanzbericht_zeigen") + f"?jahr={JAHR}")
    laptop.get_by_role("link", name="📺 Auf Monitor zeigen").click()
    laptop.select_option("#uebernahme-stelle", label="Kundenmonitor Mitte Beispiel")
    laptop.check("#uebernahme-geprueft")
    laptop.get_by_role("button", name="Weiter …").click()
    laptop.get_by_role("button", name="Ja, es läuft keine Ausgabe – jetzt umschalten").click()
    expect(laptop.locator(".aufmon-stand")).to_contain_text("Mitte Beispiel")
    expect(laptop.locator(".aufmon-stand")).to_contain_text("noch 1:5")

    # Der Monitor merkt es beim nächsten Nachfragen (höchstens 10 Sekunden)
    expect(monitor.locator("#folie-titel")).to_be_visible(timeout=15_000)
    expect(monitor.locator(".fb-leiste")).to_have_count(0)

    laptop.keyboard.press("ArrowRight")
    expect(monitor.locator("#folie-ueberblick")).to_be_visible()
    laptop.keyboard.press("Space")
    expect(monitor.locator("#folie-ueberblick [data-schritt]").nth(0)).to_have_class("fb-balken da")
    laptop.keyboard.press("ArrowLeft")
    expect(monitor.locator("#folie-ueberblick [data-schritt]").nth(0)).to_have_class("fb-balken")

    laptop.get_by_role("button", name="Monitor zurückgeben").click()
    expect(laptop.get_by_role("link", name="📺 Auf Monitor zeigen")).to_be_visible()
    monitor.wait_for_url(f"**{adresse}")
    expect(monitor.locator("#folie-titel")).to_have_count(0)
    kontext.close()
    assert not fehler, fehler


def test_auf_anderem_bildschirm_zeigen_und_steuern(angemeldet, admin, browser, live_server):
    """Laptop steuert, ein anderer Bildschirm folgt über den Link – ohne Anmeldung (ADR 0271)."""
    _daten()
    laptop = oeffnen(angemeldet, admin, reverse("bank:finanzbericht_zeigen") + f"?jahr={JAHR}")
    laptop.get_by_role("link", name="🔗 Auf anderem Bildschirm zeigen").click()
    laptop.get_by_role("button", name="Link erzeugen").click()
    adresse = laptop.locator("#bildschirm-adresse").inner_text()
    assert "/bildschirm/" in adresse
    expect(laptop.locator(".bildschirm-qr svg")).to_be_visible()

    # Der andere Bildschirm öffnet den Link einmal, ohne Anmeldung
    kontext = browser.new_context(viewport={"width": 1280, "height": 720})
    schirm = kontext.new_page()
    fehler = []
    schirm.on("pageerror", lambda e: fehler.append(str(e)))
    schirm.goto(adresse)
    expect(schirm.locator("#folie-titel")).to_be_visible()
    expect(schirm.locator(".fb-leiste")).to_have_count(0)

    laptop.get_by_role("link", name="Zur Präsentation").click()
    expect(laptop.locator(".aufmon-stand")).to_contain_text("Läuft auf anderem Bildschirm")
    expect(laptop.locator(".aufmon-stand")).to_contain_text("noch 1:5")
    laptop.keyboard.press("ArrowRight")
    expect(schirm.locator("#folie-ueberblick")).to_be_visible()
    laptop.keyboard.press("Space")
    expect(schirm.locator("#folie-ueberblick [data-schritt]").nth(0)).to_have_class("fb-balken da")
    laptop.keyboard.press("ArrowLeft")
    expect(schirm.locator("#folie-ueberblick [data-schritt]").nth(0)).to_have_class("fb-balken")

    laptop.get_by_role("button", name="Link beenden").click()
    expect(laptop.get_by_role("link", name="🔗 Auf anderem Bildschirm zeigen")).to_be_visible()
    expect(schirm.get_by_role("heading", name="Die Präsentation ist beendet.")).to_be_visible()
    expect(schirm.locator("#folie-titel")).to_have_count(0)
    kontext.close()
    assert not fehler, fehler
