"""Abrufen direkt von den Kontoumsätzen (ADR 0259). Alle Namen und Daten sind erfunden."""

import pytest
from django.urls import reverse

from apps.bank.models import Abruf, Bankkonto
from tests import test_bank as tb

pytestmark = pytest.mark.django_db
bank, kasse, modul_an = tb.bank, tb.kasse, tb.modul_an
HX = {"HTTP_HX_REQUEST": "true"}


def _mit_pin(kasse, bank):
    zugang = tb._eingerichtet(kasse, bank)
    kasse.post(reverse("bank:zugang", args=[zugang.pk]),
               {"aktion": "speichern", "pin_speichern": "on", "pin": tb.PIN})  # fmt: skip
    return zugang


def test_ohne_gespeicherte_pin_zur_abruf_seite(kasse, bank):
    zugang = tb._eingerichtet(kasse, bank)
    antwort = kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    assert antwort["HX-Redirect"] == reverse("bank:zugang", args=[zugang.pk])
    assert not Abruf.objects.exists()


def test_abruf_laeuft_auf_der_seite_und_laedt_neu(kasse, bank):
    zugang = _mit_pin(kasse, bank)
    seite = kasse.get(reverse("bank:umsaetze")).content.decode()
    assert reverse("bank:schnell_abrufen", args=[zugang.pk]) in seite
    assert "bank-abruf-ok" not in seite

    antwort = kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    html = antwort.content.decode()
    assert "bank-balken--klein" in html and reverse("bank:schnell_stand", args=[zugang.pk]) in html
    # nur ein Element ohne hx-post fragt nach – sonst schickte htmx bei jeder Nachfrage auch
    # „Abrufen“ und startete immer wieder einen neuen Abruf
    assert "hx-post" not in html and 'hx-trigger="every 2s"' in html
    assert bank.auftraege[-1][0] == "abrufen" and bank.auftraege[-1][1]["pin"] == tb.PIN

    antwort = kasse.get(reverse("bank:schnell_stand", args=[zugang.pk]), **HX)
    assert antwort["HX-Refresh"] == "true"
    assert Abruf.objects.get().stand == Abruf.Stand.EINGELESEN

    seite = kasse.get(reverse("bank:umsaetze")).content.decode()
    assert "bank-abruf-ok" in seite  # Knopf grün
    konto = Bankkonto.objects.get()
    assert konto.letzter_abruf is not None
    assert "zuletzt abgerufen am" in seite or " Uhr" in seite


def test_fehler_fuehrt_zur_abruf_seite_und_knopf_rot(kasse, bank):
    zugang = _mit_pin(kasse, bank)
    kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    bank.setzen(zugang.kennung, stand="fehler", art="abrufen", fehler="Bank nicht erreichbar.")
    antwort = kasse.get(reverse("bank:schnell_stand", args=[zugang.pk]), **HX)
    assert antwort["HX-Redirect"] == reverse("bank:zugang", args=[zugang.pk])
    assert Abruf.objects.get().stand == Abruf.Stand.FEHLER
    assert "bank-abruf-fehler" in kasse.get(reverse("bank:umsaetze")).content.decode()


def test_freigabe_in_der_app_zur_abruf_seite(kasse, bank):
    zugang = _mit_pin(kasse, bank)
    kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    bank.setzen(zugang.kennung, stand="warte_auf_freigabe", art="abrufen")
    antwort = kasse.get(reverse("bank:schnell_stand", args=[zugang.pk]), **HX)
    assert antwort["HX-Redirect"] == reverse("bank:zugang", args=[zugang.pk])


def test_laeuft_schon_und_ohne_htmx(kasse, bank):
    zugang = _mit_pin(kasse, bank)
    bank.setzen(zugang.kennung, stand="laeuft", art="abrufen")
    antwort = kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    assert "bank-balken--klein" in antwort.content.decode()
    # läuft noch: nichts zurück, Knopf und Balken bleiben stehen (kein Flackern)
    assert kasse.get(reverse("bank:schnell_stand", args=[zugang.pk]),
                     **HX).status_code == 204  # fmt: skip
    bank.setzen(zugang.kennung)  # frei, ohne Ergebnis: abgebrochen ist kein Fehler
    antwort = kasse.get(reverse("bank:schnell_stand", args=[zugang.pk]), **HX)
    assert "HX-Redirect" not in antwort and "disabled" not in antwort.content.decode()
    antwort = kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]))
    assert antwort.url == reverse("bank:umsaetze")


def test_liegengebliebene_meldung_und_fehler_beim_start(kasse, bank, monkeypatch):
    zugang = _mit_pin(kasse, bank)
    bank.setzen(zugang.kennung, stand="fehler", art="konten", fehler="alt")
    antwort = kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    assert antwort["HX-Redirect"] == reverse("bank:zugang", args=[zugang.pk])
    bank.setzen(zugang.kennung)
    from apps.bank import ablauf
    from apps.bank.dienst import BankFehler

    def kaputt(*a, **k):
        raise BankFehler("Kein Konto gewählt.")

    monkeypatch.setattr(ablauf, "abrufen", kaputt)
    antwort = kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    assert antwort["HX-Redirect"] == reverse("bank:zugang", args=[zugang.pk])


def test_unterzeile_mit_uhrzeit():
    import datetime as dt

    from django.utils import timezone

    from apps.bank.konten import Stand

    jetzt = timezone.now()
    heute = timezone.localtime(jetzt).date()
    from apps.bank.models import Bankzugang

    konto = Bankkonto(bezeichnung="Spendenkonto Musterbank", saldo=1,
                      zugang=Bankzugang(pk=1, name="Musterbank"))  # fmt: skip
    s = Stand(konto, None, heute, "bank", jetzt)
    assert f"laut Bank am {heute:%d.%m.%Y}, {timezone.localtime(jetzt):%H:%M} Uhr" in s.unterzeile
    assert s.abruf_zeile == ""
    s = Stand(konto, None, heute - dt.timedelta(days=2), "bank", jetzt)
    assert " Uhr" not in s.unterzeile and s.abruf_zeile.startswith("zuletzt abgerufen am")
    assert Stand(konto, None, heute, "bank").abruf_zeile == ""


def test_abruf_seite_ueber_die_einstellungen(kasse, bank):
    """Auch ohne Fehler kommt man über Finanzen → Einstellungen → Kontoumsätze zur Abruf-Seite."""
    zugang = _mit_pin(kasse, bank)
    seite = kasse.get(reverse("bank:einstellungen")).content.decode()
    assert "Meine Bankzugänge" in seite
    assert f'href="{reverse("bank:zugang", args=[zugang.pk])}"' in seite
    kasse.post(reverse("bank:schnell_abrufen", args=[zugang.pk]), **HX)
    kasse.get(reverse("bank:schnell_stand", args=[zugang.pk]), **HX)
    assert "letzter Abruf: geklappt" in kasse.get(reverse("bank:einstellungen")).content.decode()


def test_stand_nur_bei_aenderung_neu(kasse, bank):
    """Die Abruf-Seite fragt alle zwei Sekunden nach; solange sich nichts ändert, kommt nichts
    zurück und die Anzeige bleibt stehen."""
    import re

    zugang = _mit_pin(kasse, bank)
    bank.setzen(zugang.kennung, stand="laeuft", art="abrufen", schritt="Konten abrufen")
    stand = reverse("bank:zugang_stand", args=[zugang.pk])
    html = kasse.get(reverse("bank:zugang", args=[zugang.pk])).content.decode()
    k = re.search(re.escape(stand) + r"\?k=([0-9a-f]+)", html).group(1)
    assert kasse.get(stand, {"k": k}, **HX).status_code == 204
    # ein neuer Schritt: die Anzeige kommt neu
    bank.setzen(zugang.kennung, stand="laeuft", art="abrufen", schritt="Umsätze lesen")
    antwort = kasse.get(stand, {"k": k}, **HX)
    assert antwort.status_code == 200 and "Umsätze lesen" in antwort.content.decode()
    # ohne Prüfwert (erster Aufruf) immer die Anzeige
    assert kasse.get(stand, **HX).status_code == 200
