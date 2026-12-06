"""Bilder für das Handbuch: Kalender (Werkzeug und Anleitung in ``hilfe_bilder.py``)."""

import datetime as dt

from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.kalender.models import Kalender, Termin
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def _termin(kalender, tag, stunde, dauer, titel, regel=""):
    beginn = timezone.make_aware(dt.datetime.combine(tag, dt.time(stunde or 0)))
    return Termin.objects.create(
        kalender=kalender, uid=f"{titel}@bild", titel=titel, ganztags=stunde is None,
        beginn=beginn, ende=beginn + dt.timedelta(hours=dauer), wiederholung=regel,
    )  # fmt: skip


def _kalender():
    t = TafelEinstellungen.laden()
    t.module = [*t.module, "kalender"]
    t.save()
    vorstand = Kalender.objects.create(name="Vorstand", farbe="6")
    vorstand.sehen.add(Group.objects.get_or_create(name="Vorstand")[0])
    alle = Kalender.objects.create(name="Allgemein", farbe="0")
    erster = timezone.localdate().replace(day=1)
    _termin(vorstand, erster + dt.timedelta(days=3), 18, 2, "Vorstandssitzung")
    _termin(vorstand, erster + dt.timedelta(days=17), 9, 3, "Kassenprüfung")
    _termin(alle, erster + dt.timedelta(days=1), 8, 1, "Lagerrunde", "FREQ=WEEKLY")
    _termin(alle, erster + dt.timedelta(days=12), None, 24, "Sommerfest")
    return vorstand


def test_hilfe_bild_kalender(angemeldet, admin, muster):
    vorstand = _kalender()
    seite = oeffnen(angemeldet, admin, reverse("kalender:start") + "?ansicht=monat")
    ansichten = seite.locator(".kal-ansichten")
    filter_ = seite.locator("#kal-filter")
    monat = seite.locator(".kal-monat")
    expect(monat.get_by_text("Vorstandssitzung")).to_be_visible()
    aufnehmen(seite, "kalender-monat", [seite.locator(".kal-kopf"), filter_, monat],
              Marke(ansichten, nummer=1, von="links", laenge=30),
              Marke(filter_.locator(".kal-quelle").first, nummer=2, von="unten", laenge=30),
              Marke(monat.get_by_text("Lagerrunde").first, nummer=3, von="unten",
                    laenge=40))  # fmt: skip

    seite.goto(reverse("kalender:kalender", args=[vorstand.pk]))
    suchen = seite.get_by_role("button", name="Kalender suchen")
    aufnehmen(seite, "kalender-einrichten",
              [seite.locator("section.karte").first, seite.locator("#caldav")],
              Marke(seite.locator("#id_sehen"), nummer=1, von="rechts", laenge=40),
              Marke(seite.locator("#id_server"), nummer=2, von="rechts", laenge=40),
              Marke(suchen, nummer=3, von="rechts", laenge=40))  # fmt: skip
