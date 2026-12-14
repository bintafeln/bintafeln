"""Stände der Meldungen zum Fahrzeug (ADR 0222). Alle Daten sind erfunden."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TafelEinstellungen
from apps.touren import meldungen
from apps.touren.models import Fahrzeug, Fahrzeugmeldung, Meldestand

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["touren"]
    t.save()


@pytest.fixture
def meldung():
    wagen = Fahrzeug.objects.create(name="Kühlwagen", kennzeichen="MU-ST 1")
    return Fahrzeugmeldung.objects.create(
        fahrzeug=wagen, fahrzeug_name=str(wagen), art="mangel", text="Rücklicht defekt",
        gemeldet_von_name="Fritz Probe")  # fmt: skip


def test_vorgaben_aus_der_migration():
    namen = list(Meldestand.objects.values_list("name", "erledigt"))
    assert ("In Arbeit", False) in namen and ("Behoben", True) in namen


def test_stand_offen_und_abschliessend(meldung, admin):
    meldungen.stand_setzen(meldung, admin, "In Arbeit", "Ersatzteil bestellt")
    meldung.refresh_from_db()
    assert meldung.offen and meldung.stand == "In Arbeit" and meldung.stand_am
    assert meldung.erledigt_notiz == "Ersatzteil bestellt"
    assert meldung in meldungen.offene()
    meldungen.stand_setzen(meldung, admin, "Behoben")
    meldung.refresh_from_db()
    assert not meldung.offen and meldung.stand == "Behoben"
    assert meldung.erledigt_notiz == "Ersatzteil bestellt"  # Notiz bleibt
    # wieder auf einen offenen Stand: die Meldung ist wieder offen
    meldungen.stand_setzen(meldung, admin, "Bei der nächsten Wartung")
    meldung.refresh_from_db()
    assert meldung.offen
    with pytest.raises(meldungen.MeldungFehler):
        meldungen.stand_setzen(meldung, admin, "Gibt es nicht")
    meldungen.wieder_oeffnen(meldung)
    meldung.refresh_from_db()
    assert meldung.offen and meldung.stand == ""


def test_ausgeschalteter_stand_bleibt_bei_der_meldung_waehlbar(meldung, admin):
    meldungen.stand_setzen(meldung, admin, "Termin in der Werkstatt")
    Meldestand.objects.filter(name="Termin in der Werkstatt").update(aktiv=False)
    meldung.refresh_from_db()
    assert "Termin in der Werkstatt" not in [s.name for s in meldungen.staende()]
    assert "Termin in der Werkstatt" in [s.name for s in meldungen.staende(meldung)]
    (mit,) = meldungen.mit_wahl([meldung])
    assert "Termin in der Werkstatt" in [s.name for s in mit.wahl]
    # Stand umbenannt und gelöscht: der alte Text bleibt an der Meldung und lässt sich behalten
    Meldestand.objects.filter(name="Termin in der Werkstatt").delete()
    assert "Termin in der Werkstatt" in [s.name for s in meldungen.staende(meldung)]
    meldungen.stand_setzen(meldung, admin, "Termin in der Werkstatt", "neu notiert")
    meldung.refresh_from_db()
    assert meldung.offen and meldung.erledigt_notiz == "neu notiert"


def test_seite_stand_setzen_filtern_und_erledigen(admin_client, meldung):
    url = reverse("touren:meldung_erledigen", args=[meldung.pk])
    admin_client.post(url, {"stand": "In Arbeit", "notiz": "beim Händler"})
    meldung.refresh_from_db()
    assert meldung.stand == "In Arbeit" and meldung.offen
    liste = reverse("touren:meldungen")
    seite = admin_client.get(liste, {"stand": "s:In Arbeit"}).content.decode()
    assert "Rücklicht defekt" in seite and 'value="s:In Arbeit" selected' in seite
    assert "Rücklicht defekt" not in admin_client.get(liste, {"stand": "neu"}).content.decode()
    startseite = admin_client.get(reverse("core:start")).content.decode()
    assert "In Arbeit" in startseite and 'name="stand"' in startseite
    # „✓ Erledigt“ schließt ab, auch wenn ein offener Stand gewählt ist
    admin_client.post(url, {"stand": "In Arbeit", "notiz": "", "erledigt": "1"})
    meldung.refresh_from_db()
    assert not meldung.offen and meldung.erledigt_notiz == "beim Händler"
    admin_client.post(url, {"stand": "Gibt es nicht"})
    meldung.refresh_from_db()
    assert meldung.stand == "In Arbeit"
    erledigt_am = meldung.erledigt_am
    assert erledigt_am and erledigt_am <= timezone.now()


def test_staende_unter_einrichten_pflegen(admin_client):
    seite = admin_client.get(reverse("touren:einrichten")).content.decode()
    assert 'id="meldestaende"' in seite
    daten = {
        "meldestaende": "1",
        "ms-TOTAL_FORMS": "1",
        "ms-INITIAL_FORMS": "0",
        "ms-0-name": "Wartet auf Teil",
        "ms-0-reihenfolge": "5",
        "ms-0-aktiv": "on",
    }
    admin_client.post(reverse("touren:einrichten"), daten)
    stand = Meldestand.objects.get(name="Wartet auf Teil")
    assert not stand.erledigt and meldungen.staende()[0] == stand


def test_termin_in_der_werkstatt(meldung):
    import datetime as dt

    meldungen.termin_setzen(meldung, "2027-01-14", "09:30", "  Werkstatt   Muster ")
    meldung.refresh_from_db()
    assert meldung.termin_am == dt.date(2027, 1, 14) and meldung.termin_um == dt.time(9, 30)
    assert meldung.termin_ort == "Werkstatt Muster"
    (e,) = meldungen.kalender(dt.date(2027, 1, 1), dt.date(2027, 2, 1))
    assert e["titel"].startswith("Werkstatt: Kühlwagen") and not e["ganztags"]
    assert e["ort"] == "Werkstatt Muster" and e["beschreibung"] == "Rücklicht defekt"
    assert meldungen.kalender(dt.date(2027, 2, 1), dt.date(2027, 3, 1)) == []
    # ohne Uhrzeit: ganztägig; deutsches Datum wird gelesen
    meldungen.termin_setzen(meldung, "15.01.2027")
    (e,) = meldungen.kalender(dt.date(2027, 1, 1), dt.date(2027, 2, 1))
    assert e["ganztags"] and e["ende"] - e["beginn"] == dt.timedelta(days=1)
    with pytest.raises(meldungen.MeldungFehler):
        meldungen.termin_setzen(meldung, "morgen irgendwann")
    with pytest.raises(meldungen.MeldungFehler):
        meldungen.termin_setzen(meldung, "2027-01-15", "halb zehn")
    # erledigt: nicht mehr im Kalender; Datum leeren nimmt den Termin zurück
    meldung.erledigt_am = timezone.now()
    meldung.save()
    assert meldungen.kalender(dt.date(2027, 1, 1), dt.date(2027, 2, 1)) == []
    meldungen.termin_setzen(meldung, "", "09:00", "Werkstatt Muster")
    meldung.refresh_from_db()
    assert meldung.termin_am is None and meldung.termin_um is None and meldung.termin_ort == ""


def test_termin_ueber_die_seite_und_im_kalender(meldung, admin_client, admin, benutzer_mit_rolle):
    import datetime as dt

    from apps.touren import modul

    adresse = reverse("touren:meldung_erledigen", args=[meldung.pk])
    admin_client.post(adresse, {"stand": "", "notiz": "", "termin_am": "2027-01-14",
                                "termin_um": "", "termin_ort": ""})  # fmt: skip
    meldung.refresh_from_db()
    assert meldung.offen and meldung.termin_am == dt.date(2027, 1, 14)
    seite = admin_client.get(reverse("touren:meldungen")).content.decode()
    assert "Werkstatt Do 14.01.2027" in seite and 'name="termin_am" value="2027-01-14"' in seite
    antwort = admin_client.post(adresse, {"stand": "", "termin_am": "Unsinn"}, follow=True)
    assert "nicht lesbar" in antwort.content.decode()
    assert len(modul.kalender(admin, dt.date(2027, 1, 1), dt.date(2027, 2, 1))) == 1
    fremd = benutzer_mit_rolle("helferin", "Verteilung")
    assert modul.kalender(fremd, None, None) is None
