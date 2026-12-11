"""Kontoumsätze: Die Kategorie-Auswahl je Zeile bekommt ihre Einträge erst beim Antippen
(static/js/auswahl_nachladen.js) – danach wählen und speichern wie gewohnt. Erfundene Daten."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.bank.models import Kategorie, Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_kategorie_erst_beim_antippen(angemeldet, admin):
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    miete = Kategorie.objects.create(name="Miete Muster")
    u = Umsatz.objects.create(
        schluessel="k1", datum=dt.date.today(), betrag=Decimal("-107.10"), konto_name="Girokonto",
        name="Hausverwaltung Muster", zweck="Miete Lager", stand="uebergangen",
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=alle")
    wahl = seite.locator("#bank-umsaetze select[name=kategorie]")
    expect(wahl.locator("option")).to_have_count(1)
    wahl.click()
    anzahl = Kategorie.objects.filter(aktiv=True).count() + 2  # dazu „–“ und Umbuchung
    expect(wahl.locator("option")).to_have_count(anzahl)
    wahl.click()  # ein zweites Antippen fügt nichts doppelt ein
    expect(wahl.locator("option")).to_have_count(anzahl)
    seite.keyboard.press("Escape")
    with seite.expect_navigation():
        wahl.select_option(label="Miete Muster")
    u.refresh_from_db()
    assert u.kategorie == miete


def test_angehakte_auf_einmal_einordnen(angemeldet, admin):
    """Alle anhaken, Kategorie unten wählen, nach Rückfrage gesetzt (Kategorie für viele)."""
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    netz = Kategorie.objects.create(name="Telefon Muster")
    for nr in range(1, 4):
        Umsatz.objects.create(
            schluessel=f"v{nr}", datum=dt.date.today(), betrag=Decimal("-5.00"),
            konto_name="Girokonto", name="Netzfirma Muster", zweck=f"Rechnung {nr}",
            stand="uebergangen",
        )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=alle")
    seite.get_by_label("Alle auf dieser Seite anhaken").check()
    expect(seite.locator('#bank-umsaetze input[name="id"]:checked')).to_have_count(3)
    wahl = seite.get_by_label("Angehakte einordnen als")
    wahl.click()
    seite.keyboard.press("Escape")
    wahl.select_option(label="Telefon Muster")
    fragen = []
    seite.once("dialog", lambda d: (fragen.append(d.message), d.accept()))
    with seite.expect_navigation():
        seite.get_by_role("button", name="Kategorie setzen").click()
    assert fragen and fragen[0].startswith("3 Umsätze neu einordnen?")
    expect(seite.get_by_text("3 Umsätze als „Telefon Muster“ eingeordnet.")).to_be_visible()
    assert Umsatz.objects.filter(kategorie=netz).count() == 3


def test_kategorie_beim_tippen_suchen(angemeldet, admin):
    """Tippen grenzt die Kategorien ein und sucht überall im Eintrag: „kfz“ findet auch die
    Unterkategorien von „Fahrzeuge Muster“ (static/js/suchwahl.js)."""
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    ober = Kategorie.objects.create(name="Fahrzeuge Muster")
    steuer = Kategorie.objects.create(name="Kfz-Steuern", ober=ober)
    Kategorie.objects.create(name="Kfz-Werkstatt", ober=ober)
    Kategorie.objects.create(name="Kaffee Muster")
    u = Umsatz.objects.create(
        schluessel="s1", datum=dt.date.today(), betrag=Decimal("-88.00"), konto_name="Girokonto",
        name="Finanzamt Muster", zweck="Steuer Transporter", stand="uebergangen",
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=alle")
    wahl = seite.locator("#bank-umsaetze select[name=kategorie]")
    wahl.click()
    liste = seite.locator(".suchwahl-liste li:visible:not(.suchwahl-neu)")
    neu = seite.locator(".suchwahl-liste li.suchwahl-neu")
    expect(seite.locator(".suchwahl-suche")).to_be_focused()
    seite.keyboard.type("kfz")
    expect(liste).to_have_count(2)  # nicht „Kaffee Muster“, nicht „Fahrzeuge Muster“ allein
    expect(liste.first).to_have_text("Fahrzeuge Muster › Kfz-Steuern")
    seite.keyboard.type(" werk")
    expect(liste).to_have_count(1)
    seite.keyboard.type("xyz")
    expect(liste).to_have_count(0)
    expect(neu).to_have_text("+ „kfz werkxyz“ neu anlegen")  # stattdessen: neu anlegen
    seite.keyboard.press("Escape")  # zu, nichts geändert
    expect(seite.locator(".suchwahl")).to_have_count(0)

    wahl.focus()
    seite.keyboard.type("steu")  # gleich lostippen öffnet die Suche mit dem ersten Buchstaben
    expect(liste).to_have_count(1)
    with seite.expect_navigation():
        seite.keyboard.press("Enter")
    u.refresh_from_db()
    assert u.kategorie == steuer

    # Auch der Filter oben und die Seite „ändern“ suchen so
    seite.locator("#kategorie").click()
    seite.keyboard.type("gibtesnicht")
    expect(seite.get_by_text("Kein Eintrag passt.")).to_be_visible()  # im Filter legt man nichts an
    seite.locator(".suchwahl-suche").fill("werkstatt")
    with seite.expect_navigation():
        seite.locator(".suchwahl-liste li:visible").click()
    assert "kategorie=" in seite.url


def test_neue_kategorie_gleich_in_der_auswahl_anlegen(angemeldet, admin):
    """Was es noch nicht gibt, lässt sich in der Auswahl anlegen – auch als Unterkategorie mit
    „Ober > Unter“; der Umsatz bekommt die neue Kategorie gleich."""
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    ober = Kategorie.objects.create(name="Fahrzeuge Muster")
    Kategorie.objects.create(name="Kfz-Steuern", ober=ober)
    u = Umsatz.objects.create(
        schluessel="n1", datum=dt.date.today(), betrag=Decimal("-240.00"), konto_name="Girokonto",
        name="Reifenhandel Muster", zweck="Winterreifen", stand="uebergangen",
    )  # fmt: skip
    seite = angemeldet(admin)
    seite.goto(reverse("bank:umsaetze") + "?stand=alle")
    wahl = seite.locator("#bank-umsaetze select[name=kategorie]")
    neu = seite.locator(".suchwahl-liste li.suchwahl-neu")
    wahl.click()
    expect(neu).to_be_hidden()  # ohne Text gibt es nichts anzulegen
    seite.keyboard.type("kfz-steuern")
    expect(neu).to_be_hidden()  # gibt es schon (als Unterkategorie)

    seite.locator(".suchwahl-suche").fill("Gibt es nicht > Reifen")
    seite.keyboard.press("ArrowDown")
    seite.keyboard.press("Enter")
    expect(seite.locator(".suchwahl-leer")).to_contain_text("„Gibt es nicht“ gibt es nicht")
    assert not Kategorie.objects.filter(name="Reifen").exists()

    seite.locator(".suchwahl-suche").fill("fahrzeuge muster > Kfz-Reifen")
    expect(neu).to_have_text("+ „fahrzeuge muster > Kfz-Reifen“ neu anlegen")
    with seite.expect_navigation():
        neu.click()
    reifen = Kategorie.objects.get(name="Kfz-Reifen")
    assert reifen.ober == ober and reifen.aktiv
    u.refresh_from_db()
    assert u.kategorie == reifen
    expect(seite.locator("#bank-umsaetze")).to_contain_text("Fahrzeuge Muster › Kfz-Reifen")
