import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.konten import rollen
from apps.kunden.models import (
    Abholung,
    Ausgabestelle,
    Ausnahme,
    Bemerkung,
    Haushalt,
    KundenEinstellungen,
    Kundengruppe,
    Person,
    Sperre,
    Zugriff,
    Zusatzfeld,
    abgelaufene_zugriffe_loeschen,
    fristen_anwenden,
)

pytestmark = pytest.mark.django_db

LISTE = reverse("kunden:uebersicht")
ZUGRIFFE = reverse("kunden:zugriffe")


def detail(nummer):
    return reverse("kunden:haushalt", args=[nummer])


@pytest.fixture
def als(client, admin, benutzer_mit_rolle, anmelden):
    def anmelden_als(rolle):
        return anmelden(client, benutzer_mit_rolle(rolle.lower(), rolle))

    return anmelden_als


@pytest.fixture
def bestand():
    """Zwei erfundene Haushalte mit allem, was die Detailseite zeigen kann."""
    heute = timezone.localdate()
    stelle = Ausgabestelle.objects.create(name="Ausgabestelle Mitte")
    gruppe = Kundengruppe.objects.create(kuerzel="MO1", name="Montag früh", ausgabestelle=stelle)
    andere = Kundengruppe.objects.create(kuerzel="DI1", name="Dienstag")
    Zusatzfeld.objects.create(
        schluessel="schwerbehindert",
        bezeichnung="Schwerbehindert",
        gilt_fuer=Zusatzfeld.GiltFuer.PERSON,
        typ=Zusatzfeld.Typ.JA_NEIN,
        besondere_kategorie=True,
    )
    Zusatzfeld.objects.create(
        schluessel="hinweis",
        bezeichnung="Hinweis Haushalt",
        gilt_fuer=Zusatzfeld.GiltFuer.HAUSHALT,
        typ=Zusatzfeld.Typ.TEXT,
    )
    h = Haushalt.objects.create(
        kundennummer="1001",
        kundengruppe=gruppe,
        ausweis_gueltig_bis=heute - dt.timedelta(days=1),
        strasse="Musterweg 1",
        plz="12345",
        ort="Musterstadt",
        telefon="0000 111111",
        kontostand=Decimal("1.50"),
        zusatz={"hinweis": "bringt eigene Taschen"},
    )
    Person.objects.create(
        haushalt=h,
        ist_hauptperson=True,
        vorname="Erika",
        nachname="Mustermann",
        geburtsdatum=dt.date(1968, 3, 12),
        zusatz={"schwerbehindert": True},
    )
    Person.objects.create(
        haushalt=h, vorname="Kim", nachname="Mustermann", geburtsdatum=dt.date(2015, 1, 1)
    )
    h.abholer.create(vorname="Max", nachname="Beispiel", eigene_kundennummer="1002")
    Sperre.objects.create(haushalt=h, von=heute - dt.timedelta(days=3), begruendung="aktiv")
    Sperre.objects.create(
        haushalt=h, von=dt.date(2020, 1, 1), bis=dt.date(2020, 2, 1), begruendung="Alte Sperre"
    )
    Ausnahme.objects.create(haushalt=h, datum=heute, begruendung="Arzttermin")
    Bemerkung.objects.create(haushalt=h, datum=heute, text="Interne Notiz")
    for tage in range(8):
        Abholung.objects.create(
            haushalt=h,
            datum=heute - dt.timedelta(days=7 * tage),
            uhrzeit=dt.time(12, 30),
            beitrag=Decimal("2.00"),
            ausgabestelle=stelle,
            eingetragen_von="Ausgabe Musterstadt",
        )
    zweiter = Haushalt.objects.create(kundennummer="1002", kundengruppe=andere, status="pausiert")
    Person.objects.create(
        haushalt=zweiter, ist_hauptperson=True, vorname="Max", nachname="Beispiel"
    )
    return h


# --- Rechte und Menü ----------------------------------------------------------------------


def test_kiosk_hat_keinen_zugriff(als, bestand):
    client = als(rollen.KIOSK)
    assert client.get(LISTE).status_code == 403
    assert client.get(detail("1001")).status_code == 403
    assert "Kunden einsehen</a>" not in client.get("/").content.decode()


def test_ausgabe_sieht_liste_aber_nicht_import(als, bestand):
    client = als(rollen.AUSGABESTELLE)
    start = client.get("/").content.decode()
    # nur einmal im Menü: als Kundenliste der Ausgabestelle, nicht noch unter „Kunden“
    assert "Kundenliste</a>" in start and "Kunden einsehen" not in start
    inhalt = client.get(LISTE).content.decode()
    assert ">Mustermann</a>" in inhalt and ">Erika</a>" in inhalt
    assert "Neuen Stand importieren" not in inhalt


@pytest.mark.parametrize("rolle", [rollen.BUERO, rollen.AUSGABESTELLE])
def test_zugriffsprotokoll_nur_admin(als, rolle):
    assert als(rolle).get(ZUGRIFFE).status_code == 403


# --- Liste und Suche ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("parameter", "erwartet"),
    [
        ({}, {"1001", "1002"}),
        ({"q": "erika muster"}, {"1001"}),
        ({"q": "100"}, {"1001", "1002"}),
        ({"q": "Kim"}, {"1001"}),
        ({"q": "niemand"}, set()),
        ({"status": "pausiert"}, {"1002"}),
        ({"status": "unbekannt"}, {"1001", "1002"}),
        ({"gruppe": "x"}, {"1001", "1002"}),
        ({"merkmal": "schwerbehindert"}, {"1001"}),
        ({"merkmal": "schwerbehindert"}, {"1001"}),
        ({"merkmal": "gibtsnicht"}, {"1001", "1002"}),
    ],
)
def test_suche_und_filter(admin_client, bestand, parameter, erwartet):
    antwort = admin_client.get(LISTE, parameter)
    assert antwort.status_code == 200
    gefunden = {h.kundennummer for h in antwort.context["seite"]}
    assert gefunden == erwartet


def test_filter_kundengruppe(admin_client, bestand, gruppe_behalten):
    antwort = admin_client.get(LISTE, {"gruppe": bestand.kundengruppe.pk})
    assert [h.kundennummer for h in antwort.context["seite"]] == ["1001"]


def test_merkmal_filter_sichtbar_fuer_admin(admin_client, bestand):
    seite = admin_client.get(LISTE).content.decode()
    assert 'name="merkmal"' in seite and "Schwerbehindert" in seite


def test_merkmal_filter_nur_mit_art9_recht(als, bestand):
    c = als(rollen.AUSGABESTELLE)  # ohne das Recht „Angaben der besonderen Kategorie“
    assert 'name="merkmal"' not in c.get(LISTE).content.decode()
    ohne = {h.kundennummer for h in c.get(LISTE).context["seite"]}
    mit = {h.kundennummer for h in c.get(LISTE, {"merkmal": "schwerbehindert"}).context["seite"]}
    assert mit == ohne and len(ohne) >= 1  # Filter wird ohne Recht ignoriert


def test_genaue_kundennummer_oeffnet_haushalt(admin_client, bestand):
    antwort = admin_client.get(LISTE, {"q": "1001"})
    assert antwort.status_code == 302 and antwort.url == detail("1001")


def test_htmx_liefert_nur_die_liste(admin_client, bestand):
    antwort = admin_client.get(
        LISTE, {"q": "1001"}, HTTP_HX_REQUEST="true", HTTP_HX_TARGET="kunden-liste"
    )
    assert antwort.status_code == 200
    inhalt = antwort.content.decode()
    assert "<h1>" not in inhalt and ">Mustermann</a>" in inhalt


def test_liste_blaettert(admin_client):
    Haushalt.objects.bulk_create(Haushalt(kundennummer=f"{n:04d}") for n in range(55))
    inhalt = admin_client.get(LISTE).content.decode()  # Vorgabe: 25 je Seite
    assert "Seite 1 von 3" in inhalt and "55 Haushalte" in inhalt
    assert "⬇ Herunterladen" in inhalt  # Export-Aufklapper oben rechts
    assert '<option value="25" selected>25 je Seite</option>' in inhalt
    seite = admin_client.get(LISTE, {"seite": 2, "anzahl": "50"}).content.decode()
    assert "Seite 2 von 2" in seite and "anzahl=50" in seite  # Wahl bleibt beim Blättern
    assert "Seite 1 von" not in admin_client.get(LISTE, {"anzahl": "100"}).content.decode()
    alle = admin_client.get(LISTE, {"anzahl": "alle"})
    assert len(alle.context["zeilen"]) == 55 and "Seite 1 von" not in alle.content.decode()
    # Die zuletzt gewählte Zahl ist je Person gemerkt und gilt beim nächsten Aufruf wieder –
    # auch ohne ?anzahl= in der Adresse (hier zuletzt „alle“).
    assert len(admin_client.get(LISTE).context["zeilen"]) == 55
    # Ein ungültiger Wert ändert die gemerkte Wahl nicht.
    assert admin_client.get(LISTE, {"anzahl": "7"}).context["seite"].paginator.per_page >= 55


def test_zeilen_je_person_und_liste_uebergreifend_gemerkt(admin_client, admin):
    # Die gewählte Zeilenzahl merkt sich bintafeln je Person und wendet sie auch in anderen
    # Listen wieder an (eigener Nummernkreis-unabhängig; ADR-Notiz Zeilen je Seite).
    admin_client.get(reverse("antraege:liste"), {"zeilen": "100"})
    admin.refresh_from_db()
    assert admin.liste_zeilen == "100"
    # gilt auch in der Kundenliste, ohne ?anzahl= in der Adresse
    assert admin_client.get(LISTE).context["seite"].paginator.per_page == 100


def test_liste_kennzeichnet_abgelaufenen_ausweis(admin_client, bestand):
    inhalt = admin_client.get(LISTE).content.decode()
    assert '<span class="marke-warnung">pausiert</span>' in inhalt
    assert f'<span class="marke-warnung">{bestand.ausweis_gueltig_bis:%d.%m.%Y}</span>' in inhalt


# --- Detailansicht ------------------------------------------------------------------------


def test_buero_sieht_alles_und_zugriff_wird_protokolliert(als, bestand):
    client = als(rollen.BUERO)
    inhalt = client.get(detail("1001")).content.decode()
    for text in (
        "Musterweg 1",
        "0000 111111",
        "1,50 €",
        "Interne Notiz",
        "Max Beispiel",
        "Alte Sperre",
        "Arzttermin",
        "Schwerbehindert: ja",
        "bringt eigene Taschen",
        "Ausweis abgelaufen",
        "Gesperrt seit",
        "1 Erwachsene, 1 Kind",
    ):
        assert text in inhalt, text
    assert inhalt.count("Ausgabe Musterstadt") == 8
    assert "gespeicherten Abholungen" not in inhalt  # alle 8 sichtbar
    zugriff = Zugriff.objects.get()
    assert (zugriff.benutzername, zugriff.kundennummer) == ("büro", "1001")
    assert zugriff.besondere_kategorie is True
    assert "Zugriffe auf diesen Haushalt" not in inhalt


def test_ausgabe_sieht_nur_das_noetige(als, bestand, recht_nehmen):
    recht_nehmen(rollen.AUSGABESTELLE, "einlass.nutzen")  # sonst geht es gleich zum Einlass
    client = als(rollen.AUSGABESTELLE)
    inhalt = client.get(detail("1001")).content.decode()
    for text in (
        "Musterweg 1",
        "0000 111111",
        "Interne Notiz",
        "Alte Sperre",
        "Arzttermin",  # Ausnahmen
        "Schwerbehindert",
    ):
        assert text not in inhalt, text
    assert "bringt eigene Taschen" in inhalt and "Gesperrt seit" in inhalt
    # Hauptperson und Abholberechtigte mit Geburtsdatum, Kontostand, Karte, Notizen
    assert "12.03.1968" in inhalt and "Max Beispiel" in inhalt and "Abholberechtigt" in inhalt
    assert "1,50 €" in inhalt and "Karte gültig bis" in inhalt and "Eigene Notiz" in inhalt
    assert "Kim Mustermann" in inhalt and "01.01.2015" in inhalt and "Erwachsene" in inhalt
    assert "5 von 8 gespeicherten Abholungen" in inhalt
    assert Zugriff.objects.get().besondere_kategorie is False


def test_ausgabe_mit_freigabe_fuer_besondere_kategorie(als, bestand, recht_geben, recht_nehmen):
    recht_geben(rollen.AUSGABESTELLE, "kunden.besondere_kategorie")
    recht_nehmen(rollen.AUSGABESTELLE, "einlass.nutzen")
    inhalt = als(rollen.AUSGABESTELLE).get(detail("1001")).content.decode()
    assert "Schwerbehindert: ja" in inhalt
    assert Zugriff.objects.get().besondere_kategorie is True


def test_ausgabestelle_geht_gleich_zum_einlass(als, bestand, admin, anmelden):
    from django.test import Client

    ausgabe = als(rollen.AUSGABESTELLE)
    antwort = ausgabe.get(detail("1001"))
    assert antwort.url == "/ausgabe/?nummer=1001"
    # Der Link „Alle Angaben zum Haushalt“ am Einlass führte nur im Kreis: nicht anzeigen
    assert "Alle Angaben zum Haushalt" not in ausgabe.get(antwort.url).content.decode()
    verwaltung = anmelden(Client(), admin)
    assert verwaltung.get(detail("1001")).status_code == 200  # Verwaltung: Haushaltsseite
    assert "Alle Angaben zum Haushalt" in verwaltung.get(antwort.url).content.decode()


def test_abgeschaltete_felder_werden_nicht_angezeigt(admin_client, bestand):
    e = KundenEinstellungen.laden()
    e.telefon_erfassen = False
    e.save()
    inhalt = admin_client.get(detail("1001")).content.decode()
    assert "0000 111111" not in inhalt
    assert "Zugriffe auf diesen Haushalt" in inhalt


def test_haushalt_ohne_besondere_angaben(admin_client):
    h = Haushalt.objects.create(kundennummer="AB/7")
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Alex", nachname="Probe")
    antwort = admin_client.get(detail("AB/7"))
    assert antwort.status_code == 200
    inhalt = antwort.content.decode()
    assert "Keine Sperren." in inhalt and "Keine Abholungen." in inhalt
    assert "Ausweis abgelaufen" not in inhalt
    assert Zugriff.objects.get().besondere_kategorie is False


def test_unbekannte_kundennummer(admin_client):
    assert admin_client.get(detail("999")).status_code == 404
    assert not Zugriff.objects.exists()


# --- Zugriffsprotokoll --------------------------------------------------------------------


def test_zugriffsprotokoll_filtern(admin_client, bestand):
    Zugriff.objects.create(benutzername="büro", kundennummer="1001")
    Zugriff.objects.create(benutzername="ausgabe", kundennummer="1002")
    alle = admin_client.get(ZUGRIFFE)
    assert len(alle.context["seite"]) == 2 and "nach 365 Tagen" in alle.content.decode()
    nach_nummer = admin_client.get(ZUGRIFFE, {"kundennummer": "1002"}).context["seite"]
    assert [z.benutzername for z in nach_nummer] == ["ausgabe"]
    nach_name = admin_client.get(ZUGRIFFE, {"benutzer": "BÜRO"}).context["seite"]
    assert [z.kundennummer for z in nach_name] == ["1001"]


def test_zugriffsprotokoll_verlinkt(admin_client, admin, bestand):
    # Kundennummer verlinkt zum Haushalt, der Benutzername zum Mitarbeiter-Profil.
    h = Haushalt.objects.first()
    Zugriff.objects.create(benutzername=admin.username, kundennummer=h.kundennummer)
    seite = admin_client.get(ZUGRIFFE).content.decode()
    assert reverse("kunden:haushalt", args=[h.kundennummer]) in seite
    assert reverse("konten:mitarbeiter", args=[admin.pk]) in seite


def test_zugriffe_nach_frist_geloescht():
    alt = Zugriff.objects.create(benutzername="x", kundennummer="1")
    Zugriff.objects.filter(pk=alt.pk).update(zeitpunkt=timezone.now() - dt.timedelta(days=366))
    Zugriff.objects.create(benutzername="x", kundennummer="2")
    assert abgelaufene_zugriffe_loeschen() == 1
    assert list(Zugriff.objects.values_list("kundennummer", flat=True)) == ["2"]
    assert fristen_anwenden() == 0
    assert str(Zugriff.objects.get()) == "Zugriff auf 2 durch x"


# --- Anzeige von Zusatzfeldern ------------------------------------------------------------


@pytest.mark.parametrize(
    ("typ", "wert", "anzeige"),
    [
        (Zusatzfeld.Typ.JA_NEIN, True, "ja"),
        (Zusatzfeld.Typ.JA_NEIN, False, "nein"),
        (Zusatzfeld.Typ.JA_NEIN, None, ""),
        (Zusatzfeld.Typ.DATUM, "2026-05-04", "04.05.2026"),
        (Zusatzfeld.Typ.DATUM, "kaputt", "kaputt"),
        (Zusatzfeld.Typ.TEXT, "", ""),
        (Zusatzfeld.Typ.AUSWAHL, "vegetarisch", "vegetarisch"),
    ],
)
def test_wert_anzeigen(typ, wert, anzeige):
    assert Zusatzfeld(typ=typ).wert_anzeigen(wert) == anzeige


def test_zuletzt_aufgenommen(admin_client):
    """„Kunden → Zuletzt aufgenommen“: nur in bintafeln aufgenommene Haushalte, jüngster zuerst."""
    from django.utils import timezone

    from apps.kunden.models import Haushalt, Person

    jetzt = timezone.now()
    for nummer, name, wann in (("7101", "Alt", jetzt - dt.timedelta(days=5)),
                               ("7102", "Neu", jetzt), ("7103", "Import", None)):  # fmt: skip
        h = Haushalt.objects.create(kundennummer=nummer, aufgenommen_am=wann)
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname=name)
    seite = admin_client.get(reverse("kunden:zuletzt_aufgenommen")).content.decode()
    assert "7101" in seite and "7102" in seite and "7103" not in seite
    assert seite.index("7102") < seite.index("7101")
    assert reverse("kunden:zuletzt_aufgenommen") in admin_client.get("/").content.decode()  # Menü


def test_zuletzt_aufgenommen_mit_zeitraum(admin_client):
    """Ohne Angabe die letzten 50; mit Zeitraum alle aus dieser Zeit, seitenweise."""
    from django.utils import timezone

    from apps.kunden.models import Haushalt

    # mittags, damit „vor n Tagen“ auch spät abends und über die Zeitumstellung hinweg auf den
    # gemeinten Kalendertag fällt
    url, jetzt = reverse("kunden:zuletzt_aufgenommen"), timezone.localtime().replace(hour=12)
    heute = timezone.localdate()
    Haushalt.objects.bulk_create(
        Haushalt(kundennummer=f"8{nr:03d}", aufgenommen_am=jetzt - dt.timedelta(days=nr))
        for nr in range(120)
    )
    ohne = admin_client.get(url)
    assert len(ohne.context["zeilen"]) == 50 and ohne.context["seite"] is None
    assert "die letzten 50" in ohne.content.decode() and 'type="date"' in ohne.content.decode()
    # letzte 30 Tage: genau diese, mit Anzahl
    von = f"{heute - dt.timedelta(days=29):%Y-%m-%d}"
    antwort = admin_client.get(url, {"von": von, "bis": f"{heute:%Y-%m-%d}"})
    assert antwort.context["gesamt"] == 30 and len(antwort.context["zeilen"]) == 30
    assert "30 Haushalte" in antwort.content.decode()
    assert f'href="?von={von}&amp;bis={heute:%Y-%m-%d}"' in antwort.content.decode()  # Schnellwahl
    # nur „von“: alles seither, mehr als eine Seite
    alt = f"{heute - dt.timedelta(days=99):%Y-%m-%d}"
    antwort = admin_client.get(url, {"von": alt})
    assert antwort.context["gesamt"] == 100 and len(antwort.context["zeilen"]) == 50
    zweite = admin_client.get(url, {"von": alt, "seite": 2})
    assert len(zweite.context["zeilen"]) == 50
    assert {z["h"].pk for z in zweite.context["zeilen"]}.isdisjoint(
        {z["h"].pk for z in antwort.context["zeilen"]}
    )
    # nur „bis“, vertauschte Angaben, Unsinn, leerer Zeitraum
    bis = f"{heute - dt.timedelta(days=110):%Y-%m-%d}"
    assert admin_client.get(url, {"bis": bis}).context["gesamt"] == 10
    vertauscht = admin_client.get(url, {"von": f"{heute:%Y-%m-%d}", "bis": von})
    assert vertauscht.context["gesamt"] == 30
    assert admin_client.get(url, {"von": "quatsch"}).context["seite"] is None
    leer = admin_client.get(url, {"von": "2001-01-01", "bis": "2001-12-31"}).content.decode()
    assert "In diesem Zeitraum wurde niemand aufgenommen" in leer


def test_filter_der_kundenliste_bleiben_erhalten(admin_client, admin, bestand, monkeypatch):
    """Status, Kundengruppe, Ausgabetag, Merkmal und Sortierung merkt sich das Konto: Der nächste
    Aufruf ohne Angaben führt wieder dorthin. Der Ausgabetag wird nur gemerkt, wenn er von der
    Vorgabe (heute) abweicht; der Suchtext nie. „Zurücksetzen“ vergisst alles."""
    from apps.kunden import views

    monkeypatch.setattr(views, "_standard_tag", lambda request: "")  # Vorgabe hier: alle Tage
    # Ohne gemerkte Filter: keine Umleitung
    assert admin_client.get(LISTE).status_code == 200
    # Filter wählen (wie das Formular: alle Felder dabei, Tag wie die Vorgabe)
    admin_client.get(LISTE, {"q": "", "status": "pausiert", "gruppe": "", "tag": "", "sort": ""})
    admin.refresh_from_db()
    assert admin.listen_filter["kunden"] == "status=pausiert&gruppe=&sort="  # Tag = Vorgabe: nicht
    antwort = admin_client.get(LISTE)
    assert antwort.status_code == 302 and antwort.url == f"{LISTE}?status=pausiert&gruppe=&sort="
    assert {h.kundennummer for h in admin_client.get(antwort.url).context["seite"]} == {"1002"}
    # Ein anderer Tag als die Vorgabe bleibt stehen; der Suchtext nicht
    admin_client.get(LISTE, {"q": "Kim", "status": "", "tag": "Di"})
    admin.refresh_from_db()
    assert admin.listen_filter["kunden"] == "status=&tag=Di"
    assert admin_client.get(LISTE).url == f"{LISTE}?status=&tag=Di"
    # Eine Suche allein (z. B. aus dem Seitenkopf) wird nicht umgeleitet und ändert nichts
    assert admin_client.get(LISTE, {"q": "niemand"}).status_code == 200
    admin.refresh_from_db()
    assert admin.listen_filter["kunden"] == "status=&tag=Di"
    # Zurücksetzen
    seite = admin_client.get(f"{LISTE}?status=&tag=Di").content.decode()
    assert 'href="?filter=zuruecksetzen"' in seite
    antwort = admin_client.get(LISTE, {"filter": "zuruecksetzen"})
    assert antwort.status_code == 302 and antwort.url == LISTE
    admin.refresh_from_db()
    assert "kunden" not in admin.listen_filter
    assert admin_client.get(LISTE).status_code == 200


def test_werkseinstellungen_vergessen_gemerkte_filter(admin, benutzer_mit_rolle):
    from apps.konten import verwaltung

    ziel = benutzer_mit_rolle("eva", "Büro")
    ziel.listen_filter = {"kunden": "status=pausiert"}
    ziel.save()
    verwaltung.werkseinstellungen(admin, ziel)
    ziel.refresh_from_db()
    assert ziel.listen_filter == {}


def test_statusfilter_zeigt_was_am_einlass_gilt(admin_client):
    """„aktiv“ = in einer Kundengruppe und nicht gesperrt; eine laufende Sperre zählt als
    gesperrt, auch wenn das Feld „Status“ aktiv sagt."""
    import datetime as dt

    from apps.kunden.models import Sperre

    heute = dt.date.today()
    gruppe = Kundengruppe.objects.create(kuerzel="S1", name="Statusgruppe")
    Haushalt.objects.create(kundennummer="7001", kundengruppe=gruppe)
    Haushalt.objects.create(kundennummer="7002")  # aktiv, aber ohne Kundengruppe
    gesperrt = Haushalt.objects.create(kundennummer="7003", kundengruppe=gruppe)
    Sperre.objects.create(haushalt=gesperrt, von=heute - dt.timedelta(days=3))
    alt = Haushalt.objects.create(kundennummer="7004", kundengruppe=gruppe)
    Sperre.objects.create(haushalt=alt, von=heute - dt.timedelta(days=30),
                          bis=heute - dt.timedelta(days=1))  # fmt: skip
    Haushalt.objects.create(kundennummer="7005", status="gesperrt")
    Haushalt.objects.create(kundennummer="7006", status="pausiert")
    Haushalt.objects.create(kundennummer="7007", status="beendet")

    def nummern(status):
        seite = admin_client.get(LISTE, {"status": status, "tag": "", "q": "700"})
        return {z["h"].kundennummer for z in seite.context["zeilen"]}

    assert nummern("aktiv") == {"7001", "7004"}
    assert nummern("ohne_gruppe") == {"7002"}
    assert nummern("gesperrt") == {"7003", "7005"}
    assert nummern("pausiert") == {"7006"}
    assert nummern("beendet") == {"7007"}
    assert len(nummern("")) == 7
    # Die Spalte „Status“ zeigt dasselbe
    inhalt = admin_client.get(LISTE, {"status": "gesperrt", "tag": "", "q": "700"}).content.decode()
    assert '<span class="marke-warnung">gesperrt</span>' in inhalt
    assert "trifft zu" not in inhalt


def test_alle_zeigt_bei_grossem_bestand_hoechstens_eine_begrenzte_seite(admin_client, monkeypatch):
    """„alle“ auf einer Seite wäre bei tausenden Haushalten sehr langsam: dann wird geblättert."""
    from apps.core import listen

    assert listen.je_seite("alle", 12) == 12
    assert listen.je_seite("alle", 0) == 1
    assert listen.je_seite("alle", 11600) == listen.ALLE_HOECHSTENS
    monkeypatch.setattr(listen, "ALLE_HOECHSTENS", 3)
    Haushalt.objects.bulk_create([Haushalt(kundennummer=f"9{i:03d}") for i in range(7)])
    url = reverse("kunden:uebersicht")
    antwort = admin_client.get(url, {"anzahl": "alle", "tag": ""})
    assert len(antwort.context["seite"]) == 3
    assert antwort.context["seite"].paginator.num_pages == 3
    assert "höchstens 3 Zeilen auf einer Seite" in antwort.content.decode()
    # eine kurze Liste steht weiter ganz auf einer Seite, ohne Hinweis
    kurz = admin_client.get(
        url, {"anzahl": "alle", "tag": "", "q": "9001"}, headers={"HX-Request": "true"}
    )
    assert "höchstens" not in kurz.content.decode()
    # 25 je Seite: kein Hinweis
    assert "höchstens" not in admin_client.get(url, {"anzahl": "25", "tag": ""}).content.decode()


def test_kundenliste_liest_die_spaltenwahl_nicht_je_spalte(
    admin_client, django_assert_max_num_queries
):
    Haushalt.objects.bulk_create([Haushalt(kundennummer=f"8{i:03d}") for i in range(30)])
    url = reverse("kunden:uebersicht")
    admin_client.get(url, {"tag": ""})  # erster Aufruf: Fristen, Regeln
    # feste Zahl je Seite; das Menü fragt einmal, ob „Belege hochladen“ eingeschaltet ist
    # (+1: Fristen fragen nach erledigten Notizen zum Wechsel, ADR 0173)
    with django_assert_max_num_queries(82):
        admin_client.get(url, {"tag": ""})


def test_kontostand_ohne_buchung_zeigt_null(admin_client):
    """Ein Haushalt ohne gespeicherten Kontostand zeigt „0,00 €“ statt eines Strichs."""
    from apps.kunden import export

    h = Haushalt.objects.create(kundennummer="6001")
    assert h.kontostand is None
    seite = admin_client.get(detail("6001")).content.decode()
    assert seite.count("0,00 €") >= 2 and "<dd>–</dd>" not in seite.split("Kontostand")[1][:60]
    zeile = export.zeile(h, ["kontostand"], {"kunden.konto"}, {}, 18, None)
    assert zeile == ["0,00"]


def test_anschrift_in_google_maps_und_entfernung_von_der_tafel(admin_client):
    """Neben der Anschrift ein kleiner Knopf „Karte“: Er öffnet – wenn die Tafel ihre Anschrift
    eingetragen hat – die Route von dort (Google Maps nennt die Entfernung), sonst nur die
    Anschrift. Nur ein Link, erst beim Antippen."""
    from apps.core import karten
    from apps.core.models import TafelEinstellungen

    h = Haushalt.objects.create(kundennummer="2001", strasse="Musterweg 5", plz="12345",
                                ort="Musterstadt")  # fmt: skip
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Alex", nachname="Probe")
    ohne = Haushalt.objects.create(kundennummer="2002", ort="Musterstadt")
    Person.objects.create(haushalt=ohne, ist_hauptperson=True, vorname="Kim", nachname="Probe")
    # ohne Anschrift der Tafel: der Knopf zeigt nur die Anschrift
    inhalt = admin_client.get(detail("2001")).content.decode()
    assert inhalt.count('class="anschrift-karte"') == 1 and "</span> Karte</a>" in inhalt
    assert "Entfernung von der Tafel" not in inhalt and "📍" not in inhalt
    assert "query=Musterweg+5%2C+12345+Musterstadt" in inhalt and "origin=" not in inhalt
    t = TafelEinstellungen.laden()
    t.strasse, t.plz, t.ort = "Hauptstraße 1", "12345", "Musterstadt"
    t.save()
    # mit Anschrift der Tafel: derselbe eine Knopf öffnet die Route von dort
    inhalt = admin_client.get(detail("2001")).content.decode()
    assert inhalt.count('class="anschrift-karte"') == 1 and "</span> Karte</a>" in inhalt
    assert "Route und Entfernung von der Tafel" in inhalt and "query=Musterweg" not in inhalt
    assert "origin=Hauptstra%C3%9Fe+1%2C+12345+Musterstadt" in inhalt
    assert "destination=Musterweg+5%2C+12345+Musterstadt" in inhalt
    assert 'rel="noopener noreferrer"' in inhalt
    # ohne Straße gibt es nichts zu zeigen
    assert "anschrift-karte" not in admin_client.get(detail("2002")).content.decode()
    assert karten.zeigen("") == "" and karten.route("", "x") == "" and karten.route("x", "") == ""
