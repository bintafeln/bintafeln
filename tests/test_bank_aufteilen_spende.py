"""Ein Teil eines aufgeteilten Kontoumsatzes ist eine Spende (ADR 0247, Nachtrag): 100 € Spende
und 50 € Mitgliedsbeitrag in einer Überweisung. Alle Daten erfunden."""

import csv
import datetime as dt
import io
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import ablauf, aufteilen, datev, finanzbericht, kategorien, umbuchungen
from apps.bank import spenden as bankspenden
from apps.bank.dienst import BankFehler
from apps.bank.models import Bankkonto, DatevEinstellungen, Kategorie, Kategorieteil, Umsatz
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.konten import rollen
from apps.spenden.models import Spende, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
TAG = dt.date(2026, 3, 12)
S = aufteilen.SPENDE
_n = iter(range(1, 10_000))


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def wer(benutzer_mit_rolle):
    return benutzer_mit_rolle("karla", rollen.BUERO)


@pytest.fixture
def buero(wer, recht_geben, anmelden, client):
    for recht in ("bank.umsaetze", "spenden.erfassen", "spenden.sehen", "adressen.sehen"):
        recht_geben(rollen.BUERO, recht)
    anmelden(client, wer)
    return client


@pytest.fixture
def beitrag():
    return Kategorie.objects.create(name="Mitgliedsbeitrag (Test)", datev_konto="8100")


@pytest.fixture
def erika():
    return Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")


def _eingang(betrag="150.00", **mehr):
    konto = Bankkonto.objects.create(bezeichnung="Girokonto", datev_konto="1200")
    mehr.setdefault("stand", Umsatz.Stand.OFFEN)
    return Umsatz.objects.create(konto=konto, konto_name="Girokonto", schluessel=f"t{next(_n)}",
                                 datum=TAG, betrag=D(betrag), name="Erika Beispiel",
                                 zweck="Spende und Beitrag", **mehr)  # fmt: skip


def _aufgeteilt(beitrag, wer):
    u = _eingang()
    aufteilen.aufteilen(u, [(S, D("100")), (beitrag.pk, D("50"))], "Karla", wer)
    u.refresh_from_db()
    return u, u.kategorieteile.get(ist_spende=True)


def test_spendenteil_und_spender(beitrag, erika, wer):
    u, teil = _aufgeteilt(beitrag, wer)
    assert u.kategorie == beitrag and u.stand == Umsatz.Stand.UEBERGANGEN and u.spende_id is None
    assert teil.betrag == D("100") and teil.spende_id is None
    assert aufteilen.offener_spendenteil(u) == teil and aufteilen.mit_spende(u)
    spende = bankspenden.teil_uebernehmen(teil, erika, "Karla")
    assert (spende.betrag, spende.datum, spende.adresse, spende.art) == (
        D("100"), TAG, erika, Spende.Art.GELD)  # fmt: skip
    teil.refresh_from_db()
    assert teil.spende == spende and teil.spende_angelegt
    assert aufteilen.offener_spendenteil(u) is None
    with pytest.raises(BankFehler, match="schon ein Spender"):
        bankspenden.teil_uebernehmen(teil, erika, "Karla")
    # dieselbe Spende gilt nirgends mehr als „ohne Kontoumsatz“
    assert bankspenden.aehnliche(u, erika, D("100")) == []
    assert "Spende 100,00" in aufteilen.text(u)


def test_vorhandene_spende_zuordnen_statt_doppelt(beitrag, erika, wer):
    u, teil = _aufgeteilt(beitrag, wer)
    da = Spende.objects.create(art=Spende.Art.GELD, adresse=erika, datum=TAG, betrag=D("100"))
    falsch = Spende.objects.create(art=Spende.Art.GELD, adresse=erika, datum=TAG, betrag=D("150"))
    assert bankspenden.aehnliche(u, erika, teil.betrag) == [da]
    with pytest.raises(BankFehler, match="Betrag"):
        bankspenden.teil_zuordnen(teil, falsch, "Karla")
    bankspenden.teil_zuordnen(teil, da, "Karla")
    teil.refresh_from_db()
    assert teil.spende == da and not teil.spende_angelegt
    # nur zugeordnet: beim Aufheben bleibt die Spende in der Spendenliste
    aufteilen.aufheben(u, wer)
    assert Spende.objects.filter(pk=da.pk).exists() and not u.kategorieteile.exists()


@pytest.mark.parametrize("zeilen,meldung", [
    ([(S, D("150"))], "mindestens zwei Zeilen"),
    ([(S, D("100")), (0, D("40"))], "ergeben 140,00"),
])  # fmt: skip
def test_was_nicht_geht(beitrag, wer, zeilen, meldung):
    u = _eingang()
    zeilen = [(beitrag.pk if k == 0 else k, b) for k, b in zeilen]
    with pytest.raises(BankFehler, match=meldung):
        aufteilen.aufteilen(u, zeilen, "Karla", wer)
    assert not u.kategorieteile.exists()


def test_nur_bei_eingaengen(beitrag, wer):
    u = _eingang("-150.00")
    with pytest.raises(BankFehler, match="Nur ein Eingang"):
        aufteilen.aufteilen(u, [(S, D("100")), (beitrag.pk, D("50"))], "Karla", wer)


def test_zwei_spender_und_neu_speichern_behaelt_die_spende(beitrag, erika, wer):
    max_ = Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    u = _eingang("200.00")
    aufteilen.aufteilen(u, [(S, D("100")), (S, D("60")), (beitrag.pk, D("40"))], "Karla", wer)
    a, b = u.kategorieteile.filter(ist_spende=True).order_by("-betrag")
    s1 = bankspenden.teil_uebernehmen(a, erika, "Karla")
    s2 = bankspenden.teil_uebernehmen(b, max_, "Karla")
    # anders verteilt: die Spende über 100 bleibt, die über 60 fällt weg (Papierkorb)
    andere = Kategorie.objects.create(name="Erstattung (Test)")
    aufteilen.aufteilen(u, [(S, D("100")), (beitrag.pk, D("40")), (andere.pk, D("60"))],
                        "Karla", wer)  # fmt: skip
    teile = list(u.kategorieteile.filter(ist_spende=True))
    assert [t.spende for t in teile] == [s1]
    assert not Spende.objects.filter(pk=s2.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Spende").count() == 1


def test_aufheben_legt_die_spende_in_den_papierkorb(beitrag, erika, wer):
    u, teil = _aufgeteilt(beitrag, wer)
    spende = bankspenden.teil_uebernehmen(teil, erika, "Karla")
    aufteilen.aufheben(u, wer)
    u.refresh_from_db()
    assert not u.kategorieteile.exists() and u.kategorie == beitrag
    assert not Spende.objects.filter(pk=spende.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Spende").exists()


def test_bestaetigte_spende_sperrt(beitrag, erika, wer):
    u, teil = _aufgeteilt(beitrag, wer)
    spende = bankspenden.teil_uebernehmen(teil, erika, "Karla")
    b = Zuwendungsbestaetigung.objects.create(
        nummer=990001, art=Zuwendungsbestaetigung.Art.choices[0][0], adresse=erika,
        ausgestellt_am=TAG, betrag=D("100"))  # fmt: skip
    Spende.objects.filter(pk=spende.pk).update(bestaetigung=b)
    with pytest.raises(BankFehler, match="990001"):
        aufteilen.aufheben(u, wer)
    andere = Kategorie.objects.create(name="Erstattung (Test)")
    with pytest.raises(BankFehler, match="stornieren"):
        aufteilen.aufteilen(u, [(beitrag.pk, D("50")), (andere.pk, D("100"))], "Karla", wer)
    assert u.kategorieteile.count() == 2 and Spende.objects.filter(pk=spende.pk).exists()
    # der Betrag der Spende bleibt, der Rest lässt sich weiter umverteilen
    aufteilen.aufteilen(u, [(S, D("100")), (beitrag.pk, D("20")), (andere.pk, D("30"))],
                        "Karla", wer)  # fmt: skip
    assert u.kategorieteile.get(ist_spende=True).spende == spende


def test_nichts_hebt_die_aufteilung_nebenbei_auf(beitrag, erika, wer):
    u, teil = _aufgeteilt(beitrag, wer)
    bankspenden.teil_uebernehmen(teil, erika, "Karla")
    andere = Kategorie.objects.create(name="Erstattung (Test)")
    with pytest.raises(BankFehler, match="Aufteilung"):
        kategorien.setzen(u, andere, "Karla")
    with pytest.raises(ValueError, match="Aufteilung"):
        umbuchungen.setzen(u, "Karla")
    assert kategorien.hindernis(u) == "mit Spende"
    assert kategorien.viele_setzen([u], andere, "Karla") == (0, {"mit Spende": 1})
    assert not bankspenden.moeglich(u) and not ablauf.loeschbar(u)
    assert u.kategorieteile.count() == 2


def test_summen_finanzbericht_und_datev(beitrag, erika, wer):
    u, teil = _aufgeteilt(beitrag, wer)
    bankspenden.teil_uebernehmen(teil, erika, "Karla")
    summen = {z["name"]: z["summe"] for z in kategorien.summen(Umsatz.objects.all())}
    assert summen == {"Mitgliedsbeitrag (Test)": D("50.00"), "ohne Kategorie": D("100.00")}
    jahr = finanzbericht.jahr_rechnen(dt.date(2026, 1, 1), dt.date(2026, 12, 31))
    assert {p.name: p.betrag for p in jahr.einnahmen} == {
        "Spenden": D("100.00"), "Mitgliedsbeitrag (Test)": D("50.00")}  # fmt: skip
    e = DatevEinstellungen.laden()
    e.berater, e.mandant, e.konto_spenden = 1234567, 12345, "8200"
    e.save()
    zeilen = datev.zusammenstellen(TAG, TAG).zeilen
    assert sorted((z.betrag, z.gegenkonto) for z in zeilen) == [
        (D("50.00"), "8100"), (D("100.00"), "8200")]  # fmt: skip
    assert any("Teil als Spende" in z.grund for z in zeilen)


def test_ablauf_in_der_oberflaeche(buero, beitrag, erika):
    u = _eingang()
    adresse = reverse("bank:kategorien_aufteilen", args=[u.pk])
    assert '<option value="spende"' in buero.get(adresse).content.decode()
    antwort = buero.post(adresse, {"kategorie_0": "spende", "betrag_0": "100,00",
                                   "kategorie_1": str(beitrag.pk), "betrag_1": "50"})  # fmt: skip
    teil = Kategorieteil.objects.get(umsatz=u, ist_spende=True)
    waehlen = f"{reverse('bank:spende', args=[u.pk])}?teil={teil.pk}"
    assert antwort.status_code == 302 and antwort.url == waehlen
    seite = buero.get(waehlen).content.decode()
    assert "Teil des Umsatzes als Spende übernehmen" in seite and "100,00 €" in seite
    antwort = buero.post(waehlen, {"adresse": erika.pk, "anschrift": "behalten"})
    assert antwort.status_code == 302 and antwort.url == adresse
    spende = Spende.objects.get()
    assert spende.betrag == D("100") and spende.adresse == erika
    # Aufteilung, Liste, Export und die Seite der Spende zeigen den Teil
    assert "Spende von" in buero.get(adresse).content.decode()
    liste = buero.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert "Spende von Erika Beispiel" in liste
    datei = buero.get(reverse("bank:umsaetze"), {"stand": "alle", "export": "csv"}).content.decode(
        "utf-8-sig")  # fmt: skip
    zeile = next(z for z in csv.DictReader(io.StringIO(datei), delimiter=";"))
    assert "Spende 100,00" in zeile["Kategorie"] and zeile["Spender"] == erika.name
    spendenseite = buero.get(reverse("spenden:bearbeiten", args=[spende.pk])).content.decode()
    assert "davon diese Spende 100,00 €" in spendenseite
    # die einzelne Kategorie in der Liste hebt nichts auf
    buero.post(reverse("bank:kategorie_setzen", args=[u.pk]), {"kategorie": str(beitrag.pk)})
    assert Kategorieteil.objects.filter(umsatz=u).count() == 2


def test_ohne_recht_keine_spende(recht_geben, recht_nehmen, anmelden, client, beitrag, wer):
    recht_geben(rollen.BUERO, "bank.umsaetze")
    recht_nehmen(rollen.BUERO, "spenden.erfassen")
    u = _eingang()
    anmelden(client, wer)
    adresse = reverse("bank:kategorien_aufteilen", args=[u.pk])
    assert '<option value="spende"' not in client.get(adresse).content.decode()
    client.post(adresse, {"kategorie_0": "spende", "betrag_0": "100,00",
                          "kategorie_1": str(beitrag.pk), "betrag_1": "50,00"})  # fmt: skip
    assert not Kategorieteil.objects.exists()
    aufteilen.aufteilen(u, [(S, D("100")), (beitrag.pk, D("50"))], "Karla", wer)
    client.post(adresse, {"aufheben": "1"})
    assert Kategorieteil.objects.count() == 2
    assert "nur, wer Spenden erfassen darf" in client.get(adresse).content.decode()


def test_ganzer_betrag_auf_mehrere_spender(beitrag, erika, wer):
    """Eine Bareinzahlung mit den Spenden mehrerer Personen: nur Spendenteile, keine Kategorie."""
    u = _eingang()
    aufteilen.aufteilen(u, [(S, D("100")), (S, D("50"))], "buero", wer)
    u.refresh_from_db()
    assert aufteilen.nur_spenden(u) and u.kategorie_id is None
    assert u.stand == Umsatz.Stand.UEBERGANGEN  # entschieden, steht nicht mehr bei den offenen
    assert sorted(t.betrag for t in u.kategorieteile.all()) == [D("50"), D("100")]
    assert aufteilen.offener_spendenteil(u) is not None
    assert aufteilen.spenden_summe(Umsatz.objects.filter(pk=u.pk)) == D("150")
    # gelernt wird für einen solchen Umsatz keine Kategorie
    _eingang(kategorie=beitrag)  # gleicher Name, hat eine Kategorie
    assert kategorien.lernen(Umsatz.objects.filter(pk=u.pk)) == 0
    # aufgehoben: wieder ein offener Eingang
    aufteilen.aufheben(u, wer)
    u.refresh_from_db()
    assert not u.kategorieteile.exists() and u.stand == Umsatz.Stand.OFFEN


def test_ganz_auf_spender_in_der_maske(buero, erika):
    """Die Maske nimmt zwei Zeilen „Spende“ ohne Kategorie und führt zur Wahl des Spenders; im
    Filter „ohne Kategorie“ steht der Umsatz danach nicht."""
    u = _eingang()
    adresse = reverse("bank:kategorien_aufteilen", args=[u.pk])
    antwort = buero.post(adresse, {"kategorie_0": S, "betrag_0": "100", "kategorie_1": S,
                                   "betrag_1": "50"})  # fmt: skip
    assert antwort.status_code == 302 and "teil=" in antwort["Location"]
    assert u.kategorieteile.filter(ist_spende=True).count() == 2
    liste = buero.get(reverse("bank:umsaetze"), {"kategorie": "ohne"})
    assert u not in list(liste.context["seite"])
    assert "Aufteilung aufheben?" in buero.get(adresse).content.decode()


def test_barkasse_einnahme_wird_spende(buero, erika, beitrag, recht_geben, wer):
    """Eine Einnahme in der Barkasse hat immer eine Kategorie und damit in der Liste keinen Knopf
    mehr. Auf der Seite der Buchung stehen deshalb die zwei Wege zum Spender."""
    recht_geben(rollen.BUERO, "bank.kasse")
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse")
    u = Umsatz.objects.create(konto=kasse, konto_name="Barkasse", schluessel="bar1", datum=TAG,
                              betrag=D("150.00"), name="Sammlung", zweck="Barspenden",
                              von_hand=True, kategorie=beitrag,
                              stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip
    seite = reverse("bank:kasse_buchung_aendern", args=[u.pk])
    inhalt = buero.get(seite).content.decode()
    assert "Ist das eine Spende?" in inhalt and "Auf mehrere Spender aufteilen" in inhalt
    assert reverse("bank:spende", args=[u.pk]) in inhalt
    assert reverse("bank:spender_aufteilen", args=[u.pk]) in inhalt
    # ein Spender für den ganzen Betrag: die Buchung wird Spende und verliert ihre Kategorie
    spende = bankspenden.uebernehmen(u, erika, "buero")
    u.refresh_from_db()
    assert u.stand == Umsatz.Stand.SPENDE and u.spende == spende and u.kategorie_id is None
    assert "Ist das eine Spende?" not in buero.get(seite).content.decode()
    # eine Ausgabe bekommt die Knöpfe nie
    aus = Umsatz.objects.create(konto=kasse, konto_name="Barkasse", schluessel="bar2", datum=TAG,
                                betrag=D("-20.00"), name="Markt Muster", von_hand=True,
                                kategorie=beitrag, stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip
    anders = buero.get(reverse("bank:kasse_buchung_aendern", args=[aus.pk])).content.decode()
    assert "Ist das eine Spende?" not in anders


def _post(*zeilen):
    """Die Felder der Maske „Auf mehrere Spender aufteilen“: (Name, Adresse, Betrag[, Wahl])."""
    return {
        "spender": [z[0] for z in zeilen], "adresse": [str(z[1] or "") for z in zeilen],
        "betrag": [z[2] for z in zeilen], "vorhanden": [(z[3:] or [""])[0] for z in zeilen],
    }  # fmt: skip


def test_spender_in_einem_schritt(buero, erika, beitrag):
    """Je Zeile Spender und Betrag – beim Speichern entstehen alle Spenden, ohne Kategorien und
    ohne weitere Seiten. Wer nicht im Adressbuch steht, wird angelegt."""
    u = Umsatz.objects.create(schluessel="m1", datum=TAG, betrag=D("150.00"), name="Sammlung",
                              zweck="Barspenden", kategorie=beitrag, von_hand=True,
                              stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip
    seite = reverse("bank:spender_aufteilen", args=[u.pk])
    # „keine Spende“: in der Liste kein Knopf dorthin; der Weg steht oben in der Kategorien-Maske
    assert seite not in buero.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    maske = buero.get(reverse("bank:kategorien_aufteilen", args=[u.pk])).content.decode()
    assert "Nur Spenden mehrerer Personen?" in maske and seite in maske
    inhalt = buero.get(seite).content.decode()
    assert "Auf mehrere Spender aufteilen" in inhalt and inhalt.count('name="spender"') == 6
    # „Mehr Zeilen“ speichert nichts und behält die Eingaben
    mehr = buero.post(seite, {**_post((erika.name, erika.pk, "100"), ("", "", "")), "mehr": "1"})
    assert len(mehr.context["zeilen"]) == 7 and mehr.context["zeilen"][0].name == erika.name
    assert not u.kategorieteile.exists()
    # die Summe muss stimmen, und eine Zeile allein reicht nicht
    falsch = buero.post(seite, _post((erika.name, erika.pk, "100"), ("Paula Probe", "", "20")))
    assert "ergeben 120,00 €" in falsch.content.decode() and not u.kategorieteile.exists()
    allein = buero.post(seite, _post((erika.name, erika.pk, "150"), ("", "", "")))
    assert "mindestens zwei Zeilen" in allein.content.decode()
    doppelt = buero.post(seite, _post((erika.name, erika.pk, "100"), (erika.name, "", "50")))
    assert "steht schon in einer anderen Zeile" in doppelt.content.decode()
    # richtig: zwei Spenden, die zweite Person ist neu im Adressbuch
    antwort = buero.post(seite, _post((erika.name, erika.pk, "100,00"), ("Paula Probe", "", "50"),
                                      ("", "", "")), follow=True)  # fmt: skip
    text = antwort.content.decode()
    assert "auf 2 Spender aufgeteilt" in text and "Neu im Adressbuch: Paula Probe." in text
    u.refresh_from_db()
    assert u.kategorie_id is None and u.stand == Umsatz.Stand.UEBERGANGEN
    spenden = {s.adresse.name: s.betrag for s in Spende.objects.all()}
    assert spenden == {erika.name: D("100.00"), "Paula Probe": D("50.00")}
    assert all(t.ist_spende and t.spende_id for t in u.kategorieteile.all())
    # danach geht es hier nicht noch einmal
    assert "lässt sich hier nicht aufteilen" in buero.get(seite).content.decode()


def test_spender_mit_vorhandener_spende(buero, erika):
    """Steht die Spende schon ohne Umsatz da, entscheidet der Mensch: zuordnen oder neu."""
    schon = Spende.objects.create(art=Spende.Art.GELD, adresse=erika, datum=TAG,
                                  betrag=D("100.00"), zahlungsweg="bar")  # fmt: skip
    u = Umsatz.objects.create(schluessel="m2", datum=TAG, betrag=D("150.00"), name="Sammlung")
    seite = reverse("bank:spender_aufteilen", args=[u.pk])
    frage = buero.post(seite, _post((erika.name, erika.pk, "100"), ("Paula Probe", "", "50")))
    assert "zuordnen oder neu anlegen" in frage.content.decode()
    assert not u.kategorieteile.exists()
    buero.post(seite, _post((erika.name, erika.pk, "100", str(schon.pk)),
                            ("Paula Probe", "", "50")))  # fmt: skip
    assert Spende.objects.count() == 2  # keine zweite für Erika
    assert u.kategorieteile.get(spende=schon).spende_angelegt is False


def test_spender_aufteilen_nur_mit_recht(client, anmelden, benutzer_mit_rolle, recht_geben):
    recht_geben(rollen.AUFNAHME, "bank.umsaetze")  # sieht Umsätze, erfasst aber keine Spenden
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUFNAHME))
    u = Umsatz.objects.create(schluessel="m3", datum=TAG, betrag=D("150.00"), name="Sammlung")
    assert client.get(reverse("bank:spender_aufteilen", args=[u.pk])).status_code == 403


def test_liste_zeigt_aufgeteilte_spende_als_spende(buero, erika):
    """Ganz auf Spender aufgeteilt heißt in der Liste „Spende“ – nicht „keine Spende“ –, die
    Namen stehen zum Aufklappen da, und der Filter „Spende“ findet den Eingang."""
    paula = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Paula", nachname="Probe")
    u = Umsatz.objects.create(schluessel="l1", datum=TAG, betrag=D("150.00"), name="Sammlung")
    aufteilen.aufteilen(u, [(S, D("100")), (S, D("50"))], "buero")
    for teil, wer_ in zip(u.kategorieteile.order_by("-betrag"), (erika, paula), strict=True):
        bankspenden.teil_uebernehmen(teil, wer_, "buero")
    liste = reverse("bank:umsaetze")
    html = buero.get(liste, {"stand": "alle"}).content.decode()
    assert "auf 2 Spender aufgeteilt" in html and "<summary>2 Spender</summary>" in html
    assert "keine Spende</span>" not in html
    assert "Sammlung" in buero.get(liste, {"stand": "spende"}).content.decode()
    assert "Sammlung" not in buero.get(liste, {"stand": "uebergangen"}).content.decode()
    zeile = next(csv.reader(io.StringIO(
        buero.get(liste, {"stand": "alle", "export": "csv"}).content.decode("utf-8-sig")
        .split("\n", 1)[1]), delimiter=";"))  # fmt: skip
    assert zeile[6] == "Spende" and zeile[7] == "als Spende übernommen"
    assert "Paula Probe" in zeile[8]


def test_liste_ohne_knopf_auf_spender_aufteilen(buero, beitrag, recht_geben):
    """Mehrere Spender in einer Buchung sind selten: In der Liste steht dafür kein eigener Knopf –
    weder bei „keine Spende“ noch bei offenen Eingängen. Der Weg führt über „ändern“."""
    recht_geben(rollen.BUERO, "bank.kasse")
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse")
    keine = Umsatz.objects.create(konto=kasse, konto_name="Barkasse", schluessel="bar2", datum=TAG,
                                  betrag=D("80.00"), name="Tischgeld", von_hand=True,
                                  kategorie=beitrag, stand=Umsatz.Stand.UEBERGANGEN)  # fmt: skip
    offen = Umsatz.objects.create(schluessel="off3", datum=TAG, betrag=D("60.00"),
                                  name="Sammlung", zweck="Spende")  # fmt: skip
    inhalt = buero.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert "Auf Spender aufteilen" not in inhalt
    for u in (keine, offen):
        assert reverse("bank:spender_aufteilen", args=[u.pk]) not in inhalt
    # auf der Seite der Buchung bleibt der Weg
    seite = buero.get(reverse("bank:kasse_buchung_aendern", args=[keine.pk])).content.decode()
    assert reverse("bank:spender_aufteilen", args=[keine.pk]) in seite
    seite = buero.get(reverse("bank:umsatz_aendern", args=[offen.pk])).content.decode()
    assert reverse("bank:spender_aufteilen", args=[offen.pk]) in seite
