import datetime as dt
import re
from decimal import Decimal as D

import pytest
from auditlog.models import LogEntry
from django.urls import reverse

from apps.ausgabe import konto
from apps.ausgabe.models import AusgabeEinstellungen, Buchung
from apps.konten import rollen
from apps.kunden import importieren
from apps.kunden.forms_bearbeiten import HaushaltForm, NotizVorlageForm, PersonForm
from apps.kunden.models import (
    Abholer,
    Abholung,
    Ausgabestelle,
    Ausnahme,
    Bemerkung,
    Einkommensart,
    Gruppenzeit,
    Haushalt,
    KundenEinstellungen,
    Kundengruppe,
    NotizVorlage,
    Person,
    Sperre,
    Zusatzfeld,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def h():
    h = Haushalt.objects.create(kundennummer="2001", zusatz={"alt": "bleibt"})
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Test")
    return h


def url(name, *args):
    return reverse(f"kunden:{name}", args=args)


def neu_daten(**mehr):
    """POST-Daten für „Neuer Haushalt“ (erfunden)."""
    return {"hp-vorname": "Erika", "hp-nachname": "Neu", "a-TOTAL_FORMS": "0",
            "a-INITIAL_FORMS": "0", "gueltig_bis": ""} | mehr  # fmt: skip


def test_nur_admin(client, admin, benutzer_mit_rolle, anmelden, h):
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    assert client.get(url("bearbeiten", "2001")).status_code == 403
    assert client.get(url("haushalt_neu")).status_code == 403
    assert client.get(url("liste", "kundengruppen")).status_code == 403
    assert "Bearbeiten</a>" not in client.get(url("haushalt", "2001")).content.decode()


def test_haushalt_bearbeiten(admin_client, h, gruppe_behalten):
    Zusatzfeld.objects.create(schluessel="sb", bezeichnung="Schwerbehindert",
                              gilt_fuer="haushalt", besondere_kategorie=True)  # fmt: skip
    Zusatzfeld.objects.create(schluessel="seit", bezeichnung="Seit", gilt_fuer="haushalt",
                              typ="datum")  # fmt: skip
    Zusatzfeld.objects.create(schluessel="art", bezeichnung="Art", gilt_fuer="haushalt",
                              typ="auswahl", optionen="A\nB")  # fmt: skip
    Zusatzfeld.objects.create(schluessel="notiz", bezeichnung="Notiz", gilt_fuer="haushalt",
                              typ="text")  # fmt: skip
    gruppe = Kundengruppe.objects.create(name="Montag")
    h.kundengruppe = gruppe  # wird angezeigt, aber über den eigenen Dialog geändert
    h.save(update_fields=["kundengruppe"])
    seite = admin_client.get(url("haushalt", "2001")).content.decode()
    assert "Bearbeiten</a>" in seite
    seite = admin_client.get(url("bearbeiten", "2001")).content.decode()
    assert "kann ein Import diese Änderung" in seite and "Schwerbehindert (Art. 9)" in seite
    # Die Kundengruppe steht nicht mehr als einfaches Auswahlmenü im Formular, sondern mit einem
    # Verweis auf den komfortablen Dialog „Kundengruppe ändern" (freie Plätze, bisherige Gruppen).
    assert "Montag" in seite and "Kundengruppe ändern" in seite
    admin_client.post(
        url("bearbeiten", "2001"),
        {"kundennummer": "2001", "status": "pausiert",
         "strasse": "Erfundene Gasse 2", "zusatz_sb": "ja", "zusatz_seit": "2026-01-02",
         "zusatz_art": "B", "zusatz_notiz": ""},
    )  # fmt: skip
    h.refresh_from_db()
    assert (h.status, h.strasse) == ("pausiert", "Erfundene Gasse 2")
    assert h.kundengruppe == gruppe  # vom Formular unberührt
    assert h.zusatz == {"alt": "bleibt", "sb": True, "seit": "2026-01-02", "art": "B"}
    assert h.geaendert_von == "chefin" and h.geaendert_am
    assert LogEntry.objects.get_for_object(h).filter(action=LogEntry.Action.UPDATE).exists()
    form = HaushaltForm(instance=h)
    assert (form.initial["zusatz_sb"], form.initial["zusatz_seit"]) == (True, dt.date(2026, 1, 2))
    h.zusatz["sb"] = False
    assert HaushaltForm(instance=h).initial["zusatz_sb"] is False
    admin_client.post(url("bearbeiten", "2001"), {"kundennummer": "2002", "status": "aktiv"})
    assert Haushalt.objects.get(pk=h.pk).kundennummer == "2002"
    assert "In bintafeln geändert" in admin_client.get(url("haushalt", "2002")).content.decode()


def test_kundengruppe_aendern(admin_client):
    heute = dt.date.today()
    mitte = Ausgabestelle.objects.create(name="Mitte")
    mo = Kundengruppe.objects.create(name="Montagsgruppe", ausgabestelle=mitte,
                                     wochentage="Mo", maximum=2)  # fmt: skip
    di = Kundengruppe.objects.create(name="Dienstagsgruppe", ausgabestelle=mitte,
                                     wochentage="Di", maximum=2)  # fmt: skip
    gueltig = heute + dt.timedelta(days=30)
    hh = Haushalt.objects.create(kundennummer="5001", kundengruppe=mo, ausweis_gueltig_bis=gueltig)
    Person.objects.create(haushalt=hh, ist_hauptperson=True, vorname="A", nachname="B")
    Haushalt.objects.create(kundennummer="5002", kundengruppe=mo, ausweis_gueltig_bis=gueltig)
    # Eine volle Fremdgruppe (0 frei) darf gar nicht erscheinen
    voll = Kundengruppe.objects.create(name="Vollgruppe", ausgabestelle=mitte, wochentage="Mo",
                                       maximum=1)  # fmt: skip
    Haushalt.objects.create(kundennummer="5003", kundengruppe=voll, ausweis_gueltig_bis=gueltig)
    seite = admin_client.get(url("kundengruppe_aendern", "5001")).content.decode()
    assert "Montagsgruppe" in seite and "Dienstagsgruppe" in seite and "aktuell" in seite
    # volle Fremdgruppe ausgeblendet; die (volle) eigene Gruppe „Montagsgruppe" bleibt sichtbar.
    # Nur die auswählbaren Gruppen (Radio "g<pk>") prüfen – ein Kundengruppen-Name kann auch in der
    # „heute schon abgeholt"-Übersicht stehen, wenn heute ihr Ausgabetag ist (sonst testabhängig vom
    # Wochentag).
    assert f'id="g{voll.pk}"' not in seite  # Vollgruppe nicht zur Auswahl
    assert f'id="g{mo.pk}"' in seite  # Montagsgruppe (eigene, voll) bleibt wählbar
    # Nach Ausgabestelle gruppiert, Spalte „Belegung" statt Mitglieder/Max
    assert "Belegung" in seite and "Mitte" in seite
    # Wochentagsfilter
    nur_di = admin_client.get(url("kundengruppe_aendern", "5001"), {"tag": "Di"}).content.decode()
    assert f'id="g{di.pk}"' in nur_di and f'id="g{mo.pk}"' not in nur_di
    # Gruppe ändern → Historie wird fortgeschrieben
    antwort = admin_client.post(url("kundengruppe_aendern", "5001"), {"kundengruppe": di.pk})
    assert antwort.status_code == 302
    hh.refresh_from_db()
    assert hh.kundengruppe_id == di.pk
    assert Gruppenzeit.objects.filter(kundennummer="5001", gruppe_name="Dienstagsgruppe").exists()


def test_datensparsamkeit_blendet_felder_aus(h):
    e = KundenEinstellungen.laden()
    e.telefon_erfassen = e.email_erfassen = False
    e.staatsangehoerigkeit_erfassen = e.familienstand_erfassen = False
    e.save()
    assert "telefon" not in HaushaltForm(instance=h).fields
    form = PersonForm(instance=h.personen.first())
    assert "familienstand" not in form.fields and "staatsangehoerigkeit" not in form.fields


def test_haushalt_neu_und_loeschen(admin_client, admin):
    assert "Neuer Haushalt" in admin_client.get(url("uebersicht")).content.decode()
    antwort = admin_client.post(url("haushalt_neu"), neu_daten(kundennummer="3001"))
    h = Haushalt.objects.get(kundennummer="3001")
    assert antwort.url == url("haushalt", "3001") and h.geaendert_am
    assert h.hauptperson.vorname == "Erika" and h.status == "aktiv"
    seite = admin_client.get(url("haushalt_neu")).content.decode()
    assert "Neuer Haushalt" in seite and "2. Anschrift und Kontakt" in seite
    assert 'name="kundennummer"' in seite and 'value="3002"' in seite  # Admin darf ändern
    assert seite.count('aria-current="page"') == 1  # nur „Neuer Haushalt“ im Menü markiert
    b = konto.einzahlen(h, D("5"), None, "chefin")
    admin_client.post(url("haushalt_loeschen", "3001"))
    assert not Haushalt.objects.exists()
    b.refresh_from_db()
    assert b.haushalt is None and b.kundennummer == "3001"  # Kasse bleibt vollständig


def test_neuer_haushalt_in_der_reihenfolge_des_bueros(client, admin, benutzer_mit_rolle, anmelden,
                                                     recht_geben):  # fmt: skip
    recht_geben(rollen.BUERO, "kunden.bearbeiten")
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    Haushalt.objects.create(kundennummer="1041")
    mitte = Ausgabestelle.objects.create(name="Mitte")
    frei = Kundengruppe.objects.create(name="Fr 13:30", ausgabestelle=mitte, wochentage="Fr",
                                       maximum=5)  # fmt: skip
    voll = Kundengruppe.objects.create(name="Voll", ausgabestelle=mitte, maximum=1)
    Haushalt.objects.create(kundennummer="9", kundengruppe=voll)
    art = Einkommensart.objects.create(bezeichnung="Bürgergeld")
    Zusatzfeld.objects.filter(schluessel="ernaehrung").update(aktiv=True)
    seite = client.get(url("haushalt_neu")).content.decode()
    reihenfolge = ["1. Hauptperson", "2. Anschrift", "3. Weitere Angaben", "4. Angehörige",
                   "5. Bescheid", "6. Ausgabestelle und Kundengruppe", "Kundennummer"]  # fmt: skip
    stellen = [seite.index(t) for t in reihenfolge]
    assert stellen == sorted(stellen)
    assert 'name="kundennummer"' not in seite and "voraussichtlich <strong>1042</strong>" in seite
    assert "Fr 13:30" in seite and ">Voll<" not in seite and "Ernährung" in seite
    assert "Kein Schweinefleisch" not in seite  # Vorschlag, aber ausgeschaltet
    daten = neu_daten(**{
        "kundennummer": "5555",  # ohne Recht wirkungslos
        "hp-anrede": "Frau", "hp-geburtsdatum": "1980-01-02", "strasse": "Weg 1",
        "zusatz_ernaehrung": "vegetarisch", "einkommensart": art.pk,
        "gueltig_bis": "eigenes", "gueltig_eigenes": "2099-12-31", "kundengruppe": frei.pk,
        "a-TOTAL_FORMS": "3", "a-0-vorname": "Ben", "a-0-geburtsdatum": "2015-03-04",
        "a-0-staatsangehoerigkeit": "Ukraine", "a-1-vorname": "", "a-2-nachname": "",
    })  # fmt: skip
    antwort = client.post(url("haushalt_neu"), daten)
    h = Haushalt.objects.get(kundennummer="1042")
    assert antwort.url == url("haushalt", "1042")
    assert (h.strasse, h.einkommensart, h.kundengruppe) == ("Weg 1", art, frei)
    assert h.ausweis_gueltig_bis == dt.date(2099, 12, 31) and h.kunde_seit == dt.date.today()
    assert h.zusatz == {"ernaehrung": "vegetarisch"}
    assert h.hauptperson.nachname == "Neu" and h.hauptperson.anrede == "Frau"
    ben = h.personen.get(ist_hauptperson=False)
    assert (ben.vorname, ben.nachname, ben.staatsangehoerigkeit) == ("Ben", "Neu", "Ukraine")
    # Fehler: Nachname fehlt, Angehöriger ohne Vorname, Datum in der Vergangenheit
    fehler = client.post(url("haushalt_neu"), neu_daten(**{
        "hp-nachname": "", "a-TOTAL_FORMS": "1", "a-0-nachname": "Ohne",
        "gueltig_bis": "eigenes", "gueltig_eigenes": "2000-01-01"})).content.decode()  # fmt: skip
    assert "Bitte den Vornamen angeben." in fehler and "Vergangenheit" in fehler
    assert Haushalt.objects.count() == 3
    # Bearbeiten: Kundennummer ohne Recht nicht änderbar
    recht_geben(rollen.BUERO, "kunden.alle_ausgabestellen")
    seite = client.get(url("bearbeiten", "1042")).content.decode()
    assert 'name="kundennummer"' not in seite
    client.post(url("bearbeiten", "1042"), {"kundennummer": "7", "status": "aktiv"})
    assert Haushalt.objects.filter(kundennummer="1042").exists()


def test_haushalt_loeschen_mit_bestaetigungsseite(admin_client, h):
    from apps.kunden.models import Notiz

    Notiz.objects.create(kundennummer="2001", text="x")
    seite = admin_client.get(url("haushalt", "2001")).content.decode()
    assert "Zum Einlass</a>" in seite and "Ausweis drucken</a>" in seite and "Löschen" in seite
    assert "/ausgabe/?nummer=2001" in seite
    frage = admin_client.get(url("haushalt_loeschen", "2001")).content.decode()
    assert "Papierkorb" in frage and "30 Tage" in frage and "Erika Test" in frage
    assert '<td>Personen</td><td class="zahl">1</td>' in frage
    assert '<td>Notizen</td><td class="zahl">1</td>' in frage
    assert Haushalt.objects.filter(kundennummer="2001").exists()  # Aufruf allein löscht nichts
    admin_client.post(url("haushalt_loeschen", "2001"))
    assert not Haushalt.objects.exists() and not Notiz.objects.exists()


def test_loeschen_fragt_konkret(admin_client, h):
    p = h.personen.get()
    seite = admin_client.get(url("teil", "2001", "person", p.pk)).content.decode()
    assert "Person „Erika Test“ aus Haushalt 2001 in den Papierkorb legen?" in seite
    stelle = Ausgabestelle.objects.create(name="Nord")
    alt = admin_client.get(url("listeneintrag", "ausgabestellen", stelle.pk))
    assert alt.url == url("ausgabestelle_bearbeiten", stelle.pk)  # eigene Seite (ADR 0048)
    seite = admin_client.get(alt.url).content.decode()
    assert "Ausgabestelle „Nord“ in den Papierkorb legen?" in seite


def test_kundenseite_fuer_ausgabe(client, admin, benutzer_mit_rolle, anmelden, h, recht_nehmen):
    recht_nehmen(rollen.AUSGABESTELLE, "einlass.nutzen")  # mit Einlass geht es gleich dorthin
    anmelden(client, benutzer_mit_rolle("kim", rollen.AUSGABESTELLE))
    seite = client.get(url("haushalt", "2001")).content.decode()
    assert "Zum Einlass</a>" in seite and "Löschen" not in seite
    assert "Ausweis drucken</a>" not in seite
    assert client.get(url("haushalt_loeschen", "2001")).status_code == 403


def test_neue_person_uebernimmt_namen_und_staatsangehoerigkeit(admin_client, h):
    """Über dem Formular steht der Haushalt; Nachname und Staatsangehörigkeit der Hauptperson
    sind vorbelegt, sodass der Vorname genügt."""
    erika = Person.objects.get(vorname="Erika")
    erika.staatsangehoerigkeit, erika.ist_hauptperson = "Ukraine", True
    erika.save()
    seite = admin_client.get(url("teil_neu", "2001", "person")).content.decode()
    assert 'id="haushalt-personen"' in seite and f"Erika <strong>{erika.nachname}</strong>" in seite
    assert f'name="nachname" value="{erika.nachname}"' in seite
    assert re.search(r'<option value="Ukraine"[^>]* selected', seite)
    assert f'<datalist id="nachnamen-im-haushalt"><option value="{erika.nachname}">' in seite
    daten = {"vorname": "Mila", "nachname": erika.nachname, "staatsangehoerigkeit": "Ukraine"}
    admin_client.post(url("teil_neu", "2001", "person"), daten)
    mila = Person.objects.get(vorname="Mila")
    assert (mila.nachname, mila.staatsangehoerigkeit) == (erika.nachname, "Ukraine")
    # beim Ändern einer vorhandenen Person wird nichts vorbelegt
    seite = admin_client.get(url("teil", "2001", "person", mila.pk)).content.decode()
    assert "außerdem im Haushalt" in seite and "vorbelegt" not in seite


def test_personen(admin_client, h):
    Zusatzfeld.objects.create(schluessel="sb", bezeichnung="Schwerbehindert", gilt_fuer="person")
    seite = admin_client.get(url("teil_neu", "2001", "person")).content.decode()
    assert '<option value="Frau">Frau</option>' in seite and "verwitwet" in seite
    daten = {"vorname": "Max", "nachname": "Test", "ist_hauptperson": "on", "anrede": "Herr",
             "familienstand": "ledig"}  # fmt: skip
    admin_client.post(url("teil_neu", "2001", "person"), daten)
    max_ = Person.objects.get(vorname="Max")
    # Ja/Nein als Häkchen: nicht angekreuzt = nein, ohne einen Wert zu speichern
    assert max_.ist_hauptperson and max_.zusatz == {}
    assert not Person.objects.get(vorname="Erika").ist_hauptperson
    alt = Person.objects.get(vorname="Erika")
    alt.familienstand, alt.staatsangehoerigkeit = "unbekannt (alt)", "deutsch"
    alt.save()
    seite = admin_client.get(url("teil", "2001", "person", alt.pk)).content.decode()
    assert "unbekannt (alt)" in seite and "Löschen" in seite
    assert '<option value="deutsch" selected>deutsch</option>' in seite  # Importwert bleibt
    assert '<option value="Türkei" data-land="TR">Türkei</option>' in seite
    daten = {"vorname": "Erika", "nachname": "Test", "ist_hauptperson": "on"}
    admin_client.post(url("teil", "2001", "person", alt.pk), daten)
    assert Person.objects.get(ist_hauptperson=True) == alt
    admin_client.post(url("teil_loeschen", "2001", "person", max_.pk))
    assert not Person.objects.filter(vorname="Max").exists()
    assert admin_client.get(url("teil_neu", "2001", "gibtsnicht")).status_code == 404


def test_abholer_sperren_anmerkungen_ausnahmen(admin_client, h):
    admin_client.post(url("teil_neu", "2001", "abholer"), {"vorname": "Otto", "nachname": "A"})
    assert Abholer.objects.get().vorname == "Otto"
    seite = admin_client.get(url("teil_neu", "2001", "sperre")).content.decode()
    assert '<option value="chefin" selected>chefin</option>' in seite  # vorbelegt
    # Datum vorbelegt: von heute bis in einem Jahr (überschreibbar)
    heute = dt.date.today()
    assert f'value="{heute:%d.%m.%Y}"' in seite
    assert f'value="{heute + dt.timedelta(days=365):%d.%m.%Y}"' in seite
    daten = {"von": "2026-02-01", "bis": "2026-01-01"}
    falsch = admin_client.post(url("teil_neu", "2001", "sperre"), daten).content.decode()
    assert "nicht vor" in falsch
    daten = {"von": "2026-01-01", "begruendung": "Test", "eingetragen_von": "chefin"}
    admin_client.post(url("teil_neu", "2001", "sperre"), daten)
    assert Sperre.objects.get().eingetragen_von == "chefin"
    # Die aktive Sperre steht deutlich oben in den Angaben des Haushalts
    maske = admin_client.get(reverse("kunden:haushalt", args=["2001"])).content.decode()
    assert "sperre-hinweis" in maske and "<strong>Gesperrt</strong> seit 01.01.2026" in maske
    # Neue Anmerkung: das heutige Datum ist vorbelegt; beim Ändern bleibt das gespeicherte
    from django.utils import timezone

    neu = admin_client.get(url("teil_neu", "2001", "anmerkung"))
    assert neu.context["form"].initial["datum"] == timezone.localdate()
    assert f'value="{timezone.localdate():%d.%m.%Y}"' in neu.content.decode()
    admin_client.post(url("teil_neu", "2001", "anmerkung"),
                      {"datum": "2026-03-01", "text": "Erfundene Anmerkung",
                       "verfasst_von": "chefin"})  # fmt: skip
    assert Bemerkung.objects.get().verfasst_von == "chefin"
    vorhanden = admin_client.get(url("teil", "2001", "anmerkung", Bemerkung.objects.get().pk))
    assert 'value="01.03.2026"' in vorhanden.content.decode()
    admin_client.post(url("teil_neu", "2001", "ausnahme"), {"datum": "2026-03-02"})
    a = Ausnahme.objects.get()
    assert a.erfasst_am  # in bintafeln erfasst
    admin_client.post(url("teil", "2001", "ausnahme", a.pk), {"datum": "2026-03-03"})
    a.refresh_from_db()
    assert a.datum == dt.date(2026, 3, 3)
    seite = admin_client.get(url("bearbeiten", "2001")).content.decode()
    for text in ("Otto", "Test", "Erfundene Anmerkung", "03.03.2026"):
        assert text in seite


def test_abholung_loeschen_nimmt_buchung_zurueck(admin_client, h):
    stelle = Ausgabestelle.objects.create(name="Mitte")
    alt = Abholung.objects.create(haushalt=h, datum=dt.date(2026, 10, 1))
    neu = Abholung.objects.create(haushalt=h, datum=dt.date(2026, 10, 8), beitrag=D("2"))
    h.letzter_besuch = neu.datum
    h.save()
    e = AusgabeEinstellungen(anschreiben_erlaubt=True)
    konto.abholung_buchen(neu, D("2"), D("0"), e, stelle, "kim")
    h.refresh_from_db()
    assert h.kontostand == D("-2")
    assert "08.10.2026" in admin_client.get(url("bearbeiten", "2001")).content.decode()
    admin_client.post(url("abholung_loeschen", "2001", neu.pk))
    h.refresh_from_db()
    assert (h.kontostand, h.letzter_besuch) == (D("0"), alt.datum) and not Buchung.objects.exists()
    admin_client.post(url("abholung_loeschen", "2001", alt.pk))
    h.refresh_from_db()
    assert h.letzter_besuch is None


def test_notiz_vorlagen_pflegen(admin_client, h):
    from apps.kunden.models import Notiz, NotizVorlage

    assert url("liste", "notizvorlagen") in admin_client.get(url("einstellungen")).content.decode()
    admin_client.post(url("listeneintrag_neu", "notizvorlagen"),
                      {"text": "Bescheide geprüft", "reihenfolge": 1, "aktiv": "on"})  # fmt: skip
    assert str(NotizVorlage.objects.get(melden="")) == "Bescheide geprüft"
    seite = admin_client.get(url("haushalt", "2001")).content.decode()
    assert "Bescheide geprüft</button>" in seite and "Notiz-Vorlagen bearbeiten" in seite
    admin_client.post(url("notiz_neu", "2001"), {"text": "Bescheide geprüft"})
    assert Notiz.objects.get().text == "Bescheide geprüft"


def test_feste_notiz_vorlagen(admin_client):
    """Vorlagen zu Anliegen, auf die das Programm reagiert: Text änderbar, Anliegen nicht, nicht
    löschbar. Angelegt per Datenmigration."""
    v = NotizVorlage.objects.get(melden="ausweis")
    assert v.fest and v.text == "Neuen Ausweis drucken"
    seite = admin_client.get(url("listeneintrag", "notizvorlagen", v.pk)).content.decode()
    assert "Feste Vorlage" in seite and "endgültig löschen" not in seite
    admin_client.post(url("listeneintrag", "notizvorlagen", v.pk),
                      {"text": "Bitte neue Karte", "reihenfolge": 5, "aktiv": "on",
                       "melden": "sonstiges"})  # fmt: skip
    v.refresh_from_db()
    assert (v.text, v.melden) == ("Bitte neue Karte", "ausweis")  # Anliegen bleibt
    antwort = admin_client.post(url("listeneintrag_loeschen", "notizvorlagen", v.pk), follow=True)
    assert "ist fest" in antwort.content.decode() and NotizVorlage.objects.filter(pk=v.pk).exists()
    andere = NotizVorlage.objects.create(text="Nur Notiz")
    admin_client.post(url("listeneintrag_loeschen", "notizvorlagen", andere.pk))
    assert not NotizVorlage.objects.filter(pk=andere.pk).exists()


def test_listen_pflegen(admin_client):
    seite = admin_client.get(url("einstellungen")).content.decode()
    assert url("liste", "kundengruppen") in seite
    assert admin_client.get(url("liste", "gibtsnicht")).status_code == 404
    stelle = Ausgabestelle.objects.create(name="Nord")
    admin_client.post(url("listeneintrag_neu", "kundengruppen"),
                      {"kuerzel": "DI", "name": "Dienstag", "ausgabestelle": stelle.pk,
                       "wochentage": ["Fr", "Di"], "uhrzeit": "14:00", "aktiv": "on"})  # fmt: skip
    gruppe = Kundengruppe.objects.get()
    assert gruppe.wochentage == "Di, Fr" and gruppe.uhrzeit == dt.time(14, 0)
    seite = admin_client.get(url("listeneintrag", "kundengruppen", gruppe.pk)).content.decode()
    assert "checked" in seite
    liste = admin_client.get(url("liste", "kundengruppen")).content.decode()
    assert ">DI</a></td>" in liste and "Dienstag" in liste and "14:00" in liste
    assert "überschreibt Kundengruppen" in liste
    # Belegung (nur zur Anzeige): zwei Haushalte in der Gruppe, ein beendeter zählt nicht
    from apps.kunden.models import Haushalt

    Haushalt.objects.create(kundennummer="5001", kundengruppe=gruppe)
    Haushalt.objects.create(kundennummer="5002", kundengruppe=gruppe)
    Haushalt.objects.create(
        kundennummer="5003", kundengruppe=gruppe, status=Haushalt.Status.BEENDET
    )
    liste = admin_client.get(url("liste", "kundengruppen")).content.decode()
    assert 'data-titel="Belegung" data-wert="2">2</td>' in liste
    antwort = admin_client.post(url("listeneintrag_loeschen", "ausgabestellen", stelle.pk),
                                follow=True)  # fmt: skip
    assert "wird noch verwendet" in antwort.content.decode()
    admin_client.post(url("listeneintrag_loeschen", "kundengruppen", gruppe.pk))
    admin_client.post(url("listeneintrag_loeschen", "ausgabestellen", stelle.pk))
    assert not Ausgabestelle.objects.exists()
    admin_client.post(url("listeneintrag_neu", "einkommensarten"), {"bezeichnung": "Rente"})
    e = Einkommensart.objects.get()
    assert not e.aktiv
    inaktiv = admin_client.get(url("liste", "einkommensarten")).content.decode()
    assert "inaktiv" in inaktiv


def test_import_warnt_vor_handaenderungen(h, admin):
    from apps.kunden.models import Haushalt as HaushaltModell

    HaushaltModell.objects.filter(pk=h.pk).update(geaendert_am=h.importiert_am)
    datei = b"kundennummer;nachname;vorname\n2001;Test;Erika\n"
    ergebnis = importieren.pruefen({"haushalte.csv": datei})
    assert any("von Hand geänderte" in m["text"] for m in ergebnis.warnungen)


def test_notizen_haushaltsseite_import_und_umnummern(
    client, admin, benutzer_mit_rolle, anmelden, h, recht_nehmen
):
    from apps.kunden.models import Notiz, fristen_anwenden

    recht_nehmen(rollen.AUSGABESTELLE, "einlass.nutzen")  # Haushaltsseite statt Einlass
    anmelden(client, benutzer_mit_rolle("kim", rollen.AUSGABESTELLE))
    client.post(url("notiz_neu", "2001"), {"text": "Erfundene Notiz"})
    client.post(url("notiz_neu", "2001"), {"text": ""})
    n = Notiz.objects.get()
    seite = client.get(url("haushalt", "2001")).content.decode()
    assert "Erfundene Notiz" in seite and "löschen</button>" in seite  # eigene, von heute
    Notiz.objects.filter(pk=n.pk).update(benutzer=None)  # wie von jemand anderem
    assert "löschen</button>" not in client.get(url("haushalt", "2001")).content.decode()
    assert client.post(reverse("kunden:notiz_loeschen", args=[n.pk])).status_code == 403
    admin_client = anmelden(client, admin)
    assert "löschen</button>" in admin_client.get(url("haushalt", "2001")).content.decode()
    # Kundennummer ändern: Notizen ziehen mit
    admin_client.post(url("bearbeiten", "2001"), {"kundennummer": "2009", "status": "aktiv"})
    assert Notiz.objects.get().kundennummer == "2009"
    # Import: Notiz bleibt, solange es die Kundennummer gibt
    Notiz.objects.create(kundennummer="weg", text="verwaist")
    datei = b"kundennummer;nachname;vorname\n2009;Test;Erika\n"
    ergebnis = importieren.pruefen({"haushalte.csv": datei})
    importieren.uebernehmen(ergebnis.daten, benutzer=None, dateien=["haushalte.csv"],
                            pruefsumme="x", anzahl_warnungen=0)  # fmt: skip
    assert list(Notiz.objects.values_list("text", flat=True)) == ["Erfundene Notiz"]
    Notiz.objects.create(kundennummer="weg", text="verwaist")
    assert fristen_anwenden() >= 1 and Notiz.objects.count() == 1
    admin_client.post(reverse("kunden:notiz_loeschen", args=[Notiz.objects.get().pk]))
    assert not Notiz.objects.exists()
    Notiz.objects.create(kundennummer="2009", text="x")
    admin_client.post(url("haushalt_loeschen", "2009"))
    assert not Notiz.objects.exists()


def test_notiz_vorlage_bietet_alte_anliegen_nicht_mehr_an():
    neu = dict(NotizVorlageForm().fields["melden"].choices)
    assert "zugehoerig" not in neu and "adresse" in neu
    assert "verlaengern" not in neu and "ausweis" not in neu  # haben ihre feste Vorlage
    alt = NotizVorlage(text="Gehört zu uns", melden="zugehoerig")
    assert "zugehoerig" in dict(NotizVorlageForm(instance=alt).fields["melden"].choices)


def test_haushaltsgroesse_wird_berechnet(admin_client, h):
    """Erwachsene und Kinder sind keine Eingabefelder, sondern ergeben sich aus den Angehörigen."""
    heute = dt.date.today()
    Person.objects.create(haushalt=h, vorname="Kim", nachname="Test",
                          geburtsdatum=heute.replace(year=heute.year - 5))  # fmt: skip
    Person.objects.create(haushalt=h, vorname="Lou", nachname="Test",
                          geburtsdatum=heute.replace(year=heute.year - 17))  # fmt: skip
    form = HaushaltForm(instance=h)
    assert "anzahl_erwachsene" not in form.fields and "anzahl_kinder" not in form.fields
    assert form.initial["groesse"] == "1 Erwachsene, 2 Kinder"
    assert form.fields["groesse"].disabled and "unter 18 Jahren Kind" in form.fields[
        "groesse"].help_text  # fmt: skip
    seite = admin_client.get(url("bearbeiten", h.kundennummer)).content.decode()
    assert 'value="1 Erwachsene, 2 Kinder"' in seite and "disabled" in seite
    assert "groesse" not in HaushaltForm().fields  # neuer Haushalt: noch keine Angehörigen


def test_kundengruppe_maximum_ab_datum(admin_client):
    """Neues Maximum mit Datum: steht in der Liste, gilt am Tag von selbst (ADR 0174)."""
    from django.utils import timezone

    from apps.kunden import verlegung

    heute = timezone.localdate()
    spaeter = heute + dt.timedelta(days=10)
    g = Kundengruppe.objects.create(name="Mittwoch", wochentage="Mi", maximum=40)
    seite = url("listeneintrag", "kundengruppen", g.pk)
    felder = {"name": "Mittwoch", "wochentage": ["Mi"], "maximum": "40", "aktiv": "on"}
    # nur eines von beiden geht nicht
    antwort = admin_client.post(seite, {**felder, "maximum_neu": "50"})
    assert "ab wann das neue Maximum gilt" in antwort.content.decode()
    antwort = admin_client.post(seite, {**felder, "maximum_ab": f"{spaeter:%d.%m.%Y}"})
    assert "Bitte das neue Maximum angeben" in antwort.content.decode()
    admin_client.post(seite, {**felder, "maximum_neu": "50",
                              "maximum_ab": f"{spaeter:%d.%m.%Y}"})  # fmt: skip
    g.refresh_from_db()
    assert (g.maximum, g.maximum_neu, g.maximum_ab) == (40, 50, spaeter)
    assert g.maximum_am(heute) == 40 and g.maximum_am(spaeter) == 50
    liste = admin_client.get(url("liste", "kundengruppen")).content.decode()
    assert f"40 → 50 ab {spaeter:%d.%m.%Y}" in liste
    # vor dem Tag ändert der tägliche Lauf nichts, am Tag wird das neue zum Maximum
    assert verlegung.maxima_anwenden(heute) == 0
    assert verlegung.maxima_anwenden(spaeter) == 1
    g.refresh_from_db()
    assert (g.maximum, g.maximum_neu, g.maximum_ab) == (50, None, None)
    # ein Datum von heute oder früher gilt sofort
    admin_client.post(seite, {**felder, "maximum": "50", "maximum_neu": "30",
                              "maximum_ab": f"{heute:%d.%m.%Y}"})  # fmt: skip
    g.refresh_from_db()
    assert (g.maximum, g.maximum_neu, g.maximum_ab) == (30, None, None)


def test_kundennummer_nur_erlaubte_zeichen_beim_aendern():
    """Eine neue oder geänderte Kundennummer besteht nur aus Buchstaben, Ziffern, „-“ und „/“;
    eine vorhandene Nummer mit anderen Zeichen blockiert das Bearbeiten nicht."""
    from apps.kunden.forms_bearbeiten import HaushaltForm
    from apps.kunden.models import Haushalt

    alt = Haushalt.objects.create(kundennummer="12 a")

    def fehler(nummer):
        form = HaushaltForm({"kundennummer": nummer, "status": "aktiv"}, instance=alt)
        form.is_valid()
        return form.errors.get("kundennummer")

    assert not fehler("12 a")  # unverändert: bleibt
    assert not fehler("A-12/3")
    assert "Nur Buchstaben" in str(fehler("<b>1"))
    assert "Nur Buchstaben" in str(fehler("12 b"))
