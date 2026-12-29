"""Bilder für das Handbuch: Modul Gebäude (Werkzeug und Anleitung in ``hilfe_bilder.py``)."""

import datetime
import re

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.gebaeude.models import Abschnitt, GebaeudeEinstellungen, Geraet
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def test_hilfe_bild_gebaeude_batterien(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    for nr, (name, raum, zustand) in enumerate([
        ("Thermostat Büro", "Büro", "88"), ("Fenster Büro", "Büro", "54"),
        ("Thermostat Lager", "Lager", "23"), ("Fenster Lager", "Lager", "71"),
        ("Tür Hof", "Lager", "unavailable"),
    ]):  # fmt: skip
        Geraet.objects.create(kennung=f"sensor.muster_{nr}_batterie", name=name, raum=raum,
                              zustand=zustand, art=Geraet.Art.BATTERIE, anzeigen=True,
                              reihenfolge=nr)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:batterien"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    expect(seite.locator(".batterie")).to_have_count(5)
    aufnehmen(
        seite, "gebaeude-batterien", seite.locator("section.karte"),
        Marke(seite.locator(".batterie--mittel"), nummer=1, von="rechts"),
        Marke(seite.locator(".batterie--niedrig"), nummer=2, von="unten", laenge=40),
        Marke(seite.locator(".batterie--unbekannt"), nummer=3, von="unten", laenge=40),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_anordnen(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    kopf = Abschnitt.objects.create(seite="batterien", art="ueberschrift", titel="Erdgeschoss",
                                    reihenfolge=10)  # fmt: skip
    buero = Abschnitt.objects.create(seite="batterien", titel="Büro", breite="halb", reihenfolge=20)
    lager = Abschnitt.objects.create(
        seite="batterien", titel="Lager", breite="halb", reihenfolge=30
    )
    assert kopf.pk
    for nr, (name, gruppe) in enumerate([
        ("Thermostat Büro", buero), ("Fenster Büro", buero),
        ("Thermostat Lager", lager), ("Fenster Lager", lager),
    ]):  # fmt: skip
        Geraet.objects.create(kennung=f"sensor.muster_{nr}_batterie", name=name, zustand="60",
                              art=Geraet.Art.BATTERIE, anzeigen=True, abschnitt=gruppe,
                              reihenfolge=nr)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:anordnen", args=["batterien"]))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    expect(seite.locator(".anordnen-kachel")).to_have_count(4)
    aufnehmen(
        seite, "gebaeude-anordnen", seite.locator("section.karte"),
        Marke(seite.locator(".abschnitt-ueberschrift .abschnitt-titel"), nummer=1, von="unten",
              laenge=30),
        Marke(seite.locator(".abschnitt-breite").first, nummer=2, von="unten", laenge=30),
        Marke(seite.locator(".anordnen-gruppe").first, nummer=3, von="unten", laenge=30),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_tuerfreigabe(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    e = GebaeudeEinstellungen.laden()
    e.letzter_kontakt = timezone.now()
    zustand = {"tuer_automatik": "on", "tuer_ziel": "0201 555 000", "tuer_status": "bereit"}
    for feld, bereich in e.TUER_FELDER.items():
        setattr(e, feld, Geraet.objects.create(
            kennung=f"{bereich}.muster_{feld}", name=feld, zustand=zustand.get(feld, ""),
            gemeldet_am=timezone.now(),
        ))  # fmt: skip
    e.save()
    Geraet.objects.filter(pk=e.tuer_liste_id).update(werte={"optionen": [
        "+4920155501 - Erika Muster", "020155502 - Max Beispiel", "020155503",
    ]})  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:tuerfreigabe"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    expect(seite.locator("#gebaeude-tuer-liste tbody tr")).to_have_count(3)
    seite.get_by_label("Rufnummer").fill("0201 555 04")
    seite.get_by_label("Name (freiwillig)").fill("Theo Technik")
    aufnehmen(
        seite, "gebaeude-tuerfreigabe", seite.locator("section.karte"),
        Marke(seite.locator("#gebaeude-tuer-stand"), "rahmen", nummer=1),
        Marke(seite.locator("#gebaeude-tuer-liste"), "rahmen", nummer=2),
        Marke(seite.get_by_role("button", name="Hinzufügen"), nummer=3, von="rechts"),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_batteriewarnung(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    for nr, (name, raum, zustand) in enumerate([
        ("Thermostat Lager", "Lager", "7"), ("Fenster Büro", "Büro", "unavailable"),
    ]):  # fmt: skip
        Geraet.objects.create(kennung=f"sensor.muster_{nr}_batterie", name=name, raum=raum,
                              zustand=zustand, art=Geraet.Art.BATTERIE, anzeigen=True,
                              batterie_tief_seit=timezone.now())  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("core:start"))
    eule = seite.locator("#batterie-eule summary")
    expect(eule).to_be_visible()
    eule.click()
    brief = seite.locator(".batterie-eule-brief")
    expect(brief).to_contain_text("nur noch 7 %")
    aufnehmen(
        seite, "gebaeude-batteriewarnung", [seite.locator("header.kopf"), brief],
        Marke(eule, nummer=1, von="links"),
        Marke(seite.locator(".batterie-eule-liste"), "rahmen", nummer=2),
        Marke(brief.get_by_role("button", name="✓ Gelesen"), nummer=3, von="links"),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_fenster(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    kopf = Abschnitt.objects.create(seite="fenster", art="ueberschrift", titel="Erdgeschoss",
                                    reihenfolge=10)  # fmt: skip
    buero = Abschnitt.objects.create(seite="fenster", titel="Büro", breite="halb", reihenfolge=20)
    lager = Abschnitt.objects.create(seite="fenster", titel="Lager", breite="halb", reihenfolge=30)
    assert kopf.pk
    for nr, (name, gruppe, zustand, klasse) in enumerate([
        ("Fenster links", buero, "off", "window"), ("Fenster rechts", buero, "off", "window"),
        ("Tür Flur", buero, "off", "door"), ("Fenster Lager", lager, "on", "window"),
        ("Tür Hof", lager, "on", "door"), ("Rolltor", lager, "unavailable", "garage_door"),
    ]):  # fmt: skip
        Geraet.objects.create(kennung=f"binary_sensor.muster_{nr}", name=name, zustand=zustand,
                              art=Geraet.Art.FENSTER, anzeigen=True, abschnitt=gruppe,
                              werte={"klasse": klasse}, reihenfolge=nr,
                              geaendert_am=timezone.make_aware(
                                  datetime.datetime(2026, 12, 4, 7, 5 + 9 * nr)))  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:fenster"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    expect(seite.locator(".fenster-kachel")).to_have_count(6)
    expect(seite.locator(".fenster-stand")).to_contain_text("2 offen")
    seite.emulate_media(reduced_motion="reduce")
    aufnehmen(
        seite, "gebaeude-fenster", seite.locator("section.karte"),
        Marke(seite.locator(".fenster-stand"), nummer=1, von="rechts"),
        Marke(seite.locator(".fenster-kachel--zu").first, nummer=2, von="unten", laenge=40),
        Marke(seite.locator(".fenster-kachel--offen").first, nummer=3, von="unten", laenge=40),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_heizung(angemeldet, admin, muster):
    from apps.gebaeude.models import Auftrag

    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    for nr, (name, zustand, ist, soll) in enumerate([
        ("Heizkörper Fenster", "heat", "20.5", "21.0"), ("Heizkörper Tür", "heat", "19.0", "20.0"),
        ("Heizkörper Lager", "off", "14.5", "16.0"),
    ]):  # fmt: skip
        Geraet.objects.create(kennung=f"climate.muster_{nr}", name=name, raum="Büro",
                              art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                              zustand=zustand, werte={"ist": ist, "soll": soll},
                              reihenfolge=nr)  # fmt: skip
    komfort = Geraet.objects.create(kennung="input_boolean.muster_komfort", name="Komfortschaltung",
                                    raum="Büro", art=Geraet.Art.LICHT, anzeigen=True,
                                    schaltbar=True, schalterseite="heizung", zustand="off",
                                    reihenfolge=9)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:heizung"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator(".heizkoerper")).to_have_count(3)
    # Kein Knopf „Stellen“: die getippte Temperatur gilt nach dem Verlassen des Feldes
    expect(seite.get_by_role("button", name=re.compile("stellen"))).to_have_count(0)
    feld = seite.get_by_label("Gewünschte Temperatur für Heizkörper Tür")
    feld.fill("21.5")
    with seite.expect_navigation():
        feld.blur()
    expect(seite.locator(".heizkoerper").nth(1)).to_contain_text("Heizkörper Tür auf 21,5 °C")
    expect(seite.locator(".meldungen")).to_have_count(0)  # keine Zeile oben, nichts springt
    # der neue Wert steht gleich da – rot, bis Home Assistant ihn bestätigt
    feld = seite.get_by_label("Gewünschte Temperatur für Heizkörper Tür")
    expect(feld).to_have_value("21.5")
    expect(feld).to_have_class(re.compile("heiz-grad--offen"))
    # Enter im Feld stellt ebenfalls (nicht „−“, der erste sichtbare Knopf)
    feld.fill("22")
    with seite.expect_navigation():
        feld.press("Enter")
    expect(seite.get_by_label("Gewünschte Temperatur für Heizkörper Tür")).to_have_value("22.0")
    # „Ausschalten“ steht in derselben Zeile wie die Vorgaben
    vorgaben = seite.locator(".heizkoerper").nth(1).locator(".heiz-vorgaben")
    expect(vorgaben.get_by_role("button", name="Heizkörper Tür ausschalten")).to_be_visible()
    # Komfortschaltung umlegen: Rückmeldung „wartet“
    seite.get_by_role("switch", name="Komfortschaltung").click()
    expect(seite.locator(".schalter-karte")).to_contain_text("wartet auf Home Assistant")
    assert Auftrag.objects.filter(geraet=komfort, dienst="homeassistant.turn_on").exists()
    seite.goto(reverse("gebaeude:heizung"))
    seite.evaluate("document.querySelectorAll('.meldungen').forEach(e => e.remove())")
    aufnehmen(
        seite, "gebaeude-heizung", seite.locator("section.karte"),
        Marke(seite.locator(".heiz-ist").first, nummer=1, von="links"),
        Marke(seite.locator(".heiz-stellen").first, nummer=2, von="links"),
        Marke(seite.locator(".schalter-karte .kippschalter"), nummer=3, von="rechts"),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_schalter(angemeldet, admin, muster):
    """Kundenmonitore (ADR 0230): der kleine Monitor zeigt den echten Kundenmonitor, bleibt
    beim Erneuern der Seite stehen, und der Schalter schaltet mit Rückmeldung."""
    from apps.aufruf.models import AufrufEinstellungen
    from apps.ausgabe.models import Ausgabestelle
    from apps.gebaeude.models import Auftrag

    t = TafelEinstellungen.laden()
    t.module = ["gebaeude", "aufruf"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    stelle = Ausgabestelle.objects.filter(aktiv=True).first() or Ausgabestelle.objects.create(
        name="Musterstelle")  # fmt: skip
    monitor = AufrufEinstellungen.laden(stelle)
    an = Geraet.objects.create(kennung="switch.muster_monitor_1", name="Kundenmonitor Eingang",
                               raum="Wartebereich", art=Geraet.Art.LICHT, anzeigen=True,
                               schaltbar=True, schalterseite="schalter", zustand="on",
                               bildschirm=f"aufruf:{monitor.pk}", reihenfolge=1)  # fmt: skip
    Geraet.objects.create(kennung="switch.muster_monitor_2", name="Kundenmonitor Hof",
                          raum="Wartebereich", art=Geraet.Art.LICHT, anzeigen=True,
                          schaltbar=True, schalterseite="schalter", zustand="off",
                          bildschirm=f"aufruf:{monitor.pk}", reihenfolge=2)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:schalter"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator(".kleinbild")).to_have_count(2)
    rahmen = seite.frame_locator(f"#kleinbild-{an.pk}")
    expect(rahmen.locator("body")).to_be_visible()
    expect(seite.locator(".kleinbild--aus .kleinbild-dunkel")).to_be_visible()
    # Erneuern wie alle 30 Sekunden: der kleine Monitor wird nicht neu geladen
    seite.evaluate(f"document.getElementById('kleinbild-{an.pk}').dataset.alt = '1'")
    seite.evaluate("htmx.ajax('GET', location.pathname, {target: '#gebaeude-schalter', "
                   "headers: {'HX-Request': 'true'}})")  # fmt: skip
    seite.wait_for_load_state("networkidle")
    expect(seite.locator(f"#kleinbild-{an.pk}")).to_have_attribute("data-alt", "1")
    # Schalter umlegen: Rückmeldung „wartet“
    seite.get_by_role("switch", name="Kundenmonitor Eingang").click()
    expect(seite.locator(".schalter-karte").first).to_contain_text("wartet auf Home Assistant")
    assert Auftrag.objects.filter(geraet=an, dienst="homeassistant.turn_off").exists()
    Auftrag.objects.all().delete()
    seite.goto(reverse("gebaeude:schalter"))
    seite.evaluate("document.querySelectorAll('.meldungen').forEach(e => e.remove())")
    expect(seite.frame_locator(f"#kleinbild-{an.pk}").locator("body")).to_be_visible()
    seite.wait_for_timeout(500)
    aufnehmen(
        seite, "gebaeude-schalter", seite.locator("section.karte"),
        Marke(seite.locator(".kippschalter").first, nummer=1, von="links"),
        Marke(seite.locator(".kleinbild-gehaeuse").first, nummer=2, von="oben"),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_heizung_verlauf(angemeldet, admin, muster):
    """Klick auf den Namen einer Heizung öffnet ihren Temperaturverlauf (erfundene Werte)."""
    import datetime as dt
    import math

    from apps.gebaeude.models import Temperaturwert

    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    g = Geraet.objects.create(kennung="climate.muster_verlauf", name="Heizkörper Büro", raum="Büro",
                              art=Geraet.Art.HEIZUNG, anzeigen=True, zustand="heat",
                              werte={"ist": "19.5", "soll": "20.0"})  # fmt: skip
    gestern = timezone.localdate() - dt.timedelta(days=1)
    anfang = timezone.make_aware(dt.datetime.combine(gestern, dt.time.min))
    werte = []
    for i in range(0, 24 * 60, 15):  # nachts 16 °C gewünscht, tagsüber 20 °C
        soll = 20.0 if 7 * 60 <= i < 18 * 60 else 16.0
        ist = soll - 1.5 + math.sin(i / 90) * 0.4
        werte.append(Temperaturwert(geraet=g, zeit=anfang + dt.timedelta(minutes=i), ist=ist,
                                    soll=soll))  # fmt: skip
    Temperaturwert.objects.bulk_create(werte)
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:heizung"))
    seite.get_by_role("button", name="Menü einfahren").click()
    seite.get_by_role("link", name="Heizkörper Büro").click()
    expect(seite.locator("h1")).to_have_text("Heizkörper Büro")
    seite.get_by_role("link", name="Gestern").click()
    expect(seite.locator("svg.diagramm")).to_be_visible()
    aufnehmen(
        seite, "gebaeude-heizung-verlauf", seite.locator("section.karte"),
        Marke(seite.locator(".energie-tag").last, nummer=1, von="rechts", laenge=60),
        Marke(seite.locator("svg.diagramm"), nummer=2, von="rechts", laenge=60),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_schranke(angemeldet, admin, muster):
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    Geraet.objects.create(kennung="button.muster_schranke", name="Schranke Hof",
                          zustand="unknown", art=Geraet.Art.TASTE, anzeigen=True,
                          schaltbar=True, schalterseite=Geraet.Schalterseite.SCHRANKE)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:schranke"))
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("nav.seitenmenue")).to_be_hidden()
    seite.get_by_role("button", name="Schranke öffnen").click()
    expect(seite.locator(".schranke--oeffnet")).to_be_visible()
    seite.wait_for_timeout(3200)  # der Baum hebt sich
    aufnehmen(
        seite, "gebaeude-schranke", seite.locator("section.karte"),
        Marke(seite.locator(".schranke-bild"), nummer=1, von="rechts"),
        Marke(seite.locator(".schranke-stand"), nummer=2, von="rechts"),
        Marke(seite.get_by_role("button", name="Schranke öffnen"), nummer=3, von="rechts"),
        Marke(seite.locator(".schranke-protokoll h2"), nummer=4, von="rechts"),
    )  # fmt: skip


def test_hilfe_bild_gebaeude_vorheizen(angemeldet, admin, muster):
    from decimal import Decimal

    from apps.gebaeude.models import Vorheizen

    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    aussen = Geraet.objects.create(kennung="sensor.muster_aussen", name="Außentemperatur",
                                   zustand="3.5", werte={"einheit": "°C"},
                                   gemeldet_am=timezone.now())  # fmt: skip
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID,
        defaults={"letzter_kontakt": timezone.now(), "aussen_fuehler": aussen},
    )
    heiz = []
    for nr, (raum, name) in enumerate([("Büro", "Heizkörper Fenster"),
                                       ("Büro", "Heizkörper Tür"),
                                       ("Aufenthaltsraum", "Heizkörper")]):  # fmt: skip
        heiz.append(
            Geraet.objects.create(
                kennung=f"climate.muster_v{nr}",
                name=name,
                raum=raum,
                art=Geraet.Art.HEIZUNG,
                anzeigen=True,
                schaltbar=True,
                zustand="heat",
                werte={"ist": "16", "soll": "16"},
            )
        )
    komfort = Geraet.objects.create(kennung="input_boolean.muster_komfort_v",
                                    name="Komfortschaltung Büro", art=Geraet.Art.LICHT,
                                    anzeigen=True, schaltbar=True,
                                    schalterseite="heizung")  # fmt: skip
    morgen = timezone.localdate() + datetime.timedelta(days=1)
    p = Vorheizen.objects.create(titel="Dienstbesprechung", ankunft=datetime.time(9, 0),
                                 datum=morgen, grad=Decimal("21"), angelegt_von=admin)  # fmt: skip
    p.heizkoerper.add(heiz[0], heiz[1])
    p.schalter.add(komfort)
    w = Vorheizen.objects.create(titel="Ausgabe", ankunft=datetime.time(13, 30), wochentage="1,3",
                                 angelegt_von=admin)  # fmt: skip
    w.schalter.add(komfort)
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:vorheizen"), hoehe=1400)
    seite.get_by_role("button", name="Menü einfahren").click()
    expect(seite.locator("table.tabelle tbody tr")).to_have_count(2)
    expect(seite.locator(".vorheizen-aussen")).to_contain_text("60 Minuten")
    # „Jede Woche“ blendet das Datum aus und die Wochentage ein
    datum = seite.get_by_label("Am", exact=True)
    expect(datum).to_be_visible()
    seite.get_by_label("Jede Woche", exact=True).check()
    expect(datum).to_be_hidden()
    seite.get_by_label("Di", exact=True).check()
    seite.get_by_label("Warm um").fill("10:00")
    seite.get_by_label("Aufenthaltsraum – Heizkörper").check()
    seite.get_by_label("Heizkörper stellen auf").select_option("20.0")
    seite.evaluate("document.querySelectorAll('.meldungen').forEach(e => e.remove())")
    aufnehmen(
        seite, "gebaeude-vorheizen", seite.locator("section.karte"),
        Marke(seite.locator(".vorheizen-aussen"), nummer=1, von="rechts"),
        Marke(seite.locator("table.tabelle tbody tr").first, nummer=2, von="rechts", laenge=40),
        Marke(seite.locator("#neu"), nummer=3, von="rechts"),
    )  # fmt: skip
    with seite.expect_navigation():
        seite.get_by_role("button", name="Anlegen").click()
    expect(seite.locator("table.tabelle tbody tr")).to_have_count(3)
    assert Vorheizen.objects.filter(ankunft=datetime.time(10, 0), wochentage="1").exists()


def test_hilfe_bild_gebaeude_vorheizen_jetzt(angemeldet, admin, muster):
    """Die einfache Seite: je Raum ein Knopf; ein Tipp heizt den Raum sofort."""
    from apps.gebaeude.models import Auftrag

    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()
    GebaeudeEinstellungen.objects.update_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID, defaults={"letzter_kontakt": timezone.now()}
    )
    for nr, (raum, ist, soll) in enumerate([("Büro", "16.5", "16"), ("Küche", "17", "21"),
                                            ("Besprechungsraum", "15.5", "16"),
                                            ("Lager vorn", "14", "16")]):  # fmt: skip
        Geraet.objects.create(kennung=f"climate.muster_j{nr}", name="Heizkörper", raum=raum,
                              art=Geraet.Art.HEIZUNG, anzeigen=True, schaltbar=True,
                              zustand="heat", werte={"ist": ist, "soll": soll})  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("gebaeude:vorheizen_jetzt"), hoehe=900)
    seite.get_by_role("button", name="Menü einfahren").click()
    kacheln = seite.locator(".vorheizen-kachel")
    expect(kacheln).to_have_count(4)
    expect(seite.locator(".vorheizen-kachel--heizt")).to_contain_text("Küche")
    aufnehmen(
        seite, "gebaeude-vorheizen-jetzt", seite.locator("section.karte"),
        Marke(kacheln.first, nummer=1, von="oben", laenge=30),
        Marke(seite.locator(".vorheizen-kachel--heizt"), nummer=2, von="oben", laenge=30),
        Marke(seite.get_by_role("link", name="Für einen bestimmten Tag"), nummer=3, von="rechts"),
    )  # fmt: skip
    # ein Tipp genügt: Auftrag an Home Assistant, der Knopf zeigt „wird eingeschaltet“
    with seite.expect_navigation():
        kacheln.filter(has_text="Büro").get_by_role("button").click()
    assert Auftrag.objects.get().daten == {"temperature": 21.0}
    expect(seite.locator(".vorheizen-kachel--offen")).to_contain_text("wird eingeschaltet")
