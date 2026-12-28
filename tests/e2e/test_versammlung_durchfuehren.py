"""Tagesordnung in der Versammlung durchklicken (ADR 0287): Pfeiltasten steuern, ein zweites
Fenster folgt von selbst. Alle Daten erfunden."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.mitglieder.models import Tagesordnungspunkt
from tests.e2e.hilfe_bilder import Marke, aufnehmen

pytestmark = pytest.mark.e2e
JAHR = dt.date.today().year


def _punkte():
    punkte = (("Begrüßung", ""), ("Bericht des Vorstands", "Kassenbericht\nAussprache"),
              ("Entlastung des Vorstands", ""), ("Verschiedenes", ""))  # fmt: skip
    for titel, unter in punkte:
        Tagesordnungspunkt.objects.create(jahr=JAHR, titel=titel, unterpunkte=unter)


def test_tagesordnung_durchklicken(angemeldet, admin, live_server):
    _punkte()
    seite = angemeldet(admin)
    adresse = live_server.url + reverse("mitglieder:versammlung_zeigen") + f"?jahr={JAHR}"
    seite.goto(adresse)
    assert seite.locator(".to-offen").count() == 4
    zweite = seite.context.new_page()  # schaut nur zu
    zweite.goto(adresse)
    seite.keyboard.press("ArrowRight")
    seite.locator(".to-aktuell").wait_for()
    seite.keyboard.press("ArrowRight")
    seite.locator(".to-erledigt").wait_for()
    assert seite.locator(".to-aktuell .to-titel").inner_text() == "Bericht des Vorstands"
    # das zweite Fenster folgt ohne Neuladen
    zweite.locator(".to-erledigt").wait_for(timeout=10000)
    assert zweite.locator(".to-aktuell .to-titel").inner_text() == "Bericht des Vorstands"
    zweite.close()
    seite.get_by_role("button", name="Verschiedenes").click()  # zu einem Punkt springen
    seite.wait_for_function("document.querySelectorAll('.to-erledigt').length === 3")
    seite.keyboard.press("ArrowLeft")
    seite.wait_for_function("document.querySelectorAll('.to-erledigt').length === 2")
    aufnehmen(
        seite, "mitglieder-versammlung-zeigen", seite.locator("body"),
        Marke(seite.locator(".to-erledigt").first, "rahmen", 1),
        Marke(seite.locator(".to-aktuell"), "rahmen", 2),
        Marke(seite.locator("#to-weiter"), nummer=3, von="oben"),
    )  # fmt: skip
    seite.goto("about:blank")  # das Nachladen endet, bevor die Datenbank geleert wird


def test_lange_tagesordnung_passt_auf_einen_bildschirm(angemeldet, admin, live_server):
    """Auch vierzehn Punkte stehen ganz auf dem Bildschirm – die Schrift wird dafür kleiner. Oben
    in einer Zeile: links die Versammlung, rechts die Tafel."""
    _punkte()
    for i in range(10):
        Tagesordnungspunkt.objects.create(jahr=JAHR, titel=f"Weiterer Punkt {i + 1}")
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": 1180, "height": 820})
    seite.goto(live_server.url + reverse("mitglieder:versammlung_zeigen") + f"?jahr={JAHR}")
    seite.wait_for_function("document.body.classList.contains('to-passt')")
    letzter = seite.locator(".to-punkt").last.bounding_box()
    leiste = seite.locator(".fb-leiste").bounding_box()
    assert letzter["y"] + letzter["height"] <= leiste["y"]
    assert seite.evaluate("window.scrollY") == 0
    titel = seite.locator(".to-kopf h1").bounding_box()
    tafel = seite.locator(".to-tafel").bounding_box()
    assert tafel["x"] > titel["x"] + titel["width"]  # rechts daneben, nicht darunter
    assert tafel["y"] < titel["y"] + titel["height"]
    seite.goto("about:blank")


def test_datei_hochladen_und_zeigen(angemeldet, admin, live_server, tmp_path):
    """Ein Bild am Punkt hochladen (das Skript schickt es in Stücken) und in der Versammlung
    zeigen: Es erscheint statt der Tagesordnung, Esc schließt es (ADR 0288)."""
    from PIL import Image

    from apps.mitglieder.models import PunktInhalt

    _punkte()
    punkt = Tagesordnungspunkt.objects.get(jahr=JAHR, titel="Bericht des Vorstands")
    datei = tmp_path / "saal.png"
    Image.new("RGB", (640, 360), "#2c5c94").save(datei)
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("mitglieder:punkt", args=[punkt.pk]))
    seite.locator("#inhalte input[name=titel]").first.fill("Der Saal")
    seite.locator("#inhalte input[type=file]").set_input_files(str(datei))
    seite.get_by_role("button", name="Hochladen").click()
    seite.get_by_role("link", name="Der Saal").wait_for()
    inhalt = PunktInhalt.objects.get()
    assert (inhalt.sorte, inhalt.groesse) == ("bild", datei.stat().st_size)

    seite.goto(live_server.url + reverse("mitglieder:versammlung_zeigen") + f"?jahr={JAHR}")
    zweite = seite.context.new_page()  # schaut nur zu
    zweite.goto(seite.url)
    aufnehmen(
        seite, "mitglieder-versammlung-inhalt", seite.locator("body"),
        Marke(seite.get_by_role("button", name="▶ Der Saal"), "rahmen", 1),
    )  # fmt: skip
    seite.get_by_role("button", name="▶ Der Saal").click()
    seite.locator(".to-gezeigt img").wait_for()
    assert seite.evaluate("document.querySelector('.to-gezeigt img').naturalWidth") == 640
    zweite.locator(".to-gezeigt img").wait_for(timeout=10000)  # folgt von selbst
    seite.keyboard.press("Escape")
    seite.locator(".to-liste").wait_for()
    zweite.locator(".to-liste").wait_for(timeout=10000)
    zweite.goto("about:blank")
    seite.goto("about:blank")


def test_einladung_bleibt_bei_der_versammlung(angemeldet, admin, live_server):
    """Die Einladung öffnet den Serienbrief, links bleibt „Jahreshauptversammlung“ aktiv; der
    Text lässt sich aus der Vorschau ändern, danach steht dieselbe Vorschau wieder da."""
    from playwright.sync_api import expect

    from apps.adressen.models import Adresse
    from apps.mitglieder.models import Mitglied

    _punkte()
    a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika",
                               nachname="Beispiel", strasse="Lindenweg 2",
                               plz="12345", ort="Musterstadt")  # fmt: skip
    Mitglied.objects.create(adresse=a, nummer="7", art="Aktives Mitglied",
                            eintritt=dt.date(2020, 1, 1))  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(live_server.url + reverse("mitglieder:versammlung") + f"?datum={JAHR}-06-01")
    seite.get_by_role("button", name="Einladung als Serienbrief").click()
    expect(seite.get_by_role("heading", name="Serienbrief erstellen")).to_be_visible()
    aktiv = seite.locator("a[aria-current=page]")
    expect(aktiv).to_have_text("Jahreshauptversammlung")
    seite.get_by_role("button", name="Vorschau", exact=True).click()
    expect(seite.locator("#sb-empfaenger tbody tr")).to_have_count(1)
    seite.get_by_role("button", name="✎ Text des Briefs ändern").click()
    expect(seite.get_by_role("link", name="← Zurück zum Serienbrief")).to_be_visible()
    seite.get_by_label("Betreff").fill("Einladung mit neuem Betreff")
    seite.get_by_label("Betreff").blur()
    seite.wait_for_timeout(1500)  # das sofortige Speichern
    seite.get_by_role("link", name="← Zurück zum Serienbrief").click()
    expect(seite.locator("#sb-empfaenger tbody tr")).to_have_count(1)
    expect(seite.get_by_text("Einladung mit neuem Betreff")).to_be_visible()
    expect(aktiv).to_have_text("Jahreshauptversammlung")
    seite.get_by_role("link", name="← Zurück zu „Jahreshauptversammlung“").click()
    expect(seite.get_by_role("heading", name="Jahreshauptversammlung")).to_be_visible()
