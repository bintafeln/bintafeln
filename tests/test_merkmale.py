"""Mitgelieferte Merkmale am Einlass und auf dem Ausweis (ADR 0071). Nur erfundene Daten."""

import datetime as dt
import importlib
import re

import pytest
from django.apps import apps as django_apps
from django.urls import reverse
from django.utils import timezone

from apps.core.auswahl import FESTE_MERKMALE
from apps.konten import rollen
from apps.kunden import ausweis, merkmale
from apps.kunden.forms import ZusatzfeldForm
from apps.kunden.models import (
    Ausgabestelle,
    AusweisVorlage,
    Haushalt,
    Kundengruppe,
    Person,
    Zugriff,
    Zusatzfeld,
)

pytestmark = [pytest.mark.django_db, pytest.mark.merkmale]
FESTE = [s for s, *_ in FESTE_MERKMALE]
EMPFANG = reverse("ausgabe:empfang")


@pytest.fixture
def haushalt():
    stelle = Ausgabestelle.objects.create(name="Ausgabestelle Mitte")
    gruppe = Kundengruppe.objects.create(name="Jeden Tag", ausgabestelle=stelle,
                                         wochentage="Mo, Di, Mi, Do, Fr, Sa, So")  # fmt: skip
    h = Haushalt.objects.create(
        kundennummer="00042",
        kundengruppe=gruppe,
        ausweis_gueltig_bis=timezone.localdate() + dt.timedelta(days=99),
    )
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster",
                          zusatz={"schwerbehindert": True, "vegetarier": True})  # fmt: skip
    Person.objects.create(haushalt=h, vorname="Kim", nachname="Muster",
                          zusatz={"blind": False, "hilfe_einkauf": True})  # fmt: skip
    return h


def test_mitgeliefert_und_nicht_doppelt():
    felder = {z.schluessel: z for z in Zusatzfeld.objects.filter(schluessel__in=FESTE)}
    assert list(felder) == [s for s, *_ in FESTE_MERKMALE]
    sb = felder["schwerbehindert"]
    assert sb.typ == "ja_nein" and sb.einlass and sb.besondere_kategorie and sb.aktiv
    assert sb.ausweis == "rollstuhl" and not felder["vegetarier"].besondere_kategorie
    merkmale.feste_anlegen()  # wiederholbar
    assert Zusatzfeld.objects.filter(schluessel__in=FESTE).count() == len(FESTE_MERKMALE)


def test_migration_uebernimmt_vorhandenes_feld():
    Zusatzfeld.objects.filter(schluessel__in=FESTE).delete()
    Zusatzfeld.objects.create(
        schluessel="schwerbehindert",
        bezeichnung="SB (alt)",
        gilt_fuer="haushalt",
        typ="auswahl",
        optionen="ja\nnein",
    )
    Zusatzfeld.objects.create(schluessel="blind", bezeichnung="Blind", ausweis="kuerzel",
                              kuerzel="B")  # fmt: skip
    migration = importlib.import_module("apps.kunden.migrations.0029_feste_merkmale")
    migration.anlegen(django_apps, None)
    sb = Zusatzfeld.objects.get(schluessel="schwerbehindert")
    assert sb.fest and sb.bezeichnung == "SB (alt)" and not sb.einlass  # keine Ja/Nein-Frage
    blind = Zusatzfeld.objects.get(schluessel="blind")
    assert blind.fest and blind.einlass and blind.ausweis == "kuerzel"  # Einstellung bleibt
    assert Zusatzfeld.objects.filter(schluessel__in=FESTE).count() == len(FESTE_MERKMALE)
    migration.zuruecksetzen(django_apps, None)  # löscht nichts
    assert Zusatzfeld.objects.filter(schluessel__in=FESTE).count() == len(FESTE)
    assert not Zusatzfeld(schluessel="eigenes").fest


def test_einstellungen_feste_art_und_kuerzel():
    sb = Zusatzfeld.objects.get(schluessel="schwerbehindert")
    form = ZusatzfeldForm(instance=sb)
    assert all(form.fields[n].disabled for n in ("schluessel", "gilt_fuer", "typ", "optionen"))
    daten = {"bezeichnung": "Schwerbehindert", "reihenfolge": 1, "aktiv": "",
             "besondere_kategorie": "on", "einlass": "on", "ausweis": "kuerzel"}  # fmt: skip
    form = ZusatzfeldForm(daten, instance=sb)
    assert not form.is_valid() and "kuerzel" in form.errors
    form = ZusatzfeldForm({**daten, "kuerzel": "SB"}, instance=sb)
    assert form.is_valid(), form.errors
    form.save()
    sb.refresh_from_db()
    assert not sb.aktiv and sb.typ == "ja_nein" and sb.kuerzel == "SB"  # Art bleibt fest
    # Einlass und Ausweis nur für Ja/Nein
    neu = ZusatzfeldForm({"schluessel": "notiz", "bezeichnung": "Notiz", "gilt_fuer": "person",
                          "typ": "text", "reihenfolge": 0, "aktiv": "on", "einlass": "on",
                          "ausweis": "rollstuhl"})  # fmt: skip
    assert neu.is_valid(), neu.errors
    feld = neu.save()
    assert not feld.einlass and feld.ausweis == ""


def test_einlass_zeigt_nur_ja_und_art9_nur_mit_recht(
    haushalt, admin_client, client, benutzer_mit_rolle, anmelden
):
    seite = admin_client.get(EMPFANG, {"nummer": "00042"}).content.decode()
    assert "<dt>Merkmale</dt>" in seite
    assert "Erika Muster: " in seite and '<span class="merkmal">Schwerbehindert</span>' in seite
    assert '<span class="merkmal">Vegetarier</span>' in seite
    assert "Kim Muster: " in seite and "Braucht Hilfe beim Einkauf" in seite
    assert '<span class="merkmal">Blind</span>' not in seite  # „nein“ wird nicht gezeigt
    assert Zugriff.objects.get(benutzername="chefin").besondere_kategorie

    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    seite = client.get(EMPFANG, {"nummer": "00042"}).content.decode()
    assert "Vegetarier" in seite and "Schwerbehindert" not in seite  # Art. 9 ohne Recht
    assert not Zugriff.objects.get(benutzername="anton").besondere_kategorie

    # Abgeschaltet oder nicht für den Einlass: nichts zu sehen
    Zusatzfeld.objects.filter(schluessel="vegetarier").update(aktiv=False)
    Zusatzfeld.objects.filter(schluessel="hilfe_einkauf").update(einlass=False)
    seite = client.get(EMPFANG, {"nummer": "00042"}).content.decode()
    assert "<dt>Merkmale</dt>" not in seite


def test_einlass_rollstuhl_symbol_bei_schwerbehindert(
    haushalt, admin, admin_client, client, benutzer_mit_rolle, anmelden
):
    # Schwerbehindert (Ausweis-Symbol „rollstuhl“) → ♿ neben der Nummer; nur mit dem Art.-9-Recht.
    assert merkmale.rollstuhl_einlass(haushalt, admin) is True
    seite = admin_client.get(EMPFANG, {"nummer": "00042"}).content.decode()
    assert 'class="rollstuhl"' in seite and "♿" in seite

    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    assert merkmale.rollstuhl_einlass(haushalt, anton) is False  # ohne Art.-9-Recht kein Symbol
    anmelden(client, anton)
    assert "♿" not in client.get(EMPFANG, {"nummer": "00042"}).content.decode()

    # Ist niemand schwerbehindert, erscheint kein Symbol.
    p = haushalt.personen.get(vorname="Erika")
    p.zusatz = {"vegetarier": True}
    p.save()
    assert merkmale.rollstuhl_einlass(haushalt, admin) is False
    assert "♿" not in admin_client.get(EMPFANG, {"nummer": "00042"}).content.decode()


def test_haushaltsfeld_und_eine_person(haushalt, admin):
    Zusatzfeld.objects.create(schluessel="lieferung", bezeichnung="Lieferung", gilt_fuer="haushalt",
                              einlass=True)  # fmt: skip
    haushalt.zusatz = {"lieferung": True}
    haushalt.save()
    zeilen, art9 = merkmale.einlass(haushalt, admin)
    assert zeilen[0] == {"name": "", "merkmale": ["Lieferung"]} and art9
    assert zeilen[1]["merkmale"] == ["Schwerbehindert", "Vegetarier"]


def test_ausweis_symbole(haushalt, monkeypatch, pdf_text, admin_client):
    assert merkmale.ausweis(haushalt) == [("rollstuhl", "")]
    Zusatzfeld.objects.filter(schluessel="vegetarier").update(ausweis="kuerzel", kuerzel="V")
    Zusatzfeld.objects.filter(schluessel="hilfe_einkauf").update(ausweis="rollstuhl")
    assert merkmale.ausweis(haushalt) == [("rollstuhl", ""), ("kuerzel", "V")]  # nur einmal ♿
    assert merkmale.ausweis(Haushalt.objects.create(kundennummer="00043")) == []

    gezeichnet = []
    echt = ausweis._rollstuhl
    monkeypatch.setattr(ausweis, "_rollstuhl", lambda *a: gezeichnet.append(a) or echt(*a))
    vorlage = AusweisVorlage.laden()
    vorlage.vorderseite = [*ausweis.STANDARD, {"typ": "merkmale", "x": 60, "y": 30, "b": 20,
                                                "h": 6, "ausrichtung": "rechts"}]  # fmt: skip
    vorlage.save()
    e = next(x for x in vorlage.elemente_vorne() if x["typ"] == "merkmale")
    assert e["typ"] == "merkmale" and e["farbe"] == ausweis.MERKMAL_FARBE
    text = pdf_text(admin_client.get(reverse("kunden:ausweis", args=["00042"])))
    assert len(gezeichnet) == 1 and "(V) Tj" in text


def test_bearbeiten_mit_haekchen_und_grad_der_behinderung(haushalt, admin_client):
    erika = haushalt.personen.get(vorname="Erika")
    url = reverse("kunden:teil", args=[haushalt.kundennummer, "person", erika.pk])
    seite = admin_client.get(url).content.decode()
    assert 'name="zusatz_vegetarier" id="id_zusatz_vegetarier" checked' in seite
    for feld in ("schwerbehindert", "blind", "taub", "stumm"):  # statt einzelner Häkchen
        assert f'name="zusatz_{feld}"' not in seite
    assert 'name="gdb"' in seite and "Bisher als „schwerbehindert“ erfasst" in seite
    assert 'value="G"' in seite and 'value="Bl"' in seite

    daten = {"vorname": "Erika", "nachname": "Muster", "zusatz_vegetarier": "on",
             "gdb": "80", "merkzeichen": ["G", "Bl"]}  # fmt: skip
    admin_client.post(url, daten)
    erika.refresh_from_db()
    z = erika.zusatz
    assert z["gdb"] == "GdB 80" and z["schwerbehindert"] and z["blind"]
    assert z["merkzeichen"].startswith("G (") and "Bl (" in z["merkzeichen"] and z["vegetarier"]
    seite = admin_client.get(url).content.decode()
    assert '<option value="80" selected>' in seite
    assert re.search(r'value="Bl"[^>]* checked', seite)
    assert not re.search(r'value="B"[^>]* checked', seite)

    admin_client.post(url, {**daten, "gdb": "30", "merkzeichen": []})  # unter 50
    erika.refresh_from_db()
    assert not erika.zusatz["schwerbehindert"] and not erika.zusatz["blind"]
    admin_client.post(url, {**daten, "gdb": ""})  # keine Angabe
    erika.refresh_from_db()
    assert "gdb" not in erika.zusatz and "merkzeichen" not in erika.zusatz
    assert erika.zusatz["vegetarier"]


def test_neuer_haushalt_mit_behinderung_auch_bei_angehoerigen(admin_client, gruppe_behalten):
    url = reverse("kunden:haushalt_neu")
    seite = admin_client.get(url).content.decode()
    assert 'name="hp-gdb"' in seite and 'name="a-0-gdb"' in seite
    assert 'name="hp-zusatz_taub"' not in seite and 'name="hp-zusatz_schwerbehindert"' not in seite
    admin_client.post(url, {
        "kundennummer": "88", "hp-vorname": "Erika", "hp-nachname": "Neu", "hp-gdb": "50",
        "hp-merkzeichen": ["aG"], "a-TOTAL_FORMS": "1", "a-INITIAL_FORMS": "0",
        "a-0-vorname": "Kim", "a-0-nachname": "Neu", "a-0-gdb": "100", "a-0-merkzeichen": ["TBl"],
        "gueltig_bis": ""})  # fmt: skip
    h = Haushalt.objects.get(kundennummer="88")
    erika, kim = h.personen.get(vorname="Erika"), h.personen.get(vorname="Kim")
    assert erika.zusatz["gdb"] == "GdB 50" and erika.zusatz["schwerbehindert"]
    assert erika.zusatz["merkzeichen"].startswith("aG (") and "blind" not in erika.zusatz
    assert kim.zusatz["gdb"] == "GdB 100" and kim.zusatz["blind"]


def _person(haushalt, vorname, gdb, merkzeichen="", vorgelegt=None):
    p = Person.objects.create(haushalt=haushalt, vorname=vorname, nachname="Probe")
    merkmale.behinderung_aendern(p, gdb, merkzeichen.split() if merkzeichen else [], vorgelegt)
    p.save()
    return p


def test_bedingungen_fuer_schwerbehindert(haushalt):
    """Die Tafel legt fest, wer als schwerbehindert gilt (ADR 0092); Blind bleibt Merkmal."""
    from apps.kunden.models import KundenEinstellungen

    e = KundenEinstellungen.laden()
    assert merkmale.gilt_schwerbehindert(50, "", None, e)  # Vorgabe wie bisher: ab GdB 50
    assert not merkmale.gilt_schwerbehindert(40, "", None, e)
    e.sb_ab_gdb, e.sb_merkzeichen, e.sb_ausweis_vorgelegt = 70, "G, aG", True
    assert not merkmale.gilt_schwerbehindert(60, "G", True, e)  # GdB zu klein
    assert not merkmale.gilt_schwerbehindert(80, "Bl", True, e)  # falsches Merkzeichen
    assert not merkmale.gilt_schwerbehindert(80, "G (erheblich gehbehindert)", False, e)
    assert merkmale.gilt_schwerbehindert(80, "G (erheblich gehbehindert)", True, e)
    # Merkzeichen, die bei jedem Grad genügen: GdB unter der Grenze, aber „G“, „H“ oder „B“
    e.sb_ab_gdb, e.sb_merkzeichen, e.sb_immer_merkzeichen = 100, "", "G, H, B"
    assert not merkmale.gilt_schwerbehindert(80, "", True, e)
    assert not merkmale.gilt_schwerbehindert(80, "RF", True, e)
    assert merkmale.gilt_schwerbehindert(80, "G", True, e)
    assert merkmale.gilt_schwerbehindert(30, "B (Begleitperson berechtigt)", True, e)
    assert not merkmale.gilt_schwerbehindert(80, "G", False, e)  # Ausweis bleibt nötig
    assert not merkmale.gilt_schwerbehindert(0, "G", True, e)  # keine Behinderung
    assert merkmale.gilt_schwerbehindert(100, "", True, e)
    e.sb_ab_gdb, e.sb_merkzeichen, e.sb_immer_merkzeichen = 70, "G, aG", ""

    ohne_gdb = Person.objects.create(haushalt=haushalt, vorname="Ohne", nachname="Grad",
                                     zusatz={"schwerbehindert": True})  # fmt: skip
    gehend = _person(haushalt, "Gerd", 80, "G", vorgelegt=True)
    blind = _person(haushalt, "Bea", 80, "Bl")
    assert gehend.zusatz["schwerbehindert"] and blind.zusatz["schwerbehindert"]
    e.save()
    assert merkmale.neu_bewerten() == 1
    blind.refresh_from_db()
    gehend.refresh_from_db()
    ohne_gdb.refresh_from_db()
    assert not blind.zusatz["schwerbehindert"] and blind.zusatz["blind"]
    assert gehend.zusatz["schwerbehindert"] and gehend.zusatz["sb_ausweis"]
    assert ohne_gdb.zusatz["schwerbehindert"]  # ohne GdB bleibt es, wie es ist


def test_einstellungen_bewerten_neu(haushalt, admin_client):
    from apps.kunden.models import KundenEinstellungen

    bea = _person(haushalt, "Bea", 60, "Bl")
    url = reverse("kunden:einstellungen")
    seite = admin_client.get(url).content.decode()
    assert 'name="sb_ab_gdb"' in seite and 'name="sb_merkzeichen"' in seite
    assert 'name="sb_immer_merkzeichen"' in seite
    from apps.kunden.forms import KundenEinstellungenForm

    daten = {k: v for k, v in KundenEinstellungenForm(instance=KundenEinstellungen.laden())
             .initial.items() if v is not None}  # fmt: skip
    daten = {k: (list(v) if isinstance(v, list | tuple) else v) for k, v in daten.items()}
    for k in [k for k, v in daten.items() if v is False]:
        daten.pop(k)
    daten.update({"sb_ab_gdb": "70", "verlaengern_felder": [], "verlaengern_einkommensarten": []})
    antwort = admin_client.post(url, daten, follow=True)
    assert "bei 1 Person neu gesetzt" in antwort.content.decode()
    bea.refresh_from_db()
    assert not bea.zusatz["schwerbehindert"]


def test_ausweis_vorgelegt_an_der_person(haushalt, admin_client):
    from apps.kunden.models import KundenEinstellungen

    e = KundenEinstellungen.laden()
    e.sb_ausweis_vorgelegt = True
    e.save()
    erika = haushalt.personen.get(vorname="Erika")
    url = reverse("kunden:teil", args=[haushalt.kundennummer, "person", erika.pk])
    assert 'name="sb_ausweis"' in admin_client.get(url).content.decode()
    daten = {"vorname": "Erika", "nachname": "Muster", "gdb": "80"}
    admin_client.post(url, daten)
    erika.refresh_from_db()
    assert not erika.zusatz["schwerbehindert"]
    admin_client.post(url, {**daten, "sb_ausweis": "on"})
    erika.refresh_from_db()
    assert erika.zusatz["schwerbehindert"] and erika.zusatz["sb_ausweis"]
