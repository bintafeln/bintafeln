"""Bilder für das Handbuch: Tour streichen im Fahrerplan und Touren bei einer Schließzeit
(ADR 0234). Alle Daten sind erfunden; Werkzeug in ``hilfe_bilder.py``."""

import datetime as dt
import re

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen
from tests.e2e.test_hilfe_bilder_module import _fahrdienst


def _module():
    t = TafelEinstellungen.laden()
    t.module = ["fahrdienst", "touren"]
    t.bundesland = "NW"
    t.save()


def _naechster_fahrtag(tour):
    from apps.fahrdienst import plan

    heute = timezone.localdate()
    tage = plan.fahrtage(heute + dt.timedelta(days=3), heute + dt.timedelta(days=40))
    return next(d for d in tage if tour.faehrt_am(d))


def test_hilfe_bild_tour_streichen(angemeldet, admin, muster):
    from apps.fahrdienst.models import Streichung, Tour

    _module()
    _fahrdienst()
    tour = Tour.objects.order_by("reihenfolge").first()
    tag = _naechster_fahrtag(tour)
    seite = oeffnen(angemeldet, admin, reverse("fahrdienst:streichen",
                                               args=[f"{tag:%Y-%m-%d}", tour.pk]))  # fmt: skip
    aufnehmen(
        seite,
        "fahrdienst-streichen",
        seite.locator("section.karte"),
        Marke(seite.locator("#streich-grund"), nummer=1, von="rechts"),
        Marke(seite.locator("#streich-anmerkung"), nummer=2, von="rechts"),
        Marke(
            seite.get_by_role("button", name="Tour an diesem Tag streichen"), nummer=3, von="rechts"
        ),  # fmt: skip
    )
    seite.locator("#streich-grund").select_option("Feiertag")
    seite.get_by_role("button", name="Tour an diesem Tag streichen").click()
    expect(seite.locator(".fd-gestrichen").first).to_be_visible()
    assert Streichung.objects.get().grund == "Feiertag"


def test_hilfe_bild_touren_bei_schliesszeit(angemeldet, admin, muster):
    from apps.ausgabe.models import Ausgabestelle, Schliesszeit
    from apps.fahrdienst.models import Streichung
    from apps.fahrdienst.models import Tour as FahrdienstTour
    from apps.touren import ablauf
    from apps.touren.models import Station, Tour

    _module()
    _fahrdienst()
    stelle = Ausgabestelle.objects.create(name="Ausgabe Süd", strasse="Musterweg 3", plz="12345",
                                          ort="Musterstadt")  # fmt: skip
    halt = Station.objects.get(ausgabestelle=stelle)
    markt = Station.objects.create(kennung="M-1", art="markt", name="Markt am Platz",
                                   strasse="Platz", hausnummer="1", plz="12345",
                                   ort="Musterstadt")  # fmt: skip
    ft = FahrdienstTour.objects.order_by("reihenfolge").first()
    ganz = Tour.objects.create(name=ft.name, fahrdienst_tour=ft)
    teil = Tour.objects.create(name="Bäckertour", fahrtage="Mo, Mi, Fr")
    for t in (ganz, teil):
        ablauf.halt_anhaengen(t, markt)
        ablauf.halt_anhaengen(t, halt)
    von = _naechster_fahrtag(ft)
    zu = Schliesszeit.objects.create(ausgabestelle=stelle, bezeichnung="Renovierung", von=von,
                                     bis=von + dt.timedelta(days=4))  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("kunden:listeneintrag",
                                               args=["schliesszeiten", zu.pk]))  # fmt: skip
    teil_wahl = seite.locator(f"input[name='tour-{teil.pk}'][value='halt']")
    teil_wahl.check()
    bereich = seite.locator("#touren-schliessung")
    aufnehmen(
        seite,
        "touren-schliessung",
        bereich,
        Marke(bereich.locator("tbody tr").nth(1).locator("fieldset"), "rahmen", 1),
        Marke(teil_wahl, nummer=2, von="links"),
        Marke(
            bereich.get_by_role("button", name="Für die Touren übernehmen"), nummer=3, von="rechts"
        ),  # fmt: skip
    )
    bereich.get_by_role("button", name="Für die Touren übernehmen").click()
    expect(seite.locator("#touren-schliessung")).not_to_contain_text("noch nicht übernommen")
    assert Streichung.objects.filter(schliesszeit=zu).exists()


def test_hilfe_bild_schliesszeiten_der_stationen(angemeldet, admin, muster):
    from apps.ausgabe.models import Ausgabestelle, Schliesszeit
    from apps.touren import ablauf, schliessung
    from apps.touren.models import Station, StationsSchliesszeit, Tour

    _module()
    stelle = Ausgabestelle.objects.create(name="Ausgabe Süd", strasse="Musterweg 3", plz="12345",
                                          ort="Musterstadt")  # fmt: skip
    halt = Station.objects.get(ausgabestelle=stelle)
    kita = Station.objects.create(kennung="E-1", art="einrichtung", name="Kita Sonnenschein",
                                  strasse="Gartenweg", hausnummer="4", plz="12345",
                                  ort="Musterstadt")  # fmt: skip
    schule = Station.objects.create(kennung="E-2", art="einrichtung", name="Bachschule",
                                    strasse="Schulstraße", hausnummer="2", plz="12345",
                                    ort="Musterstadt")  # fmt: skip
    sued = Tour.objects.create(name="Südtour", fahrtage="Mo, Mi, Fr")
    for s in (halt, kita, schule):
        ablauf.halt_anhaengen(sued, s)
    von = timezone.localdate() + dt.timedelta(days=10)
    ferien = StationsSchliesszeit.objects.create(
        station=kita, bezeichnung="Betriebsferien", von=von, bis=von + dt.timedelta(days=13)
    )
    StationsSchliesszeit.objects.create(station=schule, bezeichnung="Ferien", von=von,
                                        bis=von + dt.timedelta(days=6))  # fmt: skip
    Schliesszeit.objects.create(ausgabestelle=stelle, bezeichnung="Renovierung",
                                von=von + dt.timedelta(days=20),
                                bis=von + dt.timedelta(days=24))  # fmt: skip
    schliessung.speichern(ferien, {sued.pk: "halt"})
    seite = oeffnen(angemeldet, admin, reverse("touren:schliesszeiten"))
    tabellen = seite.locator("table.tabelle")
    aufnehmen(
        seite,
        "touren-schliesszeiten",
        seite.locator("section.karte"),
        Marke(seite.locator("#schliesszeit-neu"), nummer=1, von="links"),
        Marke(seite.locator("#ausgabestellen"), nummer=2, von="rechts"),
        Marke(tabellen.nth(1).locator("tbody tr").nth(1).locator("td").last, "rahmen", 3),
        Marke(seite.locator("#einrichtungen"), nummer=4, von="rechts"),
    )
    # eintragen und für die Tour festlegen
    seite.locator("#schliesszeit-neu").click()
    expect(seite.get_by_role("heading", name="Neue Schließzeit")).to_be_visible()


def test_hilfe_bild_geschlossen_melden(angemeldet, admin, muster):
    from apps.touren import ablauf
    from apps.touren.models import Station, StationsSchliesszeit, Tour

    _module()
    kita = Station.objects.create(kennung="E-1", art="einrichtung", name="Kita Sonnenschein",
                                  strasse="Gartenweg", hausnummer="4", plz="12345",
                                  ort="Musterstadt")  # fmt: skip
    heute = timezone.localdate()
    tour = Tour.objects.create(name="Kurzfristig Süd", datum=heute)
    ablauf.halt_anhaengen(tour, kita)
    seite = oeffnen(angemeldet, admin, reverse("touren:fahren", args=[tour.pk]))
    # wer Schließzeiten eintragen darf, kommt aus der Tour in die ganze Maske – und wieder zurück
    seite.get_by_role("link", name="Geschlossen? Schließzeit eintragen").click()
    expect(seite.get_by_role("heading", name="Neue Schließzeit")).to_be_visible()
    seite.get_by_role("link", name="zurück zur Tour").click()
    expect(seite).to_have_url(re.compile(rf"/{tour.pk}/.*#halt-1$"))
    # die Mannschaft ohne dieses Recht meldet über die kleine Seite
    melden = reverse("touren:schliesszeit_melden", args=[kita.pk])
    seite.goto(seite.url.split("/touren/")[0] + f"{melden}?tour={tour.pk}")
    bis = heute + dt.timedelta(days=14)
    seite.locator("#schliesszeit-melden input[type=text]").nth(1).fill(f"{bis:%d.%m.%Y}")
    aufnehmen(
        seite,
        "touren-geschlossen-melden",
        seite.locator("section.karte"),
        Marke(seite.locator("#schliesszeit-melden .feld").nth(0), nummer=1, von="rechts"),
        Marke(seite.locator("#schliesszeit-melden .feld").nth(1), nummer=2, von="rechts"),
        Marke(
            seite.get_by_role("button", name="Als geschlossen eintragen"), nummer=3, von="rechts"
        ),  # fmt: skip
    )
    seite.get_by_role("button", name="Als geschlossen eintragen").click()
    expect(seite.locator(".meldung").first).to_contain_text("als geschlossen eingetragen")
    assert StationsSchliesszeit.objects.get().gemeldet_am == heute
