"""Kundenmonitor: Eine einzige Info bleibt stehen, statt nach jeder Anzeigedauer aus- und
wieder eingeblendet zu werden; mehrere wechseln weiter."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.aufruf import ablauf
from apps.aufruf.models import AufrufEinstellungen, AufrufInfo
from apps.ausgabe.ampel import WOCHENTAGE
from apps.core.models import TafelEinstellungen
from apps.kunden.models import Ausgabestelle, Haushalt, Kundengruppe, Person

pytestmark = pytest.mark.e2e

ZAEHLEN = """() => {
  window.wechsel = 0;
  document.querySelectorAll('.info-item').forEach((el) => {
    new MutationObserver(() => { window.wechsel += 1; })
      .observe(el, { attributes: true, attributeFilter: ['class'] });
  });
}"""


def _monitor(browser, live_server, infos):
    """Der Monitor läuft ohne Anmeldung; das Konto ``admin`` gibt es nur, damit bintafeln
    eingerichtet ist."""
    t = TafelEinstellungen.laden()
    t.module = ["aufruf"]
    t.save()
    stelle = Ausgabestelle.objects.create(name="Mitte Beispiel")
    # die Infos stehen neben den Nummern, also muss der Aufruf laufen
    heute = timezone.localdate()
    gruppe = Kundengruppe.objects.create(name="Früh", ausgabestelle=stelle, uhrzeit=dt.time(12, 0),
                                         wochentage=WOCHENTAGE[heute.weekday()])  # fmt: skip
    for nummer in ("101", "102", "103"):
        h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=gruppe)
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster")
    ablauf.starten(stelle, heute)
    for titel in infos:
        AufrufInfo.objects.create(titel=titel, text=f"Text {titel}", dauer=3)
    kontext = browser.new_context(base_url=live_server.url, viewport={"width": 1280, "height": 720})
    seite = kontext.new_page()
    seite.goto(reverse("aufruf:monitor", args=[AufrufEinstellungen.laden(stelle).schluessel]))
    seite.wait_for_selector(".info-item.active")
    seite.evaluate(ZAEHLEN)
    return kontext, seite


def test_eine_info_bleibt_stehen(browser, live_server, admin):
    kontext, seite = _monitor(browser, live_server, ["Wetter"])
    seite.wait_for_timeout(4500)  # länger als die Anzeigedauer von 3 Sekunden
    assert seite.evaluate("window.wechsel") == 0
    assert seite.locator(".info-item.active").count() == 1
    kontext.close()


def test_mehrere_infos_wechseln_weiter(browser, live_server, admin):
    kontext, seite = _monitor(browser, live_server, ["Wetter", "Hinweis"])
    seite.wait_for_timeout(4500)
    assert seite.evaluate("window.wechsel") > 0
    kontext.close()
