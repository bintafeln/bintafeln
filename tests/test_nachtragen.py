"""Abholungen nachtragen (ADR 0091)."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe import kasse
from apps.ausgabe.models import Buchung
from apps.kunden.models import Abholung, Ausgabestelle, Haushalt, Kundengruppe, Person

pytestmark = pytest.mark.django_db

SEITE = reverse("ausgabe:nachtragen")
HEUTE = timezone.localdate()
GESTERN = HEUTE - dt.timedelta(days=1)
ALLE_TAGE = "Mo Di Mi Do Fr Sa So"


@pytest.fixture(autouse=True)
def _zeit_fest(monkeypatch):
    # Uhr auf HEUTE 12:00 einfrieren, damit Aufbau (HEUTE/GESTERN) und die „heute/gestern"-Prüfung
    # im Server nicht über Mitternacht auf verschiedene Tage fallen.
    fest = timezone.make_aware(dt.datetime.combine(HEUTE, dt.time(12, 0)))
    monkeypatch.setattr(timezone, "now", lambda: fest)


@pytest.fixture
def tafel():
    """Erfundene Ausgabestelle mit einer Gruppe, die jeden Tag dran ist, und drei Haushalten."""
    mitte = Ausgabestelle.objects.create(name="Mitte")
    nord = Ausgabestelle.objects.create(name="Nord")
    g = Kundengruppe.objects.create(name="A", ausgabestelle=mitte, wochentage=ALLE_TAGE)
    gueltig = HEUTE + dt.timedelta(days=200)
    haushalte = {}
    for nummer, ausweis in (("00001", gueltig), ("00002", gueltig),
                            ("00003", HEUTE - dt.timedelta(days=30))):  # fmt: skip
        h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=g,
                                    ausweis_gueltig_bis=ausweis)  # fmt: skip
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Eva", nachname="Probe")
        haushalte[nummer] = h
    return mitte, nord, haushalte


@pytest.fixture
def ausgabe(client, admin, benutzer_mit_rolle, anmelden):
    return anmelden(client, benutzer_mit_rolle("theke", "Ausgabestelle"))


@pytest.fixture
def chefin(client, admin, anmelden):
    return anmelden(client, admin)


def test_liste_des_tages_mit_beitrag_und_rot(chefin, tafel):
    mitte, _, _ = tafel
    antwort = chefin.get(SEITE, {"datum": HEUTE.isoformat(), "stelle": mitte.pk})
    text = antwort.content.decode()
    assert antwort.status_code == 200
    assert "00001" in text and "00003" in text
    assert 'name="betrag_00001" value="1,50"' in text and "Probe, Eva" in text
    assert "Ausweis abgelaufen" in text
    # Die Kundennummer ist zum Kunden verlinkt (mit Recht kunden.ansehen)
    assert f'href="{reverse("kunden:haushalt", args=["00001"])}"' in text


def test_angehakte_nachtragen_mit_eigenem_betrag(chefin, tafel):
    mitte, _, hh = tafel
    antwort = chefin.post(SEITE, {
        "datum": GESTERN.isoformat(), "stelle": mitte.pk, "nummer": ["00001", "00002"],
        "betrag_00001": "1,50", "betrag_00002": "0",
    }, follow=True)  # fmt: skip
    assert "2 Abholungen am" in antwort.content.decode()
    a = Abholung.objects.get(haushalt=hh["00001"])
    assert a.datum == GESTERN and a.nachgetragen and a.ausgabestelle == mitte and a.uhrzeit is None
    assert Abholung.objects.get(haushalt=hh["00002"]).beitrag == D("0")
    s = kasse.summe(Buchung.objects.filter(datum=GESTERN, ausgabestelle=mitte))
    assert s["abholungen"] == 1 and s["beitraege_bar"] == D("1.50")
    hh["00001"].refresh_from_db()
    assert hh["00001"].letzter_besuch == GESTERN and hh["00001"].kontostand == D("0")
    # noch einmal abgeschickt: nichts doppelt
    chefin.post(SEITE, {"datum": GESTERN.isoformat(), "stelle": mitte.pk, "nummer": ["00001"]})
    assert Abholung.objects.filter(haushalt=hh["00001"]).count() == 1
    text = chefin.get(SEITE, {"datum": GESTERN.isoformat(), "stelle": mitte.pk}).content.decode()
    assert "schon eingetragen (nachgetragen)" in text


def test_einzeln_nachtragen_ohne_betrag_nimmt_beitrag(chefin, tafel):
    _, nord, hh = tafel
    chefin.post(SEITE, {"datum": HEUTE.isoformat(), "stelle": nord.pk, "einzeln": "1",
                        "kundennummer": "00002", "betrag": ""})  # fmt: skip
    a = Abholung.objects.get(haushalt=hh["00002"])
    assert a.beitrag == D("1.50") and a.ausgabestelle == nord
    antwort = chefin.post(SEITE, {"datum": HEUTE.isoformat(), "stelle": nord.pk, "einzeln": "1",
                                  "kundennummer": "99999"}, follow=True)  # fmt: skip
    assert "keinen Kunden mit dieser Nummer" in antwort.content.decode()


def test_admin_darf_alte_tage_und_rot(chefin, tafel):
    mitte, _, hh = tafel
    vor_monat = HEUTE - dt.timedelta(days=40)
    chefin.post(SEITE, {"datum": vor_monat.isoformat(), "stelle": mitte.pk,
                        "nummer": ["00003"], "betrag_00003": "2"})  # fmt: skip
    assert Abholung.objects.get(haushalt=hh["00003"]).datum == vor_monat


def test_ausgabe_nur_heute_und_gestern_und_nicht_rot(ausgabe, tafel):
    mitte, _, hh = tafel
    alt = (HEUTE - dt.timedelta(days=2)).isoformat()
    assert "ältere Tage" in ausgabe.get(SEITE, {"datum": alt, "stelle": mitte.pk}).content.decode()
    ausgabe.post(SEITE, {"datum": alt, "stelle": mitte.pk, "nummer": ["00001"]})
    assert not Abholung.objects.exists()
    text = ausgabe.get(SEITE, {"datum": GESTERN.isoformat(), "stelle": mitte.pk}).content.decode()
    assert 'value="00003" aria-label="00003 nachtragen" disabled' in text
    antwort = ausgabe.post(SEITE, {"datum": GESTERN.isoformat(), "stelle": mitte.pk,
                                   "nummer": ["00001", "00003"]}, follow=True)  # fmt: skip
    assert "trägt ein Admin" in antwort.content.decode()
    assert list(Abholung.objects.values_list("haushalt__kundennummer", flat=True)) == ["00001"]
    morgen = (HEUTE + dt.timedelta(days=1)).isoformat()
    ausgabe.post(SEITE, {"datum": morgen, "stelle": mitte.pk, "einzeln": "1",
                         "kundennummer": "00002"})  # fmt: skip
    assert Abholung.objects.count() == 1


def test_nur_mit_recht(client, admin, benutzer_mit_rolle, anmelden, tafel):
    c = anmelden(client, benutzer_mit_rolle("kiosk", "Kiosk"), zwei_faktor=False)
    assert c.get(SEITE).status_code == 403


# --- Nach einem Wechsel der Ausgabestelle: die Abholung zählt dort, wo der Kunde damals war ------


@pytest.fixture
def gewechselt(tafel):
    """Haushalt 00001 ist vor fünf Tagen von Mitte nach Nord gewechselt; Mitte ist geschlossen."""
    from apps.kunden.models import Gruppenzeit

    mitte, nord, haushalte = tafel
    alt = Kundengruppe.objects.get(name="A")
    neu = Kundengruppe.objects.create(name="N", ausgabestelle=nord, wochentage=ALLE_TAGE)
    tag = HEUTE - dt.timedelta(days=5)
    h = haushalte["00001"]
    Gruppenzeit.objects.create(kundennummer="00001", kundengruppe=alt, gruppe_name="A", bis=tag)
    Gruppenzeit.objects.create(kundennummer="00001", kundengruppe=neu, gruppe_name="N", von=tag)
    h.kundengruppe = neu
    h.save()
    return mitte, nord, h, tag


def test_nachgetragene_abholung_steht_an_der_stelle_von_damals(gewechselt):
    from apps.kunden import gruppen

    mitte, nord, h, tag = gewechselt
    vorher = Abholung.objects.create(haushalt=h, datum=tag - dt.timedelta(days=2))
    am_tag = Abholung.objects.create(haushalt=h, datum=tag)
    heute = Abholung.objects.create(haushalt=h, datum=HEUTE)
    assert vorher.ausgabestelle == mitte
    assert am_tag.ausgabestelle == nord and heute.ausgabestelle == nord
    # eine ausdrücklich gewählte Stelle bleibt
    assert Abholung.objects.create(haushalt=h, datum=tag - dt.timedelta(days=3),
                                   ausgabestelle=nord).ausgabestelle == nord  # fmt: skip
    # für den Import: dieselbe Auskunft aus den gesammelten Zeiten
    fruehere = gruppen.fruehere_stellen()
    assert gruppen.stelle_aus(fruehere, "00001", tag - dt.timedelta(days=2)) == mitte.pk
    assert gruppen.stelle_aus(fruehere, "00001", tag) is None
    assert gruppen.stelle_aus(fruehere, "00002", tag) is None


def test_liste_eines_frueheren_tags_nach_dem_stand_von_damals(chefin, gewechselt):
    mitte, nord, h, tag = gewechselt
    Kundengruppe.objects.filter(name="A").update(aktiv=False)  # Mitte ist geschlossen
    davor = tag - dt.timedelta(days=1)
    html = chefin.get(SEITE, {"datum": davor.isoformat(), "stelle": mitte.pk}).content.decode()
    assert "00001" in html and "A (damals)" in html
    # an der neuen Stelle stand der Haushalt an dem Tag noch nicht
    html = chefin.get(SEITE, {"datum": davor.isoformat(), "stelle": nord.pk}).content.decode()
    assert "00001" not in html
    # ab dem Wechsel schon
    html = chefin.get(SEITE, {"datum": tag.isoformat(), "stelle": nord.pk}).content.decode()
    assert "00001" in html
    chefin.post(SEITE, {"datum": davor.isoformat(), "stelle": mitte.pk, "nummer": ["00001"],
                        "betrag_00001": "2,00"})  # fmt: skip
    assert Abholung.objects.get(haushalt=h, datum=davor).ausgabestelle == mitte


def test_migration_stellt_uebernommene_abholungen_richtig(gewechselt):
    import importlib

    from django.apps import apps as django_apps

    mitte, nord, h, tag = gewechselt
    davor = tag - dt.timedelta(days=2)
    falsch = Abholung.objects.create(haushalt=h, datum=davor, ausgabestelle=nord)
    Buchung.objects.create(haushalt=h, kundennummer="00001", datum=davor, importiert=True,
                           art=Buchung.Art.ABHOLUNG, ausgabestelle=nord)  # fmt: skip
    am_einlass = Abholung.objects.create(haushalt=h, datum=davor - dt.timedelta(days=7),
                                         ausgabestelle=nord, erfasst_am=timezone.now())  # fmt: skip
    danach = Abholung.objects.create(haushalt=h, datum=tag, ausgabestelle=nord)
    modul = importlib.import_module("apps.kunden.migrations.0064_abholungen_alte_stelle")
    modul.berichtigen(django_apps, None)
    falsch.refresh_from_db()
    assert falsch.ausgabestelle == mitte
    assert Buchung.objects.get(datum=davor).ausgabestelle == mitte
    am_einlass.refresh_from_db()
    danach.refresh_from_db()
    assert am_einlass.ausgabestelle == nord and danach.ausgabestelle == nord


def test_admin_traegt_an_jeder_auch_lange_geschlossenen_stelle_nach(chefin, ausgabe_konto, tafel):
    mitte, nord, haushalte = tafel
    alt = Ausgabestelle.objects.create(name="Altstadt", aktiv=False,
                                       schliesst_am=HEUTE - dt.timedelta(days=400))  # fmt: skip
    tag = HEUTE - dt.timedelta(days=420)
    html = chefin.get(SEITE, {"datum": tag.isoformat(), "stelle": alt.pk}).content.decode()
    assert "Altstadt (geschlossen)" in html
    chefin.post(SEITE, {"datum": tag.isoformat(), "stelle": alt.pk, "einzeln": "1",
                        "kundennummer": "00002", "betrag": "1,00"})  # fmt: skip
    assert Abholung.objects.get(haushalt=haushalte["00002"], datum=tag).ausgabestelle == alt
    # ohne das Recht für alle Tage steht die lange geschlossene Stelle nicht zur Wahl
    assert "Altstadt" not in ausgabe_konto.get(SEITE).content.decode()


@pytest.fixture
def ausgabe_konto(admin, benutzer_mit_rolle, anmelden):
    from django.test import Client

    return anmelden(Client(), benutzer_mit_rolle("theke2", "Ausgabestelle"))
