"""Modul Touren: Seite einer Tour in der Planung – „Angefahren am“ nur bei mehreren Fahrtagen,
verständlicher Knopf zur Fahreransicht, kompakte Kopfzeile. Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.fahrdienst.models import Tour as FahrdienstTour
from apps.touren import ablauf
from apps.touren.forms import TourForm
from apps.touren.models import Station, Tour

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def module_an():
    t = TafelEinstellungen.laden()
    t.module = ["touren", "fahrdienst"]
    t.save()


@pytest.fixture
def buero(client, admin, benutzer_mit_rolle, anmelden):
    return anmelden(client, benutzer_mit_rolle("bernd", "Büro"))


def tour(fahrtage="", **mehr):
    t = Tour.objects.create(name="Probetour", fahrtage=fahrtage, **mehr)
    for nr in (1, 2):
        s = Station.objects.create(kennung=f"M-{nr}", art="markt", name=f"Markt {nr}",
                                   strasse="Musterweg", hausnummer=str(nr), plz="12345",
                                   ort="Musterstadt")  # fmt: skip
        ablauf.halt_anhaengen(t, s)
    return t


def seite(client, t):
    return client.get(reverse("touren:tour", args=[t.pk])).content.decode()


def tabelle(html):
    """Nur die Liste der Stationen – das Formular oben hat eigene Fahrtage-Häkchen."""
    return html[html.index('id="stationen"') :]


def test_ein_fahrtag_ohne_tage_spalte(buero):
    html = seite(buero, tour("Mo"))
    assert "Angefahren am" not in html and "tour-tagewahl" not in html
    assert "an keinem Fahrtag" not in html


def test_mehrere_fahrtage_nur_diese_tage(buero):
    html = tabelle(seite(buero, tour("Mo, Do")))
    assert "Angefahren am" in html
    assert 'value="Mo"' in html and 'value="Do"' in html and 'value="Di"' not in html


def test_aus_dem_fahrerplan_nur_dessen_tage(buero):
    ft = FahrdienstTour.objects.create(name="Nordtour", fahrtage="Mo")
    html = seite(buero, tour(fahrdienst_tour=ft))
    assert "Angefahren am" not in html
    ft.fahrtage = "Mo, Mi"
    ft.save()
    html = tabelle(seite(buero, Tour.objects.get(name="Probetour")))
    assert "Angefahren am" in html and 'value="Mi"' in html and 'value="Fr"' not in html


def test_halt_an_keinem_fahrtag_wird_gezeigt_und_laesst_sich_loesen(buero):
    t = tour("Mo")
    h = t.halte.first()
    h.wochentage = "Di"
    h.save()
    html = seite(buero, t)
    assert "an keinem Fahrtag der Tour (Di)" in html
    buero.post(reverse("touren:halt_aendern", args=[h.pk]), {"aktion": "tage"})
    h.refresh_from_db()
    assert h.wochentage == ""
    assert "an keinem Fahrtag" not in seite(buero, t)


def test_knopf_zur_fahreransicht_erklaert(buero):
    html = seite(buero, tour("Mo"))
    assert "So sehen es die Fahrer" not in html
    assert "📱 Fahreransicht öffnen" in html and 'aria-describedby="fahreransicht-hilfe"' in html
    assert "auf dem Handy sehen" in html


def test_formular_reihenfolge_und_kurze_hilfe():
    form = TourForm()
    assert list(form.fields)[:4] == ["name", "fahrdienst_tour", "fahrtage", "aktiv"]
    assert len(form.fields["fahrtage"].help_text) < 90
    assert form.fields["fahrdienst_tour"].help_text.startswith("Dann kommen Fahrtage")


def test_karte_hat_knopf_fuer_gross(buero):
    from apps.core import geheimnis
    from apps.touren.models import TourenEinstellungen

    e = TourenEinstellungen.laden()
    e.karten_schluessel_verschluesselt = geheimnis.verschluesseln("erfundener-schluessel")
    e.save()
    html = seite(buero, tour("Mo"))
    assert "data-tourkarte-karten" in html
    assert "⛶ Groß zeigen" in html and "data-tourkarte-klein" in html
