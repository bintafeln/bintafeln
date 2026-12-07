"""Konten der Ausgabestellen für Einlass-Tablets (ADR 0059). Alle Daten sind erfunden."""

import time

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.konten import rollen, zwei_faktor
from apps.konten.middleware import StellenKontoMiddleware
from apps.kunden.models import Ausgabestelle, Haushalt, Kundengruppe

pytestmark = pytest.mark.django_db
ANMELDEN = reverse("konten:anmelden")
PW = "Drei-Woerter-Tafel-2026"


@pytest.fixture
def mitte():
    s = Ausgabestelle.objects.create(name="Carnaper Tisch", strasse="Weg 1", plz="1",
                                     ort="Musterstadt")  # fmt: skip
    nord = Ausgabestelle.objects.create(name="Nord")
    Haushalt.objects.create(kundennummer="101", kundengruppe=Kundengruppe.objects.create(
        name="Mo", ausgabestelle=s, wochentage="Mo"))  # fmt: skip
    Haushalt.objects.create(kundennummer="201", kundengruppe=Kundengruppe.objects.create(
        name="Nord Mo", ausgabestelle=nord, wochentage="Mo"))  # fmt: skip
    return s


def konto_anlegen(admin_client, stelle, passwort=PW):
    return admin_client.post(reverse("konten:stelle", args=[stelle.pk]),
                             {"passwort1": passwort, "passwort2": passwort})  # fmt: skip


def test_anlegen_und_anmelden_mit_namen(admin_client, mitte):
    assert "kein Konto" in admin_client.get(reverse("konten:stellen")).content.decode()
    antwort = konto_anlegen(admin_client, mitte)
    assert antwort.status_code == 302
    konto = get_user_model().objects.get(stelle=mitte)
    assert konto.username == f"ausgabestelle-{mitte.pk}" and konto.first_name == "Carnaper Tisch"
    assert list(konto.groups.values_list("name", flat=True)) == [rollen.AUSGABESTELLE]
    assert list(konto.ausgabestellen.all()) == [mitte]
    assert not zwei_faktor.ist_pflicht(konto)  # Rolle Ausgabestelle hat sonst Pflicht
    seite = admin_client.get(reverse("konten:stelle", args=[mitte.pk])).content.decode()
    assert "Anmelden mit" in seite and "Passwort ändern" in seite
    # Tablet: Name der Ausgabestelle (Groß/Klein egal) und Passwort, kein Code
    tablet = Client()
    antwort = tablet.post(ANMELDEN, {"username": "carnaper tisch", "password": PW})
    assert antwort.status_code == 302 and antwort.url == "/"
    start = tablet.get("/")
    assert start.status_code == 200 and "stellen_konto.js" in start.content.decode()
    # Keine Auskunft nach Art. 15 für das Konto einer Ausgabestelle (gehört keiner Person)
    assert "Meine Daten" not in tablet.get(reverse("konten:mein_konto")).content.decode()
    assert tablet.get(reverse("konten:meine_auskunft")).status_code == 404
    assert "Meine Daten" in admin_client.get(reverse("konten:mein_konto")).content.decode()
    liste = tablet.get(reverse("kunden:uebersicht"), {"tag": ""})
    assert [h.kundennummer for h in liste.context["seite"].object_list] == ["101"]
    # In der Liste der Mitarbeitenden steht das Konto nicht; dessen Seite führt zur Stelle
    assert (
        "ausgabestelle-" not in admin_client.get(reverse("konten:mitarbeitende")).content.decode()
    )
    antwort = admin_client.get(reverse("konten:mitarbeiter", args=[konto.pk]))
    assert antwort.url == reverse("konten:stelle", args=[mitte.pk])


def test_passwort_fehler(admin_client, mitte):
    daten = {"passwort1": PW, "passwort2": PW + "x"}
    seite = admin_client.post(reverse("konten:stelle", args=[mitte.pk]), daten).content.decode()
    assert "stimmen nicht überein" in seite
    assert not get_user_model().objects.filter(stelle=mitte).exists()


def test_passwort_ohne_regeln(admin_client, mitte):
    """Das Passwort eines Ausgabestellen-Kontos legt der Admin frei fest – auch kurz oder dem
    Namen der Ausgabestelle ähnlich."""
    konto_anlegen(admin_client, mitte, "123")
    konto = get_user_model().objects.get(stelle=mitte)
    assert konto.check_password("123")
    konto_anlegen(admin_client, mitte, "Carnaper.Tisch")  # wie der Name der Ausgabestelle
    konto.refresh_from_db()
    assert konto.check_password("Carnaper.Tisch")


def test_sperren_und_entsperren(admin_client, mitte):
    konto_anlegen(admin_client, mitte)
    url = reverse("konten:stelle", args=[mitte.pk])
    admin_client.post(url, {"aktion": "sperren"})
    konto = get_user_model().objects.get(stelle=mitte)
    assert not konto.is_active
    assert "gesperrt" in admin_client.get(reverse("konten:stellen")).content.decode()
    assert (
        Client().post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW}).status_code == 200
    )
    admin_client.post(url, {"aktion": "entsperren"})
    konto.refresh_from_db()
    assert konto.is_active


def test_sperren_ohne_konto_verboten(admin_client, mitte):
    url = reverse("konten:stelle", args=[mitte.pk])
    assert admin_client.post(url, {"aktion": "sperren"}).status_code == 403


def test_abmeldung_nach_30_minuten(admin_client, mitte):
    konto_anlegen(admin_client, mitte)
    tablet = Client()
    tablet.post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW})
    assert tablet.get("/").status_code == 200
    sitzung = tablet.session
    sitzung[StellenKontoMiddleware.SCHLUESSEL] = time.time() - 31 * 60
    sitzung.save()
    antwort = tablet.get("/", follow=True)
    assert antwort.redirect_chain[-1][0] == ANMELDEN
    assert "30 Minuten ohne Eingabe" in antwort.content.decode()
    assert "_auth_user_id" not in tablet.session


def _tablet_vor(admin_client, mitte, minuten):
    konto_anlegen(admin_client, mitte)
    tablet = Client()
    tablet.post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW})
    sitzung = tablet.session
    vorher = time.time() - minuten * 60
    sitzung[StellenKontoMiddleware.SCHLUESSEL] = vorher
    sitzung.save()
    return tablet, vorher


def _zuletzt(tablet):
    return tablet.session[StellenKontoMiddleware.SCHLUESSEL]


def test_abfragen_im_hintergrund_halten_die_anmeldung_nicht(admin_client, mitte):
    """Zähler im Menü, Post und Fortschritt fragen alle 30–60 s nach – das ist keine Eingabe."""
    tablet, vorher = _tablet_vor(admin_client, mitte, 20)
    assert tablet.get(reverse("core:menue_zahlen"), HTTP_HX_REQUEST="true").status_code == 200
    tablet.get(reverse("core:menue_zahlen"), HTTP_SEC_FETCH_DEST="empty")  # fetch()
    tablet.get("/?_still=1")  # Neuladen nach Ablauf durch stellen_konto.js
    assert _zuletzt(tablet) == vorher
    # nach Ablauf meldet auch die nächste Hintergrund-Abfrage ab
    sitzung = tablet.session
    sitzung[StellenKontoMiddleware.SCHLUESSEL] = time.time() - 31 * 60
    sitzung.save()
    antwort = tablet.get(reverse("core:menue_zahlen"), HTTP_HX_REQUEST="true")
    assert antwort["HX-Redirect"].startswith(ANMELDEN)
    assert "_auth_user_id" not in tablet.session


@pytest.mark.parametrize("anfrage", ["seite", "htmx_von_hand", "formular"])
def test_eingaben_starten_die_zeit_neu(admin_client, mitte, anfrage):
    tablet, vorher = _tablet_vor(admin_client, mitte, 20)
    if anfrage == "seite":
        tablet.get("/", HTTP_SEC_FETCH_DEST="document")
    elif anfrage == "htmx_von_hand":  # Suche, Klick: stellen_konto.js setzt X-Eingabe
        tablet.get(reverse("core:menue_zahlen"), HTTP_HX_REQUEST="true", HTTP_X_EINGABE="1")
    else:
        tablet.post(reverse("konten:mein_konto"), {})
    assert _zuletzt(tablet) > vorher + 19 * 60


def test_sperre_nach_fehlversuchen(admin, mitte, admin_client):
    konto_anlegen(admin_client, mitte)
    c = Client()
    for _ in range(5):
        assert "falsch" in c.post(ANMELDEN, {"username": "Carnaper Tisch",
                                             "password": "falsch"}).content.decode()  # fmt: skip
    seite = c.post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW}).content.decode()
    assert "Zu viele falsche Versuche" in seite


def test_nur_fuer_verwalter(admin, benutzer_mit_rolle, anmelden, mitte):
    c = anmelden(Client(), benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert c.get(reverse("konten:stellen")).status_code == 403
    assert c.get(reverse("konten:stelle", args=[mitte.pk])).status_code == 403


def test_zwei_faktor_nur_mit_freigabe(admin_client, mitte):
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from apps.konten.models import AnmeldeEinstellungen
    from tests.test_zwei_faktor import einrichten

    konto_anlegen(admin_client, mitte)
    konto = get_user_model().objects.get(stelle=mitte)
    tablet = Client()
    tablet.post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW})
    assert "Zwei-Faktor" not in tablet.get(reverse("konten:mein_konto")).content.decode()
    assert tablet.get(reverse("konten:zwei_faktor_einrichten")).status_code == 404
    # freigeschaltet: sichtbar und einrichtbar (aber keine Pflicht)
    url = reverse("konten:anmelde_einstellungen")
    admin_client.post(url, {"vertrauen_tage": "0", "stellen_zwei_faktor": "on",
                            "protokoll_tage": "90", "fehlversuche": "5", "schmuck_prozent": 25,
                            "sperre_minuten": "15"})  # fmt: skip
    assert AnmeldeEinstellungen.laden().stellen_zwei_faktor
    assert "Zwei-Faktor" in tablet.get(reverse("konten:mein_konto")).content.decode()
    einrichten(tablet, konto)
    assert TOTPDevice.objects.filter(user=konto).exists()
    # wieder aus: Geräte entfernt, Anmeldung mit Name und Passwort klappt ohne Code
    antwort = admin_client.post(
        url,
        {"vertrauen_tage": "0", "protokoll_tage": "90", "fehlversuche": "5",
         "sperre_minuten": "15", "schmuck_prozent": "25"},
        follow=True,
    )  # fmt: skip
    assert "Zwei-Faktor bei den Konten der Ausgabestellen entfernt" in antwort.content.decode()
    assert not TOTPDevice.objects.filter(user=konto).exists()
    neu = Client()
    antwort = neu.post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW})
    assert antwort.status_code == 302 and antwort.url == "/"
    # Für andere Konten ändert die Freigabe nichts
    assert "Zwei-Faktor" in admin_client.get(reverse("konten:mein_konto")).content.decode()


def test_ausgabestellen_konto_ohne_pin_passwort_benachrichtigungen(admin_client, mitte):
    """Ein Ausgabestellen-Konto ist keine Person: keine PIN, kein eigenes Passwort, keine
    Benachrichtigungen (sie bekommt keine)."""
    from apps.aushang import pin

    konto_anlegen(admin_client, mitte)
    konto = get_user_model().objects.get(stelle=mitte)
    tablet = Client()
    tablet.post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW})
    seite = tablet.get(reverse("konten:mein_konto")).content.decode()
    assert "Passwort ändern" not in seite
    assert "Benachrichtigungen" not in seite
    assert "PIN" not in seite
    # Die Seiten sind auch direkt nicht erreichbar
    assert tablet.get(reverse("konten:passwort_aendern")).status_code == 404
    assert tablet.get(reverse("konten:benachrichtigungen")).status_code == 404
    assert tablet.get(reverse("aushang:meine_pin")).status_code == 404
    # Selbst eine (etwa aus Altbestand) gesetzte PIN taucht in der Monitor-Auswahl nicht auf
    pin.setzen(konto, "482915")
    assert konto.pk not in pin.mit_pin()
    # Beim Admin (einer Person) sind die Kacheln dagegen da
    admin_seite = admin_client.get(reverse("konten:mein_konto")).content.decode()
    assert "Passwort ändern" in admin_seite and "Benachrichtigungen" in admin_seite


def test_dienstplan_nur_wenn_admin_fuer_stelle_einschaltet(admin_client, mitte):
    """Das Tablet-Konto sieht den Dienstplan nur, wenn ein Admin ihn für diese Ausgabestelle
    einschaltet (ADR 0059)."""
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = ["dienstplan"]
    t.save()
    konto_anlegen(admin_client, mitte)
    tablet = Client()
    tablet.post(ANMELDEN, {"username": "Carnaper Tisch", "password": PW})
    plan = reverse("dienstplan:plan")
    # Standard: nicht im Menü und nicht erreichbar
    assert "Dienstplan der Verteilung" not in tablet.get(reverse("core:start")).content.decode()
    assert tablet.get(plan).status_code == 403
    # Admin schaltet ihn für diese Ausgabestelle ein
    admin_client.post(reverse("konten:stelle", args=[mitte.pk]), {"aktion": "dienstplan_an"})
    mitte.refresh_from_db()
    assert mitte.dienstplan_sichtbar
    # Jetzt sichtbar und erreichbar
    assert "Dienstplan der Verteilung" in tablet.get(reverse("core:start")).content.decode()
    assert tablet.get(plan).status_code == 200
    # Und wieder ausschaltbar
    admin_client.post(reverse("konten:stelle", args=[mitte.pk]), {"aktion": "dienstplan_aus"})
    assert tablet.get(plan).status_code == 403


def test_rollen_unter_mein_konto_nicht_auf_der_startseite(admin_client):
    start = admin_client.get(reverse("core:start")).content.decode()
    assert "Ihre Rollen" not in start and "keine Rolle zugeordnet" not in start
    konto = admin_client.get(reverse("konten:mein_konto")).content.decode()
    assert "Ihre Rollen" in konto and '<span class="marke-rolle">Admin</span>' in konto


def test_anmeldung_trotz_leerzeichen_nach_punkt(admin_client):
    """Am iPad macht die Autokorrektur aus „St.Probe“ oft „St. Probe“ – die Anmeldung klappt
    trotzdem; Personen-Benutzernamen mit Punkt ebenso."""
    stelle = Ausgabestelle.objects.create(name="St.Probe")
    konto_anlegen(admin_client, stelle, "eins.zwei.drei")
    for name in ("St.Probe", "St. Probe", "st . probe"):
        antwort = Client().post(reverse("konten:anmelden"),
                                {"username": name, "password": "eins.zwei.drei"})  # fmt: skip
        assert antwort.status_code == 302, name
    get_user_model().objects.create_user(username="erika.muster", password="Ein.langes.Wort9")
    daten = {"username": "erika. muster", "password": "Ein.langes.Wort9"}
    antwort = Client().post(reverse("konten:anmelden"), daten)
    assert antwort.status_code == 302
    seite = Client().get(reverse("konten:anmelden")).content.decode()
    assert 'autocapitalize="none"' in seite and 'autocorrect="off"' in seite


def test_hinweis_bei_leerzeichen_im_passwort(admin_client, mitte):
    """Leerzeichen im Passwort sieht man nicht: beim Festlegen abgelehnt, bei der Anmeldung
    erklärt."""
    seite = konto_anlegen(admin_client, mitte, "eins. zwei").content.decode()
    assert "enthält ein Leerzeichen" in seite
    assert not get_user_model().objects.filter(stelle=mitte).exists()
    konto_anlegen(admin_client, mitte, "eins.zwei")
    daten = {"username": mitte.name, "password": "eins. zwei"}
    seite = Client().post(reverse("konten:anmelden"), daten).content.decode()
    assert "Leerzeichen" in seite and "falsch" in seite


def test_personen_passwort_ohne_leerzeichen():
    from django.contrib.auth import password_validation
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError, match="Leerzeichen"):
        password_validation.validate_password("Sehr.langes Passwort42")
    password_validation.validate_password("Sehr.langes.Passwort42")
