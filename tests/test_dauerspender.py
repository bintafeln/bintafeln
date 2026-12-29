"""Dauerspender-Listen einlesen und nach Rhythmus zeigen (ADR 0272) – nur erfundene Daten."""

import datetime as dt
import io
from decimal import Decimal

import openpyxl
import pytest
from django.urls import reverse

from apps.adressen import abos
from apps.adressen.models import Adresse, Bankverbindung
from apps.konten import rollen

pytestmark = pytest.mark.django_db

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]  # fmt: skip


def _mappe(jahr=2026, monat=None, quartal=None, halbjahr=None, jahr_blatt=None) -> bytes:
    """Eine Liste wie die der Tafel: je Blatt Kopf mit Jahr, „Betrag“ je Spalte, Summenzeile."""
    mappe = openpyxl.Workbook()
    mappe.remove(mappe.active)
    blaetter = [
        ("Monat", MONATE, monat),
        ("Quartal", [f"Quartal {n}" for n in range(1, 5)], quartal),
        ("Halbjahr", ["Halbjahr 1", "Halbjahr 2"], halbjahr),
        ("Jahr", ["Jahr"], jahr_blatt),
    ]
    for titel, spalten, zeilen in blaetter:
        if zeilen is None:
            continue
        blatt = mappe.create_sheet(titel)
        blatt.append([None, jahr, *spalten])
        blatt.append(["Lfd.Nr.", "Zahlungsempfänger", *["Betrag"] * len(spalten)])
        for nummer, (name, werte) in enumerate(zeilen, 1):
            blatt.append([nummer, name, *werte])
        blatt.append([None, None, *[99] * len(spalten)])  # Summenzeile ohne Namen
    ziel = io.BytesIO()
    mappe.save(ziel)
    return ziel.getvalue()


def _person(vorname, nachname) -> Adresse:
    return Adresse.objects.create(art="person", vorname=vorname, nachname=nachname)


def _eintragen(daten: bytes, kein_abo=frozenset(), wahl=None):
    liste = abos.lesen(daten)
    abos.zuordnen(liste)
    if wahl is None:
        wahl = {n: z.vorwahl for n, z in enumerate(liste.zeilen) if z.vorwahl}
    return liste, abos.uebernehmen(liste, wahl, set(kein_abo), "test", 27)


def _namen(monat) -> dict[str, Decimal]:
    return {b.adresse.nachname: b.betrag for b in abos.im_monat(monat)}


def test_lesen_erkennt_ende_beginn_und_wechsel():
    daten = _mappe(
        monat=[
            ("Probe, Max", [10] * 10 + [None, None]),
            ("Beispiel, Erika", [20, 20, 20, 20] + [None] * 8),  # endet im April
            ("Muster, Ida", [None, None, 5, 5, 5, 8, 8, 8, 8, 8, None, None]),  # ab März, Wechsel
            ("Leer, Lars", [None] * 12),
        ],
        quartal=[("Viertel, Vera", [30, 30, 30, None])],
    )
    liste = abos.lesen(daten)
    nach = {z.name: z for z in liste.zeilen}
    assert liste.jahr == 2026 and set(nach) == {"Probe, Max", "Beispiel, Erika", "Muster, Ida",
                                                 "Viertel, Vera"}  # fmt: skip
    assert liste.bis == dt.date(2026, 10, 31)
    max_ = nach["Probe, Max"]
    assert max_.laeuft and not max_.spaeter_begonnen and not max_.wechsel
    assert max_.stuecke == [(dt.date(2026, 1, 1), dt.date(2026, 10, 31), Decimal("10.00"))]
    erika = nach["Beispiel, Erika"]
    assert not erika.laeuft and erika.letzte == dt.date(2026, 4, 30)
    ida = nach["Muster, Ida"]
    assert ida.spaeter_begonnen and ida.wechsel and ida.betrag == Decimal("8.00")
    # das leere vierte Quartal ist noch nicht abgebucht – kein Ende
    vera = nach["Viertel, Vera"]
    assert vera.laeuft and vera.stuecke[-1][1] == dt.date(2026, 9, 30)
    assert any("Leer, Lars" in h for h in liste.hinweise)


def test_keine_excel_datei_und_verschiedene_jahre():
    with pytest.raises(abos.Fehler):
        abos.lesen(b"keine Excel-Datei")
    mappe = openpyxl.Workbook()
    mappe.active.title = "Monat"
    mappe.active.append([None, 2026, "Januar"])
    mappe.active.append(["Lfd.Nr.", "Zahlungsempfänger", "Betrag"])
    mappe.active.append([1, "Probe, Max", 10])
    zweites = mappe.create_sheet("Quartal")
    zweites.append([None, 2025, "Quartal 1"])
    zweites.append(["Lfd.Nr.", "Zahlungsempfänger", "Betrag"])
    zweites.append([1, "Probe, Ida", 10])
    ziel = io.BytesIO()
    mappe.save(ziel)
    with pytest.raises(abos.Fehler, match="verschiedene Jahre"):
        abos.lesen(ziel.getvalue())


def test_abgleich_bietet_nur_an_wer_im_monat_spendet():
    """Der Fall aus der Praxis: Ende im April → im Oktober nicht mehr, im April noch; wer erst im
    März beginnt, im Februar noch nicht; der Betrag ist der des Monats."""
    for vorname, nachname in (("Max", "Probe"), ("Erika", "Beispiel"), ("Ida", "Muster")):
        _person(vorname, nachname)
    _eintragen(_mappe(monat=[
        ("Probe, Max", [10] * 10 + [None, None]),
        ("Beispiel, Erika", [20, 20, 20, 20] + [None] * 8),
        ("Muster, Ida", [None, None, 5, 5, 5, 8, 8, 8, 8, 8, None, None]),
    ]))  # fmt: skip
    assert _namen(dt.date(2026, 4, 27)) == {"Probe": 10, "Beispiel": 20, "Muster": 5}
    assert _namen(dt.date(2026, 10, 27)) == {"Probe": 10, "Muster": 8}
    assert _namen(dt.date(2026, 2, 27)) == {"Probe": 10, "Beispiel": 20}
    # nach dem Zeitraum der Liste gilt, was am Abo steht: Erika ist beendet, die anderen laufen
    assert _namen(dt.date(2026, 12, 27)) == {"Probe": 10, "Muster": 8}
    erika = Bankverbindung.objects.get(adresse__nachname="Beispiel")
    assert erika.abo == "monat" and erika.abo_letzte_zahlung == dt.date(2026, 4, 27)
    ida = Bankverbindung.objects.get(adresse__nachname="Muster")
    assert ida.abo_erste_zahlung == dt.date(2026, 3, 27) and ida.abo_betrag == Decimal("8.00")
    # die Sammellastschrift nimmt dieselbe Liste
    from apps.bank import sammel

    assert [b.adresse.nachname for b in sammel.abos(dt.date(2026, 10, 27))] == ["Muster", "Probe"]


def test_listen_aus_anderen_jahren_stoeren_sich_nicht():
    """Erst 2026, dann rückwirkend 2025 – und umgekehrt: jeweils dasselbe Ergebnis."""

    def pruefen():
        assert _namen(dt.date(2025, 3, 27)) == {"Probe": 7, "Alt": 12}
        assert _namen(dt.date(2025, 9, 27)) == {"Probe": 7}  # Alt hat im Juni 2025 aufgehört
        assert _namen(dt.date(2026, 3, 27)) == {"Probe": 10, "Neu": 15}
        probe = Bankverbindung.objects.get(adresse__nachname="Probe")
        assert probe.abo_betrag == Decimal("10.00") and probe.abo_letzte_zahlung is None
        # der Stand am Abo kommt aus der jüngeren Liste: Alt ist dort beendet bzw. gestrichen
        assert Bankverbindung.objects.get(adresse__nachname="Neu").abo == "monat"
        assert not _namen(dt.date(2027, 1, 27)).get("Alt")

    liste_2025 = _mappe(2025, monat=[("Probe, Max", [7] * 12),
                                     ("Alt, Anna", [12] * 6 + [None] * 6)])  # fmt: skip
    liste_2026 = _mappe(2026, monat=[("Probe, Max", [10] * 10 + [None, None]),
                                     ("Neu, Nora", [15] * 10 + [None, None])])  # fmt: skip
    for folge in ((liste_2026, liste_2025), (liste_2025, liste_2026)):
        Adresse.objects.all().delete()
        for vorname, nachname in (("Max", "Probe"), ("Anna", "Alt"), ("Nora", "Neu")):
            _person(vorname, nachname)
        for daten in folge:
            liste = abos.lesen(daten)
            abos.zuordnen(liste)
            wahl = {n: z.vorwahl for n, z in enumerate(liste.zeilen) if z.vorwahl}
            fehlen = {b.pk for b in abos.nicht_in_der_liste(liste, set(wahl.values()))}
            abos.uebernehmen(liste, wahl, fehlen, "test", 27)
        pruefen()


def test_dieselbe_liste_noch_einmal_aendert_nichts():
    _person("Max", "Probe")
    daten = _mappe(monat=[("Probe, Max", [10, 10, 12, 12] + [None] * 8)])
    _eintragen(daten)
    bank = Bankverbindung.objects.get()
    vorher = list(bank.abo_abschnitte.values_list("von", "bis", "betrag"))
    _eintragen(daten)
    assert list(bank.abo_abschnitte.values_list("von", "bis", "betrag")) == vorher
    assert len(vorher) == 2 and _namen(dt.date(2026, 2, 1)) == {"Probe": 10}


def test_streichen_mit_ausnahme():
    """Wer nicht in der Liste steht, wird gestrichen – außer der Haken ist herausgenommen."""
    weg = Bankverbindung.objects.create(adresse=_person("Willi", "Weg"), abo="monat",
                                        abo_betrag=Decimal("5"), mandatsreferenz="M-1")  # fmt: skip
    bleibt = Bankverbindung.objects.create(adresse=_person("Berta", "Bleibt"), abo="jahr",
                                           abo_betrag=Decimal("50.00"))  # fmt: skip
    _person("Max", "Probe")
    liste = abos.lesen(_mappe(monat=[("Probe, Max", [10] * 3 + [None] * 9)]))
    abos.zuordnen(liste)
    fehlen = abos.nicht_in_der_liste(liste, {liste.zeilen[0].vorwahl})
    assert {b.pk for b in fehlen} == {weg.pk, bleibt.pk}
    zahlen = abos.uebernehmen(liste, {0: liste.zeilen[0].vorwahl}, {weg.pk}, "test", 27)
    assert zahlen == {"eingetragen": 1, "neu": 1, "kein_abo": 1, "gestrichen": 1}
    weg.refresh_from_db()
    bleibt.refresh_from_db()
    assert weg.abo == "" and weg.abo_betrag is None and weg.mandatsreferenz == "M-1"  # bleibt
    assert bleibt.abo == "jahr"
    assert _namen(dt.date(2026, 2, 1)) == {"Probe": 10, "Bleibt": 50}


def test_zuordnen_nur_eindeutige_vorgewaehlt():
    einer = _person("Max", "Probe")
    _person("Ida", "Doppelt")
    _person("Ida", "Doppelt")
    _person("Karla", "Ähnlich-Meier")
    liste = abos.lesen(_mappe(monat=[
        ("Probe, Max", [10]), ("Doppelt, Ida", [10]), ("Meier, Karl", [10]), ("Fremd, Fritz", [10]),
    ]))  # fmt: skip
    abos.zuordnen(liste)
    max_, doppelt, meier, fremd = liste.zeilen
    assert max_.vorwahl == einer.pk
    assert doppelt.vorwahl is None and len(doppelt.kandidaten) == 2
    assert meier.vorwahl is None and not meier.genau and len(meier.kandidaten) == 1
    assert fremd.kandidaten == []
    with pytest.raises(abos.Fehler, match="mehreren Zeilen"):
        abos.uebernehmen(liste, {0: einer.pk, 1: einer.pk}, set(), "test", 27)
    assert not Bankverbindung.objects.exists()


def test_seiten(anmelden, client, recht_geben, recht_nehmen, benutzer_mit_rolle):
    """Einlesen über die Oberfläche: Vorschau, Eintragen, Übersicht, Export – nur mit dem Recht."""
    seite, einlesen = reverse("adressen:dauerspender"), reverse("adressen:dauerspender_einlesen")
    buero = benutzer_mit_rolle("karla", rollen.BUERO)
    recht_nehmen(rollen.BUERO, "adressen.bankdaten")
    anmelden(client, buero)
    assert client.get(seite).status_code == 403 and client.get(einlesen).status_code == 403
    recht_geben(rollen.BUERO, "adressen.bankdaten", "adressen.sehen")
    max_ = _person("Max", "Probe")
    alt = Bankverbindung.objects.create(adresse=_person("Willi", "Weg"), abo="monat",
                                        abo_betrag=Decimal("5.00"))  # fmt: skip
    datei = io.BytesIO(_mappe(monat=[("Probe, Max", [10, 10, 10, 10] + [None] * 8)],
                              jahr_blatt=[("Fremd, Fritz", [100])]))  # fmt: skip
    datei.name = "liste.xlsx"
    antwort = client.post(einlesen, {"datei": datei, "einzugstag": "27"})
    assert antwort.status_code == 200
    text = antwort.content.decode()
    assert "Januar bis Dezember 2026" in text and "Nicht im Adressbuch" in text
    assert f'name="kein_abo" value="{alt.pk}"' in text and "endet April" not in text
    # ein Haken im Tabellenkopf setzt oder entfernt alle „Streichen“-Haken auf einmal
    assert 'data-alle="kein_abo" checked' in text and "js/auswahl.js" in text
    antwort = client.post(einlesen, {"daten": antwort.context["daten"], "einzugstag": "27",
                                     "adresse_0": str(max_.pk)})  # fmt: skip
    assert antwort.status_code == 302 and "monat=12&jahr=2026" in antwort["Location"]
    alt.refresh_from_db()
    assert alt.abo == "monat"  # Haken nicht mitgeschickt: bleibt
    bank = Bankverbindung.objects.get(adresse=max_)
    assert bank.abo == "monat" and bank.abo_betrag == Decimal("10.00")
    assert bank.geaendert_von == buero.get_username()
    april = client.get(seite, {"monat": 4, "jahr": 2026})
    inhalt = april.content.decode()
    assert "Probe" in inhalt and "Monatlich" in inhalt and "Je Halbjahr" in inhalt
    # die Knöpfe hinter „Herunterladen“ brauchen das Formular „auswahl“ auf der Seite
    assert 'id="auswahl"' in inhalt and 'form="auswahl" name="aktion" value="csv"' in inhalt
    csv = client.get(seite, {"monat": 4, "jahr": 2026, "aktion": "csv"}).content.decode()
    assert "Monatlich;" in csv and "Probe" in csv and "10,00" in csv
    # eine verfälschte Vorschau wird abgewiesen
    antwort = client.post(einlesen, {"daten": "gefälscht", "einzugstag": "27"})
    assert antwort.status_code == 302


def test_dieselbe_adresse_auf_zwei_blaettern(admin, anmelden, client):
    """Wer auf zwei Blättern steht, hat zwei Abos: Beide Zeilen sind vorgewählt und nennen das
    andere Abo. Nur dieselbe Adresse zweimal auf einem Blatt ist markiert und wird abgewiesen."""
    anmelden(client, admin)
    einlesen = reverse("adressen:dauerspender_einlesen")
    max_ = _person("Max", "Probe").pk
    erika = _person("Erika", "Beispiel").pk
    datei = io.BytesIO(_mappe(monat=[("Probe, Max", [10] * 12), ("Beispiel, Erika", [5] * 12)],
                              jahr_blatt=[("Probe, Max", [100])]))  # fmt: skip
    datei.name = "liste.xlsx"
    antwort = client.post(einlesen, {"datei": datei, "einzugstag": "27"})
    text = antwort.content.decode()
    assert 'class="zeile-aktiv"' not in text
    assert [z.gewaehlt for z in antwort.context["liste"].zeilen] == [max_, erika, max_]
    assert "Dieselbe Adresse hat auch ein Abo: Jährlich." in text
    assert "Dieselbe Adresse hat auch ein Abo: Monatlich." in text
    # von Hand dieselbe Adresse zweimal auf dem Blatt „Monat“: abgewiesen, beide Zeilen rot
    wahl = {"adresse_0": str(max_), "adresse_1": str(max_), "adresse_2": str(max_)}
    antwort = client.post(einlesen, {"daten": antwort.context["daten"], "einzugstag": "27", **wahl})
    text = antwort.content.decode()
    assert antwort.status_code == 200 and text.count('class="zeile-aktiv"') == 2
    assert 'id="doppelt-0"' in text and 'href="#doppelt-0"' in text
    assert "<strong>2</strong> Zeilen haben dieselbe Adresse" in text
    assert "auch gewählt bei: Beispiel, Erika (Monatlich)" in text
    assert "auch gewählt bei: Probe, Max (Monatlich)" in text
    assert not Bankverbindung.objects.exists()
    # richtig zugeordnet: beide Abos von Max werden eingetragen
    wahl["adresse_1"] = str(erika)
    antwort = client.post(einlesen, {"daten": antwort.context["daten"], "einzugstag": "27", **wahl})
    assert antwort.status_code == 302
    bank = Bankverbindung.objects.get(adresse_id=max_)
    assert bank.abos_im_monat(dt.date(2026, 5, 1)) == [("monat", 10), ("jahr", 100)]
    # auf der Seite der Bankverbindung steht das zweite Abo zum Lesen
    seite = client.get(reverse("adressen:bankdaten", args=[max_])).content.decode()
    assert "Weitere Abos aus den Dauerspender-Listen" in seite and "100,00" in seite
    seite = client.get(reverse("adressen:bankdaten", args=[erika])).content.decode()
    assert "Weitere Abos" not in seite


def _abos(monat) -> list[tuple]:
    return sorted((b.adresse.nachname, b.abo, b.betrag) for b in abos.im_monat(monat))


def test_mehrere_abos_je_adresse():
    """Monatlich und je Quartal zugleich: jedes Abo für sich – in der Übersicht, mit eigenem
    Ende, über das Ende des selteneren Blatts hinaus und nach der Liste."""
    _person("Max", "Probe")
    _person("Erika", "Beispiel")
    _eintragen(_mappe(
        monat=[("Probe, Max", [10] * 10 + [None, None]),
               ("Beispiel, Erika", [5, 5, 5, 5] + [None] * 8)],  # monatlich endet im April
        quartal=[("Probe, Max", [30, 30, 30, None]), ("Beispiel, Erika", [20, 20, 20, None])],
    ))  # fmt: skip
    assert _abos(dt.date(2026, 2, 1)) == [
        ("Beispiel", "monat", 5), ("Beispiel", "quartal", 20),
        ("Probe", "monat", 10), ("Probe", "quartal", 30),
    ]  # fmt: skip
    # Oktober: das Blatt „Quartal“ endet im September – wer dabei war, läuft weiter
    assert _abos(dt.date(2026, 10, 1)) == [
        ("Beispiel", "quartal", 20), ("Probe", "monat", 10), ("Probe", "quartal", 30),
    ]  # fmt: skip
    # nach der Liste laufen beide Abos weiter
    assert _abos(dt.date(2027, 3, 1)) == [
        ("Beispiel", "quartal", 20), ("Probe", "monat", 10), ("Probe", "quartal", 30),
    ]  # fmt: skip
    # die Angaben am Abo folgen einem laufenden Abo
    erika = Bankverbindung.objects.get(adresse__nachname="Beispiel")
    assert erika.abo == "quartal" and erika.abo_letzte_zahlung is None
    assert Bankverbindung.objects.get(adresse__nachname="Probe").abo == "monat"
    gruppen = {g["rhythmus"]: g for g in abos.uebersicht(dt.date(2026, 2, 1))}
    assert [b.adresse.nachname for b in gruppen["quartal"]["zeilen"]] == ["Beispiel", "Probe"]
    assert gruppen["quartal"]["summe"] == 50 and gruppen["monat"]["summe"] == 15
    monatlich = next(b for b in gruppen["monat"]["zeilen"] if b.adresse.nachname == "Beispiel")
    assert monatlich.bis == dt.date(2026, 4, 30)
    assert [w["rhythmus"] for w in abos.weitere(erika)] == ["monat"]
    # dieselbe Liste noch einmal, Max steht nicht mehr auf dem Blatt „Quartal“: nur das entfällt
    _eintragen(_mappe(
        monat=[("Probe, Max", [10] * 10 + [None, None]),
               ("Beispiel, Erika", [5, 5, 5, 5] + [None] * 8)],
        quartal=[("Beispiel, Erika", [20, 20, 20, None])],
    ))  # fmt: skip
    assert _abos(dt.date(2026, 2, 1)) == [
        ("Beispiel", "monat", 5), ("Beispiel", "quartal", 20), ("Probe", "monat", 10),
    ]  # fmt: skip
    assert _abos(dt.date(2027, 3, 1)) == [("Beispiel", "quartal", 20), ("Probe", "monat", 10)]


@pytest.mark.parametrize("folge", [(2025, 2026), (2026, 2025)])
def test_mehrere_abos_reihenfolge_der_jahre_ist_egal(folge):
    _person("Max", "Probe")
    listen = {
        2025: _mappe(2025, monat=[("Probe, Max", [10] * 12)], jahr_blatt=[("Probe, Max", [100])]),
        2026: _mappe(2026, monat=[("Probe, Max", [12] * 12)]),
    }
    for jahr in folge:
        _eintragen(listen[jahr])
    assert _abos(dt.date(2025, 6, 1)) == [("Probe", "jahr", 100), ("Probe", "monat", 10)]
    assert _abos(dt.date(2026, 6, 1)) == [("Probe", "monat", 12)]
    assert _abos(dt.date(2027, 6, 1)) == [("Probe", "monat", 12)]
    # wer nicht in der Liste steht und nicht gestrichen wird, behält beide Abos
    bank = Bankverbindung.objects.get()
    liste = abos.lesen(_mappe(2025, monat=[("Fremd, Fritz", [1] * 12)]))
    abos.zuordnen(liste)
    assert [b.pk for b in abos.nicht_in_der_liste(liste, set())] == [bank.pk]
    abos.uebernehmen(liste, {}, set(), "test", 27)
    assert _abos(dt.date(2025, 6, 1)) == [("Probe", "jahr", 100), ("Probe", "monat", 10)]
    abos.uebernehmen(liste, {}, {bank.pk}, "test", 27)
    assert _abos(dt.date(2025, 6, 1)) == []
    assert abos.austragen({bank.pk}, "test") == 1 and _abos(dt.date(2026, 6, 1)) == []


def _stand(jahre=(2024, 2025, 2026, 2027)) -> dict:
    return {(j, m): _namen(dt.date(j, m, 1)) for j in jahre for m in (1, 6, 12)}


@pytest.mark.parametrize("folge", [(2026, 2025, 2024), (2024, 2025, 2026), (2025, 2026, 2024)])
def test_reihenfolge_der_jahre_ist_egal(folge):
    """Neueste Liste zuerst oder zuletzt: Es kommt dasselbe heraus. Wer nur in einer älteren Liste
    steht, ist danach kein laufender Dauerspender; wer ein Jahr aussetzt, fehlt in dem Jahr."""
    for vorname, nachname in (("Max", "Probe"), ("Erika", "Beispiel"), ("Paul", "Pause"),
                              ("Nora", "Neu")):  # fmt: skip
        _person(vorname, nachname)
    listen = {
        2024: [("Probe, Max", [10] * 12), ("Beispiel, Erika", [5] * 12), ("Pause, Paul", [7] * 12)],
        2025: [("Probe, Max", [10] * 12), ("Beispiel, Erika", [5] * 12)],
        2026: [("Probe, Max", [12] * 12), ("Pause, Paul", [7] * 12), ("Neu, Nora", [20] * 12)],
    }
    for jahr in folge:
        liste = abos.lesen(_mappe(jahr=jahr, monat=listen[jahr]))
        abos.zuordnen(liste)
        wahl = {n: z.vorwahl for n, z in enumerate(liste.zeilen)}
        fehlen = abos.nicht_in_der_liste(liste, set(wahl.values()))
        abos.uebernehmen(liste, wahl, {b.pk for b in fehlen}, "test", 27)
    stand = _stand()
    assert stand[(2024, 6)] == {"Probe": 10, "Beispiel": 5, "Pause": 7}
    assert stand[(2025, 6)] == {"Probe": 10, "Beispiel": 5}
    assert stand[(2026, 6)] == {"Probe": 12, "Pause": 7, "Neu": 20}
    assert stand[(2027, 1)] == {"Probe": 12, "Pause": 7, "Neu": 20}  # es gilt die jüngste Liste


def test_wer_bleiben_soll_behaelt_sein_abo_im_zeitraum_der_liste():
    """Haken bei „Streichen“ herausgenommen: Das Abo gilt auch im Zeitraum der Liste weiter."""
    _person("Max", "Probe")
    bleibt = Bankverbindung.objects.create(adresse=_person("Berta", "Bleibt"), abo="monat",
                                           abo_betrag=Decimal("9.00"))  # fmt: skip
    _eintragen(_mappe(monat=[("Probe, Max", [10] * 12)]))  # nichts gestrichen
    assert _namen(dt.date(2026, 5, 1)) == {"Probe": 10, "Bleibt": 9}
    bleibt.refresh_from_db()
    assert bleibt.abo == "monat" and bleibt.abo_abschnitte.count() == 1


def test_noch_einmal_einlesen_berichtigt_einen_alten_stand():
    """Stand vor dieser Änderung: Wer nur in der älteren Liste stand, lief weiter. Liest man die
    jüngste Liste noch einmal ein, steht er unter „Nicht in dieser Liste“ und wird gestrichen."""
    from apps.adressen.models import AboAbschnitt

    _person("Max", "Probe")
    alt = Bankverbindung.objects.create(adresse=_person("Erika", "Beispiel"), abo="monat",
                                        abo_betrag=Decimal("5.00"))  # fmt: skip
    AboAbschnitt.objects.create(bankverbindung=alt, von=dt.date(2025, 1, 1),
                                bis=dt.date(2025, 12, 31), rhythmus="monat", betrag=5)  # fmt: skip
    liste = abos.lesen(_mappe(monat=[("Probe, Max", [10] * 12)]))
    abos.zuordnen(liste)
    wahl = {0: liste.zeilen[0].vorwahl}
    fehlen = abos.nicht_in_der_liste(liste, set(wahl.values()))
    assert [b.pk for b in fehlen] == [alt.pk]
    abos.uebernehmen(liste, wahl, {alt.pk}, "test", 27)
    assert _namen(dt.date(2025, 5, 1)) == {"Beispiel": 5}
    assert _namen(dt.date(2026, 5, 1)) == {"Probe": 10} == _namen(dt.date(2027, 5, 1))


def test_austragen_fuer_einen_neuanfang(admin, anmelden, client, benutzer_mit_rolle, recht_nehmen):
    """Angehakte Spenden-Abos samt Verlauf austragen; IBAN und Mandat bleiben."""
    from apps.adressen.models import AboZeitraum

    max_ = _person("Max", "Probe")
    _person("Erika", "Beispiel")
    _eintragen(_mappe(monat=[("Probe, Max", [10] * 12), ("Beispiel, Erika", [5] * 12)]))
    Bankverbindung.objects.filter(adresse=max_).update(iban="DE02120300000000202051",
                                                       mandatsreferenz="M-7")  # fmt: skip
    seite = reverse("adressen:dauerspender_einlesen")
    austragen = reverse("adressen:dauerspender_austragen")
    buero = benutzer_mit_rolle("karla", rollen.BUERO)
    recht_nehmen(rollen.BUERO, "adressen.bankdaten")
    anmelden(client, buero)
    assert client.post(austragen, {"bank": ["1"]}).status_code == 403
    anmelden(client, admin)
    text = client.get(seite).content.decode()
    assert "Neu anfangen: Spenden-Abos austragen (2)" in text and "Schon eingelesen:" in text
    assert 'data-alle="bank"' in text and "2026" in text
    assert client.get(austragen).status_code == 405
    # ohne Haken passiert nichts
    client.post(austragen, {})
    assert len(abos.mit_abo()) == 2
    bank = Bankverbindung.objects.get(adresse=max_)
    client.post(austragen, {"bank": [str(bank.pk)]})
    bank.refresh_from_db()
    assert bank.abo == "" and bank.abo_betrag is None and not bank.abo_abschnitte.exists()
    assert bank.iban == "DE02120300000000202051" and bank.mandatsreferenz == "M-7"
    assert _namen(dt.date(2026, 5, 1)) == {"Beispiel": 5} and AboZeitraum.objects.count() == 1
    # sind alle ausgetragen, sind auch die eingelesenen Zeiträume vergessen
    antwort = client.post(austragen, {"bank": [str(b.pk) for b in abos.mit_abo()]}, follow=True)
    assert "Sie können die Listen neu einlesen" in antwort.content.decode()
    assert not abos.mit_abo() and not AboZeitraum.objects.exists()


def test_seit_zeigt_den_aeltesten_eingelesenen_monat():
    """Ohne eingetragenen Beginn steht unter „Seit“ der älteste eingelesene Monat – über die Jahre
    hinweg, aber nicht über eine Unterbrechung."""
    _person("Max", "Probe")
    _person("Paul", "Pause")
    Bankverbindung.objects.create(adresse=Adresse.objects.get(nachname="Probe"), abo="monat",
                                  abo_betrag=Decimal("10.00"))  # fmt: skip
    listen = {2024: [("Probe, Max", [10] * 12), ("Pause, Paul", [7] * 12)],
              2025: [("Probe, Max", [10] * 12)],
              2026: [("Probe, Max", [10] * 12), ("Pause, Paul", [7] * 12)]}  # fmt: skip
    for jahr in (2026, 2025, 2024):
        liste = abos.lesen(_mappe(jahr=jahr, monat=listen[jahr]))
        abos.zuordnen(liste)
        wahl = {n: z.vorwahl for n, z in enumerate(liste.zeilen)}
        fehlen = abos.nicht_in_der_liste(liste, set(wahl.values()))
        abos.uebernehmen(liste, wahl, {b.pk for b in fehlen}, "test", 27)
    seit = {b.adresse.nachname: abos.seit_bis(b, dt.date(2026, 6, 1))[0]
            for b in abos.im_monat(dt.date(2026, 6, 1))}  # fmt: skip
    assert seit["Probe"] == dt.date(2024, 1, 1)  # hatte schon vorher ein Abo ohne Beginn
    assert seit["Pause"].year == 2026  # 2025 ausgesetzt: seit dem Wiederbeginn


def test_verlauf_zeigt_laufende_abos_ohne_ende(admin_client):
    """Endet ein Abschnitt nur mit der eingelesenen Liste, läuft das Abo weiter – auf der Seite
    der Adresse steht dann „seit … läuft weiter“ statt eines Enddatums."""
    laeuft, beendet = _person("Max", "Probe"), _person("Anna", "Alt")
    _eintragen(_mappe(monat=[("Probe, Max", [50] * 12), ("Alt, Anna", [10] * 4 + [None] * 8)]))
    (einer,) = abos.verlauf(Bankverbindung.objects.get(adresse=laeuft))
    assert einer["laeuft"] and einer["name"] == "Monatlich" and einer["betrag"] == Decimal("50")
    assert not any(x["laeuft"] for x in abos.verlauf(Bankverbindung.objects.get(adresse=beendet)))
    seite = admin_client.get(reverse("adressen:adresse", args=[laeuft.pk])).content.decode()
    assert "seit 01.2026" in seite and "läuft weiter" in seite and "bis 12.2026:" not in seite
    andere = admin_client.get(reverse("adressen:adresse", args=[beendet.pk])).content.decode()
    assert "01.2026 bis 04.2026" in andere and "läuft weiter" not in andere


def test_nachname_und_vorname_getrennt(admin_client):
    """Die Übersicht führt Nachname und Vorname in eigenen Spalten und ordnet nach Nachname."""
    paar = Adresse.objects.create(art="person", vorname="Max", nachname="Probe",
                                  vorname2="Erika", nachname2="")  # fmt: skip
    allein = _person("Eva", "Muster")
    firma = Adresse.objects.create(art="organisation", organisation="Musterhandel GmbH")
    assert abos.namensteile(allein) == ("Muster", "Eva")
    assert abos.namensteile(firma) == ("Musterhandel GmbH", "")
    nachname, vorname = abos.namensteile(paar)
    assert nachname == "Probe" and set(vorname.split(" und ")) == {"Max", "Erika"}
    zwei = Adresse.objects.create(art="person", vorname="Max", nachname="Probe",
                                  vorname2="Erika", nachname2="Beispiel")  # fmt: skip
    assert set(abos.namensteile(zwei)[0].split(" und ")) == {"Probe", "Beispiel"}

    _eintragen(_mappe(monat=[("Muster, Eva", [10] * 12), ("Probe, Max", [5] * 12)]),
               wahl={0: allein.pk, 1: paar.pk})  # fmt: skip
    monat = dt.date(2026, 2, 1)
    zeilen = next(g for g in abos.uebersicht(monat) if g["rhythmus"] == "monat")["zeilen"]
    assert [
        (b.nachname, b.vorname.split(" und ")[0] in ("Max", "Erika", "Eva")) for b in zeilen
    ] == [("Muster", True), ("Probe", True)]
    seite = admin_client.get(reverse("adressen:dauerspender") + "?monat=2&jahr=2026")
    text = seite.content.decode()
    assert "<th>Nachname</th><th>Vorname</th>" in text and ">Muster</a>" in text
    assert "<td>Eva</td>" in text
    csv = admin_client.get(reverse("adressen:dauerspender") + "?monat=2&jahr=2026&aktion=csv")
    assert "Nachname" in csv.content.decode("utf-8-sig") and "Muster" in csv.content.decode(
        "utf-8-sig"
    )
