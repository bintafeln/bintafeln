"""Modul Kalender (ADR 0250): CalDAV lesen und schreiben (gegen einen nachgebauten Server),
Serien, Sichtbarkeit je Rolle, Seiten, Export und Abo."""

import datetime as dt
import re
import socket

import pytest
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core import geheimnis
from apps.core.models import TafelEinstellungen
from apps.kalender import abgleich, caldav, ical, termine
from apps.kalender.caldav import Antwort, CalDavFehler
from apps.kalender.models import Kalender, KalenderAbo, Termin, Zugang
from apps.konten import rollen

pytestmark = pytest.mark.django_db

SERVER = "https://caldav.example.org"
HEIM = "/kalender/erika/"
KAL = f"{SERVER}{HEIM}vorstand/"


def _ics(uid, beginn, ende, titel="Vorstandssitzung", extra=""):
    return (
        f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//DE\r\nBEGIN:VEVENT\r\nUID:{uid}\r\n"
        f"DTSTAMP:20260101T000000Z\r\nDTSTART:{beginn}\r\nDTEND:{ende}\r\n"
        f"SUMMARY:{titel}\r\n{extra}END:VEVENT\r\nEND:VCALENDAR\r\n"
    )


class Server:
    """Nachgebauter CalDAV-Server: Einträge je Adresse mit Stand (ETag)."""

    def __init__(self):
        self.eintraege = {}
        self.anfragen = []
        self.nr = 0

    def anlegen(self, name, daten):
        self.nr += 1
        self.eintraege[f"{KAL}{name}"] = (daten, f'"{self.nr}"')

    def __call__(self, methode, adresse, benutzer, passwort, daten=None, kopf=None):
        kopf = kopf or {}
        self.anfragen.append((methode, adresse, benutzer, passwort, kopf))
        if passwort != "geheim":
            return Antwort(401, {}, "")
        if methode == "PROPFIND":
            if adresse == SERVER:
                return Antwort(
                    207,
                    {},
                    (
                        '<d:multistatus xmlns:d="DAV:"><d:response><d:href>/</d:href><d:propstat>'
                        "<d:prop><d:current-user-principal><d:href>/personen/erika/</d:href>"
                        "</d:current-user-principal></d:prop></d:propstat></d:response>"
                        "</d:multistatus>"
                    ),
                )
            if adresse.endswith("/personen/erika/"):
                return Antwort(
                    207,
                    {},
                    (
                        '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                        f"<d:response><d:href>/personen/erika/</d:href><d:propstat><d:prop>"
                        f"<c:calendar-home-set><d:href>{HEIM}</d:href></c:calendar-home-set>"
                        "</d:prop></d:propstat></d:response></d:multistatus>"
                    ),
                )
            return Antwort(
                207,
                {},
                (
                    '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                    f"<d:response><d:href>{HEIM}</d:href><d:propstat><d:prop><d:resourcetype>"
                    "<d:collection/></d:resourcetype></d:prop></d:propstat></d:response>"
                    f"<d:response><d:href>{HEIM}vorstand/</d:href><d:propstat><d:prop>"
                    "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
                    "<d:displayname>Vorstand</d:displayname><c:supported-calendar-component-set>"
                    '<c:comp name="VEVENT"/></c:supported-calendar-component-set></d:prop>'
                    "</d:propstat></d:response>"
                    f"<d:response><d:href>{HEIM}aufgaben/</d:href><d:propstat><d:prop>"
                    "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
                    "<d:displayname>Aufgaben</d:displayname><c:supported-calendar-component-set>"
                    '<c:comp name="VTODO"/></c:supported-calendar-component-set></d:prop>'
                    "</d:propstat></d:response></d:multistatus>"
                ),
            )
        if methode == "REPORT":
            teile = "".join(
                f"<d:response><d:href>{a.removeprefix(SERVER)}</d:href><d:propstat><d:prop>"
                f"<d:getetag>{e}</d:getetag><c:calendar-data>{d.replace('&', '&amp;')}"
                "</c:calendar-data></d:prop></d:propstat></d:response>"
                for a, (d, e) in self.eintraege.items()
            )
            return Antwort(
                207,
                {},
                '<d:multistatus xmlns:d="DAV:" '
                f'xmlns:c="urn:ietf:params:xml:ns:caldav">{teile}</d:multistatus>',
            )
        if methode == "PUT":
            alt = self.eintraege.get(adresse)
            if kopf.get("If-None-Match") == "*" and alt:
                return Antwort(412, {}, "")
            if "If-Match" in kopf and (not alt or alt[1] != kopf["If-Match"]):
                return Antwort(412, {}, "")
            self.nr += 1
            self.eintraege[adresse] = (daten, f'"{self.nr}"')
            return Antwort(201, {"etag": f'"{self.nr}"'}, "")
        if methode == "GET":
            alt = self.eintraege.get(adresse)
            if not alt:
                return Antwort(404, {}, "")
            return Antwort(200, {"etag": alt[1]}, alt[0])
        if methode == "DELETE":
            alt = self.eintraege.get(adresse)
            if not alt:
                return Antwort(404, {}, "")
            if "If-Match" in kopf and alt[1] != kopf["If-Match"]:
                return Antwort(412, {}, "")
            del self.eintraege[adresse]
            return Antwort(204, {}, "")
        return Antwort(405, {}, "")


@pytest.fixture
def server(monkeypatch):
    s = Server()
    monkeypatch.setattr(caldav, "_anfrage", s)
    # Namensauflösung: example.org liegt im Internet (keine echte Anfrage im Test)
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(0, 0, 0, "", ("93.184.216.34", port))]
    )
    return s


@pytest.fixture
def modul_an(admin):
    t = TafelEinstellungen.laden()
    t.module = ["kalender", "warteliste"]
    t.save()


def _zugang(passwort="geheim") -> Zugang:
    return Zugang.objects.create(
        anbieter="andere",
        server=SERVER,
        benutzer="erika@example.org",
        passwort=geheimnis.verschluesseln(passwort),
    )


def _caldav_kalender(schreiben=True) -> Kalender:
    return Kalender.objects.create(
        name="Vorstand", zugang=_zugang(), caldav_adresse=KAL, schreiben=schreiben
    )


# --- CalDAV-Client --------------------------------------------------------------------------


def test_pruefen_nur_https_und_internet(monkeypatch):
    with pytest.raises(CalDavFehler, match="https"):
        caldav.pruefen("http://caldav.example.org")
    with pytest.raises(CalDavFehler, match="eigenen Felder"):
        caldav.pruefen("https://erika:pw@caldav.example.org")
    for ip in ("127.0.0.1", "10.0.0.5", "192.168.1.2", "169.254.169.254", "::1"):
        monkeypatch.setattr(
            socket, "getaddrinfo", lambda host, port, *a, ip=ip, **k: [(0, 0, 0, "", (ip, port))]
        )
        with pytest.raises(CalDavFehler, match="nicht im Internet"):
            caldav.pruefen("https://intern.example.org/")
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(0, 0, 0, "", ("93.184.216.34", port))]
    )
    assert caldav.pruefen(" https://caldav.example.org/ ") == "https://caldav.example.org/"


def test_kalender_suchen_findet_nur_terminkalender(server):
    gefunden = caldav.kalender_suchen(SERVER, "erika@example.org", "geheim")
    assert [(g.adresse, g.name) for g in gefunden] == [(KAL, "Vorstand")]
    with pytest.raises(CalDavFehler, match="Anmeldung abgelehnt"):
        caldav.kalender_suchen(SERVER, "erika@example.org", "falsch")


def test_abrufen_mit_serie_ausnahme_und_abweichung(server, admin):
    server.anlegen(
        "a.ics", _ics("a@test", "20261207T170000Z", "20261207T180000Z", extra="LOCATION:Büro\r\n")
    )
    serie = _ics(
        "s@test",
        "20261201T090000Z",
        "20261201T100000Z",
        "Frühstück",
        extra="RRULE:FREQ=WEEKLY;COUNT=4\r\nEXDATE:20261208T090000Z\r\n",
    )
    abweichung = (
        "BEGIN:VEVENT\r\nUID:s@test\r\nDTSTAMP:20260101T000000Z\r\n"
        "RECURRENCE-ID:20261215T090000Z\r\nDTSTART:20261215T110000Z\r\n"
        "DTEND:20261215T120000Z\r\nSUMMARY:Frühstück später\r\nEND:VEVENT\r\n"
    )
    server.anlegen("s.ics", serie.replace("END:VCALENDAR", abweichung + "END:VCALENDAR"))
    k = _caldav_kalender()
    assert abgleich.abrufen(k) == 3
    assert k.termine.count() == 3 and not k.abruf_fehler and k.abgerufen_am
    a = k.termine.get(uid="a@test")
    assert a.ort == "Büro" and a.href == f"{KAL}a.ics" and a.etag
    eintraege = termine.eintraege(admin, dt.date(2026, 11, 30), dt.date(2027, 1, 1))
    fruehstueck = [
        (e.titel, timezone.localtime(e.beginn).strftime("%d.%m. %H:%M"))
        for e in eintraege
        if e.titel.startswith("Frühstück")
    ]
    # 01.12., (08.12. ausgelassen), 15.12. verschoben, 22.12.
    assert fruehstueck == [
        ("Frühstück", "01.12. 10:00"),
        ("Frühstück später", "15.12. 12:00"),
        ("Frühstück", "22.12. 10:00"),
    ]
    # Was auf dem Server fehlt, verschwindet auch hier
    del server.eintraege[f"{KAL}a.ics"]
    abgleich.abrufen(k)
    assert not k.termine.filter(uid="a@test").exists()


def test_abruf_fehler_steht_am_kalender(server, admin):
    k = _caldav_kalender()
    k.zugang.passwort = geheimnis.verschluesseln("falsch")
    k.zugang.save()
    with pytest.raises(CalDavFehler):
        abgleich.abrufen(k)
    k.refresh_from_db()
    assert "Anmeldung abgelehnt" in k.abruf_fehler
    abgleich.regelmaessig()  # wirft nicht, Fehler bleibt stehen


def test_speichern_und_loeschen_auf_dem_server(server, admin):
    k = _caldav_kalender()
    t = Termin(
        kalender=k,
        titel="Kassenprüfung",
        ort="Lager",
        beginn=timezone.make_aware(dt.datetime(2026, 12, 9, 15)),
        ende=timezone.make_aware(dt.datetime(2026, 12, 9, 16)),
    )
    abgleich.speichern(t)
    assert t.pk and t.href.startswith(KAL) and t.etag
    daten, _ = server.eintraege[t.href]
    assert "SUMMARY:Kassenprüfung" in daten and "LOCATION:Lager" in daten
    assert server.anfragen[-1][4] == {
        "Content-Type": "text/calendar; charset=utf-8",
        "If-None-Match": "*",
    }
    # Ändern behält, was bintafeln nicht kennt (Erinnerung)
    server.eintraege[t.href] = (
        daten.replace(
            "END:VEVENT",
            "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT15M\r\nEND:VALARM\r\nEND:VEVENT",
        ),
        '"99"',
    )
    abgleich.abrufen(k)
    t = k.termine.get()
    t.titel = "Kassenprüfung 2026"
    abgleich.speichern(t)
    daten, _ = server.eintraege[t.href]
    assert "Kassenprüfung 2026" in daten and "VALARM" in daten and "SEQUENCE:" in daten
    # Nur ein neuer Stand (z. B. eine Erinnerung dazu): trotzdem gespeichert
    server.eintraege[t.href] = (daten, '"anders"')
    t.titel = "Kassenprüfung 2027"
    abgleich.speichern(t)
    daten, _ = server.eintraege[t.href]
    assert "Kassenprüfung 2027" in daten
    # Inzwischen anderswo inhaltlich geändert: kein Überschreiben
    server.eintraege[t.href] = (daten.replace("Kassenprüfung 2027", "Kasse"), '"anders"')
    t.titel = "Überschrieben?"
    with pytest.raises(CalDavFehler, match="inzwischen anderswo"):
        abgleich.speichern(t)
    assert "Überschrieben" not in server.eintraege[t.href][0]
    abgleich.abrufen(k)
    t = k.termine.get()
    abgleich.loeschen_vom_server(t)
    assert not server.eintraege and not k.termine.exists()


def test_nur_lesen_schreibt_nie(server, admin):
    k = _caldav_kalender(schreiben=False)
    t = Termin(kalender=k, titel="X", beginn=timezone.now(), ende=timezone.now())
    with pytest.raises(CalDavFehler, match="nichts schreiben"):
        abgleich.speichern(t)
    assert not server.anfragen and not Termin.objects.exists()


# --- Termine und Sichtbarkeit ---------------------------------------------------------------


def test_sichtbarkeit_je_rolle(admin, benutzer_mit_rolle, recht_geben):
    alle = Kalender.objects.create(name="Allgemein")
    vorstand = Kalender.objects.create(name="Vorstand")
    rolle = Group.objects.create(name="Vorstand")
    vorstand.sehen.add(rolle)
    vorstand.eintragen.add(rolle)
    buero = benutzer_mit_rolle("bea", rollen.BUERO)  # Büro hat „Kalender sehen“ als Vorgabe
    vs = benutzer_mit_rolle("vera", rollen.BUERO)
    vs.groups.add(rolle)
    ohne = benutzer_mit_rolle("otto", rollen.AUFNAHME)
    assert set(termine.sichtbare(buero)) == {alle}
    assert set(termine.sichtbare(vs)) == {alle, vorstand}
    assert not termine.sichtbare(ohne).exists()
    assert set(termine.sichtbare(admin)) == {alle, vorstand}
    # dazu jeweils der eigene private Kalender (ADR 0253)
    assert set(termine.eintragbare(vs)) == {vorstand, termine.privater(vs)}
    assert termine.eintragbare(buero) == [termine.privater(buero)]
    assert set(termine.eintragbare(admin)) == {alle, vorstand, termine.privater(admin)}


def test_serie_lokal_und_ganztags(admin):
    k = Kalender.objects.create(name="Allgemein")
    Termin.objects.create(
        kalender=k,
        uid="w@b",
        titel="Team",
        beginn=timezone.make_aware(dt.datetime(2026, 12, 1, 18)),
        ende=timezone.make_aware(dt.datetime(2026, 12, 1, 19)),
        wiederholung="FREQ=WEEKLY",
    )
    Termin.objects.create(
        kalender=k,
        uid="g@b",
        titel="Fest",
        ganztags=True,
        beginn=timezone.make_aware(dt.datetime(2026, 12, 24)),
        ende=timezone.make_aware(dt.datetime(2026, 12, 27)),
    )
    liste = termine.eintraege(admin, dt.date(2026, 12, 21), dt.date(2026, 12, 28))
    team = [e for e in liste if e.titel == "Team"]
    assert len(team) == 1 and timezone.localtime(team[0].beginn).day == 22 and team[0].serie
    fest = next(e for e in liste if e.titel == "Fest")
    assert fest.tage == [dt.date(2026, 12, 24), dt.date(2026, 12, 25), dt.date(2026, 12, 26)]
    # Vor dem ersten Termin der Serie nichts
    assert not termine.eintraege(admin, dt.date(2026, 11, 1), dt.date(2026, 11, 30))


def test_einfache_wiederholung_und_regel():
    assert termine.einfache_wiederholung("") == ("", None)
    assert termine.einfache_wiederholung("FREQ=WEEKLY;UNTIL=20270101") == (
        "WEEKLY",
        dt.date(2027, 1, 1),
    )
    assert termine.einfache_wiederholung("FREQ=WEEKLY;BYDAY=TU;INTERVAL=2") is None
    assert termine.regel("MONTHLY", dt.date(2027, 3, 1), True) == "FREQ=MONTHLY;UNTIL=20270301"
    assert termine.regel("DAILY", None, False) == "FREQ=DAILY"


def test_schliesszeiten_und_warteliste_im_kalender(admin, modul_an):
    from apps.ausgabe.models import Schliesszeit
    from apps.kunden.models import Ausgabestelle
    from apps.warteliste.models import Termin as WTermin

    stelle = Ausgabestelle.objects.create(name="Nord")
    Schliesszeit.objects.create(
        ausgabestelle=stelle,
        von=dt.date(2026, 12, 23),
        bis=dt.date(2026, 12, 31),
        bezeichnung="Weihnachten",
    )
    WTermin.objects.create(datum=dt.date(2026, 12, 10), von=dt.time(9))
    liste = termine.eintraege(admin, dt.date(2026, 12, 1), dt.date(2027, 1, 1))
    titel = {e.titel for e in liste}
    assert "Nord geschlossen (Weihnachten)" in titel
    assert any(t.startswith("Neuanmeldung") for t in titel)
    kennungen = [q[0] for q in termine.quellen(admin)]
    assert "schliesszeiten" in kennungen and "m:warteliste" in kennungen
    aus = termine.eintraege(
        admin, dt.date(2026, 12, 1), dt.date(2027, 1, 1), {"schliesszeiten", "m:warteliste"}
    )
    assert not aus


# --- Seiten ---------------------------------------------------------------------------------


def test_seiten_und_termin_eintragen(admin_client, modul_an):
    k = Kalender.objects.create(name="Allgemein", farbe="2")
    for ansicht in ("monat", "wochen", "woche", "tag", "liste"):
        antwort = admin_client.get(
            reverse("kalender:start"), {"ansicht": ansicht, "datum": "2026-12-07"}
        )
        assert antwort.status_code == 200
    antwort = admin_client.post(
        reverse("kalender:termin_neu"),
        {
            "kalender": k.pk,
            "titel": "Mitgliederversammlung",
            "tag": "2026-12-10",
            "von": "18:00",
            "bis": "20:00",
            "ort": "Saal",
            "wiederholen": "",
        },
    )
    assert antwort.status_code == 302
    t = Termin.objects.get(titel="Mitgliederversammlung")
    assert t.angelegt_von == "chefin" and timezone.localtime(t.beginn).hour == 18
    inhalt = admin_client.get(
        reverse("kalender:start"), {"ansicht": "monat", "datum": "2026-12-07"}
    ).content.decode()
    assert "Mitgliederversammlung" in inhalt and "kal-farbe-2" in inhalt
    # ändern
    antwort = admin_client.post(
        reverse("kalender:termin", args=[t.pk]),
        {
            "kalender": k.pk,
            "titel": "MV",
            "tag": "2026-12-10",
            "ganztags": "on",
            "wiederholen": "YEARLY",
        },
    )
    assert antwort.status_code == 302
    t.refresh_from_db()
    assert t.titel == "MV" and t.ganztags and t.wiederholung == "FREQ=YEARLY"
    # löschen → Papierkorb
    admin_client.post(reverse("kalender:termin_loeschen", args=[t.pk]))
    assert not Termin.objects.exists()
    from apps.core.models import PapierkorbEintrag

    assert PapierkorbEintrag.objects.filter(art="Termin").exists()


def test_fuenf_wochen_ab_der_laufenden_woche(admin_client, modul_an):
    """„5 Wochen“: ab dem Montag der Woche, keine vergangenen Wochen des Monats, wochenweise
    blättern, kein Monat ausgegraut."""
    seite = admin_client.get(
        reverse("kalender:start"), {"ansicht": "wochen", "datum": "2026-12-16"}
    ).content.decode()
    tage = re.findall(r'class="kal-tag[^"]*" role="cell" data-tag="([0-9-]+)"', seite)
    # ohne Termin am Wochenende nur Montag bis Freitag
    assert len(tage) == 25 and tage[0] == "2026-12-14" and tage[-1] == "2027-01-15"
    assert "14.12. – 17.01.2027" in seite and "kal-anderer-monat" not in seite
    assert "?ansicht=wochen&datum=2026-12-07" in seite  # ‹ eine Woche zurück
    assert "?ansicht=wochen&datum=2026-12-21" in seite  # › eine Woche vor
    assert ">1. Jan<" in seite  # der Monatswechsel ist am Ersten zu sehen (Freitag, 1.1.2027)


def test_wochenende_nur_mit_eigenem_termin(admin_client, modul_an):
    """Samstag und Sonntag stehen nur da, wenn ein Termin eigens am Wochenende liegt – ein Termin,
    der nur darüber hinwegläuft, holt die Spalten nicht hervor."""
    k = Kalender.objects.create(name="Allgemein", farbe="2")
    zone = timezone.get_current_timezone()

    def ganztags(titel, von, bis):
        Termin.objects.create(
            kalender=k, uid=titel, titel=titel, ganztags=True,
            beginn=dt.datetime.combine(von, dt.time(0), zone),
            ende=dt.datetime.combine(bis + dt.timedelta(days=1), dt.time(0), zone),
        )  # fmt: skip

    def spalten(ansicht):
        seite = admin_client.get(
            reverse("kalender:start"), {"ansicht": ansicht, "datum": "2026-12-09"}
        ).content.decode()
        tage = re.findall(r'class="kal-tag[^"]*"[^>]* data-tag="([0-9-]+)"', seite)
        return {dt.date.fromisoformat(t).weekday() for t in tage}, seite

    ganztags("Betriebsferien", dt.date(2026, 12, 7), dt.date(2026, 12, 20))  # über zwei Wochen
    for ansicht in ("monat", "wochen", "woche"):
        tage, seite = spalten(ansicht)
        assert tage == {0, 1, 2, 3, 4} and "--kal-spalten: 5" in seite
    ganztags("Sommerfest", dt.date(2026, 12, 12), dt.date(2026, 12, 12))  # eigens am Samstag
    for ansicht in ("monat", "wochen", "woche"):
        tage, seite = spalten(ansicht)
        assert tage == {0, 1, 2, 3, 4, 5} and "--kal-spalten: 6" in seite
    assert ">Sa<" in spalten("monat")[1] and ">So<" not in spalten("monat")[1]
    # liegt der Samstagstermin außerhalb des gezeigten Zeitraums, bleibt die Spalte weg
    seite = admin_client.get(
        reverse("kalender:start"), {"ansicht": "woche", "datum": "2026-12-16"}
    ).content.decode()
    assert "--kal-spalten: 5" in seite and 'name="we" value="1">' in seite
    # mit dem Häkchen stehen beide Tage immer da – und es bleibt beim Blättern und gemerkt
    seite = admin_client.get(
        reverse("kalender:start"), {"ansicht": "woche", "datum": "2026-12-16", "we": "1"}
    ).content.decode()
    assert "--kal-spalten: 7" in seite and 'name="we" value="1" checked>' in seite
    assert "?ansicht=woche&datum=2026-12-21&amp;we=1" in seite
    assert admin_client.get(reverse("kalender:start")).url.endswith("?ansicht=woche&we=1")


def test_tagesansicht(admin_client, modul_an):
    k = Kalender.objects.create(name="Allgemein")
    Termin.objects.create(
        kalender=k,
        uid="a@b",
        titel="Lieferung",
        ort="Lager",
        beschreibung="Zwei Paletten",
        beginn=_um(2026, 12, 9, 9),
        ende=_um(2026, 12, 9, 10),
    )
    Termin.objects.create(
        kalender=k,
        uid="b@b",
        titel="Morgen",
        beginn=_um(2026, 12, 10, 9),
        ende=_um(2026, 12, 10, 10),
    )
    html = admin_client.get(
        reverse("kalender:start"), {"ansicht": "tag", "datum": "2026-12-09"}
    ).content.decode()
    assert "Mittwoch, 09.12.2026" in html and ">Tag</a>" in html
    assert "Lieferung" in html and "Zwei Paletten" in html and "09:00–10:00" in html
    assert "Morgen" not in html and "datum=2026-12-10" in html and "datum=2026-12-08" in html
    leer = admin_client.get(reverse("kalender:start"), {"ansicht": "tag", "datum": "2026-12-11"})
    assert "Keine Termine an diesem Tag." in leer.content.decode()


def _um(jahr, monat, tag, stunde):
    return timezone.make_aware(dt.datetime(jahr, monat, tag, stunde))


def test_termin_auf_anderen_tag_ziehen(admin_client, modul_an):
    """Ziehen im Monat: Uhrzeit und Dauer bleiben, auch über die Zeitumstellung; Serien nicht."""
    k = Kalender.objects.create(name="Allgemein")
    t = Termin.objects.create(
        kalender=k,
        uid="z@b",
        titel="Kassenprüfung",
        beginn=_um(2026, 10, 20, 15),
        ende=_um(2026, 10, 20, 17),
    )
    serie = Termin.objects.create(
        kalender=k,
        uid="s@b",
        titel="Team",
        wiederholung="FREQ=WEEKLY",
        beginn=_um(2026, 10, 19, 18),
        ende=_um(2026, 10, 19, 19),
    )
    html = admin_client.get(
        reverse("kalender:start"), {"ansicht": "monat", "datum": "2026-10-01"}
    ).content.decode()
    url = reverse("kalender:termin_verschieben", args=[t.pk])
    assert f'data-verschieben="{url}"' in html and 'data-tag="2026-10-20"' in html
    assert reverse("kalender:termin_verschieben", args=[serie.pk]) not in html
    assert "kalender_ziehen.js" in html
    # über die Umstellung auf Winterzeit (25.10.) hinweg: weiter 15–17 Uhr
    assert admin_client.post(url, {"tag": "2026-10-27"}).status_code == 204
    t.refresh_from_db()
    assert timezone.localtime(t.beginn) == _um(2026, 10, 27, 15)
    assert timezone.localtime(t.ende) == _um(2026, 10, 27, 17)
    antwort = admin_client.post(url, {"tag": "kein Tag"})
    assert antwort.status_code == 400 and "Kein gültiger Tag" in antwort.content.decode()
    antwort = admin_client.post(
        reverse("kalender:termin_verschieben", args=[serie.pk]), {"tag": "2026-10-28"}
    )
    assert antwort.status_code == 400 and "Serie" in antwort.content.decode()
    serie.refresh_from_db()
    assert timezone.localtime(serie.beginn).day == 19
    assert admin_client.get(url).status_code == 405


def test_ziehen_nur_wer_eintragen_darf(client, anmelden, benutzer_mit_rolle, modul_an):
    k = Kalender.objects.create(name="Allgemein")
    t = Termin.objects.create(
        kalender=k,
        uid="z@b",
        titel="Sitzung",
        beginn=_um(2026, 12, 9, 9),
        ende=_um(2026, 12, 9, 10),
    )
    anmelden(client, benutzer_mit_rolle("bea", rollen.BUERO))  # sieht, trägt nicht ein
    url = reverse("kalender:termin_verschieben", args=[t.pk])
    html = client.get(reverse("kalender:start"), {"datum": "2026-12-09"}).content.decode()
    assert "Sitzung" in html and "data-verschieben" not in html
    assert client.post(url, {"tag": "2026-12-10"}).status_code == 404
    t.refresh_from_db()
    assert timezone.localtime(t.beginn).day == 9


def test_ziehen_schreibt_auf_den_server(admin_client, modul_an, server):
    k = _caldav_kalender()
    t = Termin(kalender=k, titel="Vorstand", beginn=_um(2026, 12, 9, 15), ende=_um(2026, 12, 9, 16))
    abgleich.speichern(t)
    admin_client.post(reverse("kalender:termin_verschieben", args=[t.pk]), {"tag": "2026-12-11"})
    daten, _ = server.eintraege[t.href]
    assert "20261211T" in daten
    # anderswo geändert: nicht verschoben, Meldung für das Skript
    server.eintraege[t.href] = (daten.replace("SUMMARY:Vorstand", "SUMMARY:Anders"), '"anders"')
    antwort = admin_client.post(
        reverse("kalender:termin_verschieben", args=[t.pk]), {"tag": "2026-12-12"}
    )
    assert antwort.status_code == 400 and "Nicht verschoben" in antwort.content.decode()


def test_fremder_kalender_bleibt_verborgen(client, anmelden, benutzer_mit_rolle, modul_an):
    geheim = Kalender.objects.create(name="Vorstand")
    geheim.sehen.add(Group.objects.create(name="Vorstand"))
    t = Termin.objects.create(
        kalender=geheim, uid="x@b", titel="Geheim", beginn=timezone.now(), ende=timezone.now()
    )
    anmelden(client, benutzer_mit_rolle("bea", rollen.BUERO))
    assert client.get(reverse("kalender:termin", args=[t.pk])).status_code == 404
    assert client.post(reverse("kalender:termin_loeschen", args=[t.pk])).status_code == 404
    # eintragen nur in den eigenen privaten Kalender (ADR 0253)
    seite = client.get(reverse("kalender:termin_neu")).content.decode()
    assert "Privat (nur für mich)" in seite and "Vorstand" not in seite
    assert "Geheim" not in client.get(reverse("kalender:start")).content.decode()


def test_zugang_verbinden_holt_alle_kalender(admin_client, modul_an, server):
    server.anlegen("a.ics", _ics("a@test", "20261207T170000Z", "20261207T180000Z"))
    daten = {"anbieter": "andere", "server": "caldav.example.org", "benutzer": "erika@example.org"}
    # falsches Passwort: nichts gespeichert
    antwort = admin_client.post(reverse("kalender:zugang_neu"), {**daten, "passwort": "falsch"})
    assert "Keine Verbindung" in antwort.content.decode() and not Zugang.objects.exists()
    antwort = admin_client.post(reverse("kalender:zugang_neu"), {**daten, "passwort": "geheim"})
    z = Zugang.objects.get()
    assert antwort.url == reverse("kalender:einrichten") + f"#zugang-{z.pk}"
    assert z.server == SERVER and geheimnis.entschluesseln(z.passwort) == "geheim"
    (k,) = z.kalender.all()  # nur Terminkalender, keine Aufgabenliste
    assert k.name == "Vorstand" and k.caldav_adresse == KAL and k.zeigen and not k.schreiben
    assert k.termine.count() == 1
    inhalt = admin_client.get(reverse("kalender:einrichten")).content.decode()
    assert "Vorstand" in inhalt and "geheim" not in inhalt and "erika@example.org" in inhalt
    # Ändern ohne Passwort behält das gespeicherte
    admin_client.post(reverse("kalender:zugang", args=[z.pk]), {**daten, "passwort": ""})
    z.refresh_from_db()
    assert geheimnis.entschluesseln(z.passwort) == "geheim"
    seite = admin_client.get(reverse("kalender:zugang", args=[z.pk])).content.decode()
    assert "geheim" not in seite
    # Einstellungen am Kalender: keine Serverfelder mehr
    admin_client.post(
        reverse("kalender:kalender", args=[k.pk]),
        {"name": "Vorstand neu", "farbe": "2", "zeigen": "on", "schreiben": "on"},
    )
    k.refresh_from_db()
    assert k.name == "Vorstand neu" and k.schreiben and k.caldav_adresse == KAL
    # Adresse im eigenen Netz wird abgelehnt
    socket.getaddrinfo = lambda host, port, *a, **kw: [(0, 0, 0, "", ("192.168.0.10", port))]
    antwort = admin_client.post(
        reverse("kalender:zugang_neu"),
        {**daten, "server": "https://nas.example.org/dav/", "passwort": "geheim"},
    )
    assert "nicht im Internet" in antwort.content.decode() and Zugang.objects.count() == 1


def test_anbieter_setzt_den_server(admin_client, modul_an, server, monkeypatch):
    gesehen = []
    monkeypatch.setattr(caldav, "kalender_suchen", lambda s, b, p: gesehen.append(s) or [])
    admin_client.post(
        reverse("kalender:zugang_neu"),
        {"anbieter": "gmx", "server": "egal", "benutzer": "erika@example.org", "passwort": "pw"},
    )
    assert gesehen[0] == "https://caldav.gmx.net"
    assert Zugang.objects.get().server == "https://caldav.gmx.net"
    antwort = admin_client.post(
        reverse("kalender:zugang_neu"),
        {"anbieter": "nextcloud", "benutzer": "erika", "passwort": "pw"},
    )
    assert "Adresse des Servers angeben" in antwort.content.decode()


def test_zeigen_aus_und_an(admin_client, admin, modul_an, server):
    server.anlegen("a.ics", _ics("a@test", "20261207T170000Z", "20261207T180000Z"))
    k = _caldav_kalender()
    abgleich.abrufen(k)
    assert k.termine.count() == 1
    admin_client.post(reverse("kalender:kalender_zeigen", args=[k.pk]), {"zeigen": "0"})
    k.refresh_from_db()
    assert not k.zeigen and not k.termine.exists() and k.abgerufen_am is None
    assert k.pk not in [x.pk for x in termine.sichtbare(admin)]
    assert k.pk not in [x.pk for x in abgleich.faellig()]
    assert admin_client.post(reverse("kalender:abrufen", args=[k.pk])).status_code == 404
    admin_client.post(reverse("kalender:zugang_alle", args=[k.zugang_id]))
    k.refresh_from_db()
    assert k.zeigen and k.termine.count() == 1
    admin_client.post(reverse("kalender:kalender_zeigen", args=[k.pk]), {"zeigen": "0"})
    admin_client.post(reverse("kalender:kalender_zeigen", args=[k.pk]), {"zeigen": "1"})
    k.refresh_from_db()
    assert k.zeigen and k.termine.count() == 1


def test_neu_suchen_markiert_verschwundene(server, admin):
    z = _zugang()
    alt = Kalender.objects.create(
        zugang=z, caldav_adresse=f"{SERVER}{HEIM}weg/", name="Weg", farbe="3", zeigen=False
    )
    neu = abgleich.kalender_finden(z)
    assert [k.name for k in neu] == ["Vorstand"] and neu[0].farbe != "3"
    alt.refresh_from_db()
    assert alt.verschwunden and not alt.zeigen
    neu[0].name = "Umbenannt"
    neu[0].save()
    assert abgleich.kalender_finden(z) == []  # bekannte bleiben, wie sie sind
    assert Kalender.objects.get(pk=neu[0].pk).name == "Umbenannt"
    z.passwort = geheimnis.verschluesseln("falsch")
    z.save()
    with pytest.raises(CalDavFehler):
        abgleich.kalender_finden(z)
    z.refresh_from_db()
    assert "Anmeldung abgelehnt" in z.fehler and z.gesucht_am


def test_zugang_entfernen_und_eigene_kalender(admin_client, modul_an, server):
    k = _caldav_kalender()
    eigen = Kalender.objects.create(name="Allgemein")
    # Kalender eines Zugangs lassen sich nicht einzeln löschen
    assert admin_client.post(reverse("kalender:kalender_loeschen", args=[k.pk])).status_code == 404
    anzahl = len(server.anfragen)
    admin_client.post(reverse("kalender:zugang_loeschen", args=[k.zugang_id]))
    assert not Zugang.objects.exists() and list(Kalender.objects.all()) == [eigen]
    assert len(server.anfragen) == anzahl  # beim Anbieter bleibt alles
    from apps.core.models import PapierkorbEintrag

    assert PapierkorbEintrag.objects.filter(art="Kalender-Zugang").exists()
    admin_client.post(reverse("kalender:kalender_loeschen", args=[eigen.pk]))
    assert not Kalender.objects.exists()


def test_export_und_abo(admin_client, admin, modul_an):
    k = Kalender.objects.create(name="Allgemein")
    Termin.objects.create(
        kalender=k,
        uid="e@b",
        titel="Sommerfest",
        ort="Hof",
        beginn=timezone.make_aware(dt.datetime(2026, 12, 12, 14)),
        ende=timezone.make_aware(dt.datetime(2026, 12, 12, 18)),
    )
    antwort = admin_client.get(
        reverse("kalender:export"), {"von": "2026-12-01", "bis": "2027-01-01"}
    )
    text = antwort.content.decode()
    assert antwort["Content-Type"].startswith("text/calendar") and "SUMMARY:Sommerfest" in text
    # Abo-Link: nur der Prüfwert wird gespeichert, der Link erscheint einmal
    admin_client.post(reverse("kalender:abo_neu"))
    seite = admin_client.get(reverse("konten:mein_konto")).content.decode()
    link = seite.split('class="kal-abo-link"', 1)[0].rsplit('value="', 1)[1].split('"', 1)[0]
    schluessel = link.rsplit("/", 1)[1].removesuffix(".ics")
    assert KalenderAbo.objects.get().pruefwert == ical.pruefwert(schluessel) != schluessel
    assert link not in admin_client.get(reverse("konten:mein_konto")).content.decode()
    anonym = Client()
    assert anonym.get(reverse("kalender:abo", args=["falsch"])).status_code == 404
    abo = anonym.get(reverse("kalender:abo", args=[schluessel]))
    assert abo.status_code == 200 and "BEGIN:VCALENDAR" in abo.content.decode()
    # gesperrtes Konto bekommt nichts
    admin.is_active = False
    admin.save()
    assert anonym.get(reverse("kalender:abo", args=[schluessel])).status_code == 404
    admin.is_active = True
    admin.save()
    admin_client.post(reverse("kalender:abo_ende"))
    assert anonym.get(reverse("kalender:abo", args=[schluessel])).status_code == 404


def test_abo_folgt_den_rechten(benutzer_mit_rolle, recht_nehmen, modul_an):
    bea = benutzer_mit_rolle("bea", rollen.BUERO)
    schluessel = ical.abo_erzeugen(bea)
    assert Client().get(reverse("kalender:abo", args=[schluessel])).status_code == 200
    recht_nehmen(rollen.BUERO, "kalender.sehen")
    recht_nehmen(rollen.BUERO, "kalender.mein")
    assert Client().get(reverse("kalender:abo", args=[schluessel])).status_code == 404


def test_auskunft(admin, pdf_text, admin_client, modul_an):
    ical.abo_erzeugen(admin)
    k = Kalender.objects.create(name="Allgemein")
    Termin.objects.create(
        kalender=k,
        uid="a@b",
        titel="Inventur",
        angelegt_von="chefin",
        beginn=timezone.now(),
        ende=timezone.now(),
    )
    from apps.kalender.modul import auskunft_mitarbeiter

    class Pdf:
        def __init__(self):
            self.text = []

        def ueberschrift(self, t):
            self.text.append(t)

        def absatz(self, t, klein=False):
            self.text.append(t)

        def tabelle(self, kopf, zeilen, **k):
            self.text += [" ".join(z) for z in zeilen]

    pdf = Pdf()
    auskunft_mitarbeiter(admin, pdf)
    assert "Kalender" in pdf.text and any("Inventur" in t for t in pdf.text)


def test_anleitung_ohne_zugangsdaten(admin):
    _caldav_kalender()
    Kalender.objects.create(name="Allgemein")
    from apps.kalender.modul import anleitung

    ((titel, zeilen),) = anleitung(None)
    text = str(zeilen)
    assert "caldav.example.org" in text and "nur in bintafeln" in text and "Andere" in text
    assert "erika" not in text and "geheim" not in text


# --- Nextcloud und andere Anbieter ----------------------------------------------------------

NC = "https://cloud.example.org"


def test_nextcloud_einstieg_wird_gefunden(monkeypatch):
    """Nur die Adresse der Nextcloud angegeben: bintafeln probiert die üblichen Einstiege."""
    gefragt = []

    def anfrage(methode, adresse, benutzer, passwort, daten=None, kopf=None):
        gefragt.append(adresse)
        if adresse == f"{NC}/remote.php/dav/":
            return Antwort(
                207,
                {},
                (
                    '<d:multistatus xmlns:d="DAV:"><d:response><d:href>/remote.php/dav/</d:href>'
                    "<d:propstat><d:prop><d:current-user-principal><d:href>"
                    "/remote.php/dav/principals/users/erika/</d:href></d:current-user-principal>"
                    "</d:prop></d:propstat></d:response></d:multistatus>"
                ),
            )
        if adresse.endswith("/principals/users/erika/"):
            return Antwort(
                207,
                {},
                (
                    '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                    "<d:response><d:href>x</d:href><d:propstat><d:prop><c:calendar-home-set>"
                    "<d:href>/remote.php/dav/calendars/erika/</d:href></c:calendar-home-set>"
                    "</d:prop></d:propstat></d:response></d:multistatus>"
                ),
            )
        if adresse.endswith("/calendars/erika/"):
            return Antwort(
                207,
                {},
                (
                    '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                    "<d:response><d:href>/remote.php/dav/calendars/erika/personal/</d:href>"
                    "<d:propstat><d:prop><d:resourcetype><d:collection/><c:calendar/>"
                    "</d:resourcetype><d:displayname>Persönlich</d:displayname></d:prop>"
                    "</d:propstat></d:response></d:multistatus>"
                ),
            )
        return Antwort(405, {}, "<html>nicht hier</html>")

    monkeypatch.setattr(caldav, "_anfrage", anfrage)
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(0, 0, 0, "", ("93.184.216.34", port))]
    )
    gefunden = caldav.kalender_suchen(NC, "erika", "app-passwort")
    assert [(g.adresse, g.name) for g in gefunden] == [
        (f"{NC}/remote.php/dav/calendars/erika/personal/", "Persönlich")
    ]
    assert gefragt[:3] == [NC, f"{NC}/.well-known/caldav", f"{NC}/remote.php/dav/"]


def test_kein_caldav_und_abgelehnt(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(0, 0, 0, "", ("93.184.216.34", port))]
    )
    monkeypatch.setattr(caldav, "_anfrage", lambda *a, **k: Antwort(404, {}, ""))
    with pytest.raises(CalDavFehler, match="kein CalDAV-Kalender"):
        caldav.kalender_suchen(NC, "erika", "pw")
    gefragt = []

    def abgelehnt(methode, adresse, *a, **k):
        gefragt.append(adresse)
        return Antwort(401, {}, "")

    monkeypatch.setattr(caldav, "_anfrage", abgelehnt)
    with pytest.raises(CalDavFehler, match="Anmeldung abgelehnt"):
        caldav.kalender_suchen(NC, "erika", "falsch")
    assert gefragt == [NC]  # bei falschem Passwort nicht weiter probieren


def test_passwort_nie_zu_fremdem_anbieter(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(0, 0, 0, "", ("93.184.216.34", port))]
    )
    monkeypatch.setattr(
        caldav,
        "_anfrage",
        lambda *a, **k: Antwort(
            207,
            {},
            (
                '<d:multistatus xmlns:d="DAV:"><d:response><d:href>/</d:href><d:propstat><d:prop>'
                "<d:current-user-principal><d:href>https://boese.example.net/p/</d:href>"
                "</d:current-user-principal></d:prop></d:propstat></d:response></d:multistatus>"
            ),
        ),
    )
    with pytest.raises(CalDavFehler, match="anderen Anbieter"):
        caldav.kalender_suchen(NC, "erika", "pw")
    assert caldav.gleicher_anbieter("https://caldav.icloud.com/", "https://p23-caldav.icloud.com/x")
    assert not caldav.gleicher_anbieter("https://caldav.gmx.net/", "https://caldav.example.org/")


def test_weiterleitung_behaelt_anmeldung_und_bleibt_beim_anbieter(monkeypatch):
    import urllib.request

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(0, 0, 0, "", ("93.184.216.34", port))]
    )
    req = urllib.request.Request(  # noqa: S310
        f"{NC}/.well-known/caldav",
        data=b"<x/>",
        method="PROPFIND",
        headers={"Authorization": "Basic abc", "Depth": "0"},
    )
    neu = caldav._Weiterleitung().redirect_request(req, None, 301, "Moved", {}, "/remote.php/dav/")
    assert neu.full_url == f"{NC}/remote.php/dav/" and neu.get_method() == "PROPFIND"
    assert neu.data == b"<x/>" and neu.get_header("Authorization") == "Basic abc"
    with pytest.raises(CalDavFehler, match="anderen Anbieter"):
        caldav._Weiterleitung().redirect_request(
            req, None, 301, "Moved", {}, "https://boese.example.net/"
        )


def test_eigener_server_im_netz_ueber_env(monkeypatch, settings):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(0, 0, 0, "", ("192.168.1.20", port))]
    )
    with pytest.raises(CalDavFehler, match="BINTAFELN_KALENDER_SERVER"):
        caldav.pruefen("https://nextcloud.verein.example/")
    settings.KALENDER_SERVER = ["nextcloud.verein.example"]
    assert (
        caldav.pruefen("https://Nextcloud.verein.example/") == "https://Nextcloud.verein.example/"
    )
    with pytest.raises(CalDavFehler, match="https"):
        caldav.pruefen("http://nextcloud.verein.example/")
    with pytest.raises(CalDavFehler, match="BINTAFELN_KALENDER_SERVER"):
        caldav.pruefen("https://anderer.verein.example/")


def test_antwort_mit_html_und_steuerzeichen_in_terminen(monkeypatch, server):
    """Einladungen aus Outlook bringen HTML samt „<!DOCTYPE html>“ mit, manche Beschreibungen
    Steuerzeichen – das ist Text im Termin, kein Grund, die ganze Antwort zu verwerfen."""
    ics = _ics(
        "o@test",
        "20261207T170000Z",
        "20261207T180000Z",
        "Einladung\x0b",
        extra="X-ALT-DESC;FMTTYPE=text/html:<!DOCTYPE html><p>Hallo</p>\r\n",
    )
    antwort = (
        '<?xml version="1.0"?>\n<!-- GMX -->\n<d:multistatus xmlns:d="DAV:" '
        'xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response><d:href>/kal/o.ics</d:href>'
        '<d:propstat><d:prop><d:getetag>"1"</d:getetag>'
        f"<c:calendar-data><![CDATA[{ics}]]></c:calendar-data></d:prop></d:propstat>"
        "</d:response><d:response><d:href>/kal/p.ics</d:href><d:propstat><d:prop>"
        "<c:calendar-data>SUMMARY:Rest&#11;&#x1F;</c:calendar-data></d:prop></d:propstat>"
        "</d:response></d:multistatus>"
    )
    monkeypatch.setattr(caldav, "_anfrage", lambda *a, **k: Antwort(207, {}, antwort))
    jetzt = timezone.now()
    (eintrag, zweiter) = caldav.termine_holen(KAL, "erika", "geheim", jetzt, jetzt)
    assert "<!DOCTYPE html>" in eintrag.daten and "Einladung" in eintrag.daten
    assert eintrag.href == f"{SERVER}/kal/o.ics" and zweiter.daten == "SUMMARY:Rest"


def test_dtd_im_vorspann_wird_nicht_gelesen():
    for text in (
        '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaa">]><d>&a;</d>',
        "<!-- x --><!doctype d><d/>",
    ):
        with pytest.raises(CalDavFehler, match="kein CalDAV"):
            caldav._xml(text)
    with pytest.raises(CalDavFehler, match="Zeile 1"):
        caldav._xml("<d><e></d>")
    assert caldav._xml("<d>&lt;!DOCTYPE html&gt;</d>").text == "<!DOCTYPE html>"


def test_konto_adresse_statt_kalender_wird_erkannt_und_entfernbar(admin_client, modul_an, server):
    """Aus der ersten Einrichtung: als Kalender steht die Adresse des Kontos (wie fürs iPad).
    GMX schickt darauf eine leere Antwort; „Kalender neu suchen“ schaltet ihn ab, dann lässt er
    sich entfernen."""
    z = _zugang()
    alt = Kalender.objects.create(
        zugang=z, caldav_adresse=f"{SERVER}/personen/erika/", name="Bernd", schreiben=True
    )
    Termin.objects.create(
        kalender=alt, uid="x@test", titel="Alt", beginn=timezone.now(), ende=timezone.now()
    )
    leer = server.__call__

    def antwort(methode, adresse, *a, **k):
        if methode == "REPORT" and adresse.endswith("/personen/erika/"):
            return Antwort(207, {}, "")
        return leer(methode, adresse, *a, **k)

    caldav._anfrage = antwort
    abgleich.abrufen(alt)
    alt.refresh_from_db()
    assert not alt.abruf_fehler
    url = reverse("kalender:kalender_loeschen", args=[alt.pk])
    assert admin_client.post(url).status_code == 404  # noch nicht als verschwunden erkannt
    admin_client.post(reverse("kalender:zugang_suchen", args=[z.pk]))
    alt.refresh_from_db()
    assert alt.verschwunden and not alt.zeigen and not alt.termine.exists()
    assert alt.pk not in [k.pk for k in abgleich.faellig()]
    seite = admin_client.get(reverse("kalender:kalender", args=[alt.pk])).content.decode()
    assert "Kalender löschen" in seite and "beim Anbieter ändert sich nichts" in seite
    anzahl = len(server.anfragen)
    admin_client.post(url)
    assert not Kalender.objects.filter(pk=alt.pk).exists() and z.kalender.count() == 1
    assert len(server.anfragen) == anzahl


def _gmx_artig(server, multiget=True):
    """Wie GMX bei manchen Kalendern: die Abfrage nach Zeitraum kommt leer zurück."""
    echt = server.__call__

    def antwort(methode, adresse, benutzer, passwort, daten=None, kopf=None):
        if methode == "REPORT" and "calendar-query" in daten:
            server.anfragen.append((methode, adresse, benutzer, passwort, kopf or {}))
            return Antwort(207, {}, "")
        if methode == "REPORT" and not multiget:
            return Antwort(207, {}, "")
        if methode == "PROPFIND" and adresse == KAL:
            teile = "".join(
                f"<d:response><d:href>{a.removeprefix(SERVER)}</d:href><d:propstat><d:prop>"
                f"<d:resourcetype/><d:getetag>{e}</d:getetag></d:prop></d:propstat></d:response>"
                for a, (d, e) in server.eintraege.items()
            )
            return Antwort(
                207,
                {},
                '<d:multistatus xmlns:d="DAV:"><d:response>'
                f"<d:href>{KAL.removeprefix(SERVER)}</d:href><d:propstat><d:prop>"
                "<d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat>"
                f"</d:response>{teile}</d:multistatus>",
            )
        if methode == "GET" and adresse in server.eintraege:
            server.anfragen.append((methode, adresse, benutzer, passwort, kopf or {}))
            d, e = server.eintraege[adresse]
            return Antwort(200, {"etag": e}, d)
        return echt(methode, adresse, benutzer, passwort, daten, kopf)

    caldav._anfrage = antwort


def _einfach_ics(uid, beginn):
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
        f"UID:{uid}\r\nSUMMARY:Termin {uid}\r\nDTSTART:{beginn:%Y%m%dT%H%M%SZ}\r\n"
        f"DTEND:{beginn + dt.timedelta(hours=1):%Y%m%dT%H%M%SZ}\r\n"
        "END:VEVENT\r\nEND:VCALENDAR\r\n"
    )


@pytest.mark.parametrize("multiget", [True, False])
def test_leere_antwort_holt_alle_eintraege(server, multiget):
    """Kommt die Abfrage nach Zeitraum leer zurück, holt bintafeln alle Einträge (gesammelt,
    sonst einzeln) und behält nur die im Zeitraum."""
    jetzt = timezone.now().replace(microsecond=0)
    server.anlegen("bald.ics", _einfach_ics("bald", jetzt + dt.timedelta(days=3)))
    server.anlegen("uralt.ics", _einfach_ics("uralt", jetzt - dt.timedelta(days=4000)))
    kalender = _caldav_kalender()
    _gmx_artig(server, multiget)
    assert abgleich.abrufen(kalender) == 1
    kalender.refresh_from_db()
    assert not kalender.abruf_fehler
    assert [t.uid for t in kalender.termine.all()] == ["bald"]
    get = [a for a in server.anfragen if a[0] == "GET"]
    assert len(get) == (0 if multiget else 2)


def test_leere_antwort_ohne_eintraege_ist_leerer_kalender(server):
    kalender = _caldav_kalender()
    _gmx_artig(server)
    assert abgleich.abrufen(kalender) == 0


def test_leere_antwort_und_nichts_lesbar_ist_fehler(server):
    """Liefert der Server die Einträge auch einzeln nicht, bleiben die Termine stehen."""
    jetzt = timezone.now().replace(microsecond=0)
    server.anlegen("bald.ics", _einfach_ics("bald", jetzt + dt.timedelta(days=3)))
    kalender = _caldav_kalender()
    Termin.objects.create(kalender=kalender, uid="alt@test", titel="Alt", beginn=jetzt, ende=jetzt)
    _gmx_artig(server, multiget=False)
    echt = caldav._anfrage
    caldav._anfrage = lambda m, a, *r, **k: (
        Antwort(200, {}, "<html></html>") if m == "GET" else echt(m, a, *r, **k)
    )
    with pytest.raises(CalDavFehler, match="nicht aus"):
        abgleich.abrufen(kalender)
    assert kalender.termine.filter(uid="alt@test").exists()


def test_gepackte_antwort_wird_entpackt():
    """GMX schickt große Antworten gepackt (gzip), auch ungefragt."""
    import gzip
    import zlib

    xml = "<d:multistatus xmlns:d='DAV:'>ä</d:multistatus>".encode()
    assert caldav._entpacken(gzip.compress(xml), "gzip") == xml
    assert caldav._entpacken(zlib.compress(xml), "deflate") == xml
    roh = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    assert caldav._entpacken(roh.compress(xml) + roh.flush(), "deflate") == xml
    assert caldav._entpacken(xml, "") == xml
    assert caldav._entpacken(b"", "gzip") == b""
    with pytest.raises(CalDavFehler, match="entpacken"):
        caldav._entpacken(b"kaputt", "gzip")


def test_anfrage_entpackt_und_liest_zeichensatz(monkeypatch):
    import gzip
    import io

    gesendet = {}

    class Oeffner:
        def open(self, anfrage, timeout):
            gesendet.update(anfrage.header_items())
            daten = gzip.compress("\ufeff<a>ü</a>".encode("utf-8"))
            antwort = io.BytesIO(daten)
            antwort.status = 207
            antwort.headers = {
                "Content-Encoding": "gzip",
                "Content-Type": 'application/xml; charset="utf-8"',
            }
            return antwort

    monkeypatch.setattr(caldav.urllib.request, "build_opener", lambda *a: Oeffner())
    monkeypatch.setattr(caldav, "pruefen", lambda adresse: adresse)
    antwort = caldav._anfrage("REPORT", "https://caldav.example.org/k/", "erika", "geheim")
    assert antwort.text == "<a>ü</a>"
    assert gesendet["Accept-encoding"] == "identity"


def test_leere_antwort_eigene_meldung():
    with pytest.raises(CalDavFehler, match="leere Antwort"):
        caldav._xml("  ")


def test_termine_eines_moduls_in_einem_gemeinsamen_kalender(
    admin, admin_client, modul_an, benutzer_mit_rolle, recht_geben
):
    """Die Tafel legt die Termine der Neuanmeldung in einen gemeinsamen Kalender: Sie stehen dann
    nur dort – mit seinem Namen und seiner Farbe, ohne eigene Zeile – und nur für die, die ihn
    sehen."""
    from apps.warteliste.models import Termin as WTermin

    t = TafelEinstellungen.laden()
    t.module = [*t.module, "warteliste"]
    t.save()
    WTermin.objects.create(datum=dt.date(2026, 12, 10), von=dt.time(9))
    k = Kalender.objects.create(name="Allgemein", farbe="2")
    anderer = Kalender.objects.create(name="Vorstand", farbe="3", mit_quellen=["m:warteliste"])
    seite = admin_client.get(reverse("kalender:kalender", args=[k.pk])).content.decode()
    assert "Termine aus „Warteliste“" in seite
    daten = {"name": "Allgemein", "farbe": "2", "mit_quellen": ["m:warteliste"]}
    assert admin_client.post(reverse("kalender:kalender", args=[k.pk]), daten).status_code == 302
    k.refresh_from_db()
    anderer.refresh_from_db()
    assert k.mit_quellen == ["m:warteliste"] and anderer.mit_quellen == []  # nur in einem

    zeitraum = (dt.date(2026, 12, 1), dt.date(2027, 1, 1))
    assert "m:warteliste" not in [q[0] for q in termine.quellen(admin)]
    (e,) = [e for e in termine.eintraege(admin, *zeitraum) if e.titel.startswith("Neuanmeldung")]
    assert (e.quelle, e.farbe, e.kennung) == ("Allgemein", "2", f"k{k.pk}")
    # mit dem Kalender ausgeblendet
    aus = termine.eintraege(admin, *zeitraum, {f"k{k.pk}"})
    assert not [e for e in aus if e.titel.startswith("Neuanmeldung")]
    # wer den Kalender nicht sieht, sieht die Termine im Kalender nicht
    k.sehen.add(Group.objects.get_or_create(name="Vorstand")[0])
    berta = benutzer_mit_rolle("berta", rollen.BUERO)
    recht_geben(rollen.BUERO, "kalender.sehen", "warteliste.sehen")
    assert not [e for e in termine.eintraege(berta, *zeitraum) if e.titel.startswith("Neuanm")]
    # wieder abgewählt: eigene Zeile wie zuvor
    admin_client.post(
        reverse("kalender:kalender", args=[k.pk]), {"name": "Allgemein", "farbe": "2"}
    )
    assert "m:warteliste" in [q[0] for q in termine.quellen(admin)]
