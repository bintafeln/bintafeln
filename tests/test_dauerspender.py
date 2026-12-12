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


def test_dieselbe_adresse_bei_zwei_zeilen_ist_markiert(admin, anmelden, client):
    """Steht jemand auf zwei Blättern, sind beide Zeilen markiert und nennen einander."""
    anmelden(client, admin)
    einlesen = reverse("adressen:dauerspender_einlesen")
    _person("Max", "Probe")
    _person("Erika", "Beispiel")
    datei = io.BytesIO(_mappe(monat=[("Probe, Max", [10] * 12), ("Beispiel, Erika", [5] * 12)],
                              jahr_blatt=[("Probe, Max", [100])]))  # fmt: skip
    datei.name = "liste.xlsx"
    antwort = client.post(einlesen, {"datei": datei, "einzugstag": "27"})
    # die Vorschau wählt bei doppelten Namen nichts vor, also ist noch nichts markiert
    assert 'class="zeile-aktiv"' not in antwort.content.decode()
    max_ = Adresse.objects.get(nachname="Probe").pk
    erika = Adresse.objects.get(nachname="Beispiel").pk
    wahl = {"adresse_0": str(max_), "adresse_1": str(erika), "adresse_2": str(max_)}
    # von Hand zweimal dieselbe Adresse: abgewiesen, beide Zeilen rot, jede nennt die andere
    antwort = client.post(einlesen, {"daten": antwort.context["daten"], "einzugstag": "27", **wahl})
    text = antwort.content.decode()
    assert antwort.status_code == 200 and text.count('class="zeile-aktiv"') == 2
    assert 'id="doppelt-0"' in text and 'href="#doppelt-0"' in text
    assert "<strong>2</strong> Zeilen haben dieselbe Adresse" in text
    assert "auch gewählt bei: Probe, Max (Jährlich)" in text
    assert "auch gewählt bei: Probe, Max (Monatlich)" in text
    # eine der beiden Zeilen auf „nicht eintragen“: keine Markierung mehr nötig, es wird eingetragen
    wahl["adresse_2"] = ""
    antwort = client.post(einlesen, {"daten": antwort.context["daten"], "einzugstag": "27", **wahl})
    assert antwort.status_code == 302
