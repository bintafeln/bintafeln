# ruff: noqa: F811 (Fixtures aus test_fahrdienst)
"""Schließzeiten belieferter Einrichtungen und anderer Stationen (ADR 0275). Namen erfunden."""

import datetime as dt
from urllib.parse import urlencode

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe.models import Ausgabestelle, Schliesszeit
from apps.core.menue import menue
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.fahrdienst.models import Streichung
from apps.touren import ablauf, schliessung
from apps.touren.models import SchliessTour, Station, StationsSchliesszeit, Tour
from tests.test_fahrdienst import MITTWOCH, heute_ist_mittwoch, team  # noqa: F401
from tests.test_tour_streichung import MONTAG
from tests.test_touren_zusatz import station

pytestmark = pytest.mark.django_db
DIENSTAG = MONTAG + dt.timedelta(days=1)


@pytest.fixture
def lage(team, heute_ist_mittwoch):
    """Die Tour „Mitte“ aus dem Fahrerplan holt an einem Markt ab und beliefert die Ausgabestelle
    und einen Kindergarten; die Nordtour (ohne Fahrerplan, montags) nur den Kindergarten."""
    t = TafelEinstellungen.laden()
    t.module = ["touren", "fahrdienst"]
    t.bundesland = "NW"
    t.save()
    p, mitte, _ = team
    stelle = Ausgabestelle.objects.create(name="Zentrale", strasse="Musterweg 1", plz="12345",
                                          ort="Musterstadt")  # fmt: skip
    zentrale = Station.objects.get(ausgabestelle=stelle)
    kita = Station.objects.create(kennung="KITA-1", name="Kita Sonnenschein", plz="12345",
                                  ort="Musterstadt", art=Station.Art.EINRICHTUNG)  # fmt: skip
    aus_plan = Tour.objects.create(name="Mitte", fahrdienst_tour=mitte)
    for s in (station(1), zentrale, kita):
        ablauf.halt_anhaengen(aus_plan, s)
    nord = Tour.objects.create(name="Nordtour", fahrtage="Mo", fahrer=p["eva"])
    for s in (station(2), kita):
        ablauf.halt_anhaengen(nord, s)
    ferien = StationsSchliesszeit.objects.create(station=kita, bezeichnung="Ferien", von=MONTAG,
                                                 bis=DIENSTAG)  # fmt: skip
    return {"p": p, "stelle": stelle, "zentrale": zentrale, "kita": kita, "plan": aus_plan,
            "nord": nord, "ferien": ferien, "mitte": mitte}  # fmt: skip


def namen(tour, tag):
    return [h.station.name for h in ablauf.halte(tour, tag)]


def test_vorschlag_je_tour(lage):
    """Schließt eine Station, ist „Nur dieser Halt entfällt“ vorgewählt – auch wenn die Tour nur
    sie beliefert. Bei einer Ausgabestelle bleibt es: einzige belieferte Stelle → Tour fällt aus."""
    zeilen = schliessung.betroffene(lage["ferien"])
    assert [(z["tour"].name, z["wahl"], len(z["tage"])) for z in zeilen] == [
        ("Mitte", "halt", 2), ("Nordtour", "halt", 1)]  # fmt: skip
    assert schliessung.grund(lage["ferien"]) == "Kita Sonnenschein geschlossen (Ferien)"
    # ebenso bei der Ausgabestelle: die Tour bringt dem Kindergarten weiter seine Ware
    zu = Schliesszeit.objects.create(ausgabestelle=lage["stelle"], von=MONTAG, bis=MONTAG)
    assert [(z["tour"].name, z["wahl"]) for z in schliessung.betroffene(zu)] == [("Mitte", "halt")]
    nur_stelle = Tour.objects.create(name="Südtour", fahrtage="Mo", fahrer=lage["p"]["eva"])
    ablauf.halt_anhaengen(nur_stelle, lage["zentrale"])
    assert schliessung.vorschlag(nur_stelle, lage["zentrale"]) == "ganz"


def test_eintragen_und_touren_festlegen(lage, admin_client):
    kita, plan, nord = lage["kita"], lage["plan"], lage["nord"]
    lage["ferien"].delete()
    # eintragen: die Station ist vorgewählt; mit beiden Rechten stehen auch die Ausgabestellen
    # zur Wahl (ADR 0289)
    neu = reverse("touren:schliesszeit_neu")
    inhalt = admin_client.get(f"{neu}?station={kita.pk}").content.decode()
    assert f'value="{kita.pk}" selected' in inhalt
    assert f'<option value="{lage["zentrale"].pk}">Zentrale (Ausgabestelle)</option>' in inhalt
    antwort = admin_client.post(neu, {"station": kita.pk, "bezeichnung": "Ferien",
                                      "von": "16.11.2026", "bis": "15.11.2026"})  # fmt: skip
    assert "Das Ende liegt vor dem Beginn" in antwort.content.decode()
    antwort = admin_client.post(neu, {"station": kita.pk, "bezeichnung": "Ferien",
                                      "von": "16.11.2026", "bis": "17.11.2026"})  # fmt: skip
    zeit = StationsSchliesszeit.objects.get()
    assert (zeit.von, zeit.bis, zeit.eingetragen_von) == (MONTAG, DIENSTAG, "chefin")
    seite = reverse("touren:schliesszeit", args=[zeit.pk])
    assert antwort.url == seite + "#touren-schliessung"
    inhalt = admin_client.get(seite).content.decode()
    assert "Touren in dieser Zeit" in inhalt and "noch nicht übernommen" in inhalt
    # festlegen: bei „Mitte“ entfällt der Halt, die Nordtour fällt aus
    antwort = admin_client.post(reverse("touren:schliesszeit_touren", args=[zeit.pk]), {
        f"tour-{plan.pk}": "halt", f"tour-{nord.pk}": "ganz"})  # fmt: skip
    assert antwort.url == seite + "#touren-schliessung"
    assert namen(plan, MONTAG) == ["Markt 1", "Zentrale"]
    assert schliessung.entfallend(plan, MONTAG) == {
        kita.pk: "Kita Sonnenschein geschlossen (Ferien)"}  # fmt: skip
    assert not Streichung.objects.exists()
    assert schliessung.gestrichen(nord, MONTAG) == "Kita Sonnenschein geschlossen (Ferien)"
    assert schliessung.gestrichen(nord, MONTAG + dt.timedelta(days=7)) == ""
    # die Station zeigt die Schließzeit, die Liste nennt die Touren
    assert "Geschlossen 16.11.2026" in admin_client.get(
        reverse("touren:station", args=[kita.pk])).content.decode()  # fmt: skip
    liste = admin_client.get(reverse("touren:schliesszeiten")).content.decode()
    assert "Kita Sonnenschein" in liste and "Mitte: ohne diesen Halt" in liste
    assert "Nordtour: fällt aus" in liste


def test_ganze_tour_aus_dem_fahrerplan(lage):
    """„Tour fällt aus“ streicht erst, wenn auch die andere belieferte Stelle zu ist – bis dahin
    entfällt nur der Halt. Dann im Fahrerplan mit Kennung; kürzer oder gelöscht: wieder frei."""
    ferien, plan = lage["ferien"], lage["plan"]
    schliessung.speichern(ferien, {plan.pk: "ganz"}, "chefin")
    # die Zentrale wird noch beliefert: nichts gestrichen, nur der Halt fehlt
    assert not Streichung.objects.exists()
    assert schliessung.gestrichen(plan, MONTAG) == ""
    assert namen(plan, MONTAG) == ["Markt 1", "Zentrale"]
    zeile = next(z for z in schliessung.betroffene(ferien) if z["tour"] == plan)
    assert zeile["stand"].startswith("ohne diesen Halt – fällt erst aus")
    # die Zentrale wird nicht mehr angefahren: jetzt fällt die Tour aus
    plan.halte.filter(station=lage["zentrale"]).delete()
    schliessung.abgleichen(ferien, "chefin")
    zeile = next(z for z in schliessung.betroffene(ferien) if z["tour"] == plan)
    assert zeile["stand"] == "fällt aus"
    gestrichen = Streichung.objects.filter(tour=lage["mitte"])
    assert sorted(gestrichen.values_list("datum", flat=True)) == [MONTAG, DIENSTAG]
    s = gestrichen.get(datum=MONTAG)
    assert (s.quelle, s.schliesszeit_id, s.grund) == (
        schliessung.QUELLE, None, "Kita Sonnenschein geschlossen (Ferien)")  # fmt: skip
    ferien.bis = MONTAG
    ferien.save()
    assert list(gestrichen.values_list("datum", flat=True)) == [MONTAG]
    ferien.delete()
    assert not Streichung.objects.exists()


def test_alle_belieferten_stellen_zu(lage):
    """Je „nur der Halt entfällt“: Sind an einem Tag Ausgabestelle und Kindergarten beide zu, hat
    die Tour nichts abzuladen und fällt an dem Tag aus – an den anderen Tagen nicht."""
    ferien, plan = lage["ferien"], lage["plan"]
    schliessung.speichern(ferien, {plan.pk: "halt"})
    assert not Streichung.objects.exists()
    zu = Schliesszeit.objects.create(ausgabestelle=lage["stelle"], bezeichnung="Umbau",
                                     von=DIENSTAG, bis=DIENSTAG + dt.timedelta(days=1))  # fmt: skip
    schliessung.speichern(zu, {plan.pk: "halt"})
    s = Streichung.objects.get()
    assert s.datum == DIENSTAG and s.quelle == schliessung.QUELLE
    assert s.grund == "Kita Sonnenschein geschlossen (Ferien); Zentrale geschlossen (Umbau)"
    # dasselbe mit „Tour fällt aus“ an der Kita: Montag fährt sie weiter (Zentrale offen)
    schliessung.speichern(ferien, {plan.pk: "ganz"})
    assert list(Streichung.objects.values_list("datum", flat=True)) == [DIENSTAG]
    zeile = next(z for z in schliessung.betroffene(ferien) if z["tour"] == plan)
    assert zeile["stand"] == "fällt an 1 von 2 Tagen aus, sonst ohne diesen Halt"
    schliessung.speichern(ferien, {plan.pk: "halt"})
    assert namen(plan, MONTAG) == ["Markt 1", "Zentrale"]
    # die Schließzeit der Ausgabestelle fällt weg: die Tour fährt am Dienstag wieder
    zu.delete()
    assert not Streichung.objects.exists()
    # eine Tour mit nur einer belieferten Stelle und „nur der Halt“ fährt weiter (zum Abholen)
    schliessung.speichern(ferien, {plan.pk: "halt", lage["nord"].pk: "halt"})
    assert schliessung.gestrichen(lage["nord"], MONTAG) == ""
    assert namen(lage["nord"], MONTAG) == ["Markt 2"]


def test_von_hand_gestrichen_bleibt(lage):
    from apps.fahrdienst import streichung

    streichung.streichen(lage["mitte"], MONTAG, "Feiertag", "bernd")
    schliessung.speichern(lage["ferien"], {lage["plan"].pk: "ganz"})
    assert Streichung.objects.get(datum=MONTAG).grund == "Feiertag"
    lage["ferien"].delete()
    assert list(Streichung.objects.values_list("grund", flat=True)) == ["Feiertag"]


def test_liste_getrennt_und_geordnet(lage, admin_client):
    Schliesszeit.objects.create(ausgabestelle=lage["stelle"], bezeichnung="Umbau", von=MONTAG,
                                bis=MONTAG)  # fmt: skip
    bach = Station.objects.create(kennung="SCH-1", name="Bachschule", plz="12345",
                                  ort="Musterstadt", art=Station.Art.EINRICHTUNG)  # fmt: skip
    StationsSchliesszeit.objects.create(station=bach, von=MONTAG, bis=MONTAG)
    StationsSchliesszeit.objects.create(station=bach, bezeichnung="längst vorbei",
                                        von=dt.date(2026, 1, 5),
                                        bis=dt.date(2026, 1, 9))  # fmt: skip
    daten = schliessung.uebersicht()
    assert [z["name"] for z in daten["stellen"]] == ["Zentrale"]
    assert [z["name"] for z in daten["stationen"]] == ["Bachschule", "Kita Sonnenschein"]
    assert [t["tour"].name for t in daten["stationen"][1]["touren"]] == ["Mitte", "Nordtour"]
    inhalt = admin_client.get(reverse("touren:schliesszeiten")).content.decode()
    assert inhalt.index('id="ausgabestellen"') < inhalt.index("Umbau")
    assert inhalt.index("Umbau") < inhalt.index('id="einrichtungen"') < inhalt.index("Bachschule")
    assert "längst vorbei" not in inhalt
    assert "längst vorbei" in admin_client.get(
        reverse("touren:schliesszeiten") + "?alle=1").content.decode()  # fmt: skip
    # die Liste des Kerns führt auf diese eine Seite (ADR 0289)
    kern = admin_client.get(reverse("kunden:liste", args=["schliesszeiten"]))
    assert kern.status_code == 302 and kern.url == reverse("touren:schliesszeiten_stellen")


def test_loeschen_in_den_papierkorb(lage, admin_client):
    ferien = lage["ferien"]
    schliessung.speichern(ferien, {lage["plan"].pk: "ganz"})
    antwort = admin_client.post(reverse("touren:schliesszeit_loeschen", args=[ferien.pk]))
    assert antwort.url == reverse("touren:schliesszeiten")
    assert not StationsSchliesszeit.objects.exists() and not SchliessTour.objects.exists()
    assert not Streichung.objects.exists()
    assert PapierkorbEintrag.objects.filter(art="Schließzeit einer Station").exists()


def test_nur_mit_recht(lage, anmelden, recht_geben):
    client = Client()
    konto = lage["p"]["max"].konto
    anmelden(client, konto)
    ferien = lage["ferien"]
    adressen = [reverse("touren:schliesszeiten"), reverse("touren:schliesszeit_neu"),
                reverse("touren:schliesszeit", args=[ferien.pk])]  # fmt: skip
    assert [client.get(a).status_code for a in adressen] == [403, 403, 403]
    assert client.post(reverse("touren:schliesszeit_touren", args=[ferien.pk])).status_code == 403
    assert client.post(reverse("touren:schliesszeit_loeschen", args=[ferien.pk])).status_code == 403
    assert StationsSchliesszeit.objects.exists()
    # ohne das Recht steht auch auf der Station kein Link zum Eintragen
    rolle = konto.groups.first().name
    recht_geben(rolle, "touren.stationen")
    seite = client.get(reverse("touren:station", args=[lage["kita"].pk])).content.decode()
    assert "Geschlossen 16.11.2026" in seite and "Schließzeit eintragen" not in seite
    recht_geben(rolle, "touren.schliesszeiten")
    assert [client.get(a).status_code for a in adressen] == [200, 200, 200]


# --- unterwegs gemeldet (Nachtrag) ---------------------------------------------------------------


@pytest.fixture
def gemeldet(monkeypatch):
    from apps.core import benachrichtigung

    liste = []
    monkeypatch.setattr(benachrichtigung, "melden",
                        lambda art, an, betreff, text, schluessel="": liste.append(
                            (art, betreff, text)))  # fmt: skip
    return liste


def _faehrt_heute(lage):
    from apps.touren import start

    konten = [p.konto for p in lage["p"].values() if getattr(p, "konto", None)]
    return next(k for k in konten if start.darf(k, lage["plan"], MITTWOCH))


def test_mannschaft_meldet_unterwegs(lage, anmelden, gemeldet, recht_geben):
    """Wer heute auf der Tour fährt, trägt an der Station ein, dass sie schließt. Es gilt ab
    morgen mit dem Vorschlag je Tour; die Fahrdienstleitung bekommt Bescheid."""
    lage["ferien"].delete()
    kita, plan, nord = lage["kita"], lage["plan"], lage["nord"]
    client = Client()
    konto = _faehrt_heute(lage)
    anmelden(client, konto)
    # der Link steht in der Tour (hier vom Büro angesehen; die Mannschaft wird erst „Seid ihr …?“
    # gefragt)
    buero = Client()
    konto_buero = next(
        k for k in (getattr(q, "konto", None) for q in lage["p"].values())
        if k and not ablauf.faehrt_mit(plan, MITTWOCH, ablauf.person_von(k)))  # fmt: skip
    recht_geben(konto_buero.groups.first().name, "touren.besetzung")
    anmelden(buero, konto_buero)
    tour_seite = buero.get(reverse("touren:fahren", args=[plan.pk])).content.decode()
    melden = reverse("touren:schliesszeit_melden", args=[kita.pk])
    assert f"{melden}?tour={plan.pk}&amp;tag={MITTWOCH:%Y-%m-%d}" in tour_seite
    # bei der Ausgabestelle gibt es den Link nicht
    assert reverse("touren:schliesszeit_melden", args=[lage["zentrale"].pk]) not in tour_seite
    assert "hat geschlossen" in client.get(f"{melden}?tour={plan.pk}").content.decode()
    antwort = client.post(melden, {"tour": plan.pk, "von": "11.11.2026", "bis": "17.11.2026",
                                   "bezeichnung": "Ferien"})  # fmt: skip
    assert antwort.url == reverse("touren:fahren", args=[plan.pk])
    zeit = StationsSchliesszeit.objects.get()
    assert zeit.gemeldet_am == MITTWOCH and (zeit.von, zeit.bis) == (MITTWOCH, DIENSTAG)
    # Vorschlag übernommen: „Mitte“ beliefert auch die Ausgabestelle, die Nordtour nur die Kita
    assert {st.tour.name: st.art for st in SchliessTour.objects.all()} == {
        "Mitte": "halt", "Nordtour": "halt"}  # fmt: skip
    # heute bleibt alles, wie es war – ab morgen fehlt der Halt
    assert "Kita Sonnenschein" in namen(plan, MITTWOCH)
    assert "Kita Sonnenschein" not in namen(plan, MITTWOCH + dt.timedelta(days=1))
    # die Nordtour fährt – ohne die Kita
    assert schliessung.gestrichen(nord, MONTAG) == "" and "Kita Sonnenschein" not in namen(
        nord, MONTAG
    )
    art, betreff, text = gemeldet[0]
    assert (art, betreff) == ("touren_schliesszeit", "Schließzeit gemeldet: Kita Sonnenschein")
    assert "11.11.2026 bis 17.11.2026" in text and "- Nordtour: Nur dieser Halt entfällt" in text
    # dieselbe Zeit noch einmal: Hinweis statt doppelt
    antwort = client.post(melden, {"tour": plan.pk, "von": "12.11.2026", "bis": "13.11.2026"})
    assert "schon eine Schließzeit" in antwort.content.decode()
    assert StationsSchliesszeit.objects.count() == 1


def test_melden_nur_die_mannschaft_und_nie_ausgabestellen(lage, anmelden, gemeldet):
    from apps.touren import start

    lage["ferien"].delete()
    kita, plan = lage["kita"], lage["plan"]
    konten = [p.konto for p in lage["p"].values() if getattr(p, "konto", None)]
    fremd = next(k for k in konten if not start.darf(k, plan, MITTWOCH))
    client = Client()
    anmelden(client, fremd)
    daten = {"tour": plan.pk, "von": "12.11.2026", "bis": "13.11.2026"}
    antwort = client.post(reverse("touren:schliesszeit_melden", args=[kita.pk]), daten)
    assert antwort.url == reverse("touren:heute")
    # die Ausgabestelle auch nicht für die Mannschaft
    anmelden(client, _faehrt_heute(lage))
    client.post(reverse("touren:schliesszeit_melden", args=[lage["zentrale"].pk]), daten)
    assert not StationsSchliesszeit.objects.exists() and not gemeldet
    with pytest.raises(schliessung.SchliessFehler):
        schliessung.melden(kita, MONTAG, MONTAG - dt.timedelta(days=1), "", fremd)
    with pytest.raises(schliessung.SchliessFehler):
        schliessung.melden(kita, dt.date(2026, 1, 5), dt.date(2026, 1, 9), "", fremd)


# --- aus der Tour heraus (Nachtrag 2) ------------------------------------------------------------


def test_buero_traegt_aus_der_tour_ein_und_kommt_zurueck(lage, admin_client):
    """Mit dem Recht steht in der Tour „Schließzeit eintragen“: die ganze Maske, und „zurück“ führt
    über Speichern, Übernehmen und Löschen wieder zur Tour – an die Station."""
    lage["ferien"].delete()
    kita, plan = lage["kita"], lage["plan"]
    tag = f"{MITTWOCH:%Y-%m-%d}"
    tour_seite = admin_client.get(reverse("touren:fahren", args=[plan.pk])).content.decode()
    anhang = f"?station={kita.pk}&amp;tour={plan.pk}&amp;tag={tag}&amp;halt=3"
    assert reverse("touren:schliesszeit_neu") + anhang in tour_seite
    assert "Geschlossen? Melden" not in tour_seite  # wer die Maske hat, braucht die Meldung nicht
    assert f"station={lage['zentrale'].pk}&amp;tour" not in tour_seite  # nie Ausgabestellen
    neu = reverse("touren:schliesszeit_neu") + anhang.replace("&amp;", "&")
    zurueck = f"{reverse('touren:fahren', args=[plan.pk])}?tag={tag}#halt-3"
    inhalt = admin_client.get(neu).content.decode()
    assert f'href="{zurueck}"' in inhalt and "zurück zur Tour „Mitte“" in inhalt
    antwort = admin_client.post(neu, {"station": kita.pk, "von": "16.11.2026",
                                      "bis": "17.11.2026"})  # fmt: skip
    zeit = StationsSchliesszeit.objects.get()
    weg = f"?tour={plan.pk}&tag={tag}&halt=3"
    seite = reverse("touren:schliesszeit", args=[zeit.pk]) + weg
    assert antwort.url == seite + "#touren-schliessung"
    inhalt = admin_client.get(seite).content.decode()
    assert f'href="{zurueck}"' in inhalt and "Vorgeschlagen ist „Nur dieser Halt" in inhalt
    # vorgewählt ist „Nur dieser Halt entfällt“, auch bei der Nordtour, die nur die Kita beliefert
    assert inhalt.count('value="halt" checked') == 2 and 'value="ganz" checked' not in inhalt
    uebernehmen = reverse("touren:schliesszeit_touren", args=[zeit.pk]) + weg
    assert uebernehmen.replace("&", "&amp;") in inhalt
    antwort = admin_client.post(uebernehmen, {f"tour-{plan.pk}": "halt"})
    assert antwort.url == seite + "#touren-schliessung"
    antwort = admin_client.post(reverse("touren:schliesszeit_loeschen", args=[zeit.pk]) + weg)
    assert antwort.url == zurueck
    # ohne Tour bleibt alles wie bisher
    assert "← Schließzeiten</a>" in admin_client.get(
        reverse("touren:schliesszeit_neu")).content.decode()  # fmt: skip


def test_mannschaft_meldet_noch_tage_nach_der_fahrt(lage, anmelden, gemeldet, monkeypatch):
    """Vergessen einzutragen: Wer auf der Tour gefahren ist, meldet es noch eine Woche lang – auch
    wenn die Tour längst erledigt ist. Nicht für kommende Tage, nicht länger zurück."""
    lage["ferien"].delete()
    kita, plan = lage["kita"], lage["plan"]
    konto = _faehrt_heute(lage)
    spaeter = MITTWOCH + dt.timedelta(days=1)
    monkeypatch.setattr("django.utils.timezone.localdate", lambda *args: spaeter)
    assert schliessung.darf_melden(konto, plan, kita, MITTWOCH)
    assert not schliessung.darf_melden(konto, plan, kita, MITTWOCH - dt.timedelta(days=7))
    assert not schliessung.meldetag(spaeter + dt.timedelta(days=1))
    assert schliessung.meldetag(spaeter - dt.timedelta(days=7))
    client = Client()
    anmelden(client, konto)
    tour = f"{reverse('touren:fahren', args=[plan.pk])}?tag={MITTWOCH:%Y-%m-%d}"
    melden = reverse("touren:schliesszeit_melden", args=[kita.pk])
    assert (
        f"{melden}?tour={plan.pk}&amp;tag={MITTWOCH:%Y-%m-%d}" in client.get(tour).content.decode()
    )
    seite = client.get(f"{melden}?tour={plan.pk}&tag={MITTWOCH:%Y-%m-%d}").content.decode()
    assert f'name="tag" value="{MITTWOCH:%Y-%m-%d}"' in seite and f'href="{tour}"' in seite
    antwort = client.post(melden, {"tour": plan.pk, "tag": f"{MITTWOCH:%Y-%m-%d}",
                                   "von": "16.11.2026", "bis": "17.11.2026"})  # fmt: skip
    assert antwort.url == tour
    assert StationsSchliesszeit.objects.get().gemeldet_am == spaeter
    # für einen kommenden Tag der Tour gibt es den Link nicht
    kommend = (
        f"{reverse('touren:fahren', args=[plan.pk])}?tag={MITTWOCH + dt.timedelta(days=7):%Y-%m-%d}"
    )
    assert "Geschlossen? Melden" not in client.get(kommend).content.decode()


def test_eine_seite_fuer_beide_rechte(lage, anmelden, recht_geben, recht_nehmen):
    """ADR 0289: Wer nur eines der beiden Rechte hat, sieht alles, ändert aber nur seinen Teil –
    in der Liste, in der Maske „Schließzeit eintragen“ und im Menü."""
    from django.test import RequestFactory

    from apps.ausgabe.models import Schliesszeit
    from apps.core.menue import menue

    stelle = lage["zentrale"].ausgabestelle
    umbau = Schliesszeit.objects.create(ausgabestelle=stelle, bezeichnung="Umbau",
                                        von=MONTAG, bis=DIENSTAG)  # fmt: skip
    ferien, kita = lage["ferien"], lage["kita"]
    konto = lage["p"]["max"].konto
    rolle = konto.groups.first().name
    client = Client()
    anmelden(client, konto)
    liste, neu = reverse("touren:schliesszeiten"), reverse("touren:schliesszeit_neu")
    liste_stellen = reverse("touren:schliesszeiten_stellen")
    seite_station = reverse("touren:schliesszeit", args=[ferien.pk])
    seite_stelle = reverse("kunden:listeneintrag", args=["schliesszeiten", umbau.pk])

    def eintraege():
        anfrage = RequestFactory().get(liste)
        anfrage.user = type(konto).objects.get(pk=konto.pk)
        return [(b["titel"], e["url"]) for b in menue(anfrage) for e in b["eintraege"]
                if e["titel"] == "Schließzeiten"]  # fmt: skip

    # nur das Recht für die Ausgabestellen
    recht_geben(rolle, "einstellungen.schliesszeiten")
    inhalt = client.get(liste).content.decode()
    assert "Umbau" in inhalt and "Kita Sonnenschein" in inhalt
    assert seite_stelle in inhalt and seite_station not in inhalt
    assert "Schließzeiten der Stationen stehen hier zum Nachsehen" in inhalt
    assert client.get(seite_station).status_code == 403
    maske = client.get(neu).content.decode()
    assert "Zentrale (Ausgabestelle)" in maske and "Kita Sonnenschein" not in maske
    assert eintraege() == [("Ausgabestelle", liste_stellen)]
    # eine Ausgabestelle in der gemeinsamen Maske: die Schließzeit entsteht im Kern
    antwort = client.post(neu, {"station": lage["zentrale"].pk, "bezeichnung": "Inventur",
                                "von": "2027-01-04", "bis": "2027-01-08"})  # fmt: skip
    inventur = Schliesszeit.objects.get(bezeichnung="Inventur")
    assert inventur.ausgabestelle == stelle
    assert antwort.url == reverse("kunden:listeneintrag", args=[
        "schliesszeiten", inventur.pk]) + "#touren-schliessung"  # fmt: skip
    assert StationsSchliesszeit.objects.count() == 1
    # eine Station lässt sich so nicht eintragen
    client.post(neu, {"station": kita.pk, "von": "2027-02-01", "bis": "2027-02-05"})
    assert StationsSchliesszeit.objects.count() == 1

    # nur das Recht für die Stationen
    recht_nehmen(rolle, "einstellungen.schliesszeiten")
    recht_geben(rolle, "touren.schliesszeiten")
    inhalt = client.get(liste).content.decode()
    assert seite_station in inhalt and seite_stelle not in inhalt
    assert "Schließzeiten der Ausgabestellen stehen hier zum Nachsehen" in inhalt
    maske = client.get(neu).content.decode()
    assert "Kita Sonnenschein" in maske and "(Ausgabestelle)" not in maske
    client.post(neu, {"station": lage["zentrale"].pk, "von": "2027-03-01", "bis": "2027-03-05"})
    assert Schliesszeit.objects.count() == 2
    assert eintraege() == [("Dienstpläne und Touren", liste)]
    # mit beiden Rechten steht die Seite an beiden Stellen im Menü
    recht_geben(rolle, "einstellungen.schliesszeiten")
    assert eintraege() == [("Ausgabestelle", liste_stellen), ("Dienstpläne und Touren", liste)]


@pytest.mark.parametrize("name, bereich", [
    ("touren:schliesszeiten", "Dienstpläne und Touren"),
    ("touren:schliesszeiten_stellen", "Ausgabestelle"),
])  # fmt: skip
def test_menue_bleibt_wo_man_herkam(lage, admin_client, name, bereich):
    """Die Seite steht zweimal im Menü: Liste, Maske, Seiten der Schließzeiten und der Weg zurück
    bleiben in dem Bereich, aus dem man kam."""
    umbau = Schliesszeit.objects.create(ausgabestelle=lage["stelle"], bezeichnung="Umbau",
                                        von=MONTAG, bis=DIENSTAG)  # fmt: skip
    liste = reverse(name)
    von = "?" + urlencode({"von": liste})
    stelle = reverse("kunden:listeneintrag", args=["schliesszeiten", umbau.pk])
    station = reverse("touren:schliesszeit", args=[lage["ferien"].pk])
    neu = reverse("touren:schliesszeit_neu")

    def offen(adresse):
        antwort = admin_client.get(adresse)
        assert antwort.status_code == 200
        return [b["titel"] for b in menue(antwort.wsgi_request) if b["offen"]]

    inhalt = admin_client.get(liste).content.decode()
    for ziel in (stelle, station, neu):
        assert f'href="{ziel}{von}"' in inhalt
    for adresse in (liste, stelle + von, station + von, neu + von):
        assert offen(adresse) == [bereich]
    for adresse in (stelle, station, neu):
        assert f'class="zurueck-knopf" href="{liste}"' in admin_client.get(
            adresse + von).content.decode()  # fmt: skip
    # speichern, für die Touren übernehmen, anlegen, löschen: die Herkunft geht mit
    uebernehmen = reverse("touren:schliessung", args=[umbau.pk]) + von
    assert uebernehmen in admin_client.get(stelle + von).content.decode()
    assert admin_client.post(uebernehmen).url == stelle + von + "#touren-schliessung"
    antwort = admin_client.post(neu + von, {
        "station": lage["zentrale"].pk, "von": "2027-01-04", "bis": "2027-01-08"})  # fmt: skip
    assert antwort.url.endswith(von + "#touren-schliessung")
    assert offen(antwort.url) == [bereich]
    loeschen = reverse("kunden:listeneintrag_loeschen", args=["schliesszeiten", umbau.pk])
    assert admin_client.post(loeschen + von).url == liste
    loeschen = reverse("touren:schliesszeit_loeschen", args=[lage["ferien"].pk])
    assert admin_client.post(loeschen + von).url == liste


def test_liste_nennt_die_tage_bis_zur_schliessung(lage, admin_client):
    heute = timezone.localdate()
    StationsSchliesszeit.objects.all().delete()
    zeit = StationsSchliesszeit.objects.create(station=lage["kita"], von=heute, bis=heute)

    def seite(tage):
        zeit.von = zeit.bis = heute + dt.timedelta(days=tage)
        zeit.save()
        return admin_client.get(reverse("touren:schliesszeiten")).content.decode()

    assert '<small class="marke-bald">schließt in 3 Tagen</small>' in seite(3)
    assert "schließt in 1 Tag<" in seite(1)
    heute_zu = seite(0)  # nur heute geschlossen
    assert '<small class="marke-zu">morgen wieder geöffnet</small>' in heute_zu
    assert "marke-bald" not in heute_zu
    zeit.von, zeit.bis = heute - dt.timedelta(days=2), heute + dt.timedelta(days=2)
    zeit.save()
    laeuft = admin_client.get(reverse("touren:schliesszeiten")).content.decode()
    assert '<small class="marke-zu">in 3 Tagen wieder geöffnet</small>' in laeuft
