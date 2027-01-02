"""Einladungen mit Zu- und Absage im Browser: anlegen, Gäste wählen, antworten (auch in
Handybreite und am Aushang-Monitor); dazu die Bilder für das Handbuch (Werkzeug und Anleitung in
``hilfe_bilder.py``). Alle Personen sind erfunden."""

import datetime as dt

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect

from apps.adressen.models import Adresse
from apps.aushang import pin
from apps.aushang.models import Aushang, AushangSeite
from apps.core.models import MailEinstellungen, TafelEinstellungen
from apps.einladungen import gaeste
from apps.einladungen.models import Einladung
from tests.e2e.hilfe_bilder import Marke, aufnehmen, oeffnen


def _module(*namen):
    t = TafelEinstellungen.laden()
    t.module = list(namen)
    t.save()


def _fest(**mehr):
    heute = timezone.localdate()
    e = Einladung.objects.create(
        anlass="Helferfest", datum=heute + dt.timedelta(days=30), beginn=dt.time(17),
        ort="Gemeindesaal am Lindenplatz", antwort_bis=heute + dt.timedelta(days=20),
        begleitung_max=3, betreff="Einladung: {anlass}",
        text="<p>{anrede}</p><p>wir laden Sie herzlich ein.</p>", **mehr)  # fmt: skip
    gaeste.von_hand(e, [
        ("Erika Beispiel", "erika.beispiel@example.org"), ("Max Probe", "max.probe@example.org"),
        ("Olaf Test", "olaf.test@example.org"), ("Nora Nachbar", ""),
    ])  # fmt: skip
    gaeste.antworten(e.gaeste.get(name="Erika Beispiel"), "ja", 1, "Ich bringe einen Kuchen mit.")
    gaeste.antworten(e.gaeste.get(name="Olaf Test"), "nein", 0, "Leider im Urlaub.")
    return e


def test_einladung_anlegen_und_gaeste_waehlen(angemeldet, admin, muster):
    _module("einladungen")
    Adresse.objects.create(art=Adresse.Art.PERSON, anrede="Frau", vorname="Erika",
                           nachname="Beispiel", email="erika.beispiel@example.org")  # fmt: skip
    seite = oeffnen(angemeldet, admin, reverse("einladungen:neu"))
    expect(seite.locator("[contenteditable]").first).to_be_visible()
    expect(seite.locator("[contenteditable]").first).to_contain_text("wir laden Sie herzlich ein")
    seite.get_by_label("Anlass").fill("Helferfest")
    tag = timezone.localdate() + dt.timedelta(days=30)
    seite.locator("#id_datum").fill(f"{tag:%d.%m.%Y}")

    # langsame Leitung: getippt wird, bevor das Skript der Suche geladen ist
    def spaet(route):
        seite.wait_for_timeout(1500)
        route.continue_()

    seite.route("**/js/serienbrief_einzelne.js*", spaet)
    seite.get_by_role("button", name="Anlegen und Gäste wählen").click(no_wait_after=True)
    seite.locator("#sb-einzeln-suche").press_sequentially("beisp")
    seite.locator("#sb-einzeln-treffer button").first.click()
    expect(seite.locator("#sb-einzeln-gewaehlt li")).to_have_count(1)
    seite.locator("#id_weitere").fill("Max Probe; max.probe@example.org")
    seite.get_by_role("button", name="Auf die Gästeliste setzen").click()
    expect(seite.locator("#gaesteliste tbody tr")).to_have_count(2)
    e = Einladung.objects.get()
    assert sorted(e.gaeste.values_list("name", flat=True)) == ["Erika Beispiel", "Max Probe"]
    seite.wait_for_load_state("load")  # die Rückfrage und die Häkchen kommen aus einem Skript
    seite.on("dialog", lambda d: d.accept())
    seite.get_by_label("Max Probe auswählen").check()
    seite.get_by_role("button", name="Angehakte von der Liste nehmen").click()
    expect(seite.locator("#gaesteliste tbody tr")).to_have_count(1)


def test_hilfe_bild_einladungen_liste(angemeldet, admin, muster):
    _module("einladungen")
    m = MailEinstellungen.laden()
    m.server, m.absender = "mail.example.org", "post@example.org"
    m.save()
    e = _fest(stand="fertig")
    e.gaeste.exclude(email="").update(eingeladen_am=timezone.now())
    seite = oeffnen(angemeldet, admin, reverse("einladungen:einladung", args=[e.pk]))
    karte = seite.locator("section.karte").first
    expect(karte.get_by_role("button", name="ohne Antwort erinnern")).to_be_visible()
    aufnehmen(seite, "einladungen-liste", [karte.locator("h1"), seite.locator("#gaesteliste")],
              Marke(karte.locator(".kacheln"), "rahmen", 1),
              Marke(karte.locator(".einladungen-filter"), nummer=2, laenge=40),
              Marke(karte.get_by_text("⬇ Herunterladen"), nummer=3, von="rechts"),
              Marke(seite.get_by_role("link", name="Nora Nachbar"), nummer=4,
                    laenge=40))  # fmt: skip


def test_hilfe_bild_einladungen_antwort(seite, admin, muster):
    _module("einladungen")
    g = _fest(stand="fertig").gaeste.get(name="Max Probe")
    seite.set_viewport_size({"width": 390, "height": 844})
    seite.goto(reverse("einladungen:antwort", args=[gaeste.marke(g)]) + "?antwort=ja")
    breite = seite.evaluate("() => document.documentElement.scrollWidth")
    assert breite <= 390
    karte = seite.locator("section.karte").first
    aufnehmen(seite, "einladungen-antwort", karte,
              Marke(karte.locator("[name=begleitung]"), "rahmen", 1),
              Marke(karte.locator("[name=nachricht]"), "rahmen", 2),
              Marke(karte.get_by_role("button", name="Ich komme", exact=True), "rahmen",
                    3))  # fmt: skip
    karte.locator("[name=begleitung]").select_option("2")
    karte.get_by_role("button", name="Ich komme", exact=True).click()
    expect(seite.get_by_role("heading", name="Vielen Dank, Sie kommen")).to_be_visible()
    g.refresh_from_db()
    assert (g.antwort, g.begleitung) == ("ja", 2)


def test_hilfe_bild_einladungen_monitor(seite, admin, muster, benutzer_mit_rolle):
    _module("einladungen", "aushang")
    e = _fest(stand="fertig", am_monitor=True)
    ines = benutzer_mit_rolle("ines")
    adresse = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Ines", nachname="Probe",
                                     konto=ines)  # fmt: skip
    gaeste.aus_auswahl(e, [], {"jahr": 2026, "einzelne": [adresse]}, admin)
    pin.setzen(ines, "482915")
    aushang = Aushang.objects.create(name="Monitor Flur")
    AushangSeite.objects.create(aushang=aushang, art="einladungen")
    seite.set_viewport_size({"width": 1280, "height": 760})
    seite.goto(reverse("aushang:anzeige", args=[aushang.schluessel]))
    folie = seite.locator(".aushang-folie", has_text="Helferfest").first
    expect(folie).to_be_visible()
    aufnehmen(seite, "einladungen-monitor", seite.locator("body"),
              Marke(folie.locator(".einladungen-aushang-ja"), "rahmen", 1),
              Marke(folie.locator(".einladungen-aushang-nein"), "rahmen", 2),
              Marke(folie.locator(".einladungen-aushang-offen"), "rahmen", 3),
              rand=0)  # fmt: skip
    folie.click()  # große Ansicht, dann auf den eigenen Namen tippen
    seite.locator("[data-platz]", has_text="Ines Probe").locator("visible=true").first.click()
    dialog = seite.locator("dialog[open]")
    dialog.locator("[name=pin]").first.fill("482915")
    dialog.get_by_role("button", name="Ich komme", exact=True).click()
    expect(
        seite.locator(".einladungen-aushang-ja", has_text="Ines Probe")
        .locator("visible=true")
        .first
    ).to_be_visible()
    g = e.gaeste.get(name="Ines Probe")
    assert g.antwort == "ja" and "Monitor Flur" in g.geantwortet_durch


def test_einladung_mit_ueber_50_gaesten(angemeldet, admin, muster):
    """Auf dem Monitor passen alle Namen lesbar auf den Bildschirm; am Handy bleibt die Gästeliste
    kurz (eine Zeile je Gast) und nichts ragt seitlich hinaus."""
    _module("einladungen", "aushang")
    e = _fest(stand="fertig", am_monitor=True)
    namen = [f"{v} {n}" for v in ("Anna", "Bernd", "Clara", "Dieter", "Elke", "Frank")
             for n in ("Beispiel", "Erfunden", "Muster", "Nachbar", "Probe", "Test", "Sommer",
                       "Winter", "Herbst", "Testmann-Beispiel")]  # fmt: skip
    gaeste.von_hand(e, [(n, "") for n in namen])
    for g in e.gaeste.filter(name__startswith="A"):
        gaeste.antworten(g, "ja", 1, "")
    aushang = Aushang.objects.create(name="Monitor Flur")
    AushangSeite.objects.create(aushang=aushang, art="einladungen")
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 1280, "height": 720})
    monitor = reverse("aushang:anzeige", args=[aushang.schluessel])
    seite.goto(monitor)
    expect(seite.locator(".einladungen-aushang li")).to_have_count(64)
    assert seite.evaluate("""() => {
        const i = document.querySelector('.aushang-folie.sichtbar .aushang-inhalt');
        return i.scrollHeight <= i.clientHeight + 1 && i.scrollWidth <= i.clientWidth + 1
            && parseFloat(i.style.fontSize) >= 14; }""")
    seite.set_viewport_size({"width": 390, "height": 844})
    for adresse in (monitor, reverse("einladungen:einladung", args=[e.pk])):
        seite.goto(adresse)
        assert seite.evaluate("document.documentElement.scrollWidth") <= 390
    hoehe = seite.locator("#gaesteliste").bounding_box()["height"]
    assert hoehe < 64 * 75
