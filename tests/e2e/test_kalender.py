"""Kalender im Browser: Termin per Ziehen auf einen anderen Tag legen (ADR 0250)."""

import datetime as dt

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.kalender.models import Kalender, Termin


def test_termin_auf_anderen_tag_ziehen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = [*t.module, "kalender"]
    t.save()
    k = Kalender.objects.create(name="Allgemein")
    beginn = timezone.make_aware(dt.datetime(2026, 12, 9, 15))
    termin = Termin.objects.create(kalender=k, uid="z@e2e", titel="Kassenprüfung", beginn=beginn,
                                   ende=beginn + dt.timedelta(hours=2))  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("kalender:start") + "?ansicht=monat&datum=2026-12-01")
    eintrag = seite.locator(".kal-monat [data-verschieben]", has_text="Kassenprüfung")
    ziel = seite.locator('.kal-monat .kal-tag[data-tag="2026-12-17"]')
    with seite.expect_response(lambda r: "verschieben" in r.url) as antwort:
        eintrag.drag_to(ziel)
    assert antwort.value.status == 204
    expect(ziel.get_by_text("Kassenprüfung")).to_be_visible()
    expect(seite.get_by_text("auf 17.12.2026 verschoben")).to_be_visible()
    termin.refresh_from_db()
    assert timezone.localtime(termin.beginn) == timezone.make_aware(dt.datetime(2026, 12, 17, 15))

    seite.goto(reverse("kalender:start") + "?ansicht=tag&datum=2026-12-17")
    expect(seite.get_by_text("Donnerstag, 17.12.2026")).to_be_visible()
    expect(seite.locator(".kal-tagesansicht").get_by_text("Kassenprüfung")).to_be_visible()


def test_doppelklick_auf_einen_tag_oeffnet_neuen_termin(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = [*t.module, "kalender"]
    t.save()
    Kalender.objects.create(name="Allgemein")
    seite = angemeldet(admin)
    for ansicht, behaelter in (("monat", ".kal-monat"), ("woche", ".kal-woche")):
        seite.goto(reverse("kalender:start") + f"?ansicht={ansicht}&datum=2026-12-07")
        seite.locator(f'{behaelter} .kal-tag[data-tag="2026-12-10"]').dblclick(
            position={"x": 20, "y": 60}
        )
        seite.wait_for_url("**/termin/neu/?tag=2026-12-10")
        expect(seite.locator('input[name="tag"]')).to_have_value("10.12.2026")
    seite.goto(reverse("kalender:start") + "?ansicht=tag&datum=2026-12-11")
    seite.locator(".kal-tagesansicht").dblclick()
    seite.wait_for_url("**/termin/neu/?tag=2026-12-11")


def test_farbe_einer_quelle_waehlen(angemeldet, admin):
    """Farbfeld vor einem Kalender: die gewählte Farbe gilt sofort und bleibt gemerkt
    (ADR 0256)."""
    from apps.kalender import termine

    t = TafelEinstellungen.laden()
    t.module = [*t.module, "kalender"]
    t.save()
    k = Kalender.objects.create(name="Allgemein", farbe="2")
    # heute: Nach dem Wählen der Farbe zeigt die Seite wieder den laufenden Monat
    heute = timezone.localdate()
    beginn = timezone.make_aware(dt.datetime.combine(heute, dt.time(15)))
    Termin.objects.create(kalender=k, uid="f@e2e", titel="Kassenprüfung", beginn=beginn,
                          ende=beginn + dt.timedelta(hours=1))  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("kalender:start") + f"?ansicht=monat&datum={heute:%Y-%m}-01")
    feld = seite.locator(f'input.kal-farbwahl[data-quelle="k{k.pk}"]')
    expect(feld).to_have_value("#1baf7a")
    with seite.expect_navigation():
        feld.evaluate("""f => { f.value = '#ff00aa';
            f.dispatchEvent(new Event('input', {bubbles: true}));
            f.dispatchEvent(new Event('change', {bubbles: true})); }""")
    expect(seite.locator(f'input.kal-farbwahl[data-quelle="k{k.pk}"]')).to_have_value("#ff00aa")
    eintrag = seite.locator(".kal-monat .kal-termin", has_text="Kassenprüfung")
    expect(eintrag).to_have_attribute("style", "--kal: #ff00aa")
    admin.refresh_from_db()
    assert termine.eigene_farben(admin) == {f"k{k.pk}": "#ff00aa"}


def test_bis_tag_oeffnet_im_monat_des_beginns(angemeldet, admin):
    """Der Kalender von „Bis Tag“ zeigt den Monat des Beginns, nicht den heutigen."""
    t = TafelEinstellungen.laden()
    t.module = [*t.module, "kalender"]
    t.save()
    Kalender.objects.create(name="Allgemein")
    seite = angemeldet(admin)
    seite.goto(reverse("kalender:termin_neu") + "?tag=2027-02-25")
    expect(seite.locator("#id_tag")).to_have_value("25.02.2027")
    bis = seite.locator("#id_bis_tag")
    pick = bis.locator("xpath=ancestor::span[contains(@class,'datum-feld')]").locator(".datum-pick")
    pick.dispatch_event("pointerdown")  # der Tipp auf den Kalender-Knopf, ohne Kalenderfenster
    expect(pick).to_have_value("2027-02-25")
    expect(bis).to_have_value("")  # eingetragen ist damit noch nichts
    # ein eigenes Ende geht vor; rückt der Beginn später dahinter, rückt „Bis“ mit
    bis.fill("02.03.2027")
    pick.dispatch_event("pointerdown")
    expect(pick).to_have_value("2027-03-02")
    seite.locator("#id_tag").fill("05.03.2027")
    seite.locator("#id_tag").press("Tab")
    expect(bis).to_have_value("05.03.2027")
