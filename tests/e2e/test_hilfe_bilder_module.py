"""Bilder für das Handbuch der zuschaltbaren Module: Dienstplan, Fahrdienst, Aufruf, Aushang,
Warteliste, Wochenübersicht, Links, Abrechnung, Listen (Werkzeug und Anleitung in
``hilfe_bilder.py``)."""

import datetime as dt
import re

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def _module(*namen):
    t = TafelEinstellungen.laden()
    t.module = list(namen)
    t.bundesland = "NW"
    t.save()


NACHNAMEN = [
    "Beispiel",
    "Probe",
    "Sommer",
    "Winter",
    "Feld",
    "Berg",
    "Ufer",
    "Stein",
    "Linde",
    "Wald",
    "Brook",
    "Kurz",
    "Lang",
    "Nord",
    "Busch",
    "Heide",
]
VORNAMEN = ["Kim", "Alex", "Sam", "Robin", "Jule", "Toni", "Mika", "Luca"]


def _haushalte(gruppe, anzahl, start=101):
    """Erfundene Haushalte mit Hauptperson, jeder zweite mit einem Kind."""
    from apps.kunden.models import Haushalt, Person

    heute = timezone.localdate()
    for n in range(anzahl):
        h = Haushalt.objects.create(
            kundennummer=f"{start + n:05d}",
            kundengruppe=gruppe,
            ausweis_gueltig_bis=heute + dt.timedelta(days=40 + 9 * n),
        )
        nachname = NACHNAMEN[n % len(NACHNAMEN)]
        Person.objects.create(
            haushalt=h,
            ist_hauptperson=True,
            vorname=VORNAMEN[n % 8],
            nachname=nachname,
            geburtsdatum=dt.date(1950 + 3 * n, 1 + n % 12, 5),
        )
        if n % 2:
            Person.objects.create(
                haushalt=h,
                vorname="Ben",
                nachname=nachname,
                geburtsdatum=dt.date(2012 + n % 12, 3, 9),
            )


def _dienstplan():
    """Beispiel-Dienstplan an der Ausgabestelle Mitte; am nächsten Freitag fällt eine Helferin
    beim Obst aus (noch offen), beim Gemüse springt jemand ein."""
    from apps.dienstplan import beispiel, plan
    from apps.dienstplan.models import Ausfall, DienstStelle, Ersatz

    beispiel.anlegen(seed=3)
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    DienstStelle.objects.filter(ausgabestelle__name=beispiel.STELLE).update(ausgabestelle=mitte)
    Ausgabestelle.objects.filter(name=beispiel.STELLE).delete()
    stelle = DienstStelle.objects.get(ausgabestelle=mitte)
    heute = timezone.localdate()
    # Fünf Wochen voraus: Um den Jahreswechsel fallen zwei Freitage nacheinander auf Feiertage
    freitag = plan.ausgabetage(stelle, heute, heute + dt.timedelta(days=35), "Fr")[0]
    aufgaben = stelle.aufgaben.filter(wochentag="Fr")
    obst = aufgaben.filter(name="Obst").first()
    gemuese = aufgaben.filter(name="Gemüse").first()
    for a in (obst, gemuese):
        Ausfall.objects.create(
            helfer=a.besetzung.helfer,
            von=freitag,
            bis=freitag,
            grund="krank",
            eingetragen_von="Clara Beispiel",
        )
    ersatz = plan.verfuegbar(freitag)[0]
    Ersatz.objects.create(
        datum=freitag, aufgabe=gemuese, helfer=ersatz, eingetragen_von="Clara Beispiel"
    )
    return stelle, freitag, obst


def test_hilfe_bild_dienstplan(angemeldet, admin, muster, benutzer_mit_rolle, recht_geben):
    from apps.adressen.models import Adresse
    from apps.dienstplan.models import Besetzung

    _module("dienstplan")
    stelle, freitag, obst = _dienstplan()
    # Gezielt den Freitag mit dem Ausfall öffnen – sonst hängt die Standardansicht am heutigen
    # Wochentag und der offene Platz (.fd-offen) wäre je nach Testtag nicht zu sehen.
    plan_url = (
        f"{reverse('dienstplan:plan')}?stelle={stelle.ausgabestelle_id}"
        f"&tag=Fr&monat={freitag:%Y-%m}"
    )
    seite = oeffnen(angemeldet, admin, plan_url, breite=1400)
    karte = seite.locator("section.karte")
    tabelle = seite.locator("table.dp-plan")
    zeilen = tabelle.locator("tbody tr")
    offen = tabelle.locator(".fd-offen").first
    ersetzt = tabelle.locator(".fd-ersetzt").first
    aufnehmen(
        seite,
        "dienstplan-plan",
        [karte.locator("h1"), zeilen.nth(13)],
        Marke(seite.locator("form.fd-monat"), "rahmen", 1),
        Marke(offen, "rahmen", 2),
        Marke(ersetzt, "rahmen", 3),
        Marke(seite.get_by_role("link", name="Ich kann nicht – Ausfall melden"), "rahmen", 4),
    )

    # Als Planerin auf einen Namen tippen: Ausfall ohne Ersatz oder gleich den Ersatz eintragen
    kasse = stelle.aufgaben.get(wochentag="Fr", name="Kasse")
    seite.goto(reverse("dienstplan:platz", args=[f"{freitag:%Y-%m-%d}", kasse.pk]))
    seite.select_option("#dp-grund", "krank")
    aufnehmen(
        seite,
        "dienstplan-platz",
        seite.locator("section.karte"),
        Marke(seite.locator("#dp-dauer"), nummer=1, von="rechts"),
        Marke(
            seite.get_by_role("button", name="Ausfall melden (ohne Ersatz)"), nummer=2, von="rechts"
        ),
        Marke(seite.locator("#helfer"), nummer=3, von="rechts"),
        Marke(seite.get_by_role("button", name="Ersatz eintragen"), nummer=4, von="rechts"),
    )

    # Helferin mit Konto: Meine Dienste mit dem Knopf „Ich kann nicht – Ausfall melden“
    recht_geben(rollen.VERTEILUNG, "dienstplan.sehen")
    ines = benutzer_mit_rolle("ines", rollen.VERTEILUNG)
    ines.first_name, ines.last_name = "Ines", "Probe"
    ines.save()
    helferin = Adresse.objects.create(
        art=Adresse.Art.PERSON, vorname="Ines", nachname="Probe", konto=ines
    )
    b = Besetzung.objects.filter(aufgabe__stelle=stelle, aufgabe__name="Brot")
    b.update(helfer=helferin)
    seite.context.clear_cookies()
    seite = oeffnen(angemeldet, ines, reverse("core:meine_einsaetze"))
    karte = seite.locator("#einsaetze-ausgabe")
    aufnehmen(
        seite,
        "dienstplan-meine",
        karte,
        Marke(karte.locator(".fd-einsaetze li").first, nummer=1, von="rechts"),
        Marke(karte.get_by_role("link", name="Ich kann nicht – Ausfall melden"), "rahmen", 2),
    )
    expect(karte).to_contain_text("Brot")


def _fahrdienst():
    """Beispiel-Fahrerplan; am dritten Fahrtag des Monats fällt ein Fahrer aus (offen), am
    vierten springt ein Springer ein."""
    from apps.fahrdienst import beispiel, plan
    from apps.fahrdienst.models import Ausfall, Ersatz

    beispiel.anlegen(seed=3)
    erster = timezone.localdate().replace(day=1)
    tage = plan.fahrtage(erster, erster + dt.timedelta(days=27))
    eintraege = []
    for datum in tage[2:4]:
        p = next(p for _, plaetze in plan.tage([datum])[0][1] for p in plaetze if p.wer)
        Ausfall.objects.create(
            person=p.wer, von=datum, bis=datum, grund="krank", eingetragen_von="Clara Beispiel"
        )
        eintraege.append((datum, p))
    datum, p = eintraege[1]
    springer = plan.verfuegbar(datum)[0][0]
    Ersatz.objects.create(
        datum=datum, tour=p.tour, platz=p.platz, person=springer, eingetragen_von="Clara Beispiel"
    )


def test_hilfe_bild_fahrdienst(angemeldet, admin, muster):
    from django.contrib.auth import get_user_model

    from apps.fahrdienst import plan
    from apps.fahrdienst.models import Ausfall, Tour

    _module("fahrdienst")
    _fahrdienst()
    seite = oeffnen(angemeldet, admin, reverse("fahrdienst:plan"), breite=1400)
    karte = seite.locator("section.karte")
    tabelle = seite.locator("table.fd-plan")
    aufnehmen(
        seite,
        "fahrdienst-plan",
        [karte.locator("h1"), tabelle.locator("tbody tr").nth(4)],
        Marke(seite.locator("form.fd-monat"), "rahmen", 1),
        Marke(tabelle.locator(".fd-offen").first, "rahmen", 2),
        Marke(tabelle.locator(".fd-ersetzt").first, "rahmen", 3),
        Marke(tabelle.locator("thead a").first, "rahmen", 4),
        Marke(seite.get_by_role("link", name="Ich kann nicht – Ausfall melden"), "rahmen", 5),
    )

    # Als Fahrdienstleitung auf einen Namen tippen. Der nächste Fahrtag ohne eingetragenen
    # Ausfall, damit die Seite das Melde-Formular zeigt und nicht „wieder gesund“ – sonst
    # schlägt der Test je nach heutigem Datum fehl, wenn der nächste Fahrtag auf einen der
    # in `_fahrdienst()` angelegten Krank-Tage fällt.
    heute = timezone.localdate()
    ausfall_tage = set(Ausfall.objects.values_list("von", flat=True))
    datum = next(
        d for d in plan.fahrtage(heute, heute + dt.timedelta(days=28)) if d not in ausfall_tage
    )
    tour = Tour.objects.order_by("reihenfolge").first()
    seite.goto(reverse("fahrdienst:platz", args=[f"{datum:%Y-%m-%d}", tour.pk, 1]))
    aufnehmen(
        seite,
        "fahrdienst-platz",
        seite.locator("section.karte"),
        Marke(seite.locator("#ausfall-grund"), nummer=1, von="rechts"),
        Marke(seite.locator("#ersatz-dauer"), nummer=2, von="rechts"),
        Marke(seite.locator("#benutzer"), nummer=3, von="rechts"),
        Marke(seite.locator("#fd-melden"), nummer=4, von="rechts"),
    )
    # Ein Knopf für beides: Mit gewähltem Ersatz heißt er anders
    expect(seite.locator("#fd-melden")).to_have_text("Ausfall melden (ohne Ersatz)")
    seite.locator("#benutzer").select_option(index=1)
    expect(seite.locator("#fd-melden")).to_have_text("Ausfall melden und Ersatz eintragen")
    seite.locator("#benutzer").select_option("")
    expect(seite.locator("#fd-melden")).to_have_text("Ausfall melden (ohne Ersatz)")

    # Ein Fahrer trägt sich selbst aus: „Meine Einsätze“ → „Ich kann nicht – Ausfall melden“
    # (bei den einzelnen Einsätzen steht kein Link mehr – zu leicht versehentlich getippt).
    # Die Beispiel-Person Kai Nordmann bekommt dafür ein Konto mit der Rolle Fahrer (ADR 0097).
    from django.contrib.auth.models import Group

    from apps.adressen.models import Adresse

    kai_person = Adresse.objects.get(nachname="Nordmann")
    kai = get_user_model().objects.create_user("kai-fahrer", first_name="Kai", last_name="Nordmann")
    kai.groups.add(Group.objects.get(name=rollen.FAHRER))
    kai_person.konto = kai
    kai_person.save(update_fields=["konto"])
    assert plan.einsaetze(kai_person, heute, heute + dt.timedelta(days=27))
    seite.context.clear_cookies()
    seite = oeffnen(angemeldet, kai, reverse("core:meine_einsaetze"))
    einsaetze = seite.locator("#einsaetze-fahrdienst")
    expect(einsaetze.get_by_role("link", name="kann nicht", exact=True)).to_have_count(0)
    einsaetze.get_by_role("link", name="Ich kann nicht – Ausfall melden").click()
    karte = seite.locator("section.karte")
    seite.select_option("#id_dauer", "14")
    seite.select_option("#id_grund", "urlaub")
    aufnehmen(
        seite,
        "fahrdienst-ausfall",
        karte,
        Marke(seite.locator("#id_von"), nummer=1, laenge=50),
        Marke(seite.locator("#id_dauer"), nummer=2, von="rechts"),
        Marke(seite.locator("#id_grund"), nummer=3, von="rechts"),
        Marke(
            karte.get_by_role("button", name="Ausfall melden"), nummer=4, von="rechts", laenge=50
        ),
    )


def _aufruf(muster):
    """Zwölf weitere erfundene Haushalte in der Gruppe A; der Aufruf läuft seit gut einer halben
    Stunde, einige haben sich am Kiosk gemeldet."""
    from apps.aufruf import ablauf
    from apps.aufruf.models import AufrufEinstellungen

    heute = timezone.localdate()
    _haushalte(muster.kundengruppe, 12)
    stelle = muster.kundengruppe.ausgabestelle
    e = AufrufEinstellungen.laden(stelle)
    e.anzahl = 3
    e.spaetzuender_versatz = 15
    e.save()
    ablauf.starten(stelle, heute)
    ablauf.weiter(stelle, heute)
    tag = ablauf.weiter(stelle, heute)
    jetzt = timezone.now()
    for schritt, minuten in zip(tag.stand["rueckgaengig"], (35, 8), strict=True):
        schritt["zeitpunkt"] = (jetzt - dt.timedelta(minutes=minuten)).isoformat()
        schritt["zeit"] = timezone.localtime(jetzt - dt.timedelta(minutes=minuten)).strftime(
            "%H:%M"
        )
    tag.save()
    d = ablauf.stand_fuer_anzeige(tag, e, heute)
    ablauf.kiosk_melden(stelle, heute, d["current_numbers"][0])
    ablauf.kiosk_melden(stelle, heute, d["current_numbers"][2])
    return stelle, tag.stand["rueckgaengig"][0]["nummern"][0]


def test_hilfe_bild_aufruf(angemeldet, admin, muster):
    _module("aufruf")
    stelle, zu_spaet = _aufruf(muster)
    seite = oeffnen(angemeldet, admin, reverse("ausgabe:empfang"))
    leiste = seite.locator(".aufruf-leiste")
    expect(leiste).to_contain_text("Bitte eintreten")
    aufnehmen(
        seite,
        "aufruf-leiste",
        leiste,
        Marke(leiste.locator("h2 a"), nummer=1, von="rechts"),
        Marke(leiste.locator(".aufruf-leiste-nummern span").last, nummer=2, von="rechts"),
        Marke(leiste.get_by_role("button", name="Nächste 3 hereinrufen"), nummer=3, von="rechts"),
        Marke(leiste.locator(".aufruf-leiste-danach"), nummer=4, von="rechts", laenge=50),
    )

    # Am Einlass: Der Kunde war vor 35 Minuten dran
    seite.get_by_label("Kundennummer scannen oder eingeben").fill(zu_spaet)
    seite.get_by_role("button", name="Prüfen").click()
    hinweis = seite.locator(".modul-hinweis").first
    expect(hinweis).to_contain_text("Zu spät")
    knopf = seite.get_by_role("button", name="15 Nummern verschieben")
    ampel = seite.locator("aside.ampel-grafik")
    aufnehmen(
        seite,
        "aufruf-einlass",
        [seite.locator(".einlass-leiste"), ampel, knopf],
        Marke(ampel, "rahmen", 1),
        Marke(hinweis.locator(".."), "rahmen", 2),
        Marke(knopf, nummer=3, von="rechts"),
    )

    # Handy-Steuerung
    seite.set_viewport_size({"width": 400, "height": 860})
    from apps.aufruf.models import AufrufEinstellungen as _E

    seite.goto(reverse("aufruf:mobil", args=[_E.laden(stelle).steuer_schluessel]))
    knopf = seite.locator("#nextBtn")
    expect(knopf.locator(".nr-da").first).to_be_visible()
    titel = seite.locator(".card-title")
    aufnehmen(
        seite,
        "aufruf-handy",
        [seite.locator("#undoBtn"), seite.locator(".abfrage-row")],
        Marke(knopf, "rahmen", 1),
        Marke(titel.filter(has_text="Nächste Kunden"), nummer=2, von="rechts", laenge=50),
        Marke(titel.filter(has_text="Kundennummer-Abfrage"), nummer=3, von="rechts", laenge=40),
    )

    # Aufgerufene Nummern für die Homepage der Tafel (ADR 0181)
    from django.core.cache import cache

    e = _E.laden(stelle)
    e.homepage = True
    e.save()
    cache.clear()
    seite.set_viewport_size({"width": 520, "height": 300})
    seite.goto(reverse("aufruf:homepage", args=[e.homepage_schluessel]))
    kasten = seite.locator("#stand")
    aufnehmen(
        seite,
        "aufruf-homepage",
        kasten,
        Marke(kasten.locator(".nummern"), "rahmen", 1),
    )


def test_hilfe_bild_aushang(angemeldet, admin, muster, benutzer_mit_rolle, recht_geben):
    from apps.adressen.models import Adresse
    from apps.aushang import pin
    from apps.aushang.models import Aushang, AushangSeite
    from apps.dienstplan.models import Besetzung

    _module("aushang", "dienstplan")
    stelle, freitag, _ = _dienstplan()
    recht_geben(rollen.VERTEILUNG, "dienstplan.sehen")
    ines = benutzer_mit_rolle("ines", rollen.VERTEILUNG)
    ines.first_name, ines.last_name = "Ines", "Probe"
    ines.save()
    helferin = Adresse.objects.create(
        art=Adresse.Art.PERSON, vorname="Ines", nachname="Probe", konto=ines
    )
    brot = stelle.aufgaben.get(wochentag="Fr", name="Brot")
    Besetzung.objects.filter(aufgabe=brot).update(helfer=helferin)
    pin.setzen(ines, "482915")
    aushang = Aushang.objects.create(name="Monitor Ausgaberaum", sekunden=20)
    AushangSeite.objects.create(
        aushang=aushang, art="dienstplan", wert=str(stelle.ausgabestelle_id), wochen=5
    )

    # Einrichten: Seiten und Link
    seite = oeffnen(angemeldet, admin, reverse("aushang:bearbeiten", args=[aushang.pk]))
    seiten = seite.locator("section.karte", has=seite.get_by_role("heading", name="Seiten"))
    link = seite.locator(
        "section.karte", has=seite.get_by_role("heading", name="Link für den Monitor")
    )
    # Im Bild eine neutrale Adresse statt des Testservers
    seite.evaluate("""() => { const f = document.getElementById('aushang-link');
        f.value = f.value.replace(/^https?:\\/\\/[^/]+/, 'https://tafel.example'); }""")
    aufnehmen(
        seite,
        "aushang-einrichten",
        [seiten, link],
        Marke(seiten.locator("ol.aushang-seiten"), "rahmen", 1),
        Marke(seiten.get_by_role("button", name="Seite hinzufügen"), nummer=2, von="rechts"),
        Marke(seite.locator("#aushang-link"), "rahmen", 3),
    )

    # Am Monitor: Freitag groß, dann auf den eigenen Namen tippen
    seite.context.clear_cookies()
    seite.set_viewport_size({"width": 1280, "height": 760})
    seite.goto(reverse("aushang:anzeige", args=[aushang.schluessel]))
    folie = seite.locator(".aushang-folie", has_text="Freitag").first
    nr = folie.get_attribute("data-nr")
    seite.evaluate(f"() => document.querySelector('.aushang-folie[data-nr=\"{nr}\"]').click()")
    expect(seite.locator("body.aushang-gross")).to_have_count(1)
    platz = seite.locator(
        f'.aushang-folie.sichtbar [data-platz="dienstplan|{freitag:%Y-%m-%d}|{brot.pk}"]'
    )
    # Platz über dem Monitor für die Nummern der Marken (der Monitor füllt sonst den Bildschirm)
    seite.evaluate("""() => { document.body.style.boxSizing = 'border-box';
        document.body.style.padding = '40px 0 0 16px'; }""")
    aufnehmen(
        seite,
        "aushang-monitor",
        seite.locator("body"),
        Marke(seite.locator("#aushang-reiter"), "rahmen", 1),
        Marke(platz, nummer=2, von="rechts", laenge=60),
        Marke(seite.locator(".aushang-folie.sichtbar .aushang-qr"), "rahmen", 3),
        Marke(seite.get_by_role("button", name="Übersicht"), "rahmen", 4),
        rand=0,
    )
    platz.click()
    dialog = seite.locator("#aushang-dialog")
    expect(dialog).to_contain_text("Ich bin Ines Probe und kann nicht")
    aktion = dialog.locator("form.aushang-aktion").first
    aktion.locator("select[name=dauer]").select_option(index=1)
    aktion.get_by_label("Meine PIN").fill("482915")
    # Pfeile und Rahmen liegen nicht über einem modalen Dialog; fürs Bild ohne Abdunklung zeigen
    seite.evaluate(
        "() => { const d = document.getElementById('aushang-dialog'); d.close(); d.show(); }"
    )
    aufnehmen(
        seite,
        "aushang-dialog",
        dialog,
        Marke(aktion.locator("select[name=grund]"), nummer=1),
        Marke(aktion.locator("select[name=dauer]"), nummer=2, von="rechts"),
        Marke(aktion.get_by_label("Meine PIN"), nummer=3),
        Marke(aktion.get_by_role("button", name="Austragen"), nummer=4, von="rechts"),
    )


def test_hilfe_bild_aushang_fortschritt(seite, admin, muster):
    """Monitor „Fortschritt der Ausgabe“ (ADR 0135): erfundene Ausgabestelle mit 225 Haushalten,
    davon 200 heute da gewesen."""
    from apps.ausgabe.ampel import WOCHENTAGE
    from apps.aushang.models import Aushang, AushangSeite
    from apps.kunden.models import Abholung, Haushalt, Kundengruppe

    _module("aushang")
    heute = timezone.localdate()
    stelle = Ausgabestelle.objects.create(name="Ausgabestelle Süd")
    g = Kundengruppe.objects.create(name="Süd heute", ausgabestelle=stelle,
                                    wochentage=WOCHENTAGE[heute.weekday()])  # fmt: skip
    haushalte = Haushalt.objects.bulk_create(
        [Haushalt(kundennummer=f"9{n:04d}", kundengruppe=g) for n in range(225)]
    )
    Abholung.objects.bulk_create(
        [Abholung(haushalt=h, datum=heute, ausgabestelle=stelle) for h in haushalte[:200]]
    )
    aushang = Aushang.objects.create(name="Monitor Verteilung")
    AushangSeite.objects.create(aushang=aushang, art="fortschritt", wert=str(stelle.pk))
    seite.set_viewport_size({"width": 1280, "height": 720})
    seite.goto(reverse("aushang:anzeige", args=[aushang.schluessel]))
    zahl = seite.locator(".monitor-zahl")
    expect(zahl).to_contain_text("200")
    expect(zahl).to_contain_text("225")
    seite.evaluate("""() => { document.body.style.boxSizing = 'border-box';
        document.body.style.padding = '40px 0 0 16px'; }""")
    aufnehmen(seite, "aushang-fortschritt", seite.locator("body"),
              Marke(zahl, "rahmen", 1),
              Marke(seite.locator(".monitor-balken"), "rahmen", 2), rand=0)  # fmt: skip


def test_hilfe_bild_wetter(angemeldet, admin, muster, monkeypatch):
    from apps.wetter import wetter

    def holen(adresse, werte):  # statt Open-Meteo: erfundener Ort, bedeckt, 12 °C
        if adresse == wetter.SUCHE:
            return {
                "results": [
                    {
                        "name": "Musterstadt",
                        "latitude": 51.5,
                        "longitude": 7.1,
                        "postcodes": ["12345"],
                    }
                ]
            }
        return {"current": {"temperature_2m": 12.4, "weather_code": 3, "is_day": 1}}

    monkeypatch.setattr(wetter, "_json", holen)
    _module("wetter")
    Ausgabestelle.objects.filter(name="Ausgabestelle Mitte").update(
        strasse="Hauptstr. 1", plz="12345", ort="Musterstadt"
    )
    seite = oeffnen(angemeldet, admin, "/")
    platz = seite.locator(".kopf-wetter")
    expect(platz).to_contain_text("12 °C")
    aufnehmen(seite, "wetter-kopf", seite.locator(".kopf"), Marke(platz, "rahmen", 1))


def test_hilfe_bild_links(angemeldet, admin, muster):
    from django.contrib.auth.models import Group

    from apps.konten import rollen
    from apps.links.models import Link, LinkGruppe

    _module("links")
    anzeigen = LinkGruppe.objects.create(titel="Anzeigen im Wartebereich", reihenfolge=1)
    werkzeuge = LinkGruppe.objects.create(titel="Werkzeuge", reihenfolge=2)
    Link.objects.create(
        titel="Monitor",
        untertitel="Wartebereich",
        adresse="/aufruf/einstellungen/",
        symbol="📺",
        gruppe=anzeigen,
        neuer_tab=False,
        beschreibung="Links für Monitor und Kiosk",
    )
    Link.objects.create(
        titel="Webseite der Tafel", adresse="https://tafel.example", symbol="🌐", gruppe=anzeigen
    )
    server = Link.objects.create(
        titel="Serververwaltung",
        adresse="https://server.tafel.example",
        symbol="🖥️",
        gruppe=werkzeuge,
        warnung="Nur für die Technik",
    )
    server.rollen.add(Group.objects.get_or_create(name=rollen.ADMIN)[0])
    seite = oeffnen(angemeldet, admin, "/")
    bereich = seite.locator("section.link-bereich")
    aufnehmen(
        seite,
        "links-start",
        bereich,
        Marke(bereich.locator("a.link-kachel").first, "rahmen", 1),
        Marke(bereich.locator("a.link-warnung"), "rahmen", 2),
    )


def test_hilfe_bild_listen(angemeldet, admin, muster):
    _module("listen")
    _haushalte(muster.kundengruppe, 6)
    seite = oeffnen(angemeldet, admin, reverse("listen:liste", args=["kunden_stelle"]))
    seite.select_option("#f-stelle", label="Ausgabestelle Mitte")
    tabelle = seite.locator("table.tabelle")
    expect(tabelle).to_contain_text("Beispiel")
    filter_ = seite.locator("form.listen-filter")
    aufnehmen(
        seite,
        "listen-filter",
        [seite.locator("h1"), filter_],
        Marke(filter_.locator(".feld", has=seite.locator("#f-stelle")), "rahmen", 1),
        Marke(filter_.locator(".feld", has=seite.locator("#f-gliedern")), "rahmen", 2),
        Marke(filter_.locator("details.spalten-wahl summary"), nummer=3, von="unten", laenge=40),
    )
    tabelle.locator("tbody input[type=checkbox]").nth(1).check()
    tabelle.locator("tbody input[type=checkbox]").nth(3).check()
    aktionen = seite.locator(".liste-aktionen")
    aufnehmen(
        seite,
        "listen-tabelle",
        [aktionen, tabelle.locator("tbody tr").nth(4)],
        Marke(tabelle.locator("thead input[type=checkbox]"), nummer=1, laenge=50),
        Marke(tabelle.locator("thead a.sortieren").nth(2), "rahmen", 2),
        Marke(
            aktionen.get_by_role("button", name="⬇ CSV (Excel)"), nummer=3, von="oben", laenge=40
        ),
        Marke(
            aktionen.get_by_role("button", name="🖨 PDF drucken"), nummer=4, von="oben", laenge=40
        ),
    )


def test_hilfe_bild_wochenuebersicht(angemeldet, admin, muster):
    from apps.kunden.models import Kundengruppe
    from apps.wochenuebersicht.models import Selbstabholer

    _module("wochenuebersicht")
    Kundengruppe.objects.filter(pk=muster.kundengruppe.pk).update(wochentage="Di, Fr", maximum=40)
    nord = Ausgabestelle.objects.get(name="Ausgabestelle Nord")
    b = Kundengruppe.objects.create(
        kuerzel="B", name="Gruppe B", ausgabestelle=nord, wochentage="Di", maximum=25
    )
    _haushalte(muster.kundengruppe, 9)
    _haushalte(b, 6, start=201)
    Selbstabholer.objects.create(name="Kinderhaus Sonnenschein", tage="Di", personen=18)
    seite = oeffnen(angemeldet, admin, reverse("wochenuebersicht:uebersicht"))
    karte = seite.locator("section.karte")
    erste = karte.locator(".tabelle-rahmen", has=seite.locator("tr.wochen-selbst"))
    aufnehmen(
        seite,
        "wochenuebersicht-tag",
        [karte.locator("h1"), erste],
        Marke(karte.locator("label", has_text="mit Abholungen der Woche"), "rahmen", 1),
        Marke(karte.get_by_role("link", name="Querformat"), nummer=2, von="rechts", laenge=50),
        Marke(erste.locator("thead th").nth(1), "rahmen", 3),
        Marke(erste.locator("tr.wochen-selbst"), "rahmen", 4),
    )
    # Handy: je Ausgabestelle Name, darunter die Zahlen mit Beschriftung, nichts abgeschnitten
    seite.set_viewport_size({"width": 390, "height": 844})
    zeile = erste.locator("tbody tr").first
    breite = seite.evaluate("document.documentElement.scrollWidth")
    assert breite <= 390, breite
    vorher = zeile.locator("td").nth(1).evaluate("e => getComputedStyle(e, '::before').content")
    assert vorher == '"Soll"'


def test_hilfe_bild_wochenuebersicht_pause(angemeldet, admin, muster):
    """Ein Selbstabholer holt eine Zeit lang nicht ab: eintragen, dann steht es in der Übersicht."""
    from apps.wochenuebersicht.models import Selbstabholer, SelbstabholerPause

    _module("wochenuebersicht")
    haus = Selbstabholer.objects.create(name="Kinderhaus Sonnenschein",
                                        tage="Mo, Di, Mi, Do, Fr", personen=18)  # fmt: skip
    heute = timezone.localdate()
    SelbstabholerPause.objects.create(selbstabholer=haus, bezeichnung="Betriebsferien",
                                      von=heute + dt.timedelta(days=40),
                                      bis=heute + dt.timedelta(days=54),
                                      eingetragen_von="Clara Beispiel")  # fmt: skip
    adresse = reverse("wochenuebersicht:selbstabholer_bearbeiten", args=[haus.pk])
    seite = oeffnen(angemeldet, admin, adresse)
    bereich = seite.locator("#pausen")
    felder = bereich.locator("#pause-neu input[type=text]")
    # ab Montag dieser Woche: die Übersicht zeigt die laufende Woche, erste Zeile = Montag
    montag = heute - dt.timedelta(days=heute.weekday())
    felder.nth(0).fill(f"{montag:%d.%m.%Y}")
    felder.nth(1).fill(f"{montag + dt.timedelta(days=7):%d.%m.%Y}")
    aufnehmen(
        seite,
        "wochenuebersicht-pause",
        bereich,
        Marke(bereich.locator(".pause-zeile"), "rahmen", 1),
        Marke(bereich.locator("#pause-neu .formular-raster"), "rahmen", 2),
        Marke(bereich.get_by_role("button", name="Zeitraum eintragen"), nummer=3, von="rechts"),
    )
    bereich.get_by_role("button", name="Zeitraum eintragen").click()
    expect(seite.locator(".meldung").first).to_contain_text("holt vom")
    assert SelbstabholerPause.objects.count() == 2
    seite.goto(seite.url.split("/wochenuebersicht/")[0] + reverse("wochenuebersicht:uebersicht"))
    expect(seite.locator("tr.wochen-selbst").first).to_contain_text("holt nicht ab")


def test_hilfe_bild_wochenuebersicht_eigene(angemeldet, admin, muster):
    from apps.wochenuebersicht.models import EigeneListe

    _module("wochenuebersicht")
    e = EigeneListe.objects.create(name="Packliste Lager", kurz="packliste", tage="Mi,Di,Mo,Fr,Do")
    seite = oeffnen(angemeldet, admin, reverse("wochenuebersicht:eigene_bearbeiten", args=[e.pk]))
    karte = seite.locator("section.karte").first
    aufnehmen(
        seite,
        "wochenuebersicht-eigene",
        karte,
        Marke(karte.locator("#id_name"), "rahmen", 1),
        Marke(karte.locator("#id_kurz"), "rahmen", 2),
        Marke(karte.locator("fieldset").nth(1), "rahmen", 3),
        Marke(karte.locator("#adresse"), "rahmen", 4),
    )
    # das PDF kommt unter der kurzen Adresse
    antwort = seite.request.get(reverse("wochenliste:liste", args=["packliste"]))
    assert antwort.ok and antwort.headers["content-type"] == "application/pdf"


def test_hilfe_bild_abrechnung(angemeldet, admin, muster, benutzer_mit_rolle):
    from decimal import Decimal as D

    from apps.abrechnung.models import Monatsabrechnung, Posten
    from apps.ausgabe.models import Buchung

    _module("abrechnung")
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    heute = timezone.localdate()
    erster = heute.replace(day=1)
    for tag, bar in ((2, "38.50"), (9, "41.00"), (16, "36.50")):
        Buchung.objects.create(
            art=Buchung.Art.ABHOLUNG,
            soll=D(bar),
            haben=D(bar),
            bar=D(bar),
            datum=erster + dt.timedelta(days=tag),
            ausgabestelle=mitte,
        )
    abr = Monatsabrechnung.objects.create(stelle=mitte, monat=erster)
    Posten.objects.create(
        abrechnung=abr,
        datum=erster + dt.timedelta(days=3),
        betrag=D("18.90"),
        art="Reinigung",
        empfaenger="Drogerie am Markt",
        quittung="erfunden",
        quittung_typ="image/jpeg",
    )
    Posten.objects.create(
        abrechnung=abr,
        datum=erster + dt.timedelta(days=10),
        betrag=D("6.00"),
        art="Fahrtkosten",
        empfaenger="Parkhaus",
    )
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    anton.first_name, anton.last_name = "Anton", "Probe"
    anton.save()
    anton.ausgabestellen.set([mitte])
    seite = oeffnen(angemeldet, anton, reverse("abrechnung:uebersicht"))
    karte = seite.locator("section.karte")
    ausgaben = karte.locator(".tabelle-rahmen")
    aufnehmen(
        seite,
        "abrechnung-monat",
        [karte.locator("h1"), ausgaben],
        Marke(
            karte.locator("table.tabelle").first.locator("td.zahl").last,
            nummer=1,
            von="rechts",
            laenge=60,
        ),
        Marke(ausgaben.locator(".marke-warnung"), nummer=2, von="rechts", laenge=60),
        Marke(karte.get_by_role("link", name="PDF", exact=True), "rahmen", 3),
    )
    seite.fill("#id_betrag", "12,50")
    seite.select_option("#id_art", "Verbrauchsmaterial")
    seite.fill("#id_empfaenger", "Großmarkt Musterstadt")
    titel = karte.get_by_role("heading", name="Ausgabe eintragen")
    knopf = karte.get_by_role("button", name="Ausgabe speichern")
    aufnehmen(
        seite,
        "abrechnung-eintragen",
        [titel, knopf],
        Marke(seite.locator("#id_betrag"), nummer=1, von="rechts", laenge=50),
        Marke(seite.locator("#id_foto"), nummer=2, von="rechts", laenge=50),
        Marke(knopf, nummer=3, von="rechts", laenge=50),
    )


def test_hilfe_bild_warteliste(angemeldet, admin, muster):
    from apps.antraege.models import Antrag
    from apps.warteliste import ablauf
    from apps.warteliste.models import Termin

    _module("warteliste")
    antraege = []
    for i, (vorname, nachname) in enumerate(
        [
            ("Jana", "Beispiel"),
            ("Omar", "Probe"),
            ("Lea", "Sommer"),
            ("Pavel", "Winter"),
            ("Rana", "Feld"),
        ]
    ):
        a = Antrag.objects.create(
            vorname=vorname,
            nachname=nachname,
            telefon=f"0123 4567{i:02d}" if i % 2 else "",
            email="" if i % 2 else f"{vorname.lower()}@example.org",
            staatsangehoerigkeit=["deutsch", "syrisch", "ukrainisch"][i % 3],
        )
        Antrag.objects.filter(pk=a.pk).update(
            eingegangen_am=timezone.now() - dt.timedelta(days=20 - 3 * i)
        )
        antraege.append(a)
    ablauf.automatik()
    termin = Termin.objects.create(
        datum=timezone.localdate() + dt.timedelta(days=7), von=dt.time(10), bis=dt.time(12)
    )
    ablauf.einladen(antraege[:2], termin, "Clara Beispiel")

    seite = oeffnen(angemeldet, admin, reverse("warteliste:liste"), breite=1400)
    # Die Liste-Karte gezielt wählen: oben steht jetzt zusätzlich die Gruppenkapazitäten-Karte.
    karte = seite.locator("section.karte:has(.liste-kopf)").first
    for a in antraege[2:4]:
        karte.locator(f'input[name=ids][value="{a.pk}"]').check()
    einladen = karte.locator("fieldset", has_text="Ausgewählte einladen")
    aufnehmen(
        seite,
        "warteliste-liste",
        [karte.locator(".liste-kopf"), einladen],
        Marke(karte.locator("details.status-wahl > summary"), "rahmen", 1),
        Marke(karte.locator(f'input[name=ids][value="{antraege[2].pk}"]'), nummer=2, laenge=50),
        Marke(einladen.locator("select").first, nummer=3),
        Marke(einladen.get_by_role("button", name="Einladen"), nummer=4, von="rechts", laenge=50),
    )

    # Nach dem Termin: erschienen oder entschuldigt
    seite.goto(reverse("warteliste:termin", args=[termin.pk]))
    karte = seite.locator("section.karte").first
    karte.locator(f'input[name=ids][value="{antraege[0].pk}"]').check()
    status = karte.locator("fieldset", has_text="Status der Ausgewählten setzen")
    status.locator("select").first.select_option(label="erschienen")
    aufnehmen(
        seite,
        "warteliste-termin",
        [karte.locator("h1"), status],
        Marke(karte.locator(f'input[name=ids][value="{antraege[0].pk}"]'), nummer=1, laenge=50),
        Marke(status.locator("select").first, nummer=2),
        Marke(
            status.get_by_role("button", name="Status setzen"), nummer=3, von="rechts", laenge=50
        ),
    )


def test_hilfe_bild_warteliste_abgleich(angemeldet, admin, muster):
    from apps.antraege.models import Antrag
    from apps.kunden.models import Haushalt, Person
    from apps.warteliste import ablauf

    _module("warteliste")
    heute = timezone.localdate()
    h = Haushalt.objects.create(kundennummer="00077", ausweis_gueltig_bis=heute - dt.timedelta(90),
                                strasse="Beispielweg 3", plz="12345")  # fmt: skip
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Gisela", nachname="Probe",
                          geburtsdatum=dt.date(1981, 2, 18))  # fmt: skip
    a = Antrag.objects.create(
        vorname="Gisela",
        nachname="Probe",
        geburtsdatum=dt.date(1981, 2, 7),
        strasse="Beispielweg 3",
        plz="12345",
        email="gisela@example.org",
    )
    Antrag.objects.filter(pk=a.pk).update(eingegangen_am=timezone.now() - dt.timedelta(days=5))
    ablauf.automatik()
    seite = oeffnen(angemeldet, admin, reverse("warteliste:abgleich"), breite=1300)
    fall = seite.locator("section.karte section.karte").first
    aufnehmen(seite, "warteliste-abgleich", fall,
              Marke(fall.locator("li.grund-rot").first, nummer=1, von="rechts", laenge=60),
              Marke(fall.get_by_role("button", name=re.compile("Ja, derselbe Haushalt")), nummer=2,
                    von="unten", laenge=35),
              Marke(fall.get_by_role("button", name=re.compile("Nein")), nummer=3, von="unten",
                    laenge=35))  # fmt: skip


def test_hilfe_bild_warteliste_texte(angemeldet, admin):
    from apps.antraege.models import AntragEinstellungen
    from apps.core import geheimnis
    from apps.warteliste.models import WartelisteEinstellungen, WartelisteText

    _module("warteliste")
    e = WartelisteEinstellungen.laden()
    e.gruss = "Herzliche Grüße\nIhr Team der Tafel"
    e.save()
    WartelisteText.objects.create(sprache="en", gruss="Kind regards\nYour Tafel team")
    a = AntragEinstellungen.laden()
    a.ki_schluessel_verschluesselt = geheimnis.verschluesseln("sk-erfunden")
    a.save()
    seite = oeffnen(angemeldet, admin, reverse("warteliste:texte"), breite=1300)
    karte = seite.locator("section.karte").first
    zeile = karte.locator("tbody tr", has_text="Türkisch")
    aufnehmen(seite, "warteliste-texte", [karte.locator("h1"), karte.locator("tbody tr").nth(3)],
              Marke(karte.get_by_role("button", name=re.compile("mit KI")), nummer=1, von="rechts"),
              Marke(zeile.locator(".marke-warnung"), nummer=2, von="links", laenge=40),
              Marke(zeile.get_by_role("link", name="bearbeiten"), nummer=3,
                    von="rechts"))  # fmt: skip


def test_hilfe_bild_wartezeit_handy(seite, admin, muster):
    from apps.aufruf.models import HandyEinstellungen
    from apps.kunden.models import Haushalt

    _module("aufruf")
    stelle, _ = _aufruf(muster)
    HandyEinstellungen.objects.update_or_create(pk=1, defaults={"modus": "alle"})
    from apps.aufruf import ablauf

    tag = ablauf.tag_holen(stelle, timezone.localdate())
    nummer = tag.stand["gruppen"][tag.stand["index"]]["wartend"][-1]  # weit hinten
    hp = Haushalt.objects.get(kundennummer=nummer).hauptperson
    hp.geburtsdatum = dt.date(1975, 3, 12)
    hp.save()
    seite.set_viewport_size({"width": 400, "height": 760})
    seite.goto(reverse("warten:seite") + "?sprache=uk")  # zweisprachig: Deutsch und Ukrainisch
    if seite.locator(".sprach-hinweis-zu").is_visible():
        seite.locator(".sprach-hinweis-zu").click()  # Hinweis auf die Sprachwahl schließen
    seite.get_by_label("Kundennummer").fill(nummer)
    seite.get_by_label("Geburtsdatum der Hauptperson").fill("12.03.1975")
    karte = seite.locator("section.karte").first
    aufnehmen(seite, "warten-handy", karte,
              Marke(seite.get_by_label("Kundennummer"), nummer=1, von="rechts", laenge=30),
              Marke(seite.get_by_role("button", name="Anmelden"), nummer=2, von="rechts",
                    laenge=30))  # fmt: skip
    seite.get_by_role("button", name="Anmelden").click()
    gross = seite.locator(".warten-gross")
    expect(gross).to_contain_text("vor Ihnen")
    aufnehmen(seite, "warten-handy-stand", seite.locator("section.karte").first,
              Marke(gross, "rahmen", 1))  # fmt: skip


def test_hilfe_bild_wartezeit_einstellungen(angemeldet, admin, muster):
    """Ausgabestellen für die Wartezeit aufs Handy gleich im Abschnitt wählen (nur bei
    „nur an ausgewählten Ausgabestellen“ sichtbar)."""
    from apps.aufruf.models import AufrufEinstellungen

    _module("aufruf")
    _aufruf(muster)
    seite = oeffnen(angemeldet, admin, reverse("aufruf:einstellungen"))
    karte = seite.locator(
        "section.karte", has=seite.get_by_role("heading", name="Wartezeit aufs Handy")
    )
    modus = karte.locator("select[name=modus]")
    stellen = karte.locator('[data-zeigen-bei="modus=auswahl"]')
    modus.select_option("alle")
    expect(stellen).to_be_hidden()
    modus.select_option("auswahl")
    expect(stellen).to_be_visible()
    stellen.locator("summary").click()
    stellen.get_by_label("Ausgabestelle Mitte").check()
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    for _ in range(50):  # speichert von selbst (autosave)
        if AufrufEinstellungen.laden(mitte).handy:
            break
        seite.wait_for_timeout(100)
    assert AufrufEinstellungen.laden(mitte).handy
    seite.reload()
    expect(stellen).to_contain_text("Ausgabestelle Mitte")
    aufnehmen(seite, "warten-einstellungen", karte,
              Marke(modus, nummer=1, von="rechts", laenge=40),
              Marke(stellen, "rahmen", 2))  # fmt: skip


def test_hilfe_bild_vereinsportal(angemeldet, admin, muster, benutzer_mit_rolle):
    from decimal import Decimal as D

    from apps.adressen.models import Adresse
    from apps.spenden.models import Spende
    from apps.vereinsportal.models import Kontakt

    _module("vereinsportal")
    jahr = timezone.localdate().year
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    otto = Adresse.objects.create(art="person", vorname="Otto", nachname="Muster")
    firma = Adresse.objects.create(art="organisation", organisation="Bäckerei Probe GmbH")
    spenden = [(erika, "25.00", "offen"), (erika, "40.00", "versendet"), (erika, "25.00", "offen"),
               (otto, "100.00", "offen"), (firma, "250.00", "offen"),
               (firma, "250.00", "versendet")]  # fmt: skip
    for nummer, (adresse, betrag, fremd) in enumerate(spenden, start=1):
        Spende.objects.create(
            adresse=adresse,
            datum=dt.date(jahr, 2 + nummer, 10 + nummer),
            betrag=D(betrag),
            belegnummer=str(nummer),
            fremdbeleg=fremd,
        )
    Kontakt.objects.create(
        such_name="erika beispiel",
        vorname="Erika",
        nachname="Beispiel",
        email="erika.beispiel@example.org",
    )
    berta = benutzer_mit_rolle("berta", rollen.BUERO)
    seite = oeffnen(angemeldet, berta, reverse("vereinsportal:start"))
    karte = seite.locator("section.karte")
    aufnehmen(
        seite,
        "vereinsportal-einlesen",
        [karte],
        Marke(seite.locator("#finanzexport-form button"), nummer=1, von="rechts", laenge=60),
        Marke(seite.locator("#spenderliste-form button"), nummer=2, von="rechts", laenge=60),
        Marke(seite.locator("#portal-stand"), art="rahmen", nummer=3),
    )


def test_hilfe_bild_vereinsportal_abruf(
    angemeldet, admin, muster, benutzer_mit_rolle, recht_geben, settings, monkeypatch
):
    import datetime as dt

    from apps.vereinsportal import abruf
    from apps.vereinsportal.models import Abruf, PortalEinstellungen, Zugang

    _module("vereinsportal")
    settings.ABRUF_SCHLUESSEL = "nur-ein-erfundener-test-schluessel"
    PortalEinstellungen.objects.update_or_create(
        pk=1,
        defaults={
            "anmeldung_url": "https://portal.example.org/login",
            "export_url": "https://portal.example.org/export",
        },
    )
    stand = {"stand": "warte_auf_code", "schritt": "Bitte den 2FA-Code eingeben", "dateien": {}}
    monkeypatch.setattr(abruf, "_anfrage", lambda *a, **k: dict(stand, fehler=""))
    recht_geben(rollen.BUERO, "vereinsportal.abruf")
    berta = benutzer_mit_rolle("berta", rollen.BUERO)
    Zugang.objects.create(
        benutzer=berta, email="berta@example.org", passwort_verschluesselt="erfunden"
    )
    E, F = Abruf.Stand.EINGELESEN, Abruf.Stand.FEHLER
    for von, bis, wer, zustand, zahlen in [
        (dt.date(2026, 1, 1), dt.date(2026, 3, 31), "Berta Büro", E, (41, 0, 23, 38)),
        (dt.date(2026, 4, 1), dt.date(2026, 6, 30), "Vera Vorstand", F, None),
        (dt.date(2026, 4, 1), dt.date(2026, 6, 30), "Vera Vorstand", E, (36, 2, 9, 40)),
    ]:
        neu, doppelt, spender, kontakte = zahlen or (0, 0, 0, None)
        Abruf.objects.create(
            von=von, bis=bis, wer=wer, stand=zustand, neu=neu, doppelt=doppelt,
            neue_spender=spender, kontakte=kontakte,
            meldung="" if zahlen else "Die Anmeldung wurde abgelehnt.",
        )  # fmt: skip
    Abruf.objects.create(
        benutzer=berta, wer="Berta Büro", von=dt.date(2026, 7, 1), bis=dt.date(2026, 9, 30)
    )
    seite = oeffnen(angemeldet, berta, reverse("vereinsportal:abruf"))
    karte = seite.locator("section.karte")
    aufnehmen(
        seite,
        "vereinsportal-abruf",
        [karte],
        Marke(seite.locator("#mein-zugang"), art="rahmen", nummer=1),
        Marke(seite.locator("input[name=von]"), nummer=2, von="rechts", laenge=50),
        Marke(seite.locator("#abruf-form button[type=submit]"), nummer=3, von="rechts", laenge=60),
        Marke(seite.locator("#abruf-code"), nummer=4, von="rechts", laenge=60),
        Marke(seite.locator("#abruf-historie"), art="rahmen", nummer=5),
    )


def test_hilfe_bild_aufruf_neue_links(angemeldet, admin, muster):
    _module("aufruf")
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    seite = oeffnen(angemeldet, admin, reverse("aufruf:schluessel_neu", args=[mitte.pk]))
    karte = seite.locator("section.karte")
    aufnehmen(
        seite,
        "aufruf-neue-links",
        [karte],
        Marke(seite.locator("input[name=verstanden]"), nummer=1, von="links", laenge=40),
        Marke(seite.locator("input[name=passwort]"), nummer=2, von="rechts", laenge=50),
        Marke(seite.get_by_role("button", name="Neue Links erzeugen"), nummer=3, von="rechts"),
    )


def test_hilfe_bild_aufruf_nutzung(angemeldet, admin, muster):
    from apps.aufruf.models import Nutzungstag

    _module("aufruf")
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    heute = timezone.localdate()
    for i, (handy, kiosk) in enumerate([(14, 31), (12, 27), (9, 25), (7, 18)]):
        Nutzungstag.objects.create(
            ausgabestelle=mitte, datum=heute - dt.timedelta(days=7 * i), handy_haushalte=handy,
            handy_neu_aushang=3 - min(i, 2), handy_neu_ausweis=2, push_an=4 - i, kiosk=kiosk,
        )  # fmt: skip
    from apps.kunden.models import Abholung, Haushalt

    for i in range(60):
        h = Haushalt.objects.create(kundennummer=f"{4001 + i:05d}")
        for woche in range(4):
            if (i + woche) % 4:  # nicht jeder kommt jede Woche
                Abholung.objects.create(haushalt=h, datum=heute - dt.timedelta(days=7 * woche),
                                        ausgabestelle=mitte)  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("aufruf:nutzung"))
    expect(seite.locator("#nutzung-tage")).to_contain_text("31")
    aufnehmen(
        seite,
        "aufruf-nutzung",
        [seite.locator("section.karte").first, seite.locator("#nutzung-tage")],
        Marke(seite.locator("label[for=bis]"), nummer=1, von="rechts", laenge=30),
        Marke(seite.locator("#nutzung-kennzahlen .kachel").first, nummer=2, von="unten"),
        Marke(seite.locator("#nutzung-kennzahlen .kachel").last, nummer=3, von="unten"),
        Marke(seite.locator("#nutzung-tage thead"), nummer=4, von="links"),
    )


def test_hilfe_bild_angebote(angemeldet, admin, muster):
    from apps.angebote import ablauf
    from apps.angebote.models import Angebot, Interesse
    from apps.kunden.models import Haushalt, Person

    _module("angebote")
    heute = timezone.localdate()
    mitte = Ausgabestelle.objects.get(name="Ausgabestelle Mitte")
    kurs = Angebot.objects.create(
        bezeichnung="Kochkurs Frühjahr", plaetze=3, hoechstens=6,
        beschreibung="4 Abende, dienstags 17–19 Uhr, Gemeindehaus Musterstadt",
        anmeldung_von=heute - dt.timedelta(days=5), anmeldung_bis=heute + dt.timedelta(days=20),
    )  # fmt: skip
    namen = [("Anna", "Beispiel"), ("Bernd", "Probe"), ("Clara", "Test"), ("Dora", "Muster")]
    for nr, (vorname, nachname) in enumerate(namen, start=1):
        h = Haushalt.objects.create(kundennummer=f"001{nr:02d}", telefon=f"0123 4567{nr}")
        p = Person.objects.create(haushalt=h, ist_hauptperson=True, vorname=vorname,
                                  nachname=nachname, geburtsdatum=dt.date(1975, 1, nr))  # fmt: skip
        e = ablauf.eintragen(kurs, h, p, stelle=mitte, von="clara")
        Interesse.objects.filter(pk=e.pk).update(
            eingetragen_am=timezone.now() - dt.timedelta(hours=10 - nr))  # fmt: skip
    ablauf.plaetze_vergeben(kurs)
    seite = oeffnen(angemeldet, admin, reverse("angebote:angebot", args=[kurs.pk]))
    karten = seite.locator("section.karte")
    aufnehmen(
        seite,
        "angebote-angebot",
        [karten.first, karten.nth(1)],
        Marke(seite.locator(".kacheln"), art="rahmen", nummer=1),
        Marke(seite.get_by_role("button", name="Anmeldung schließen"), nummer=2, von="unten",
              laenge=25),
        Marke(seite.get_by_role("link", name="Liste als PDF"), nummer=3, von="unten", laenge=25),
        Marke(seite.get_by_role("button", name="Plätze nach Reihenfolge vergeben"), nummer=4,
              von="rechts", laenge=40),
        Marke(seite.locator("#interessierte-tabelle select").first, nummer=5, von="rechts",
              laenge=30),
    )  # fmt: skip
    # Eintragen am Einlass: der Haushalt aus „muster“ mit einer zweiten Person
    erika = Haushalt.objects.get(kundennummer="00042")
    Person.objects.create(haushalt=erika, vorname="Max", nachname="Muster",
                          geburtsdatum=dt.date(1990, 8, 3))  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("angebote:eintragen", args=[kurs.pk, "00042"]))
    aufnehmen(
        seite,
        "angebote-eintragen",
        [seite.locator("section.karte")],
        Marke(seite.locator("input[name=person]").first, nummer=1, von="links", laenge=30),
        Marke(
            seite.get_by_role("button", name="Interesse eintragen"),
            nummer=2,
            von="rechts",
            laenge=40,
        ),
    )


def test_hilfe_bild_touren(angemeldet, admin, muster):
    from apps.core import demo_daten
    from apps.touren.models import Station

    _module("touren")
    demo_daten.touren()
    markt = Station.objects.get(kennung="S-1")
    markt.anfahrt = "Rampe hinten links, bitte an der Warenannahme klingeln."
    markt.ansprechpartner = "Frau Muster, Marktleitung"
    markt.oeffnungszeiten = "Mo–Sa 7–21"
    markt.save()
    seite = oeffnen(angemeldet, admin, reverse("touren:stationen"))
    aufnehmen(
        seite,
        "touren-stationen",
        [seite.locator("section.karte")],
        Marke(seite.locator("form.filter-kompakt"), art="rahmen", nummer=1),
        Marke(seite.get_by_role("link", name="Importieren"), nummer=2, von="oben", laenge=20),
        Marke(seite.get_by_role("link", name="🧭 Google Maps").first, nummer=3, von="rechts",
              laenge=30),
        Marke(seite.get_by_role("button", name=re.compile("ins Adressbuch übertragen")),
              nummer=4, von="rechts", laenge=40),
    )  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("touren:station", args=[markt.pk]))
    aufnehmen(
        seite,
        "touren-station",
        [seite.locator("section.karte")],
        Marke(seite.locator(".aktionsleiste").first, art="rahmen", nummer=1),
        Marke(seite.locator(".notiz").first, art="rahmen", nummer=2),
        Marke(seite.get_by_role("button", name="Ins Adressbuch übertragen"), nummer=3,
              von="rechts", laenge=40),
    )  # fmt: skip


def test_hilfe_bild_touren_fahren(angemeldet, admin, muster):
    from apps.core import demo_daten
    from apps.fahrdienst import beispiel
    from apps.touren.models import Station, Tour

    _module("touren", "fahrdienst")
    beispiel.anlegen(seed=1)
    demo_daten.touren()
    markt = Station.objects.get(kennung="S-4")
    markt.anfahrt = "Hintereingang in der Seitenstraße, bitte klingeln."
    markt.save()
    tour = Tour.objects.filter(fahrdienst_tour__isnull=False).order_by("pk").first()
    montag = timezone.localdate() + dt.timedelta(days=7 - timezone.localdate().weekday())
    adresse = reverse("touren:fahren", args=[tour.pk]) + f"?tag={montag:%Y-%m-%d}"
    seite = oeffnen(angemeldet, admin, adresse)
    seite.set_viewport_size({"width": 400, "height": 900})
    seite.locator(".tour-route summary").click()
    karten = seite.locator(".karte")
    aufnehmen(
        seite,
        "touren-fahren",
        [karten.first, karten.nth(2)],
        Marke(seite.locator(".tour-angaben > p").nth(1), art="rahmen", nummer=1),
        Marke(seite.locator(".tour-route .aktionsleiste"), art="rahmen", nummer=2),
        Marke(seite.get_by_role("link", name="🧭 Navigation starten").nth(1), art="rahmen",
              nummer=3),
        Marke(seite.locator(".tour-halt .notiz").first, art="rahmen", nummer=4),
        rand=8,
    )  # fmt: skip
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_start(angemeldet, admin, muster):
    """Vor der Tour: „Seid ihr …?“ mit den Namen aus dem Fahrerplan (ADR 0150)."""
    from apps.ausgabe.ampel import WOCHENTAGE
    from apps.core import demo_daten
    from apps.fahrdienst import beispiel
    from apps.fahrdienst.models import Besetzung
    from apps.touren.models import Tour

    _module("touren", "fahrdienst")
    beispiel.anlegen(seed=1)
    demo_daten.touren()
    tour = Tour.objects.filter(fahrdienst_tour__isnull=False).order_by("pk").first()
    ft = tour.fahrdienst_tour
    ft.fahrtage = "Mo, Di, Mi, Do, Fr, Sa, So"
    ft.save()
    heute = WOCHENTAGE[timezone.localdate().weekday()]
    if not Besetzung.objects.filter(tour=ft, wochentag=heute).exists():
        for b in Besetzung.objects.filter(tour=ft, wochentag="Mo"):
            Besetzung.objects.create(tour=ft, wochentag=heute, platz=b.platz, person=b.person)
    seite = oeffnen(angemeldet, admin, reverse("touren:start", args=[tour.pk]))
    seite.set_viewport_size({"width": 400, "height": 900})
    seite.locator(".tour-aendern summary").click()
    aufnehmen(
        seite,
        "touren-start",
        [seite.locator(".tour-start")],
        Marke(seite.locator(".tour-frage"), art="rahmen", nummer=1),
        Marke(seite.get_by_role("button", name="Ja, stimmt"), art="rahmen", nummer=2),
        Marke(seite.locator(".tour-aendern form"), art="rahmen", nummer=3),
        rand=8,
    )  # fmt: skip
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_fahrt(angemeldet, admin, muster):
    """Fahrt beginnen am Handy und das Fahrtenbuch (ADR 0151)."""
    from apps.core import demo_daten
    from apps.fahrdienst import beispiel
    from apps.touren.models import Fahrt, Fahrzeug, Tour

    _module("touren", "fahrdienst")
    beispiel.anlegen(seed=1)
    demo_daten.touren()
    wagen, transporter = Fahrzeug.objects.order_by("reihenfolge")
    Fahrzeug.objects.filter(pk=wagen.pk).update(kilometerstand=48272)
    tour = Tour.objects.create(name="Sonderfahrt Lager", datum=timezone.localdate())
    for nr, (name, km, weg, f) in enumerate(
        [("Nordtour", 48210, 62, wagen), ("Südtour", 91340, 47, transporter),
         ("Nordtour", 48272, 58, wagen)], start=1):  # fmt: skip
        tag = timezone.localdate() - dt.timedelta(days=nr)
        beginn = timezone.now() - dt.timedelta(days=nr, hours=3)
        Fahrt.objects.create(
            tour=None, tour_name=name, datum=tag, fahrzeug=f, fahrzeug_name=str(f),
            besetzung="Ina Kurz, Ole Hansen", km_start=km, km_ende=km + weg, begonnen_am=beginn,
            begonnen_von_name="Ina Kurz", beendet_am=beginn + dt.timedelta(hours=3, minutes=20),
            beendet_von_name="Ina Kurz")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("touren:fahren", args=[tour.pk]))
    seite.set_viewport_size({"width": 400, "height": 900})
    seite.get_by_label("Fahrzeug").select_option(label=str(wagen))
    aufnehmen(
        seite,
        "touren-fahrt",
        [seite.locator(".tour-fahrt")],
        Marke(seite.get_by_label("Fahrzeug"), art="rahmen", nummer=1),
        Marke(seite.get_by_label("Kilometerstand bei Abfahrt"), art="rahmen", nummer=2),
        Marke(seite.get_by_role("button", name="Fahrt beginnen"), art="rahmen", nummer=3),
        rand=8,
    )
    seite.set_viewport_size({"width": 1280, "height": 900})
    seite = oeffnen(angemeldet, admin, reverse("touren:fahrten"))
    aufnehmen(
        seite,
        "touren-fahrtenbuch",
        [seite.locator("section.karte")],
        Marke(seite.locator("form.filter-kompakt"), art="rahmen", nummer=1),
        Marke(seite.locator("#ergebnis p.hinweis strong").first, art="rahmen", nummer=2),
        Marke(seite.get_by_role("link", name="Berichtigen").first, art="rahmen", nummer=3),
        rand=8,
    )
    # „Mein Fahrzeug“: die letzte eigene Fahrt war mit dem Kühlwagen (ADR 0221)
    from apps.touren.models import Fahrzeugmeldung

    Fahrt.objects.filter(datum=timezone.localdate() - dt.timedelta(days=1)).update(
        begonnen_von=admin)  # fmt: skip
    Fahrzeugmeldung.objects.create(
        fahrzeug=wagen, fahrzeug_name=str(wagen), tour_name="Nordtour", art="mangel",
        text="Abblendlicht links defekt", gemeldet_von_name="Ina Kurz")  # fmt: skip
    seite.set_viewport_size({"width": 400, "height": 900})
    seite = oeffnen(angemeldet, admin, reverse("touren:mein_fahrzeug"))
    aufnehmen(
        seite,
        "touren-mein-fahrzeug",
        [seite.locator("main")],
        Marke(seite.locator("h1"), art="rahmen", nummer=1),
        Marke(seite.locator("#meldungen ul"), art="rahmen", nummer=2),
        Marke(seite.locator("#fahrten h2"), art="rahmen", nummer=3),
        rand=8,
    )
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_kurzfristig(angemeldet, admin, muster):
    """Kurzfristige Tour in einer Maske: Stationen suchen und hinzufügen."""
    from apps.core import demo_daten

    _module("touren")
    demo_daten.touren()
    seite = oeffnen(angemeldet, admin, reverse("touren:tour_neu") + "?kurz")
    seite.get_by_label("Name").first.fill("Sonderabholung Hofladen")
    suche = seite.get_by_label("Laden oder Lieferadresse suchen")
    suche.fill("markt")
    seite.locator("#station-treffer button").first.click()
    suche.fill("bäck")
    expect(seite.locator("#station-treffer li").first).to_contain_text("äck")
    aufnehmen(
        seite,
        "touren-kurzfristig",
        [seite.locator("section.karte").first],
        Marke(suche, art="rahmen", nummer=1),
        Marke(seite.locator("#station-treffer"), art="rahmen", nummer=2),
        Marke(seite.locator("[data-stationswahl-liste]"), art="rahmen", nummer=3),
        Marke(seite.get_by_role("button", name="Tour anlegen"), art="rahmen", nummer=4),
        rand=8,
    )


def test_hilfe_bild_touren_karte(angemeldet, admin, muster):
    """Routenvorschau in der Planung (ADR 0154). Statt Google zeigt der Test eine gezeichnete
    Skizze, damit das Bild ohne Netz entsteht."""
    from apps.core import demo_daten, geheimnis
    from apps.fahrdienst import beispiel
    from apps.touren import ablauf, strecke
    from apps.touren.models import Strecke, Tour, TourenEinstellungen

    _module("touren", "fahrdienst")
    beispiel.anlegen(seed=1)
    demo_daten.touren()
    e = TourenEinstellungen.laden()
    e.zentrale = "Tafelweg 1, 12345 Musterstadt"
    e.karten_schluessel_verschluesselt = geheimnis.verschluesseln("beispiel")
    e.save()
    skizze = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 300' width='100%' height='100%'>"
        "<rect width='400' height='300' fill='#e8eee6'/>"
        "<path d='M60 240 L120 90 L230 60 L330 130 L270 230 Z' fill='none' stroke='#2b6cb0' "
        "stroke-width='6' stroke-linejoin='round'/>"
        "<g fill='#c53030'><circle cx='120' cy='90' r='9'/><circle cx='230' cy='60' r='9'/>"
        "<circle cx='330' cy='130' r='9'/><circle cx='270' cy='230' r='9'/></g>"
        "<circle cx='60' cy='240' r='11' fill='#276749'/>"
        "<text x='76' y='262' font-family='sans-serif' font-size='15'>Zentrale</text></svg>"
    )
    tour = Tour.objects.filter(fahrdienst_tour__isnull=False).order_by("pk").first()
    # die Länge der Strecke als schon gemerkt – so fragt die Seite Google nicht (ADR 0245)
    folge = strecke.kette([h.station.ziel for h in ablauf.halte(tour) if h.station.aktiv],
                          e.start_ziel)  # fmt: skip
    Strecke.objects.create(kennung=strecke.kennung(folge), meter=38400, sekunden=4380)
    seite = oeffnen(angemeldet, admin, reverse("touren:touren"))
    seite.route("https://www.google.com/**", lambda r: r.fulfill(
        status=200, content_type="text/html",
        body=f"<body style='margin:0'>{skizze}</body>"))  # fmt: skip
    seite.goto(seite.url.split("/touren/")[0] + reverse("touren:tour", args=[tour.pk]))
    seite.get_by_role("button", name="🗺 Karte zeigen").click()
    expect(seite.locator(".tour-karte iframe")).to_have_count(1)
    seite.frame_locator(".tour-karte iframe").locator("svg").wait_for()
    aufnehmen(
        seite,
        "touren-karte",
        [seite.locator("#stationen")],
        Marke(seite.locator("#tour-halte"), art="rahmen", nummer=1),
        Marke(seite.locator(".tour-karte"), art="rahmen", nummer=2),
        Marke(seite.locator("#tour-karte p").last, art="rahmen", nummer=3),
        Marke(seite.locator("#tour-strecke"), art="rahmen", nummer=4),
        rand=8,
    )
    seite.evaluate("window.localStorage.removeItem('bintafeln-tourkarte')")


def test_hilfe_bild_touren_meldungen(angemeldet, admin, muster):
    """Meldungen zum Fahrzeug auf der Startseite der Fahrdienstleitung (ADR 0155)."""
    from apps.core import demo_daten
    from apps.fahrdienst import beispiel
    from apps.touren.models import Fahrzeug, Fahrzeugmeldung

    _module("touren", "fahrdienst")
    beispiel.anlegen(seed=1)
    demo_daten.touren()
    wagen, transporter = Fahrzeug.objects.order_by("reihenfolge")
    for fahrzeug, art, text, tour in (
        (wagen, "mangel", "Abblendlicht links defekt", "Nordtour"),
        (transporter, "getankt", "vollgetankt, 52 Liter", "Südtour"),
        (wagen, "sonstiges", "Kühlung braucht lange, bis sie kalt ist", "Nordtour"),
    ):
        Fahrzeugmeldung.objects.create(
            fahrzeug=fahrzeug, fahrzeug_name=str(fahrzeug), tour_name=tour, art=art, text=text,
            gemeldet_von_name="Ina Kurz")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("core:start"))
    block = seite.locator("#fahrzeug-meldungen")
    block.locator("input[name='notiz']").first.fill("Birne bestellt")
    block.locator("select[name='stand']").first.select_option("In Arbeit")
    # Termin in der Werkstatt: aufklappen, Datum tippen – wird sofort gespeichert
    erste = block.locator(".meldung-fahrzeug").first
    erste.locator(".meldung-termin summary").click()
    datum = erste.locator(".meldung-termin input[type='text']").first
    datum.fill("14.01.2027")
    datum.press("Tab")
    erste.locator("input[name='termin_ort']").fill("Werkstatt Muster")
    erste.locator("input[name='termin_ort']").press("Tab")
    seite.wait_for_timeout(2500)
    termine = list(Fahrzeugmeldung.objects.exclude(termin_am=None).values_list(
        "termin_am", "termin_ort"))  # fmt: skip
    assert termine == [(dt.date(2027, 1, 14), "Werkstatt Muster")]
    aufnehmen(
        seite,
        "touren-meldungen",
        [block],
        Marke(block.locator("h2"), art="rahmen", nummer=1),
        Marke(block.locator(".meldung-fahrzeug > div").first, art="rahmen", nummer=2),
        Marke(block.locator(".meldung-aktion").first, art="rahmen", nummer=3),
        Marke(erste.locator(".meldung-termin"), art="rahmen", nummer=4),
        rand=8,
    )


def test_hilfe_bild_touren_zusatzstopp(angemeldet, admin, muster):
    """Zusatzstopp einfügen am Handy (ADR 0156)."""
    from apps.core import demo_daten
    from apps.touren import ablauf
    from apps.touren.models import Station, Tour

    _module("touren")
    demo_daten.touren()
    tour = Tour.objects.create(name="Nordtour heute", datum=timezone.localdate())
    for kennung in ("S-1", "S-2"):
        ablauf.halt_anhaengen(tour, Station.objects.get(kennung=kennung))
    seite = oeffnen(angemeldet, admin, reverse("touren:zusatzstopp", args=[tour.pk]))
    seite.set_viewport_size({"width": 400, "height": 900})
    seite.get_by_label("Station suchen").fill("bäck")
    expect(seite.locator("#station-treffer li").first).to_contain_text("äck")
    seite.locator("#station-treffer input[type=radio]").first.check()
    seite.get_by_label("Was ist zu tun?").fill("3 Kisten Brot vom Vortag")
    aufnehmen(
        seite,
        "touren-zusatzstopp",
        [seite.locator("section.karte").first],
        Marke(seite.locator("#station-treffer"), art="rahmen", nummer=1),
        Marke(seite.locator(".stationswahl-neu summary"), art="rahmen", nummer=2),
        Marke(seite.get_by_label("Was ist zu tun?"), art="rahmen", nummer=3),
        rand=8,
    )
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_neuer_stopp(angemeldet, admin, muster, benutzer_mit_rolle):
    """Neuer Stopp vom Büro: roter Brief über der Seite, „Gesehen“ führt zur Tour (ADR 0159)."""
    from apps.adressen.models import Adresse
    from apps.core import demo_daten
    from apps.touren import ablauf, zusatz
    from apps.touren.models import Fahrt, Station, Tour, Zusatzstopp

    _module("touren")
    demo_daten.touren()
    ich = Adresse.objects.filter(konto=admin).first() or Adresse.objects.create(
        art=Adresse.Art.PERSON, vorname="Clara", nachname="Beispiel", konto=admin
    )
    tour = Tour.objects.create(name="Nordtour", datum=timezone.localdate(), fahrer=ich)
    tour.personen.add(ich)
    for kennung in ("S-1", "S-2"):
        ablauf.halt_anhaengen(tour, Station.objects.get(kennung=kennung))
    buero = benutzer_mit_rolle("bernd", "Büro")
    buero.first_name, buero.last_name = "Bernd", "Büro"
    buero.save()
    stopp = zusatz.einfuegen(tour, tour.datum, buero, Station.objects.get(kennung="S-3"),
                             "3 Kisten Brot vom Vortag, bitte an der Rampe klingeln")  # fmt: skip
    # der Brief kommt erst, wenn die Mannschaft die Fahrt begonnen hat
    seite = oeffnen(angemeldet, admin, reverse("core:start"))
    seite.wait_for_timeout(800)
    expect(seite.locator("dialog.heuler-dialog")).to_have_count(0)
    Fahrt.objects.create(
        tour=tour, tour_name=tour.name, datum=tour.datum, km_start=48000,
        begonnen_am=timezone.now(),
    )  # fmt: skip
    seite.reload()
    seite.set_viewport_size({"width": 400, "height": 900})
    brief = seite.locator("dialog.heuler-dialog")
    expect(brief).to_be_visible()
    expect(brief).to_contain_text("Neuer Stopp für die Tour Nordtour")
    seite.keyboard.press("Escape")  # lässt sich nicht wegdrücken
    expect(brief).to_be_visible()
    seite.wait_for_timeout(1600)  # Rütteln abwarten
    aufnehmen(seite, "touren-neuer-stopp", [brief], rand=8)
    brief.get_by_role("button", name="✓ Gesehen – zur Tour").click()
    expect(seite).to_have_url(re.compile(rf"/tour/{tour.pk}/.*#zusatz-{stopp.pk}$"))
    expect(seite.locator("dialog.heuler-dialog")).to_have_count(0)
    assert Zusatzstopp.objects.get(pk=stopp.pk).gesehen_am is not None
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_fahrzeug(angemeldet, admin, muster):
    """Ein Fahrzeug mit hinterlegten Papieren (ADR 0160)."""
    from apps.core import privatdateien
    from apps.touren.models import Fahrzeug, FahrzeugDokument

    _module("touren")
    wagen = Fahrzeug.objects.create(
        name="Kühlwagen", kennzeichen="MU-ST 1", typ="Sprinter", kilometerstand=84210,
        erstzulassung=dt.date(2019, 6, 14),
        tuev_bis=timezone.localdate() + dt.timedelta(days=300),
    )  # fmt: skip
    for art in ("schein", "brief"):
        FahrzeugDokument.objects.create(
            fahrzeug=wagen, art=art, datei_typ="application/pdf",
            datei=privatdateien.ablegen(FahrzeugDokument.ORDNER, b"%PDF-1.4 erfunden"),
            hochgeladen_von_name="Clara Beispiel",
        )  # fmt: skip
    Fahrzeug.objects.create(name="Stromer", kennzeichen="MU-ST 7", typ="E-Vito", reihenfolge=2,
                            kilometerstand=12870, erstzulassung=dt.date(2024, 3, 1),
                            tuev_bis=timezone.localdate() + dt.timedelta(days=40))  # fmt: skip
    Fahrzeug.objects.create(name="Alter Transporter", kennzeichen="MU-ST 3", typ="Koffer",
                            reihenfolge=3, kilometerstand=231400,
                            erstzulassung=dt.date(2011, 5, 2),
                            verkauft_am=dt.date(2026, 9, 30))  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("touren:einrichten"))
    seite.set_viewport_size({"width": 1250, "height": 900})
    liste = seite.locator("#fahrzeuge")
    liste.locator("#fahrzeuge-archiv summary").click()
    aufnehmen(
        seite,
        "touren-fahrzeuge",
        [liste],
        Marke(liste.get_by_role("link", name="＋ Neues Fahrzeug"), art="rahmen", nummer=1),
        Marke(liste.locator("tbody tr").first.locator("td").nth(6), art="rahmen", nummer=2),
        Marke(liste.locator("tbody tr").first.locator("td").nth(1), art="rahmen", nummer=3),
        Marke(liste.locator("#fahrzeuge-archiv"), art="rahmen", nummer=4),
        rand=8,
    )
    seite.goto(reverse("touren:fahrzeug", args=[wagen.pk]))
    seite.locator("#id_art").select_option("sonstiges")
    seite.get_by_label("Bezeichnung").fill("Versicherung")
    aufnehmen(
        seite,
        "touren-fahrzeug",
        [seite.locator("section.karte").first, seite.locator("#papiere")],
        Marke(seite.locator("section.karte form").first, art="rahmen", nummer=1),
        Marke(seite.locator("#papiere table"), art="rahmen", nummer=2),
        Marke(seite.locator("#papiere form").last, art="rahmen", nummer=3),
        rand=8,
    )
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_statistik(angemeldet, admin, muster):
    """Statistik der Touren mit erfundenen Lieferscheinen und Fahrten (ADR 0157)."""
    import random
    from decimal import Decimal

    from apps.core import demo_daten
    from apps.touren.models import Fahrt, Fahrzeug, Lieferschein, Position, Station, Tour

    _module("touren")
    demo_daten.touren()
    zufall = random.Random(7)  # noqa: S311
    jahr = timezone.localdate().year
    stationen = list(Station.objects.order_by("kennung")[:6])
    wagen = Fahrzeug.objects.order_by("reihenfolge").first() or Fahrzeug.objects.create(
        name="Kühlwagen")  # fmt: skip
    touren = [Tour.objects.create(name=n) for n in ("Nordtour", "Südtour")]
    nummer = 0
    for monat in range(1, timezone.localdate().month + 1):
        for woche in range(4):
            tag = dt.date(jahr, monat, 2 + woche * 6)
            tour = touren[woche % 2]
            beginn = timezone.make_aware(dt.datetime.combine(tag, dt.time(7, 30)))
            km = zufall.randint(40, 75)
            Fahrt.objects.create(
                tour=None, tour_name=tour.name, datum=tag, fahrzeug=wagen,
                fahrzeug_name=str(wagen), km_start=1000, km_ende=1000 + km, begonnen_am=beginn,
                beendet_am=beginn + dt.timedelta(hours=3, minutes=zufall.randint(0, 50)),
                beendet_von_name="Ina Kurz")  # fmt: skip
            for s in zufall.sample(stationen, 3):
                nummer += 1
                ls = Lieferschein.objects.create(
                    nummer=nummer, station=s, station_name=s.name, tour_name=tour.name, datum=tag,
                    unterschrieben_von="Ina Kurz")  # fmt: skip
                for gruppe in zufall.sample(["Obst/Gemüse", "Backwaren", "Molkereiprodukte"], 2):
                    Position.objects.create(lieferschein=ls, warengruppe=gruppe,
                                            menge=Decimal(zufall.randint(2, 14)),
                                            einheit="kisten")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("touren:statistik"))
    aufnehmen(
        seite,
        "touren-statistik",
        [seite.locator("section.karte").first, seite.locator(".statistik-abschnitt").nth(1)],
        Marke(seite.locator("#jahr"), art="rahmen", nummer=1),
        Marke(seite.locator("#touren-kennzahlen"), art="rahmen", nummer=2),
        Marke(seite.locator(".statistik-abschnitt").first, art="rahmen", nummer=3),
        rand=8,
    )


def test_hilfe_bild_touren_lieferschein(angemeldet, admin, muster):
    from apps.core import demo_daten
    from apps.touren.models import Station

    _module("touren")
    demo_daten.touren()
    markt = Station.objects.get(kennung="S-1")
    seite = oeffnen(angemeldet, admin, reverse("touren:lieferschein", args=[markt.pk]))
    seite.set_viewport_size({"width": 400, "height": 900})
    seite.get_by_label("Obst/Gemüse: Menge").fill("6")
    seite.get_by_label("Backwaren: Menge").fill("3,5")
    seite.get_by_label("Backwaren: Einheit").select_option("kg")
    seite.get_by_role("button", name="Jetzt unterschreiben").click()
    flaeche = seite.locator("#unterschrift-flaeche")
    flaeche.scroll_into_view_if_needed()
    k = flaeche.bounding_box()
    punkte = [(30, 110), (60, 50), (90, 120), (130, 60), (170, 115), (230, 70), (300, 100)]
    seite.mouse.move(k["x"] + punkte[0][0], k["y"] + punkte[0][1])
    seite.mouse.down()
    for x, y in punkte[1:]:
        seite.mouse.move(k["x"] + x, k["y"] + y, steps=6)
    seite.mouse.up()
    aufnehmen(
        seite,
        "touren-lieferschein",
        [seite.locator("section.karte")],
        Marke(seite.locator(".ls-zeilen"), art="rahmen", nummer=1),
        Marke(flaeche, art="rahmen", nummer=2),
        Marke(seite.get_by_role("button", name="Unterschreiben und abschicken"), art="rahmen",
              nummer=3),
        rand=8,
    )  # fmt: skip
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_bilanz(angemeldet, admin, muster):
    """Nach „Tour beenden“: was die Tour heute geschafft hat (tourbilanz.py)."""
    import datetime as dt
    from decimal import Decimal

    from django.utils import timezone

    from apps.core import demo_daten
    from apps.touren import lieferscheine
    from apps.touren.models import Fahrt, Fahrzeug, Station, Tour
    from tests.test_touren_lieferscheine import unterschrift

    _module("touren")
    demo_daten.touren()
    heute = timezone.localdate()
    tour = Tour.objects.filter(halte__isnull=False).distinct().first()
    zeichnung = lieferscheine.unterschrift_lesen(unterschrift())
    stationen = [h.station for h in tour.halte.all()][:2] or list(Station.objects.all()[:2])
    mengen = [
        [("Obst/Gemüse", Decimal("6"), "kisten"), ("Backwaren", Decimal("3"), "kisten")],
        [("Obst/Gemüse", Decimal("4"), "kisten"), ("Molkereiprodukte", Decimal("12.5"), "kg")],
    ]
    for station, posten in zip(stationen, mengen, strict=False):
        lieferscheine.erstellen(station, admin, posten, zeichnung, "", tour, heute)
    beginn = timezone.make_aware(dt.datetime.combine(heute, dt.time(8, 10)))
    wagen = Fahrzeug.objects.first() or Fahrzeug.objects.create(name="Kühlwagen")
    fahrt = Fahrt.objects.create(
        tour=tour, tour_name=tour.name, datum=heute, fahrzeug=wagen, fahrzeug_name=str(wagen),
        km_start=48210, km_ende=48268, begonnen_am=beginn,
        beendet_am=beginn + dt.timedelta(hours=2, minutes=35),
        beendet_von_name="admin")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("touren:fahrt_bilanz", args=[fahrt.pk]))
    seite.set_viewport_size({"width": 400, "height": 900})
    aufnehmen(
        seite,
        "touren-bilanz",
        [seite.locator("#bilanz"), seite.locator("#bilanz-gruppen")],
        Marke(seite.locator("#bilanz .kacheln"), art="rahmen", nummer=1),
        Marke(seite.locator("#bilanz-gruppen table"), art="rahmen", nummer=2),
        rand=8,
    )
    seite.set_viewport_size({"width": 1280, "height": 900})


def test_hilfe_bild_touren_nachricht(angemeldet, admin, muster, benutzer_mit_rolle):
    """Nachricht der Fahrdienstleitung an die Mannschaft (ADR 0168): schicken unter „Touren
    heute“ (Kurztext antippen), roter Brief bei der Mannschaft, „Gelesen“, Stand beim Büro."""
    from apps.adressen.models import Adresse
    from apps.core import demo_daten
    from apps.touren import ablauf
    from apps.touren.models import Fahrt, Station, Tour, Tournachricht

    _module("touren")
    demo_daten.touren()
    ich = Adresse.objects.filter(konto=admin).first() or Adresse.objects.create(
        art=Adresse.Art.PERSON, vorname="Clara", nachname="Beispiel", konto=admin
    )
    tour = Tour.objects.create(name="Nordtour", datum=timezone.localdate(), fahrer=ich)
    tour.personen.add(ich)
    for kennung in ("S-1", "S-2"):
        ablauf.halt_anhaengen(tour, Station.objects.get(kennung=kennung))
    # Der Admin plant und fährt hier selbst mit: Er schickt und bekommt den Brief
    seite = oeffnen(angemeldet, admin, reverse("touren:heute"))
    bereich = seite.locator("#nachrichten")
    bereich.get_by_role("button", name="Bitte im Büro anrufen").click()
    expect(seite.locator("#nachricht-text")).to_have_value("Bitte im Büro anrufen")
    seite.locator("#nachricht-tour").select_option(str(tour.pk))
    aufnehmen(
        seite,
        "touren-nachricht",
        [bereich],
        Marke(seite.locator("#nachricht-tour"), art="rahmen", nummer=1),
        Marke(bereich.locator(".tour-kurztexte"), art="rahmen", nummer=2),
        Marke(bereich.get_by_role("button", name="Schicken"), art="rahmen", nummer=3),
        rand=8,
    )
    bereich.get_by_role("button", name="Schicken").click()
    expect(seite.locator("#nachrichten-tabelle")).to_contain_text("noch nicht bestätigt")
    nachricht = Tournachricht.objects.get()
    # der Brief kommt erst, wenn die Mannschaft die Fahrt begonnen hat
    seite.wait_for_timeout(800)
    expect(seite.locator("dialog.heuler-dialog")).to_have_count(0)
    Fahrt.objects.create(
        tour=tour, tour_name=tour.name, datum=tour.datum, km_start=48000,
        begonnen_am=timezone.now(),
    )  # fmt: skip
    seite.reload()
    seite.set_viewport_size({"width": 400, "height": 900})
    brief = seite.locator("dialog.heuler-dialog")
    expect(brief).to_be_visible()
    expect(brief).to_contain_text("Nachricht für die Tour Nordtour")
    expect(brief).to_contain_text("Bitte im Büro anrufen")
    seite.keyboard.press("Escape")  # lässt sich nicht wegdrücken
    expect(brief).to_be_visible()
    seite.wait_for_timeout(1600)  # Rütteln abwarten
    aufnehmen(seite, "touren-nachricht-brief", [brief], rand=8)
    brief.get_by_role("button", name="✓ Gelesen – zur Tour").click()
    expect(seite).to_have_url(re.compile(rf"/tour/{tour.pk}/"))
    expect(seite.locator("dialog.heuler-dialog")).to_have_count(0)
    nachricht.refresh_from_db()
    assert nachricht.gesehen_am is not None
    seite.set_viewport_size({"width": 1280, "height": 900})
    seite.goto(reverse("touren:heute"))
    expect(seite.locator("#nachrichten-tabelle .marke-ok")).to_be_visible()
