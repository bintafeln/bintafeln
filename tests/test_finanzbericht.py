"""Finanzbericht als Präsentation für die Jahreshauptversammlung (ADR 0263). Alle Daten erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.bank import finanzbericht
from apps.bank.models import Bankkonto, Kategorie, Kategorieteil, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
HEUTE = dt.date(2027, 2, 10)
_n = iter(range(1, 10_000))


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def konto():
    return Bankkonto.objects.create(bezeichnung="Girokonto (Test)", stand_von_hand=D("1000.00"),
                                    stand_von_hand_am=dt.date(2025, 12, 31))  # fmt: skip


@pytest.fixture
def kat():
    personal = Kategorie.objects.create(name="Personal (Test)")
    gehalt = Kategorie.objects.create(name="Gehälter (Test)", ober=personal, personen=True)
    sv = Kategorie.objects.create(name="Sozialversicherung (Test)", ober=personal)
    strom = Kategorie.objects.create(name="Strom (Test)")
    zuschuss = Kategorie.objects.create(name="Zuschüsse (Test)")
    return {"gehalt": gehalt, "sv": sv, "strom": strom, "zuschuss": zuschuss}


def _u(konto, betrag, tag=dt.date(2026, 5, 4), name="Erika Beispiel", **mehr):
    mehr.setdefault("stand", Umsatz.Stand.UEBERGANGEN)
    return Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"f{next(_n)}",
                                 datum=tag, betrag=D(betrag), name=name, zweck="Test",
                                 **mehr)  # fmt: skip


@pytest.fixture
def jahr_2026(konto, kat):
    _u(konto, "-1500.00", kategorie=kat["gehalt"], name="Max Probe")
    _u(konto, "-1200.00", kategorie=kat["gehalt"], name="Clara Muster")
    _u(konto, "-600.00", kategorie=kat["sv"])
    _u(konto, "-300.00", kategorie=kat["strom"])
    _u(konto, "5000.00", kategorie=kat["zuschuss"])
    _u(konto, "250.00", stand=Umsatz.Stand.SPENDE)  # als Spende übernommen, ohne Kategorie
    _u(konto, "40.00")  # Eingang ohne Kategorie
    _u(konto, "-800.00", umbuchung=True)  # zählt nicht
    _u(konto, "-100.00", tag=dt.date(2025, 6, 1), kategorie=kat["strom"])  # Vorjahr
    _u(konto, "900.00", tag=dt.date(2025, 6, 1), kategorie=kat["zuschuss"])


def test_summen_je_kategorie_ohne_personen(jahr_2026):
    b = finanzbericht.bericht(2026, heute=HEUTE)
    ein = {p.name: p.betrag for p in b.werte.einnahmen}
    aus = {p.name: p.betrag for p in b.werte.ausgaben}
    assert ein == {"Zuschüsse (Test)": D("5000.00"), "Spenden": D("250.00"),
                   finanzbericht.OHNE_EIN: D("40.00")}  # fmt: skip
    # Unterkategorien zählen bei der übergeordneten, die Umbuchung zählt nicht
    assert aus == {"Personal (Test)": D("3300.00"), "Strom (Test)": D("300.00")}
    personal = b.werte.ausgaben[0]
    assert [(t.name, t.betrag) for t in personal.teile] == [
        ("Gehälter (Test)", D("2700.00")),
        ("Sozialversicherung (Test)", D("600.00")),
    ]
    assert b.werte.ergebnis == D("1690.00")
    assert [(r, p.name) for r, p in b.einzeln] == [("Ausgaben", "Personal (Test)")]
    assert [(n, str(v), str(j)) for n, v, j in b.vergleich] == [
        ("Einnahmen", "900.00", "5290.00"), ("Ausgaben", "100.00", "3600.00"),
        ("Ergebnis", "800.00", "1690.00")]  # fmt: skip


def test_kontostaende_am_anfang_und_ende(jahr_2026):
    b = finanzbericht.bericht(2026, heute=HEUTE)
    [k] = b.konten
    assert (k.name, k.anfang, k.ende) == ("Girokonto (Test)", D("1000.00"), D("1890.00"))
    assert not b.laufend
    laufend = finanzbericht.bericht(2026, heute=dt.date(2026, 6, 30))
    assert laufend.laufend and laufend.bis == dt.date(2026, 6, 30)


def test_aufgeteilter_umsatz_zaehlt_je_teil(konto, kat):
    u = _u(konto, "-500.00", kategorie=kat["strom"])
    Kategorieteil.objects.create(umsatz=u, kategorie=kat["strom"], betrag=D("-200.00"))
    Kategorieteil.objects.create(umsatz=u, kategorie=kat["sv"], betrag=D("-300.00"))
    aus = {p.name: p.betrag for p in finanzbericht.bericht(2026, heute=HEUTE).werte.ausgaben}
    assert aus == {"Personal (Test)": D("300.00"), "Strom (Test)": D("200.00")}


def test_viele_kleine_kategorien_werden_sonstiges(konto):
    for i in range(10):
        _u(konto, f"-{100 * (i + 1)}.00", kategorie=Kategorie.objects.create(name=f"Posten {i}"))
    b = finanzbericht.bericht(2026, heute=HEUTE)
    balken = b.ausgaben
    assert len(balken) == finanzbericht.HOECHSTENS
    assert balken[0].name == "Posten 9" and balken[0].anteil == 100
    assert balken[-1].name == finanzbericht.SONSTIGES
    assert balken[-1].betrag == D("600.00")  # 100 + 200 + 300


def test_seite_zeigt_nur_summen(client, anmelden, benutzer_mit_rolle, recht_geben, jahr_2026):
    recht_geben(rollen.BUERO, "bank.finanzbericht")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    antwort = client.get(reverse("bank:finanzbericht_zeigen") + "?jahr=2026")
    assert antwort.status_code == 200
    html = antwort.content.decode()
    assert "Finanzbericht 2026" in html and "Personal (Test)" in html and "Gehälter (Test)" in html
    assert "Max Probe" not in html and "Clara Muster" not in html  # nie einzelne Personen
    assert "praesentation.js" in html
    assert "Vergleich mit 2025" in html
    ohne_vorjahr = client.get(reverse("bank:finanzbericht_zeigen") + "?jahr=2025").content.decode()
    assert "Vergleich mit" not in ohne_vorjahr
    # unsinniges Jahr → Vorjahr
    assert client.get(reverse("bank:finanzbericht_zeigen") + "?jahr=x").status_code == 200


def test_ohne_recht_verboten(client, anmelden, benutzer_mit_rolle, recht_geben):
    recht_geben(rollen.BUERO, "bank.umsaetze")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    assert client.get(reverse("bank:finanzbericht_zeigen")).status_code == 403


def test_abschnitt_auf_der_seite_jahreshauptversammlung(admin_client):
    antwort = admin_client.get(reverse("mitglieder:versammlung") + "?datum=2027-03-20")
    html = antwort.content.decode()
    assert "3. Finanzbericht" in html
    assert reverse("bank:finanzbericht_zeigen") + "?jahr=2026" in html


@pytest.fixture
def kasse(client, anmelden, benutzer_mit_rolle, recht_geben):
    recht_geben(rollen.BUERO, "bank.finanzbericht")
    anmelden(client, benutzer_mit_rolle("karla", rollen.BUERO))
    return client


def test_vorbereiten_folien_texte_und_kategorien(kasse, jahr_2026, kat, konto):
    from apps.bank.models import FinanzberichtEinstellungen

    seite = reverse("bank:finanzbericht") + "?jahr=2026"
    antwort = kasse.get(seite)
    assert antwort.status_code == 200
    html = antwort.content.decode()
    assert "Personal (Test)" in html and "Max Probe" not in html
    assert reverse("bank:finanzbericht_zeigen") + "?jahr=2026" in html
    personal = kat["gehalt"].ober
    antwort = kasse.post(seite, {
        "folien": ["ueberblick", "einnahmen", "ausgaben", "einzeln", "dank"],
        "untertitel": "Mitgliederversammlung (Test)", "anmerkung": "Ein gutes Jahr.",
        "dank_titel": "Danke!", "dank_text": "", "zu_sonstiges": [kat["strom"].pk],
        "ohne_folie": [personal.pk], "konten_aus": [konto.pk],
    })  # fmt: skip
    assert antwort.status_code == 302
    e = FinanzberichtEinstellungen.laden()
    assert e.folien_aus == ["konten", "vergleich"]
    b = finanzbericht.bericht(2026, heute=HEUTE)
    assert b.konten == [] and b.einzeln == []
    assert [p.name for p in b.werte.ausgaben] == ["Personal (Test)", finanzbericht.SONSTIGES]
    html = kasse.get(reverse("bank:finanzbericht_zeigen") + "?jahr=2026").content.decode()
    assert "Mitgliederversammlung (Test)" in html and "Ein gutes Jahr." in html
    assert "Danke!" in html and "folie-konten" not in html and "folie-vergleich" not in html
    assert "Strom (Test)" not in html  # nur noch unter „Sonstiges“, ohne eigene Folie


def test_zusammenfassen_loest_sonstiges_auf():
    a = finanzbericht.Posten("A", D("10"), pk=1)
    s = finanzbericht.Posten(finanzbericht.SONSTIGES, D("5"), [finanzbericht.Posten("B", D("5"))])
    c = finanzbericht.Posten("C", D("50"), pk=3)
    ergebnis = finanzbericht.zusammenfassen([c, a, s], {1})
    assert [(p.name, p.betrag) for p in ergebnis] == [("C", D("50")), ("Sonstiges", D("15"))]
    assert [t.name for t in ergebnis[1].teile] == ["A", "B"]
    assert finanzbericht.zusammenfassen([c], {1}) == [c]


def test_pdf_mit_allen_folien(kasse, jahr_2026, pdf_text):
    text = pdf_text(kasse.get(reverse("bank:finanzbericht_pdf") + "?jahr=2026"))
    for teil in [
        "Finanzbericht 2026",
        "im Überblick",
        "Kontostände",
        "Einnahmen 2026",
        "Ausgaben 2026",
        "Gehälter (Test)",
        "Vergleich mit 2025",
        "1.690 €",
    ]:
        assert teil in text, teil
    assert "Max Probe" not in text


def test_pdf_ohne_umsaetze(kasse, pdf_text):
    text = pdf_text(kasse.get(reverse("bank:finanzbericht_pdf") + "?jahr=2026"))
    assert "keine Kontoumsätze" in text


def test_pdf_ohne_ueberblick(kasse, jahr_2026, pdf_text):
    from apps.bank.models import FinanzberichtEinstellungen

    e = FinanzberichtEinstellungen.laden()
    e.folien_aus = ["ueberblick", "konten"]
    e.save()
    text = pdf_text(kasse.get(reverse("bank:finanzbericht_pdf") + "?jahr=2026"))
    assert "im Überblick" not in text and "Kontostände" not in text
    assert "Einnahmen 2026" in text


def test_kategorien_abwaehlen(kasse, jahr_2026, kat):
    from apps.bank.models import FinanzberichtEinstellungen

    e = FinanzberichtEinstellungen.laden()
    e.ausgeblendet.set([kat["sv"], kat["zuschuss"]])  # eine Unterkategorie, eine ganze
    b = finanzbericht.bericht(2026, heute=HEUTE)
    assert {p.name: p.betrag for p in b.werte.einnahmen} == {
        "Spenden": D("250.00"),
        finanzbericht.OHNE_EIN: D("40.00"),
    }
    personal = b.werte.ausgaben[0]
    assert (personal.name, personal.betrag) == ("Personal (Test)", D("2700.00"))
    assert [t.name for t in personal.teile] == ["Gehälter (Test)"]
    assert b.vorjahr.summe_ein == D("0.00")  # auch im Vorjahr nicht mitgezählt
    html = kasse.get(reverse("bank:finanzbericht") + "?jahr=2026").content.decode()
    assert "Personal (Test) › Sozialversicherung (Test)" in html  # wählbar als Unterkategorie
    kasse.post(reverse("bank:finanzbericht") + "?jahr=2026", {
        "folien": ["ueberblick"], "untertitel": "", "anmerkung": "", "dank_titel": "Danke",
        "dank_text": "", "ausgeblendet": [kat["strom"].pk],
    })  # fmt: skip
    assert list(e.ausgeblendet.all()) == [kat["strom"]]
