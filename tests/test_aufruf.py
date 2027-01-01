"""Modul Aufruf (ADR 0049, 0050): Modulschalter, Reihenfolge aus dem Kundenstamm, Seiten."""

import datetime as dt
import json
import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.aufruf import ablauf
from apps.aufruf.models import AufrufEinstellungen, AufrufInfo, AufrufTag
from apps.ausgabe.ampel import WOCHENTAGE
from apps.core import datensicherung, hilfe, module
from apps.core.models import TafelEinstellungen
from apps.konten import rechte, rollen
from apps.kunden.models import (
    Abholung,
    Ausgabestelle,
    Haushalt,
    Kundengruppe,
    Person,
    Zusatzfeld,
)
from tests.conftest import PASSWORT

pytestmark = pytest.mark.django_db


def heute():
    return timezone.localdate()


def kuerzel(tag=None):
    return WOCHENTAGE[(tag or heute()).weekday()]


@pytest.fixture
def modul_an(admin):
    t = TafelEinstellungen.laden()
    t.module = ["aufruf"]
    t.save()


def steuer(stelle) -> str:
    """Schlüssel der Steuerungs-Links der Ausgabestelle (statt ihrer Nummer in der Adresse)."""
    return AufrufEinstellungen.laden(stelle).steuer_schluessel


@pytest.fixture
def mitte():
    return Ausgabestelle.objects.create(name="Mitte")


def gruppe(stelle, name, uhrzeit, tage=None):
    return Kundengruppe.objects.create(
        name=name, ausgabestelle=stelle, wochentage=tage if tage is not None else kuerzel(),
        uhrzeit=dt.time(*uhrzeit),
    )  # fmt: skip


def haushalte(g, *nummern, status=Haushalt.Status.AKTIV):
    for n in nummern:
        h = Haushalt.objects.create(kundennummer=n, kundengruppe=g, status=status)
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster")


@pytest.fixture
def tag_daten(mitte):
    """Zwei Gruppen heute (12:00 mit 5, 13:00 mit 4 Haushalten), eine an einem anderen Tag."""
    frueh = gruppe(mitte, "Früh", (12, 0))
    spaet = gruppe(mitte, "Spät", (13, 0))
    anders = gruppe(mitte, "Anders", (12, 0), tage=WOCHENTAGE[(heute().weekday() + 1) % 7])
    haushalte(frueh, "101", "102", "103", "104", "105")
    haushalte(spaet, "201", "202", "203", "204")
    haushalte(anders, "301")
    haushalte(frueh, "199", status=Haushalt.Status.GESPERRT)
    return frueh, spaet


# ── Modulschalter ────────────────────────────────────────────────────────────


def test_modul_aus_ist_unsichtbar(admin_client):
    assert module.aktiv("aufruf") is False
    assert admin_client.get(reverse("aufruf:start")).status_code == 404
    assert admin_client.get(reverse("aufruf:einstellungen")).status_code == 404
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert "aufruf-leiste" not in seite
    assert "aufruf.steuern" in rechte.ALLE  # im Katalog, aber nicht in der Rollenverwaltung
    assert all(r.code != "aufruf.steuern" for _, liste in rechte.bereiche() for r in liste)
    assert 'id="aufruf"' not in admin_client.get(reverse("core:hilfe")).content.decode()


def test_modul_einschalten_in_den_tafel_einstellungen(admin_client):
    seite = admin_client.get(reverse("core:einstellungen")).content.decode()
    assert "Zusätzliche Module" in seite and "Aufruf –" in seite
    antwort = admin_client.post(reverse("core:einstellungen"), {
        "name": "Tafel Musterstadt", "farbe": "#e5007d", "hintergrund_staerke": 15,
        "module": ["aufruf"],
    })  # fmt: skip
    assert antwort.status_code == 302
    assert TafelEinstellungen.laden().module == ["aufruf"]
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert reverse("aufruf:leiste") in seite and "Aufruf, Monitor und Kiosk" in seite
    assert any(r.code == "aufruf.steuern" for _, liste in rechte.bereiche() for r in liste)
    assert 'id="aufruf"' in admin_client.get(reverse("core:hilfe")).content.decode()


def test_rechte_ausgeschalteter_module_bleiben_beim_speichern_der_rolle(admin_client):
    from apps.konten.models import Rolle

    rolle = Rolle.objects.get(gruppe__name=rollen.AUSGABESTELLE)
    assert "aufruf.steuern" in rolle.rechte  # Datenmigration
    antwort = admin_client.post(reverse("konten:rolle", args=[rolle.pk]), {
        "name": rolle.name, "beschreibung": "", "reihenfolge": rolle.reihenfolge,
        "rechte": ["einlass.nutzen"],
    })  # fmt: skip
    assert antwort.status_code == 302
    rolle.refresh_from_db()
    assert "aufruf.steuern" in rolle.rechte


def test_handbuch_kapitel_und_datensicherung():
    kennungen = [k.kennung for k in hilfe.alle_kapitel()]
    assert "aufruf" in kennungen and len(kennungen) == len(set(kennungen))
    assert "aufruf" in datensicherung.EIGENE_APPS
    assert "aufruf.aufruftag" in datensicherung.AUSGENOMMEN
    assert AufrufEinstellungen in datensicherung.modelle("kunden")


# ── Reihenfolge ──────────────────────────────────────────────────────────────


def test_neuer_stand_nur_heutige_gruppen_aktive_haushalte(mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    s = ablauf.neuer_stand(mitte, heute(), e)
    assert [g["name"] for g in s["gruppen"]] == ["Früh", "Spät"]
    assert sorted(s["gruppen"][0]["wartend"]) == ["101", "102", "103", "104", "105"]
    assert sorted(s["gruppen"][1]["wartend"]) == ["201", "202", "203", "204"]


def test_vorrang_zuerst(mitte, tag_daten):
    feld = Zusatzfeld.objects.create(schluessel="schwerbehindert", bezeichnung="Schwerbehindert",
                                     typ=Zusatzfeld.Typ.JA_NEIN)  # fmt: skip
    for n in ("104", "105"):
        p = Haushalt.objects.get(kundennummer=n).personen.get()
        p.zusatz = {"schwerbehindert": True}
        p.save()
    e = AufrufEinstellungen.laden(mitte)
    e.vorrang_feld = feld
    e.save()
    s = ablauf.neuer_stand(mitte, heute(), e)
    assert set(s["gruppen"][0]["wartend"][:2]) == {"104", "105"}
    tag = ablauf.starten(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["priority_flags"][:2] == [True, True] and d["priority_flags"][2] is False
    e.vorrang_symbol = False
    e.save()
    assert ablauf.stand_fuer_anzeige(tag, e, heute())["priority_flags"] == [False] * 3


def test_ablauf_starten_weiter_zurueck_fertig(mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    with pytest.raises(ablauf.AufrufFehler):
        ablauf.weiter(mitte, heute())
    tag = ablauf.starten(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    erste = d["current_numbers"]
    assert len(erste) == 3 and d["current_slot"] == "Früh (12:00)" and d["total_numbers"] == 9
    tag = ablauf.weiter(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert len(d["current_numbers"]) == 2 and d["past_numbers"] == erste
    # „Erledigt“ zählt Eingelassene (Abholung), nicht aufgerufene Batches: noch niemand da → 0
    assert d["can_undo"] and d["total_completed"] == 0
    tag = ablauf.zurueck(mitte, heute())
    assert ablauf.stand_fuer_anzeige(tag, e, heute())["current_numbers"] == erste
    for _ in range(2):
        tag = ablauf.weiter(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["current_slot"] == "Spät (13:00)" and d["slot_index"] == 2
    for _ in range(2):
        tag = ablauf.weiter(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["finished"] and d["total_numbers"] == 9 and d["total_completed"] == 0  # keine Abholung
    tag = ablauf.zurueck(mitte, heute())  # auch der letzte Schritt lässt sich zurücknehmen
    assert not ablauf.stand_fuer_anzeige(tag, e, heute())["finished"]


def test_inaktivitaet_beendet_und_fortsetzen(mitte, tag_daten):
    """Nach der eingestellten Zeit ohne Aktivität gilt die Ausgabe als beendet; „Fortsetzen“ nimmt
    sie wieder auf; 0 schaltet die automatische Beendigung aus (ADR 0050)."""
    e = AufrufEinstellungen.laden(mitte)
    e.beenden_nach_minuten = 90
    e.save()
    ablauf.starten(mitte, heute())
    ablauf.weiter(mitte, heute())
    d = ablauf.stand_fuer_anzeige(ablauf.tag_holen(mitte, heute()), e, heute())
    assert not d["finished"]  # gerade aktiv

    # Alle Aktivitätsspuren auf „vor 91 Minuten“ zurückdrehen → beendet
    alt = (timezone.now() - dt.timedelta(minutes=91)).isoformat()
    tag = ablauf.tag_holen(mitte, heute())
    tag.stand["letzte_aktivitaet"] = alt
    for schritt in tag.stand["rueckgaengig"]:
        schritt["zeitpunkt"] = alt
    tag.gestartet_am = timezone.now() - dt.timedelta(minutes=91)
    tag.save()
    d = ablauf.stand_fuer_anzeige(ablauf.tag_holen(mitte, heute()), e, heute())
    assert d["finished"] and d.get("beendet_inaktiv")

    # Fortsetzen frischt die Aktivität auf → wieder aktiv
    ablauf.fortsetzen(mitte, heute())
    d = ablauf.stand_fuer_anzeige(ablauf.tag_holen(mitte, heute()), e, heute())
    assert not d["finished"]

    # 0 = nie automatisch beenden
    e.beenden_nach_minuten = 0
    e.save()
    tag = ablauf.tag_holen(mitte, heute())
    tag.stand["letzte_aktivitaet"] = alt
    tag.gestartet_am = timezone.now() - dt.timedelta(minutes=91)
    tag.save()
    d = ablauf.stand_fuer_anzeige(ablauf.tag_holen(mitte, heute()), e, heute())
    assert not d.get("beendet_inaktiv")


def test_zaehler_zaehlt_eingelassene(mitte, tag_daten):
    """Der Fortschritt „X/Y“ wächst, sobald jemand eingelassen wird (Abholung), nicht erst beim
    nächsten „Weiter“."""
    e = AufrufEinstellungen.laden(mitte)
    tag = ablauf.starten(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["total_completed"] == 0 and d["total_numbers"] == 9
    # Zwei der gerade Aufgerufenen lassen (Abholung), ohne „Weiter“ zu drücken
    for n in d["current_numbers"][:2]:
        Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=n), datum=heute())
    d = ablauf.stand_fuer_anzeige(ablauf.aktualisieren(mitte, heute()), e, heute())
    assert d["total_completed"] == 2 and d["total_numbers"] == 9  # Zähler sofort gewachsen


def test_aufgerufen_gesamt_zaehlt_jeden_der_aufgerufen_wurde(mitte, tag_daten):
    """„x/y aufgerufen“ in der Leiste: y ist die Zahl aus der Kopfzeile am Einlass, x jeder, der
    schon aufgerufen wurde – auch die gerade angezeigten Nummern, die noch nicht am Einlass
    waren. Wer schon vor seinem Aufruf eingelassen wurde, zählt mit (sonst fehlten am Ende viele).
    Die Kopfzeile zählt nur die am Einlass Angenommenen."""
    from apps.ausgabe import stelle as stellen

    e = AufrufEinstellungen.laden(mitte)  # anzahl = 3, zwei Gruppen mit zusammen 9 Nummern
    tag = ablauf.starten(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert (d["aufgerufen_gesamt"], d["gesamt_heute"]) == (3, 9)  # drei sind aufgerufen
    f = stellen.fortschritt(mitte, heute())
    assert d["gesamt_heute"] == f.erwartet and f.abgeholt == 0  # Kopfzeile: keiner
    # Einer der Aufgerufenen wird angenommen: aufgerufen bleibt, die Kopfzeile zählt ihn
    Abholung.objects.create(
        haushalt=Haushalt.objects.get(kundennummer=d["current_numbers"][0]), datum=heute()
    )
    tag = ablauf.aktualisieren(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["aufgerufen_gesamt"] == 3 and stellen.fortschritt(mitte, heute()).abgeholt == 1
    # Jemand weit hinten in der Schlange wird schon eingelassen: zählt sofort mit
    hinten = tag.stand["gruppen"][1]["wartend"][-1]
    Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=hinten), datum=heute())
    tag = ablauf.aktualisieren(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert (d["aufgerufen_gesamt"], d["gesamt_heute"]) == (4, 9)
    tag = ablauf.weiter(mitte, heute())  # die nächsten der laufenden Gruppe werden aufgerufen
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["aufgerufen_gesamt"] == 3 + len(tag.stand["gruppen"][0]["wartend"][:3]) + 1
    assert ablauf.zaehler(tag, heute()) == (d["aufgerufen_gesamt"], 9)  # wie am Aushang
    while not ablauf.stand_fuer_anzeige(tag, e, heute())["finished"]:
        tag = ablauf.weiter(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["aufgerufen_gesamt"] == 9 == d["gesamt_heute"]  # am Ende alle, nicht weniger


def test_anzahl_einstellbar(mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    e.anzahl = 2
    e.save()
    tag = ablauf.starten(mitte, heute())
    assert len(ablauf.stand_fuer_anzeige(tag, e, heute())["current_numbers"]) == 2


def test_schon_eingelassene_fallen_heraus(mitte, tag_daten):
    tag = ablauf.starten(mitte, heute())
    wartend = tag.stand["gruppen"][0]["wartend"]
    aktuell, spaeter = wartend[0], wartend[4]
    for n in (aktuell, spaeter, "203"):
        Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=n), datum=heute())
    # Gerade aufgerufen und schon am Einlass: sofort aus „Bitte eintreten“, Platz bleibt leer
    e = AufrufEinstellungen.laden(mitte)
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["current_numbers"] == wartend[1:3] and len(d["priority_flags"]) == 2
    assert wartend[3] not in d["current_numbers"]  # niemand wird nachgerufen
    tag = ablauf.weiter(mitte, heute())
    g = tag.stand["gruppen"]
    assert aktuell in g[0]["aufgerufen"]  # war schon aufgerufen: bleibt bei den Erledigten
    assert spaeter in g[0]["eingelassen"] and spaeter not in g[0]["wartend"]
    assert "203" in g[1]["eingelassen"] and "203" not in g[1]["wartend"]
    assert ablauf.abfrage(mitte, heute(), "203")["schon_dran"] is True


def test_eingelassene_bleiben_wenn_ausgeschaltet(mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    e.eingelassene_ausblenden = False
    e.save()
    Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer="203"), datum=heute())
    tag = ablauf.starten(mitte, heute())
    assert "203" in tag.stand["gruppen"][1]["wartend"]
    erster = tag.stand["gruppen"][0]["wartend"][0]
    Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=erster), datum=heute())
    assert erster in ablauf.stand_fuer_anzeige(tag, e, heute())["current_numbers"]


def test_abgleich_mit_dem_kundenstamm(mitte, tag_daten):
    frueh, spaet = tag_daten
    tag = ablauf.starten(mitte, heute())
    aktuell = tag.stand["gruppen"][0]["wartend"][:3]
    weg = tag.stand["gruppen"][0]["wartend"][0]  # gerade aufgerufen: bleibt sichtbar
    Haushalt.objects.filter(kundennummer__in=[weg, "202"]).update(status=Haushalt.Status.BEENDET)
    haushalte(frueh, "106", "107")
    tag = ablauf.aktualisieren(mitte, heute())  # noch nicht: höchstens alle 20 Sekunden
    assert "106" not in tag.stand["gruppen"][0]["wartend"]
    tag.stand["abgeglichen"] = "2000-01-01T00:00:00+00:00"
    tag.save()
    tag = ablauf.aktualisieren(mitte, heute())
    g = tag.stand["gruppen"]
    assert g[0]["wartend"][:3] == aktuell
    assert {"106", "107"} <= set(g[0]["wartend"][3:])
    assert "202" not in g[1]["wartend"]


def test_neu_mischen(mitte, tag_daten):
    ablauf.starten(mitte, heute())
    ablauf.weiter(mitte, heute())
    tag = ablauf.neu_mischen(mitte, heute())
    assert tag.stand["rueckgaengig"] == [] and len(tag.stand["gruppen"][0]["wartend"]) == 5


def test_spaetzuender(mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    e.spaetzuender_versatz = 4
    e.save()
    tag = ablauf.starten(mitte, heute())
    zuerst = tag.stand["gruppen"][0]["wartend"][0]
    with pytest.raises(ablauf.AufrufFehler):
        ablauf.spaetzuender(mitte, heute(), zuerst)  # noch nicht aufgerufen
    ablauf.weiter(mitte, heute())
    ergebnis = ablauf.spaetzuender(mitte, heute(), zuerst)
    assert ergebnis["bereits"] is False and ergebnis["vor_der_nummer"] == 4
    a = ablauf.abfrage(mitte, heute(), zuerst)
    assert a["neu_einsortiert"] is True and a["vor_der_nummer"] == 4
    assert ablauf.spaetzuender(mitte, heute(), zuerst)["bereits"] is True
    # „Zurück“ holt ihn nicht an den alten Platz zurück (sonst stünde er doppelt da)
    tag = ablauf.zurueck(mitte, heute())
    alle = [x for g in tag.stand["gruppen"] for x in g["wartend"] + g["aufgerufen"]]
    assert alle.count(zuerst) == 1
    zeile = next(z for z in ablauf.reihenfolge(tag) if z["nummer"] == zuerst)
    assert "zu spät" in zeile["anmerkung"]


def test_abgeholte_nicht_neu_einsortieren(mitte, tag_daten):
    tag = ablauf.starten(mitte, heute())
    erster, eingelassen = tag.stand["gruppen"][0]["wartend"][0], "203"
    ablauf.weiter(mitte, heute())
    for n, uhr in ((erster, dt.time(13, 41)), (eingelassen, None)):
        Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=n), datum=heute(),
                                uhrzeit=uhr)  # fmt: skip
    a = ablauf.abfrage(mitte, heute(), erster)
    assert a["abgeholt"] is True and a["abgeholt_um"] == "13:41" and a["schon_dran"] is True
    with pytest.raises(ablauf.AufrufFehler, match="um 13:41 schon abgeholt"):
        ablauf.spaetzuender(mitte, heute(), erster)
    with pytest.raises(ablauf.AufrufFehler, match="heute schon abgeholt"):
        ablauf.spaetzuender(mitte, heute(), eingelassen)
    ablauf.weiter(mitte, heute())  # 203 wandert zu den Eingelassenen
    b = ablauf.abfrage(mitte, heute(), eingelassen)
    assert b["abgeholt"] is True and b["abgeholt_um"] == "" and b["eingelassen"] is True
    assert "abgeholt" not in ablauf.abfrage(mitte, heute(), "201")


def test_abfrage_auf_dem_monitor_ist_jetzt_dran(mitte, tag_daten):
    """Wer gerade auf dem Monitor steht, ist „jetzt dran“ – auch an zweiter oder dritter
    Stelle, nicht „gleich dran“. Wer danach kommt, wartet noch (vor_aufruf: bis zum Monitor)."""
    e = AufrufEinstellungen.laden(mitte)
    e.anzahl = 3
    e.save()
    vorab = ablauf.abfrage(mitte, heute(), "101")
    assert vorab["jetzt_dran"] is False  # vor dem Start nie „jetzt“
    tag = ablauf.starten(mitte, heute())
    frueh = tag.stand["gruppen"][0]["wartend"]
    for nummer in frueh[:3]:
        a = ablauf.abfrage(mitte, heute(), nummer)
        assert a["jetzt_dran"] is True and a["schon_dran"] is False and a["vor_der_nummer"] == 0
    vierter, fuenfter = (ablauf.abfrage(mitte, heute(), n) for n in frueh[3:5])
    assert vierter["jetzt_dran"] is False and vierter["vor_der_nummer"] == 3
    assert vierter["vor_aufruf"] == 0 and fuenfter["vor_aufruf"] == 1
    spaet = ablauf.abfrage(mitte, heute(), tag.stand["gruppen"][1]["wartend"][0])
    assert spaet["vor_der_nummer"] == 5 and spaet["vor_aufruf"] == 2
    ablauf.weiter(mitte, heute())
    a = ablauf.abfrage(mitte, heute(), frueh[0])
    assert a["schon_dran"] is True and a["jetzt_dran"] is False
    assert ablauf.abfrage(mitte, heute(), frueh[3])["jetzt_dran"] is True


def test_abfrage(mitte, tag_daten):
    Person.objects.filter(haushalt__kundennummer="201").update(staatsangehoerigkeit="Syrien")
    vorab = ablauf.abfrage(mitte, heute(), "201")
    assert vorab["vorschau"] is True and vorab["gefunden"] and vorab["sprache"] == "ar"
    # eine Nummer, die heute nicht dran ist, verrät keine Sprache (auch wenn es den Kunden gibt)
    fremd = ablauf.abfrage(mitte, heute(), "999999")
    assert fremd["gefunden"] is False and fremd["sprache"] is None
    platz = vorab["gesamt_platz"]
    tag = ablauf.starten(mitte, heute())  # die vorab genannte Reihenfolge bleibt
    assert ablauf.abfrage(mitte, heute(), "201")["gesamt_platz"] == platz
    erster = tag.stand["gruppen"][0]["wartend"][0]
    a = ablauf.abfrage(mitte, heute(), erster)
    assert a["schon_dran"] is False and a["vor_der_nummer"] == 0 and a["jetzt_dran"] is True
    ablauf.weiter(mitte, heute())
    assert ablauf.abfrage(mitte, heute(), erster)["schon_dran"] is True
    assert ablauf.abfrage(mitte, heute(), "301")["gefunden"] is False
    assert ablauf.abfrage(mitte, heute(), " 0201 ")["nummer"] == "201"


def test_keine_gruppe_heute(mitte):
    assert ablauf.abfrage(mitte, heute(), "1")["active"] is False
    with pytest.raises(ablauf.AufrufFehler, match="keine Kundengruppe"):
        ablauf.starten(mitte, heute())


def test_probelauf_als_wochentag(mitte):
    morgen = (heute().weekday() + 1) % 7
    haushalte(gruppe(mitte, "Morgen", (10, 0), tage=WOCHENTAGE[morgen]), "501")
    e = AufrufEinstellungen.laden(mitte)
    e.wochentag_probe = morgen
    e.save()
    tag = ablauf.starten(mitte, heute())
    assert tag.stand["gruppen"][0]["wartend"] == ["501"]


def test_alte_tage_werden_geloescht(mitte, tag_daten):
    alt = AufrufTag.objects.create(ausgabestelle=mitte, datum=heute() - dt.timedelta(days=40))
    ablauf.starten(mitte, heute())
    assert not AufrufTag.objects.filter(pk=alt.pk).exists()


def test_sprachen():
    from apps.aufruf.sprachen import sprachcode

    assert sprachcode("Ukraine") == "uk" and sprachcode("Arabische Republik Syrien") == "ar"
    assert sprachcode("Deutschland") == "de" and sprachcode("") is None
    assert sprachcode("Atlantis") is None


# ── Seiten mit Anmeldung ─────────────────────────────────────────────────────


def test_steuerung_ablauf_ueber_die_seiten(modul_an, admin_client, mitte, tag_daten):
    url = reverse("aufruf:steuerung", args=[steuer(mitte)])
    # Nur eine Ausgabestelle: gleich zur Handy-Steuerung
    assert admin_client.get(reverse("aufruf:start")).url == reverse(
        "aufruf:mobil", args=[steuer(mitte)]
    )
    seite = admin_client.get(url).content.decode()
    assert "Ausgabe starten" in seite and "2 Kundengruppen" in seite
    admin_client.post(reverse("aufruf:starten", args=[steuer(mitte)]))
    seite = admin_client.get(url).content.decode()
    assert "Weiter zu den nächsten Kundennummern" in seite and "Früh (12:00)" in seite
    admin_client.post(reverse("aufruf:weiter", args=[steuer(mitte)]))
    admin_client.post(reverse("aufruf:zurueck", args=[steuer(mitte)]))
    for _ in range(4):
        admin_client.post(reverse("aufruf:weiter", args=[steuer(mitte)]))
    assert "abgeschlossen" in admin_client.get(url).content.decode()
    csv = admin_client.get(reverse("aufruf:liste", args=[steuer(mitte)])).content.decode(
        "utf-8-sig"
    )
    assert csv.startswith("Platz gesamt;Kundengruppe") and "101" in csv and "Erika" not in csv


def test_api_wie_bisher(modul_an, admin_client, mitte, tag_daten):
    def post(name, **daten):
        return admin_client.post(
            reverse(f"aufruf:{name}", args=[steuer(mitte)]),
            json.dumps(daten),
            content_type="application/json",
        ).json()

    status = admin_client.get(reverse("aufruf:api_status", args=[steuer(mitte)])).json()
    assert status["has_active_session"] is False and status["available_days"]
    stand = admin_client.get(reverse("aufruf:api_stand", args=[steuer(mitte)])).json()
    assert "error" in stand
    assert post("api_starten")["success"] is True
    d = post("api_weiter")
    assert d["success"] and d["message"] == "3 Kundennummer(n) bearbeitet" and d["can_undo"]
    assert len(d["current_numbers"]) == 2 and "upcoming_numbers" in d
    erste = admin_client.get(reverse("aufruf:api_stand", args=[steuer(mitte)])).json()[
        "past_numbers"
    ]
    s = post("api_spaetzuender", nummer=erste[0])
    assert s["success"] and s["versatz"] == 30
    assert post("api_spaetzuender")["success"] is False
    abfrage = admin_client.get(reverse("aufruf:api_abfrage", args=[steuer(mitte)]),
                               {"nummer": erste[1]}).json()  # fmt: skip
    assert abfrage["schon_dran"] is True
    assert post("api_zurueck")["success"] is True


def test_mobil_und_steuerung_seiten(modul_an, admin_client, mitte, tag_daten):
    ablauf.starten(mitte, heute())
    seite = admin_client.get(reverse("aufruf:mobil", args=[steuer(mitte)])).content.decode()
    assert "Aktuelle Kunden" in seite and "const SPAET_VERSATZ = 30;" in seite
    assert reverse("aufruf:api_weiter", args=[steuer(mitte)]) in seite


def test_nur_eigene_ausgabestelle(modul_an, client, anmelden, benutzer_mit_rolle, mitte, tag_daten):
    andere = Ausgabestelle.objects.create(name="Nord")
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    anton.ausgabestellen.add(mitte)
    anmelden(client, anton)
    assert client.get(reverse("aufruf:steuerung", args=[steuer(mitte)])).status_code == 200
    assert client.get(reverse("aufruf:steuerung", args=[steuer(andere)])).status_code == 403
    assert client.get(reverse("aufruf:einstellungen")).status_code == 403


# ── Anzeige-Geräte ohne Anmeldung ────────────────────────────────────────────


def test_anzeige_nur_mit_schluessel(modul_an, mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    c = Client()
    assert c.get(reverse("aufruf:monitor", args=["falsch"])).status_code == 404
    seite = c.get(reverse("aufruf:monitor", args=[e.schluessel])).content.decode()
    assert "Ausgabe hat noch nicht begonnen" in seite
    assert "error" in c.get(reverse("aufruf:anzeige_stand", args=[e.schluessel])).json()
    ablauf.starten(mitte, heute())
    seite = c.get(reverse("aufruf:monitor", args=[e.schluessel])).content.decode()
    assert "Bitte eintreten" in seite and "--info-display-width: 45%" in seite
    assert "Erika" not in seite
    d = c.get(reverse("aufruf:anzeige_stand", args=[e.schluessel])).json()
    assert len(d["current_numbers"]) == 3 and d["infos"] == []
    for name in ("anzeige", "kiosk", "abfrage"):
        assert c.get(reverse(f"aufruf:{name}", args=[e.schluessel])).status_code == 200
    kiosk = c.get(reverse("aufruf:kiosk", args=[e.schluessel])).content.decode()
    assert "Mitte" in kiosk and "Frohnhauser" not in kiosk
    a = c.get(reverse("aufruf:anzeige_abfrage", args=[e.schluessel]), {"nummer": "201"}).json()
    assert a["gefunden"] is True
    Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer="201"), datum=heute(),
                            uhrzeit=dt.time(9, 5))  # fmt: skip
    a = c.get(reverse("aufruf:anzeige_abfrage", args=[e.schluessel]), {"nummer": "201"}).json()
    assert a["abgeholt"] is True and "abgeholt_um" not in a  # ohne Anmeldung keine Uhrzeit
    while not ablauf.stand_fuer_anzeige(ablauf.weiter(mitte, heute()), e, heute())["finished"]:
        pass
    seite = c.get(reverse("aufruf:monitor", args=[e.schluessel])).content.decode()
    assert "abgeschlossen" in seite.lower()


def test_anzeige_aus_wenn_modul_aus(admin, mitte):
    e = AufrufEinstellungen.laden(mitte)
    assert Client().get(reverse("aufruf:monitor", args=[e.schluessel])).status_code == 404


def test_layout_vom_monitor(modul_an, mitte):
    e = AufrufEinstellungen.laden(mitte)
    c = Client(enforce_csrf_checks=False)
    url = reverse("aufruf:anzeige_layout", args=[e.schluessel])
    antwort = c.post(url, json.dumps({"nextCustomers": 20, "currentNumbers": 40, "infoDisplay": 60,
                                      "currentNumbersFont": 99, "headerFont": "x"}),
                     content_type="application/json").json()  # fmt: skip
    assert antwort["success"]
    layout = antwort["layout"]
    assert layout["nextCustomers"] + layout["currentNumbers"] + layout["infoDisplay"] == 100
    assert layout["currentNumbersFont"] == 15.0 and layout["headerFont"] == 2.8
    e.refresh_from_db()
    assert e.layout_werte()["current_numbers_font"] == 15.0
    assert c.post(url, "kaputt", content_type="application/json").status_code == 400


def test_infos_auf_dem_monitor(modul_an, admin_client, mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    nord = Ausgabestelle.objects.create(name="Nord")
    antwort = admin_client.post(reverse("aufruf:info_neu"), {
        "titel": "Öffnungszeiten", "art": "text", "text": "Montag bis Freitag", "dauer": 10,
        "reihenfolge": 1, "aktiv": "on",
    })  # fmt: skip
    assert antwort.status_code == 302
    bild = SimpleUploadedFile("bild.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20, "image/png")
    admin_client.post(reverse("aufruf:info_neu"), {
        "titel": "Bild", "art": "bild", "datei": bild, "dauer": 5, "reihenfolge": 2, "aktiv": "on",
    })  # fmt: skip
    fehler = admin_client.post(reverse("aufruf:info_neu"), {
        "titel": "Leer", "art": "pdf", "dauer": 5, "reihenfolge": 3, "aktiv": "on",
    })  # fmt: skip
    assert "Bitte ein PDF hochladen." in fehler.content.decode()
    admin_client.post(reverse("aufruf:info_neu"), {
        "titel": "Nur Nord", "art": "text", "text": "x", "dauer": 5, "reihenfolge": 4,
        "aktiv": "on", "ausgabestellen": [nord.pk],
    })  # fmt: skip
    ablauf.starten(mitte, heute())
    c = Client()
    seite = c.get(reverse("aufruf:monitor", args=[e.schluessel])).content.decode()
    assert "Montag bis Freitag" in seite and "Nur Nord" not in seite
    info = AufrufInfo.objects.get(titel="Bild")
    datei = c.get(reverse("aufruf:anzeige_datei", args=[e.schluessel, info.pk]))
    assert datei.status_code == 200 and datei["X-Frame-Options"] == "SAMEORIGIN"
    nord_e = AufrufEinstellungen.laden(nord)
    url = reverse("aufruf:anzeige_datei", args=[nord_e.schluessel, info.pk])
    assert c.get(url).status_code == 200
    nur_nord = AufrufInfo.objects.get(titel="Nur Nord")
    url = reverse("aufruf:anzeige_datei", args=[e.schluessel, nur_nord.pk])
    assert c.get(url).status_code == 404
    assert len(c.get(reverse("aufruf:anzeige_stand", args=[e.schluessel])).json()["infos"]) == 2
    admin_client.post(reverse("aufruf:info_loeschen", args=[info.pk]))
    assert not AufrufInfo.objects.filter(pk=info.pk).exists()


def test_einstellungen_und_neue_links(modul_an, admin_client, mitte):
    e = AufrufEinstellungen.laden(mitte)
    seite = admin_client.get(reverse("aufruf:einstellungen")).content.decode()
    assert reverse("aufruf:monitor", args=[e.schluessel]) in seite
    antwort = admin_client.post(reverse("aufruf:einstellungen_stelle", args=[mitte.pk]), {
        "aktiv": "on", "anzahl": 4, "spaetzuender_versatz": 20, "vorrang_symbol": "on",
        "info_rotation": "on", "beenden_nach_minuten": 90,
        "eingelassene_ausblenden": "on", "wochentag_probe": "", "zu_spaet_minuten": 15,
    })  # fmt: skip
    assert antwort.status_code == 302
    e.refresh_from_db()
    assert (e.anzahl, e.spaetzuender_versatz) == (4, 20)
    alt = e.schluessel
    # Neue Links sind bewusst umständlich: eigene Seite, Folgen bestätigen, eigenes Passwort
    neu = reverse("aufruf:schluessel_neu", args=[mitte.pk])
    seite = admin_client.get(neu).content.decode()
    assert "zeigen" in seite and "nichts mehr an" in seite and 'name="passwort"' in seite
    for daten in ({}, {"verstanden": "on"}, {"passwort": PASSWORT},
                  {"verstanden": "on", "passwort": "falsch"}):  # fmt: skip
        assert admin_client.post(neu, daten).status_code == 200
        e.refresh_from_db()
        assert e.schluessel == alt
    falsch = admin_client.post(neu, {"verstanden": "on", "passwort": "falsch"})
    assert "Das Passwort stimmt nicht" in falsch.content.decode()
    steuerung_vorher = e.steuer_schluessel
    antwort = admin_client.post(neu, {"verstanden": "on", "passwort": PASSWORT})
    assert antwort.status_code == 302
    e.refresh_from_db()
    assert e.schluessel != alt and e.steuer_schluessel == steuerung_vorher
    assert Client().get(reverse("aufruf:monitor", args=[alt])).status_code == 404
    # auf der Übersicht steht kein Knopf mehr, der die Links mit einem Klick ändert
    uebersicht = admin_client.get(reverse("aufruf:einstellungen")).content.decode()
    assert f'action="{neu}"' not in uebersicht and f'href="{neu}"' in uebersicht


def test_steuerung_nur_ueber_den_schluessel(modul_an, admin_client, mitte):
    """Die Adressen der Steuerung enthalten einen zufälligen Schlüssel, nicht die Nummer der
    Ausgabestelle; mit der Nummer gibt es die Seite nicht."""
    schluessel = steuer(mitte)
    e = AufrufEinstellungen.laden(mitte)
    assert len(schluessel) >= 30 and schluessel != e.schluessel
    assert admin_client.get(reverse("aufruf:steuerung", args=[schluessel])).status_code == 200
    assert admin_client.get(reverse("aufruf:mobil", args=[schluessel])).status_code == 200
    assert admin_client.get(f"/aufruf/{mitte.pk}/").status_code == 404
    assert admin_client.get(f"/aufruf/{mitte.pk}/mobil/").status_code == 404
    # der Schlüssel der Anzeige-Geräte öffnet die Steuerung nicht
    assert admin_client.get(reverse("aufruf:steuerung", args=[e.schluessel])).status_code == 404
    # ohne Anmeldung hilft auch der richtige Schlüssel nicht
    assert Client().get(reverse("aufruf:steuerung", args=[schluessel])).status_code == 302
    uebersicht = admin_client.get(reverse("aufruf:einstellungen")).content.decode()
    assert reverse("aufruf:mobil", args=[schluessel]) in uebersicht
    start = admin_client.get(reverse("aufruf:start"))
    assert start.url == reverse("aufruf:mobil", args=[schluessel])


def test_migration_gibt_jeder_ausgabestelle_einen_eigenen_schluessel(mitte):
    andere = Ausgabestelle.objects.create(name="Nord")
    assert steuer(mitte) != steuer(andere)


# ── Hinweis am Einlass ───────────────────────────────────────────────────────


def test_einlass_hinweise(mitte, tag_daten):
    h = Haushalt.objects.get(kundennummer="201")
    assert ablauf.einlass(h, heute()) == []  # Aufruf nicht gestartet
    tag = ablauf.starten(mitte, heute())
    erster = Haushalt.objects.get(kundennummer=tag.stand["gruppen"][0]["wartend"][0])
    assert "Gerade aufgerufen" in ablauf.einlass(erster, heute())[0]["text"]
    hinweis = ablauf.einlass(h, heute())[0]
    assert hinweis["farbe"] == "gelb" and hinweis["text"].startswith("Noch nicht aufgerufen: ")
    assert hinweis["text"].endswith("zu früh") and "Kundengruppe" not in hinweis["text"]
    assert hinweis["ampel"] == "Kunde ist zu früh (Aufruf)" and hinweis["wort"] == "ZU FRÜH"
    ablauf.weiter(mitte, heute())
    hinweis = ablauf.einlass(erster, heute())[0]
    assert hinweis["farbe"] == "gruen" and hinweis["text"].startswith("Aufgerufen um")
    # 20 Minuten später: zu spät (Vorgabe 15 Minuten)
    tag = ablauf.tag_holen(mitte, heute())
    frueher = timezone.now() - dt.timedelta(minutes=20)
    tag.stand["rueckgaengig"][-1]["zeitpunkt"] = frueher.isoformat()
    tag.save()
    hinweis = ablauf.einlass(erster, heute())[0]
    assert (
        hinweis["farbe"] == "rot"
        and "Zu spät" in hinweis["text"]
        and "20 Minuten" in hinweis["text"]
    )
    assert hinweis["knopf"]["text"] == "30 Nummern verschieben"  # Vorgabe 30 Plätze
    assert hinweis["wort"] == "ZU SPÄT"  # grüne Ampel, Gelb blinkt dazu
    assert "30 wartende Nummern" in hinweis["knopf"]["erklaerung"]
    e = AufrufEinstellungen.laden(mitte)
    e.zu_spaet_minuten = 0
    e.save()
    assert ablauf.einlass(erster, heute())[0]["farbe"] == "gruen"
    ablauf.spaetzuender(mitte, heute(), erster.kundennummer)
    assert "neu einsortiert" in ablauf.einlass(erster, heute())[0]["text"]
    assert ablauf.einlass(erster, heute())[0]["wort"] == "ZU FRÜH"
    fremd = Haushalt.objects.get(kundennummer="301")
    assert ablauf.einlass(fremd, heute())[0]["text"] == "Nicht in der heutigen Aufruf-Liste"


def test_einlass_karte_zeigt_aufruf(modul_an, admin_client, mitte, tag_daten):
    ablauf.starten(mitte, heute())
    seite = admin_client.get(reverse("ausgabe:empfang"), {"nummer": "201"}).content.decode()
    assert "Aufruf:</strong> Noch nicht aufgerufen" in seite
    assert "ampel-blinkt" in seite and "ZU FRÜH" in seite  # Grün leuchtet, Gelb blinkt dazu
    assert "lampe lampe-gelb an" in seite
    assert "Kunde ist zu früh (Aufruf)" in seite and "Abholung möglich" in seite
    assert "Abholung eintragen" in seite
    t = TafelEinstellungen.laden()
    t.module = []
    t.save()
    seite = admin_client.get(reverse("ausgabe:empfang"), {"nummer": "201"}).content.decode()
    assert "Noch nicht aufgerufen" not in seite


def test_steuerung_ueber_die_leiste_im_neuen_tab(modul_an, admin_client, mitte):
    """Kein eigener Menüeintrag mehr: Der Kasten „Aufruf“ unter dem Menü führt zur Steuerung –
    sobald es eine Ausgabestelle gibt, die aufruft."""
    Ausgabestelle.objects.create(name="Nord")  # zwei Stellen: keine ist von selbst gewählt
    seite = admin_client.get(reverse("aufruf:leiste")).content.decode()
    link = f'href="{reverse("aufruf:start")}"'
    stelle = seite.index(link)
    assert 'target="_blank"' in seite[stelle : stelle + 200]
    assert "oben im Menü die Ausgabestelle wählen" in seite


def test_zurueckgenommene_abholung_kommt_an_alten_platz(mitte, tag_daten):
    from apps.ausgabe import korrekturen

    tag = ablauf.starten(mitte, heute())
    wartend = list(tag.stand["gruppen"][0]["wartend"])  # 5 Nummern, 3 werden angezeigt
    versehentlich, danach = wartend[3], wartend[4]
    abholung = Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=versehentlich),
                                       datum=heute())  # fmt: skip
    spaet_letzter = tag.stand["gruppen"][1]["wartend"][-1]
    letzte = Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=spaet_letzter),
                                     datum=heute())  # fmt: skip
    tag = ablauf.aktualisieren(mitte, heute())
    tag.stand["abgeglichen"] = "2000-01-01T00:00:00+00:00"
    tag.save()
    tag = ablauf.aktualisieren(mitte, heute())
    g = tag.stand["gruppen"]
    assert versehentlich in g[0]["eingelassen"] and spaet_letzter in g[1]["eingelassen"]
    # Korrekturwunsch genehmigt: Abholungen weg -> beim nächsten Abgleich zurück an den alten Platz
    for a in (abholung, letzte):
        k = korrekturen.beantragen("abholung", a.pk, grund="Versehentlich gebucht", anmerkung="",
                                   von="anton")  # fmt: skip
        korrekturen.entscheiden(k, annehmen=True, von="chefin")
    tag.stand["abgeglichen"] = "2000-01-01T00:00:00+00:00"
    tag.save()
    tag = ablauf.aktualisieren(mitte, heute())
    g = tag.stand["gruppen"]
    assert versehentlich not in g[0]["eingelassen"]
    assert g[0]["wartend"].index(versehentlich) == g[0]["wartend"].index(danach) - 1
    assert g[1]["wartend"][-1] == spaet_letzter  # war die letzte: wieder ans Ende


def test_zurueckgenommen_nachdem_platz_vorbei_ist(mitte, tag_daten):
    e = AufrufEinstellungen.laden(mitte)
    e.anzahl = 1
    e.save()
    tag = ablauf.starten(mitte, heute())
    wartend = list(tag.stand["gruppen"][0]["wartend"])
    x = wartend[2]
    a = Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=x), datum=heute())
    for _ in range(3):  # 4 Nummern (auch der Nachfolger) sind dran gewesen
        tag = ablauf.weiter(mitte, heute())
    assert x in tag.stand["gruppen"][0]["eingelassen"]
    a.delete()
    tag.stand["abgeglichen"] = "2000-01-01T00:00:00+00:00"
    tag.save()
    tag = ablauf.aktualisieren(mitte, heute())
    g = tag.stand["gruppen"][tag.stand["index"]]
    assert g["wartend"][1] == x  # als nächste nach der gerade angezeigten


def test_zurueckgenommen_wenn_gruppe_oder_tag_schon_fertig(mitte, tag_daten):
    tag = ablauf.starten(mitte, heute())
    x = tag.stand["gruppen"][0]["wartend"][4]
    a = Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=x), datum=heute())
    while not ablauf.stand_fuer_anzeige(
        ablauf.weiter(mitte, heute()), AufrufEinstellungen.laden(mitte), heute()
    )["finished"]:
        pass  # fmt: skip
    a.delete()
    tag = ablauf.tag_holen(mitte, heute())
    tag.stand["abgeglichen"] = "2000-01-01T00:00:00+00:00"
    tag.save()
    tag = ablauf.aktualisieren(mitte, heute())
    letzte = tag.stand["gruppen"][-1]
    assert tag.stand["index"] == len(tag.stand["gruppen"]) - 1 and x in letzte["wartend"]


# ── Kurz-Steuerung unter dem Menü ────────────────────────────────────────────


def test_knoepfe_nur_auf_der_einlass_seite(
    modul_an, mitte, tag_daten, benutzer_mit_rolle, anmelden
):
    """Hereinrufen, starten, zurück nur am Einlass; sonst zeigt der Kasten nur, wer dran ist."""
    konto = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    konto.ausgabestellen.set([mitte])
    c = anmelden(Client(), konto)
    url = reverse("aufruf:leiste")
    assert f'hx-get="{url}"' in c.get(reverse("core:start")).content.decode()
    assert f'hx-get="{url}?steuern=1"' in c.get(reverse("ausgabe:empfang")).content.decode()
    ablauf.starten(mitte, heute())
    nur_info = c.get(url).content.decode()
    assert "Bitte eintreten" in nur_info and "/" in nur_info  # Gruppe und Fortschritt
    assert "hereinrufen</button>" not in nur_info and "hx-post" not in nur_info
    am_einlass = c.get(url, {"steuern": "1"}).content.decode()
    assert "hereinrufen</button>" in am_einlass
    # Ohne steuern=1 schaltet auch ein POST nicht weiter
    vorher = ablauf.tag_holen(mitte, heute()).stand
    c.post(url, {"aktion": "weiter"})
    assert ablauf.tag_holen(mitte, heute()).stand == vorher


def test_leiste_unter_dem_menue(modul_an, mitte, tag_daten, benutzer_mit_rolle, anmelden):
    konto = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    konto.ausgabestellen.set([mitte])
    c = anmelden(Client(), konto)
    url = reverse("aufruf:leiste")
    start = c.get(reverse("core:start")).content.decode()
    assert f'hx-get="{url}"' in start
    assert 'hx-trigger="load, every 5s, einlassGeaendert from:body"' in start
    seite = c.get(url).content.decode()  # nicht auf der Einlass-Seite: nur anzeigen
    assert "Heute noch nicht gestartet" in seite and "Starten am Einlass" in seite
    assert "Aufruf starten" not in seite
    seite = c.get(url, {"steuern": "1"}).content.decode()
    assert "Aufruf starten" in seite
    assert f'href="{reverse("aufruf:mobil", args=[steuer(mitte)])}"' in seite  # „Aufruf ↗“
    seite = c.post(url, {"aktion": "starten", "steuern": "1"}).content.decode()
    erste = ablauf.tag_holen(mitte, heute()).stand["gruppen"][0]["wartend"][:3]
    assert "Bitte eintreten" in seite and all(f">{n}</span>" in seite for n in erste)
    seite = c.post(url, {"aktion": "weiter", "steuern": "1"}).content.decode()
    assert f">{erste[0]}</span>" not in seite and "letzten Schritt zurück" in seite
    seite = c.post(url, {"aktion": "zurueck", "steuern": "1"}).content.decode()
    assert f">{erste[0]}</span>" in seite
    # Unbekannte Aktion ändert nichts; Fehler werden angezeigt
    assert c.post(url, {"aktion": "loeschen", "steuern": "1"}).status_code == 200
    ablauf.weiter(mitte, heute())
    ablauf.weiter(mitte, heute())
    ablauf.weiter(mitte, heute())
    ablauf.weiter(mitte, heute())
    seite = c.get(url, {"steuern": "1"}).content.decode()
    assert "Ausgabe beendet" in seite and "Nummern aufgerufen" in seite
    assert "neu starten" in seite and "letzten Schritt zurück" in seite
    assert 'role="alert"' not in seite
    # neu starten: wieder von vorn
    seite = c.post(url, {"aktion": "neustart", "steuern": "1"}).content.decode()
    assert "Bitte eintreten" in seite and "Ausgabe beendet" not in seite


def test_leiste_fehler_und_ohne_stelle(modul_an, mitte, benutzer_mit_rolle, anmelden):
    konto = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    c = anmelden(Client(), konto)
    Ausgabestelle.objects.create(name="Nord")
    url = reverse("aufruf:leiste")
    seite = c.get(url).content.decode()  # keine Stelle gewählt: nur der Weg zur Steuerung
    assert reverse("aufruf:start") in seite and "Bitte eintreten" not in seite
    konto.ausgabestellen.set([mitte])
    # Heute keine Ausgabe an der Stelle: kein Kasten, auch nach „Ausgabe beendet“
    assert c.post(url, {"aktion": "weiter", "steuern": "1"}).content == b""
    Kundengruppe.objects.create(name="Täglich", ausgabestelle=mitte,
                                wochentage="Mo, Di, Mi, Do, Fr, Sa, So")  # fmt: skip
    seite = c.post(url, {"aktion": "weiter", "steuern": "1"}).content.decode()  # nicht gestartet
    assert 'role="alert"' in seite and "Aufruf starten" in seite
    t = TafelEinstellungen.laden()
    t.module = []
    t.save()
    assert "aufruf-leiste" not in c.get(reverse("core:start")).content.decode()


def test_einlass_knopf_verschieben(modul_an, mitte, tag_daten, benutzer_mit_rolle, anmelden,
                                   recht_nehmen):  # fmt: skip
    e = AufrufEinstellungen.laden(mitte)
    e.spaetzuender_versatz = 3
    e.save()
    tag = ablauf.starten(mitte, heute())
    erster = tag.stand["gruppen"][0]["wartend"][0]
    ablauf.weiter(mitte, heute())
    tag = ablauf.tag_holen(mitte, heute())
    frueher = timezone.now() - dt.timedelta(minutes=20)
    tag.stand["rueckgaengig"][-1]["zeitpunkt"] = frueher.isoformat()
    tag.save()
    konto = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    konto.ausgabestellen.set([mitte])
    c = anmelden(Client(), konto)
    seite = c.get(reverse("ausgabe:empfang"), {"nummer": erster}).content.decode()
    url = reverse("aufruf:verschieben", args=[steuer(mitte), erster])
    assert f'action="{url}"' in seite and "3 Nummern verschieben" in seite
    assert "wartende Nummern hinter den gerade aufgerufenen" in seite  # Erklärung (Maus darüber)
    antwort = c.post(url, follow=True)
    seite = antwort.content.decode()
    assert antwort.redirect_chain[-1][0].endswith(f"?nummer={erster}")
    assert "3 Plätze später einsortiert" in seite and "Nummern zu früh" in seite
    assert "bereits neu einsortiert" in c.post(url, follow=True).content.decode()
    # Fehler (nicht in der Liste) als Meldung; ohne Recht kein Knopf und kein Zugriff
    assert (
        "noch nicht aufgerufen"
        in c.post(
            reverse("aufruf:verschieben", args=[steuer(mitte), "999"]), follow=True
        ).content.decode()
    )
    recht_nehmen(rollen.AUSGABESTELLE, "aufruf.steuern")
    assert c.post(url).status_code == 403
    seite = c.get(reverse("ausgabe:empfang"), {"nummer": erster}).content.decode()
    assert "Nummern verschieben" not in seite


def test_ausgabestelle_ohne_aufruf(modul_an, admin_client, mitte, tag_daten, benutzer_mit_rolle,
                                   anmelden):  # fmt: skip
    """Nicht jede Ausgabestelle ruft auf: aus = kein Kasten, keine Steuerung, kein Hinweis."""
    tag = ablauf.starten(mitte, heute())
    nummer = tag.stand["gruppen"][0]["wartend"][4]
    admin_client.post(
        reverse("aufruf:einstellungen_stelle", args=[mitte.pk]),
        {
            "anzahl": 3,
            "spaetzuender_versatz": 30,
            "zu_spaet_minuten": 15,
            "beenden_nach_minuten": 90,
            "wochentag_probe": "",
        },
    )  # fmt: skip  (ohne „aktiv“ = ausgeschaltet)
    assert AufrufEinstellungen.laden(mitte).aktiv is False
    assert (
        "Kein Aufruf an dieser Ausgabestelle"
        in admin_client.get(reverse("aufruf:einstellungen")).content.decode()
    )
    konto = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    konto.ausgabestellen.set([mitte])
    c = anmelden(Client(), konto)
    assert c.get(reverse("aufruf:leiste")).content == b""
    assert c.get(reverse("aufruf:steuerung", args=[steuer(mitte)])).status_code == 403
    # Auch ohne gewählte Ausgabestelle: Wer nur an Stellen ohne Aufruf arbeitet, sieht keinen
    # Kasten; kommt eine teilnehmende Stelle dazu, erscheint der Weg zur Steuerung
    konto.gewaehlte_stelle = None
    konto.save()
    assert c.get(reverse("aufruf:leiste")).content == b""
    nord = Ausgabestelle.objects.create(name="Nord")
    konto.ausgabestellen.add(nord)
    assert reverse("aufruf:start") in c.get(reverse("aufruf:leiste")).content.decode()
    assert ablauf.einlass(Haushalt.objects.get(kundennummer=nummer), heute()) == []


def test_einlass_an_stelle_ohne_aufruf_zeigt_nichts(modul_an, admin_client, mitte, tag_daten):
    """Aufruf an der Einlass-Stelle aus: kein „zu früh“, kein Blinken, kein Verschieben – auch
    nicht für Kunden einer anderen Stelle, an der der Aufruf läuft."""
    tag = ablauf.starten(mitte, heute())
    nummer = tag.stand["gruppen"][0]["wartend"][4]
    h = Haushalt.objects.get(kundennummer=nummer)
    nord = Ausgabestelle.objects.create(name="Nord")
    assert ablauf.einlass(h, heute(), nord)  # Aufruf an Nord an: Hinweis von Mitte
    e = AufrufEinstellungen.laden(nord)
    e.aktiv = False
    e.save()
    assert ablauf.einlass(h, heute(), nord) == []
    admin = admin_client.get(reverse("core:start")).wsgi_request.user
    admin.gewaehlte_stelle = nord
    admin.save()
    seite = admin_client.get(reverse("ausgabe:empfang"), {"nummer": nummer}).content.decode()
    assert "Aufruf:" not in seite and "ampel-blinkt" not in seite
    assert "zu früh" not in seite and "Nummern verschieben" not in seite


# ── Am Kiosk gemeldet: grün, sonst dunkelrot ────────────────────────────────


def test_kiosk_meldung_faerbt_die_nummern(modul_an, mitte, tag_daten, admin, admin_client):
    from apps.aufruf.models import KioskMeldung
    from apps.kunden.models import Abholung

    e = AufrufEinstellungen.laden(mitte)
    tag = ablauf.starten(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["present_flags"] is None and d["kiosk_numbers"] is None  # noch niemand gemeldet
    erste, zweite = d["current_numbers"][:2]
    naechste = d["next_numbers"][0]

    c = Client()
    abfrage = reverse("aufruf:anzeige_abfrage", args=[e.schluessel])
    c.get(abfrage, {"nummer": zweite})  # Abfrage-Seite zählt nicht
    assert not KioskMeldung.objects.exists()
    c.get(abfrage, {"nummer": f"00{erste}", "kiosk": "1"})  # führende Nullen egal
    c.get(abfrage, {"nummer": erste, "kiosk": "1"})  # zweimal: einmal gemeldet
    c.get(abfrage, {"nummer": "999", "kiosk": "1"})  # unbekannt: nichts
    assert list(KioskMeldung.objects.values_list("kundennummer", flat=True)) == [erste]

    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["present_flags"][:2] == [True, False] and d["kiosk_numbers"] == [erste]
    assert not any(d["next_present_flags"])
    # Geräte ohne Anmeldung (Monitor) erfahren nicht, wer da ist
    oeffentlich = c.get(reverse("aufruf:anzeige_stand", args=[e.schluessel])).json()
    assert "present_flags" not in oeffentlich and "kiosk_numbers" not in oeffentlich
    # Kasten unter dem Menü und Steuerung am PC: grün bzw. dunkelrot
    admin.gewaehlte_stelle = mitte
    admin.save()
    leiste = admin_client.get(reverse("aufruf:leiste")).content.decode()
    assert f'class="nr-da" title=" am Kiosk gemeldet">{erste}<' in leiste
    assert f'class="nr-fehlt" title=" nicht am Kiosk gemeldet">{zweite}<' in leiste
    assert f'<span class="nr-fehlt">{naechste}</span>' in leiste
    steuerung = admin_client.get(reverse("aufruf:steuerung", args=[steuer(mitte)])).content.decode()
    assert "number-item nr-da" in steuerung and "number-item nr-fehlt" in steuerung
    assert f'preview-number nr-fehlt">{naechste}<' in steuerung

    # Abgeholt: sofort auch aus „Danach“ heraus; schon Abgeholte melden sich nicht mehr an
    h = Haushalt.objects.get(kundennummer=naechste)
    Abholung.objects.create(haushalt=h, datum=heute())
    assert naechste not in ablauf.stand_fuer_anzeige(tag, e, heute())["next_numbers"]
    c.get(abfrage, {"nummer": naechste, "kiosk": "1"})
    assert not KioskMeldung.objects.filter(kundennummer=naechste).exists()
    # Meldungen gelten nur für den Tag
    KioskMeldung.objects.update(datum=heute() - dt.timedelta(days=1))
    ablauf.kiosk_melden(mitte, heute(), zweite)
    assert ablauf.am_kiosk(mitte, heute()) == {zweite}
    assert KioskMeldung.objects.count() == 1


def test_alle_aufgerufenen_schon_am_einlass(modul_an, mitte, tag_daten, admin, admin_client):
    from apps.kunden.models import Abholung

    e = AufrufEinstellungen.laden(mitte)
    tag = ablauf.starten(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["alle_eingelassen"] is False
    erste = d["current_numbers"]
    for nummer in erste:
        Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=nummer), datum=heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["current_numbers"] == [] and d["alle_eingelassen"] and not d["finished"]
    seite = admin_client.get(reverse("aufruf:steuerung", args=[steuer(mitte)])).content.decode()
    assert "Alle Aufgerufenen sind schon am Einlass" in seite
    assert "Kundengruppe abgeschlossen" not in seite and "Weiter zu den nächsten" in seite
    # Der große Monitor draußen zeigt sie bis zum nächsten „Weiter“ weiter an
    monitor = Client().get(reverse("aufruf:monitor", args=[e.schluessel])).content.decode()
    assert all(re.search(rf'number-value">\s*{n}\s*<', monitor) for n in erste)
    stand = reverse("aufruf:anzeige_stand", args=[e.schluessel])
    assert f"{stand}?monitor=1" in monitor
    d = Client().get(stand, {"monitor": "1"}).json()
    assert d["current_numbers"] == erste and not d["alle_eingelassen"]
    assert Client().get(stand).json()["current_numbers"] == []  # Nummern-Anzeige: sofort weg
    admin.gewaehlte_stelle = mitte
    admin.save()
    assert "Alle schon am Einlass" in admin_client.get(reverse("aufruf:leiste")).content.decode()
    # Weiter geht es nie von selbst, nur mit dem Knopf
    tag = ablauf.aktualisieren(mitte, heute())
    assert (
        tag.stand["rueckgaengig"] == [] and tag.stand["gruppen"][0]["wartend"][: e.anzahl] == erste
    )
    tag = ablauf.weiter(mitte, heute())
    assert ablauf.stand_fuer_anzeige(tag, e, heute())["current_numbers"] != erste


def test_gruppen_nach_beginn_auch_aus_dem_namen(modul_an, mitte):
    from apps.ausgabe import ausgabetag

    for name in ("Zentrale 14:30-15:00", "Zentrale 13:00-13:30", "Zentrale 12.30-13.00"):
        haushalte(Kundengruppe.objects.create(name=name, ausgabestelle=mitte,
                                              wochentage=kuerzel()), name[-5:])  # fmt: skip
    spaet = gruppe(mitte, "Ohne Zeit im Namen", (14, 0))
    haushalte(spaet, "9")
    assert [g.name for g in ablauf.gruppen_heute(mitte, heute())] == [
        "Zentrale 12.30-13.00",
        "Zentrale 13:00-13:30",
        "Ohne Zeit im Namen",
        "Zentrale 14:30-15:00",
    ]
    assert ausgabetag.beginn(Kundengruppe(name="ohne")) is None
    tag = ablauf.starten(mitte, heute())
    assert [g["zeit"] for g in tag.stand["gruppen"]] == ["12:30", "13:00", "14:00", "14:30"]
    assert ablauf.gruppe_titel(tag.stand["gruppen"][0]) == "Zentrale 12.30-13.00"
    assert ablauf.gruppe_titel(tag.stand["gruppen"][2]) == "Ohne Zeit im Namen (14:00)"
    # Uhrzeit nachgetragen: noch nicht begonnene Gruppen ordnen sich neu
    spaet.uhrzeit = dt.time(15, 0)
    spaet.save()
    stand = tag.stand
    ablauf.abgleichen(stand, mitte, heute(), AufrufEinstellungen.laden(mitte))
    assert [g["name"] for g in stand["gruppen"]][-2:] == ["Zentrale 14:30-15:00",
                                                          "Ohne Zeit im Namen"]  # fmt: skip
    assert stand["gruppen"][0]["name"] == "Zentrale 12.30-13.00"  # laufende bleibt


def test_danach_am_gruppenende_mit_der_naechsten_gruppe(mitte, tag_daten, admin_client):
    """Geht die laufende Gruppe zu Ende, zeigt „Danach“ die ersten Nummern der nächsten Gruppe –
    nicht nichts, obwohl noch Kunden warten."""
    e = AufrufEinstellungen.laden(mitte)
    e.anzahl = 2
    e.save()
    tag = ablauf.starten(mitte, heute())
    frueh, spaet = (g["wartend"][:] for g in tag.stand["gruppen"])
    ablauf.weiter(mitte, heute())  # Früh: 2 erledigt, 2 aufgerufen, 1 danach
    tag = ablauf.weiter(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    assert d["current_numbers"] == frueh[4:5] and d["next_numbers"] == []
    assert d["following_numbers"] == spaet and d["following_slot"].startswith("Spät")
    # Kasten am Einlass: „Danach: … dann Spät (13:00): …“
    t = TafelEinstellungen.laden()
    t.module = ["aufruf"]
    t.save()
    admin = tag.ausgabestelle.mitarbeitende.model.objects.get(username="chefin")
    admin.gewaehlte_stelle = mitte
    admin.save()
    inhalt = admin_client.get(reverse("aufruf:leiste")).content.decode()
    assert "Danach:" in inhalt and "dann Spät" in inhalt and spaet[0] in inhalt


def _mailserver_einrichten():
    from apps.core import geheimnis
    from apps.core.models import MailEinstellungen

    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()


def test_reihenfolge_csv_mit_markierung(modul_an, mitte):
    from apps.aufruf import reihenfolge

    stand = {
        "gruppen": [
            {"name": "Zentrale Mo 13:00", "eingelassen": ["201", "202"], "aufgerufen": ["203"]},
        ],
        "spaetzuender": {"202": {"versatz": 10, "neuer_platz": 15, "zeit": "13:42"}},
    }  # fmt: skip
    tag = AufrufTag.objects.create(ausgabestelle=mitte, datum=heute(), stand=stand)
    text = reihenfolge.csv_text(tag)
    assert "Reihenfolge;Kundengruppe;Kundennummer;zurückgestellt" in text
    # tatsächliche Reihenfolge: 201, dann 202 (zurückgestellt, mit Versatz/Platz/Zeit), dann 203
    assert "1;Zentrale Mo 13:00;201;;;;" in text
    assert "2;Zentrale Mo 13:00;202;ja;10;15;13:42" in text
    assert "3;Zentrale Mo 13:00;203;;;;" in text
    assert "Erika" not in text  # nur Nummern, keine Namen


def test_reihenfolge_mail_bei_abschluss(modul_an, mitte):
    from django.core import mail as django_mail

    from apps.aufruf import reihenfolge

    _mailserver_einrichten()
    e = AufrufEinstellungen.laden(mitte)
    e.reihenfolge_mail = "einlass@example.org"
    e.save()
    tag = AufrufTag.objects.create(
        ausgabestelle=mitte, datum=heute(),
        stand={"gruppen": [{"name": "Zentrale", "eingelassen": ["201"], "aufgerufen": []}],
               "spaetzuender": {}},
    )  # fmt: skip
    reihenfolge.bei_abschluss(tag, e)
    assert len(django_mail.outbox) == 1
    nachricht = django_mail.outbox[0]
    assert nachricht.to == ["einlass@example.org"]
    assert nachricht.attachments and nachricht.attachments[0][0].endswith(".csv")
    tag.refresh_from_db()
    assert tag.stand.get("reihenfolge_gesendet") is True
    reihenfolge.bei_abschluss(tag, e)  # kein zweiter Versand
    assert len(django_mail.outbox) == 1


def test_reihenfolge_mail_aus_ohne_adresse(modul_an, mitte):
    from django.core import mail as django_mail

    from apps.aufruf import reihenfolge

    _mailserver_einrichten()
    e = AufrufEinstellungen.laden(mitte)  # reihenfolge_mail bleibt leer
    tag = AufrufTag.objects.create(ausgabestelle=mitte, datum=heute(),
                                   stand={"gruppen": [], "spaetzuender": {}})  # fmt: skip
    reihenfolge.bei_abschluss(tag, e)
    assert django_mail.outbox == []


def test_reihenfolge_mail_ueber_api_beim_abschluss(modul_an, admin_client, mitte, tag_daten):
    from django.core import mail as django_mail

    _mailserver_einrichten()
    e = AufrufEinstellungen.laden(mitte)
    e.reihenfolge_mail = "einlass@example.org"
    e.save()

    def post(name, **daten):
        antwort = admin_client.post(reverse(f"aufruf:{name}", args=[steuer(mitte)]),
                                    json.dumps(daten), content_type="application/json")  # fmt: skip
        return antwort.json()

    assert post("api_starten")["success"]
    for _ in range(10):
        if post("api_weiter").get("all_finished"):
            break
    assert django_mail.outbox and django_mail.outbox[0].to == ["einlass@example.org"]
    assert django_mail.outbox[0].attachments[0][0].endswith(".csv")
    post("api_weiter")  # weiter nach Abschluss: kein zweiter Versand
    assert len(django_mail.outbox) == 1


# ── Aufgerufene Nummern auf der Homepage (ADR 0181) ──────────────────────────


def _homepage(mitte, adresse="https://www.beispiel-tafel.example"):
    from django.core.cache import cache

    cache.clear()
    e = AufrufEinstellungen.laden(mitte)
    e.homepage, e.homepage_adresse = True, adresse
    e.save()
    return e


def test_homepage_zeigt_nur_die_aufgerufenen_nummern(modul_an, mitte, tag_daten):
    from django.core.cache import cache

    e = _homepage(mitte)
    assert e.homepage_schluessel and e.homepage_schluessel != e.schluessel
    c = Client()
    url = reverse("aufruf:homepage", args=[e.homepage_schluessel])
    antwort = c.get(url)
    assert "Zurzeit keine Ausgabe" in antwort.content.decode()
    # Einbetten nur von der eingetragenen Homepage, sonst bleibt alles gesperrt
    assert antwort["Content-Security-Policy"] == (
        "frame-ancestors https://www.beispiel-tafel.example"
    )
    assert "X-Frame-Options" not in antwort
    assert c.get(reverse("aufruf:monitor", args=[e.schluessel]))["X-Frame-Options"] == "DENY"
    tag = ablauf.starten(mitte, heute())
    d = ablauf.stand_fuer_anzeige(tag, e, heute())
    # Der Stand gilt ein paar Sekunden für alle Besucher
    assert "Zurzeit keine Ausgabe" in c.get(url).content.decode()
    cache.clear()
    seite = c.get(url).content.decode()
    assert "Jetzt sind dran" in seite and all(n in seite for n in d["current_numbers"])
    assert "Nächste Ausgabe" not in seite
    assert not any(n in seite for n in d["next_numbers"])  # nicht, wer danach kommt
    assert "Erika" not in seite and "csrf" not in seite.lower() and "<form" not in seite
    teil = c.get(url, {"teil": "1"}).content.decode()  # nur der Kasten zum Nachladen
    assert "<html" not in teil and d["current_numbers"][0] in teil
    # Alle Aufgerufenen schon am Einlass: keine Nummer, aber die Ausgabe läuft
    for n in d["current_numbers"]:
        Abholung.objects.create(haushalt=Haushalt.objects.get(kundennummer=n), datum=heute())
    cache.clear()
    assert "Gleich werden die nächsten Nummern aufgerufen" in c.get(url).content.decode()
    while not ablauf.stand_fuer_anzeige(ablauf.weiter(mitte, heute()), e, heute())["finished"]:
        pass
    cache.clear()
    assert "Ausgabe für heute beendet" in c.get(url).content.decode()
    assert c.post(url).status_code == 405  # nur lesen


def test_homepage_naechste_ausgabe(mitte):
    from apps.aufruf import homepage
    from apps.ausgabe.models import Schliesszeit, Sonderausgabe

    montag = dt.date(2026, 11, 30)  # ein Montag
    zeit = lambda tag, h, m=0: timezone.make_aware(dt.datetime.combine(tag, dt.time(h, m)))  # noqa: E731
    assert homepage.naechste_ausgabe(mitte, zeit(montag, 9)) is None  # keine Gruppe
    gruppe(mitte, "Früh", (12, 0), tage="Mo, Mi")
    gruppe(mitte, "Spät", (13, 30), tage="Mo, Fr")
    # heute vor dem Beginn: die früheste Gruppe des Tages
    n = homepage.naechste_ausgabe(mitte, zeit(montag, 9))
    assert n == {"tag": montag, "beginn": dt.time(12, 0), "ziel": zeit(montag, 12)}
    # kurz nach dem Beginn noch heute, eine Stunde später der nächste Tag
    assert homepage.naechste_ausgabe(mitte, zeit(montag, 12, 30))["tag"] == montag
    mittwoch = montag + dt.timedelta(days=2)
    assert homepage.naechste_ausgabe(mitte, zeit(montag, 13, 1))["tag"] == mittwoch
    # Ausgabe heute beendet: heute zählt nicht mehr
    assert homepage.naechste_ausgabe(mitte, zeit(montag, 9), heute_mit=False)["tag"] == mittwoch
    # Schließzeit wird übersprungen, ebenso ein Tag, den eine Sonderausgabe leer lässt
    Schliesszeit.objects.create(ausgabestelle=mitte, von=mittwoch, bis=mittwoch)
    freitag = montag + dt.timedelta(days=4)
    n = homepage.naechste_ausgabe(mitte, zeit(montag, 14))
    assert n["tag"] == freitag and n["beginn"] == dt.time(13, 30)
    Sonderausgabe.objects.create(ausgabestelle=mitte, datum=freitag)
    assert homepage.naechste_ausgabe(mitte, zeit(montag, 14))["tag"] == montag + dt.timedelta(7)
    # Countdown in Tagen, Stunden, Minuten – ohne Sekunden
    ziel = zeit(mittwoch, 12)
    assert homepage.countdown(ziel, zeit(montag, 9, 45)) == "noch 2 Tage, 2 Std., 15 Min."
    assert homepage.countdown(ziel, zeit(mittwoch, 11, 0)) == "noch 1 Std., 0 Min."
    assert homepage.countdown(ziel, zeit(mittwoch, 11, 58) + dt.timedelta(seconds=30)) == (
        "noch 1 Min."
    )
    assert homepage.countdown(ziel, zeit(mittwoch, 12)) == "gleich geht es los"
    assert homepage.countdown(None, zeit(mittwoch, 12)) == ""


def test_homepage_ueberspringt_feiertage(mitte):
    from apps.aufruf import homepage
    from apps.ausgabe.models import Sonderausgabe

    neujahr = dt.date(2027, 1, 1)  # ein Freitag
    frueh = timezone.make_aware(dt.datetime.combine(neujahr, dt.time(9)))
    gruppe(mitte, "Früh", (12, 0), tage="Fr")
    assert homepage.naechste_ausgabe(mitte, frueh)["tag"] == neujahr  # ohne Bundesland
    t = TafelEinstellungen.laden()
    t.bundesland = "NW"
    t.save()
    assert homepage.naechste_ausgabe(mitte, frueh)["tag"] == neujahr + dt.timedelta(7)
    # eine zusätzliche Ausgabe gilt trotz Feiertag
    Sonderausgabe.objects.create(ausgabestelle=mitte, datum=neujahr, wie_wochentag="Fr")
    assert homepage.naechste_ausgabe(mitte, frueh)["tag"] == neujahr


def test_homepage_zeigt_naechste_ausgabe_mit_countdown(modul_an, mitte):
    morgen = heute() + dt.timedelta(days=1)
    gruppe(mitte, "Morgen", (11, 15), tage=WOCHENTAGE[morgen.weekday()])
    e = _homepage(mitte)
    seite = Client().get(reverse("aufruf:homepage", args=[e.homepage_schluessel])).content.decode()
    assert "Zurzeit keine Ausgabe" in seite and "11:15 Uhr" in seite
    assert f"Nächste Ausgabe der Ausgabestelle {mitte.name}:" in seite
    assert 'class="countdown" data-ziel="' in seite and "noch " in seite and "Stand " in seite


def test_homepage_nur_mit_eigenem_schluessel_und_nur_eingeschaltet(modul_an, mitte, tag_daten):
    e = _homepage(mitte, adresse="")
    c = Client()
    url = reverse("aufruf:homepage", args=[e.homepage_schluessel])
    antwort = c.get(url)
    assert antwort.status_code == 200
    assert antwort["Content-Security-Policy"] == "frame-ancestors 'none'"  # ohne Adresse nie
    # Der Schlüssel der Geräte öffnet die Homepage-Seite nicht – und umgekehrt
    assert c.get(reverse("aufruf:homepage", args=[e.schluessel])).status_code == 404
    assert c.get(reverse("aufruf:monitor", args=[e.homepage_schluessel])).status_code == 404
    assert c.get(reverse("aufruf:anzeige_stand", args=[e.homepage_schluessel])).status_code == 404
    e.homepage = False
    e.save()
    assert c.get(url).status_code == 404
    e.homepage, e.aktiv = True, False  # kein Aufruf an der Ausgabestelle
    e.save()
    assert c.get(url).status_code == 404


def test_homepage_einstellen_und_neuer_link(modul_an, admin_client, mitte):
    url = reverse("aufruf:einstellungen_stelle", args=[mitte.pk])
    felder = {"aktiv": "on", "anzahl": 3, "spaetzuender_versatz": 30, "zu_spaet_minuten": 15,
              "beenden_nach_minuten": 90, "homepage": "on"}  # fmt: skip
    antwort = admin_client.post(url, {**felder, "homepage_adresse": "javascript:alert(1)"})
    assert "Bitte die Adresse der Homepage angeben" in antwort.content.decode()
    antwort = admin_client.post(url, {**felder, "homepage_adresse": "https://x.example 'self' *"})
    assert "Bitte die Adresse der Homepage angeben" in antwort.content.decode()
    # Nur der Anfang der Adresse bleibt stehen, auch wenn jemand eine ganze Seite einträgt
    # und mehrere sind möglich, z. B. zusätzlich eine Testversion der Homepage
    admin_client.post(url, {
        **felder,
        "homepage_adresse": "WWW.Beispiel-Tafel.example/nummern.html, http://test.example:8080",
    })  # fmt: skip
    e = AufrufEinstellungen.laden(mitte)
    assert e.homepage
    assert e.homepage_adresse == "https://www.beispiel-tafel.example http://test.example:8080"
    kopf = Client().get(reverse("aufruf:homepage", args=[e.homepage_schluessel]))
    assert kopf["Content-Security-Policy"] == f"frame-ancestors {e.homepage_adresse}"
    alt = e.homepage_schluessel
    seite = admin_client.get(reverse("aufruf:einstellungen")).content.decode()
    assert reverse("aufruf:homepage", args=[alt]) in seite
    admin_client.post(reverse("aufruf:homepage_schluessel_neu", args=[mitte.pk]))
    e.refresh_from_db()
    assert e.homepage_schluessel != alt
    assert Client().get(reverse("aufruf:homepage", args=[alt])).status_code == 404
    assert Client().get(reverse("aufruf:homepage", args=[e.homepage_schluessel])).status_code == 200


def test_info_nur_im_zeitraum(modul_an, admin_client, mitte, tag_daten):
    """„Zeigen ab“/„Zeigen bis“: Die Info steht nur in diesem Zeitraum auf dem Monitor."""
    e = AufrufEinstellungen.laden(mitte)
    tag = heute()

    def info(titel, von=None, bis=None):
        return AufrufInfo.objects.create(titel=titel, text=f"Text {titel}", zeigen_von=von,
                                         zeigen_bis=bis)  # fmt: skip

    info("Immer")
    info("Heute", tag, tag)
    info("Offen bis morgen", None, tag + dt.timedelta(days=1))
    kommt = info("Ab morgen", tag + dt.timedelta(days=1))
    vorbei = info("Bis gestern", None, tag - dt.timedelta(days=1))
    assert kommt.zeitraum_stand == "kommt" and vorbei.zeitraum_stand == "vorbei"
    ablauf.starten(mitte, tag)
    c = Client()
    seite = c.get(reverse("aufruf:monitor", args=[e.schluessel])).content.decode()
    for da in ("Text Immer", "Text Heute", "Text Offen bis morgen"):
        assert da in seite
    assert "Text Ab morgen" not in seite and "Text Bis gestern" not in seite
    stand = c.get(reverse("aufruf:anzeige_stand", args=[e.schluessel])).json()
    assert len(stand["infos"]) == 3

    # die Liste sagt, warum eine Info gerade nicht läuft
    liste = admin_client.get(reverse("aufruf:einstellungen")).content.decode()
    assert "noch nicht" in liste and "abgelaufen" in liste and ">immer<" in liste

    # Formular: Ende vor dem Beginn geht nicht; sonst werden beide Tage gespeichert
    daten = {"titel": "Schließung", "art": "text", "text": "Wir haben zu.", "dauer": 10,
             "aktiv": "on", "zeigen_von": "05.01.2027", "zeigen_bis": "02.01.2027"}  # fmt: skip
    fehler = admin_client.post(reverse("aufruf:info_neu"), daten)
    assert "Das Ende liegt vor dem Beginn." in fehler.content.decode()
    daten["zeigen_bis"] = "09.01.2027"
    assert admin_client.post(reverse("aufruf:info_neu"), daten).status_code == 302
    neu = AufrufInfo.objects.get(titel="Schließung")
    assert (neu.zeigen_von, neu.zeigen_bis) == (dt.date(2027, 1, 5), dt.date(2027, 1, 9))
