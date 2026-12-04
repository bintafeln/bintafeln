"""Bild für das Handbuch: Seite „Energie“ des Moduls Gebäude (ADR 0232). Alle Werte erfunden."""

import datetime as dt
import math

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import Energietag, GebaeudeEinstellungen, Geraet, Leistungswert
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def _sensor(kennung, zustand, einheit):
    return Geraet.objects.create(kennung=f"sensor.{kennung}", name=kennung, zustand=zustand,
                                 werte={"einheit": einheit}, art=Geraet.Art.STROM,
                                 gemeldet_am=timezone.now())  # fmt: skip


def test_hilfe_bild_gebaeude_energie(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    e = GebaeudeEinstellungen.laden()
    e.letzter_kontakt = timezone.now()
    e.energie_gesamt = _sensor("zaehler_energie", "48213.4", "kWh")
    e.leistung_gesamt = _sensor("zaehler_leistung", "3180", "W")
    for teil, (kwh, watt) in {"l1": ("19850.2", "1420"), "l2": ("16020.7", "1060"),
                              "l3": ("12342.5", "700")}.items():  # fmt: skip
        setattr(e, f"energie_{teil}", _sensor(f"zaehler_energie_{teil}", kwh, "kWh"))
        setattr(e, f"leistung_{teil}", _sensor(f"zaehler_leistung_{teil}", watt, "W"))
    e.save()
    heute = timezone.localdate()
    # 30 Tage Verbrauch und ein Jahr davor zum Vergleich – erfunden, mit Wochenrhythmus
    for i in range(800):
        tag = heute - dt.timedelta(days=i)
        g = 38 + 10 * math.sin(i / 3) + (12 if tag.weekday() in (1, 3) else 0)
        g *= 1.08 if tag.year < heute.year else 1  # im Vorjahr etwas mehr verbraucht
        Energietag.objects.create(datum=tag, gesamt=round(g, 1), l1=round(g * 0.44, 1),
                                  l2=round(g * 0.33, 1), l3=round(g * 0.21, 1))  # fmt: skip
    # Leistung über den heutigen Tag bis jetzt
    jetzt = timezone.localtime()
    anfang = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
    werte, zeit = [], anfang
    while zeit < jetzt:
        h = zeit.hour + zeit.minute / 60
        # tagsüber Kühlung und Betrieb, sanft an- und abschwellend
        tags = max(0.0, math.sin(math.pi * (h - 6.5) / 11)) if 6.5 <= h <= 17.5 else 0.0
        grund = 850 + 2700 * tags + 180 * math.sin(h * 2.3)
        werte.append(Leistungswert(zeit=zeit, gesamt=grund, l1=grund * 0.45, l2=grund * 0.33,
                                   l3=grund * 0.22))  # fmt: skip
        zeit += dt.timedelta(minutes=5)
    Leistungswert.objects.bulk_create(werte)

    seite = oeffnen(angemeldet, admin, reverse("gebaeude:energie"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator(".energie-kacheln")).to_contain_text("Leistung jetzt")
    expect(seite.locator("#energie-verlauf svg")).to_be_visible()
    # anderer Tag gewählt: die Seite springt zum Verlauf, „Gestern“ ist markiert
    seite.get_by_role("link", name="Gestern").click()
    expect(seite.locator(".energie-tag.aktiv")).to_have_text("Gestern")
    seite.get_by_role("link", name="Heute").click()
    expect(seite.locator(".energie-tag.aktiv")).to_have_text("Heute")
    seite.evaluate("window.scrollTo(0, 0)")
    aufnehmen(
        seite, "gebaeude-energie",
        [seite.locator("section.karte").first, seite.locator("#energie-verlauf")],
        Marke(seite.locator(".energie-kacheln"), nummer=1, von="rechts"),
        Marke(seite.locator(".energie-phasen"), nummer=2, von="rechts"),
        Marke(seite.locator(".energie-tage"), nummer=3, von="rechts"),
    )  # fmt: skip
