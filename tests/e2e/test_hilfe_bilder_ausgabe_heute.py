"""Bild für das Handbuch: Kachel „Ausgabe heute“ auf der Startseite (ADR 0279). Werkzeug und
Anleitung in ``hilfe_bilder.py``."""

import datetime as dt

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.kunden.models import Abholung, Ausgabestelle, Haushalt, Kundengruppe, Person
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def _haushalte(gruppe, start, anzahl):
    for n in range(anzahl):
        h = Haushalt.objects.create(kundennummer=f"{start + n:05d}", kundengruppe=gruppe)
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Eva", nachname="Muster",
                              geburtsdatum=dt.date(1975, 3, 2))  # fmt: skip
        if n % 3 == 0:
            Person.objects.create(haushalt=h, vorname="Tim", nachname="Muster",
                                  geburtsdatum=dt.date(2016, 6, 1))  # fmt: skip


def _abgeholt(stelle, nummern, vor_minuten):
    heute = timezone.localdate()
    for i, nummer in enumerate(nummern):
        Abholung.objects.create(
            haushalt=Haushalt.objects.get(kundennummer=f"{nummer:05d}"), datum=heute,
            ausgabestelle=stelle,
            erfasst_am=timezone.now() - dt.timedelta(minutes=vor_minuten + 2 * i),
        )  # fmt: skip


def test_hilfe_bild_ausgabe_heute(angemeldet, admin, muster):
    alle = "Mo, Di, Mi, Do, Fr, Sa, So"
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    nord = Ausgabestelle.objects.get(name="Ausgabestelle Nord")
    _haushalte(Kundengruppe.objects.get(kuerzel="A"), 100, 17)
    b = Kundengruppe.objects.create(kuerzel="B", name="Gruppe B", ausgabestelle=mitte,
                                    wochentage=alle)  # fmt: skip
    _haushalte(b, 200, 12)
    n = Kundengruppe.objects.create(kuerzel="N", name="Gruppe Nord", ausgabestelle=nord,
                                    wochentage=alle)  # fmt: skip
    _haushalte(n, 300, 9)
    Kundengruppe.objects.filter(ausgabestelle=mitte).update(uhrzeit=dt.time(12, 30))
    Kundengruppe.objects.filter(ausgabestelle=nord).update(uhrzeit=dt.time(10, 0))
    _abgeholt(mitte, range(100, 111), vor_minuten=3)
    _abgeholt(mitte, range(200, 204), vor_minuten=5)
    _abgeholt(nord, range(300, 309), vor_minuten=48)
    seite = oeffnen(angemeldet, admin, reverse("core:start"))
    kachel = seite.locator("#ausgabe-heute")
    expect(kachel.locator(".ausgabe-heute-karte")).to_have_count(2)
    expect(kachel.locator(".stand-fertig")).to_have_count(1)
    karte = kachel.locator(".ausgabe-heute-karte").last
    marken = [
        Marke(karte.locator(".ausgabe-heute-zahl"), nummer=1, von="rechts", laenge=40),
        Marke(karte.locator(".ausgabe-heute-letzte"), nummer=2, von="rechts", laenge=40),
        Marke(karte.locator(".ausgabe-heute-links"), nummer=3, von="rechts", laenge=40),
    ]
    aufnehmen(seite, "ausgabe-heute", [kachel], *marken)
