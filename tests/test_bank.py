"""Modul „Kontoumsätze“ (ADR 0187): persönlicher Bankzugang, Einrichten, Abruf, Liste. Der
Dienst „bank“ ist hier nachgestellt (``Dienst``); gegen das nachgebaute AqBanking läuft er in
``tests/test_bank_dienst.py``."""

import datetime as dt
from decimal import Decimal
from unittest import mock

import pytest
from django.core import mail
from django.core.management import call_command
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank import ablauf, dienst
from apps.bank import spenden as bankspenden
from apps.bank.models import Abruf, BankEinstellungen, Bankkonto, Bankzugang, Umsatz
from apps.core import geheimnis
from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.konten.models import Benutzer
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
PIN = "geheim 1"
VERFAHREN = [{"nummer": "6942", "name": "mobile TAN", "verfuegbar": False},
             {"nummer": "7946", "name": "App-Freigabe", "verfuegbar": True}]  # fmt: skip
KONTEN = [{"id": "2", "blz": "12345678", "nummer": "1111111",
           "iban": "DE02120300000000202051", "art": "bank"},
          {"id": "3", "blz": "12345678", "nummer": "2222222",
           "iban": "DE02500105170137075030", "art": "savings"}]  # fmt: skip
UMSAETZE = {"2": [
    {"datum": "12.11.2026", "betrag": "50.00", "name": "Erika Beispiel",
     "iban": "DE89370400440532013000", "zweck": "Spende"},
    {"datum": "12.11.2026", "betrag": "50.00", "name": "Erika Beispiel",
     "iban": "DE89370400440532013000", "zweck": "Spende"},
    {"datum": "13.11.2026", "betrag": "-12.50", "name": "Stadtwerke Musterstadt", "iban": "",
     "zweck": "Abschlag"},
]}  # fmt: skip


class Dienst:
    """Der Dienst „bank“ im Kleinen: merkt sich je Kennung den Stand und die Aufträge."""

    def __init__(self):
        self.staende: dict[str, dict] = {}
        self.auftraege: list[tuple[str, dict]] = []
        self.freigabe = True  # verlangt die Bank beim Anmelden eine Freigabe?
        self.umsaetze = UMSAETZE
        self.geloescht: list[str] = []

    def _leer(self):
        return {"stand": "frei", "schritt": "", "fehler": "", "art": "", "ergebnis": {}}

    def setzen(self, kennung, **werte):
        self.staende[kennung] = self._leer() | werte

    def __call__(self, pfad, daten):
        art, kennung = pfad.strip("/"), daten["kennung"]
        s = self.staende.setdefault(kennung, self._leer())
        if art == "stand":
            return dict(s)
        self.auftraege.append((art, dict(daten)))
        if art == "einrichten":
            if daten["pin"] != PIN:
                self.setzen(kennung, stand="fehler", art=art, fehler="PIN falsch, Konto …")
            else:
                self.setzen(kennung, stand="fertig", art=art, ergebnis={"verfahren": VERFAHREN})
        elif art == "paypal":
            if daten["pin"].startswith("Abgelehnt"):
                self.setzen(kennung, stand="fehler", art=art,
                            fehler="PayPal lehnt Client-ID oder Secret ab.")  # fmt: skip
            else:
                self.setzen(kennung, stand="fertig", art=art, ergebnis={"konten": [
                    {"id": "1", "blz": "PAYPAL", "nummer": "PayPal", "iban": "",
                     "art": "paypal"}]})  # fmt: skip
        elif art == "konten":
            self.setzen(kennung, stand="warte_auf_freigabe" if self.freigabe else "fertig",
                        art=art, ergebnis={"konten": KONTEN})  # fmt: skip
        elif art == "abrufen":
            if daten.get("allein") and self.freigabe:
                self.setzen(
                    kennung,
                    stand="freigabe_noetig",
                    art=art,
                    fehler="Die Bank verlangt eine Freigabe in der Banking-App.",
                )
            else:
                umsaetze = {k: v for k, v in self.umsaetze.items() if k in daten["konten"]}
                self.setzen(kennung, stand="fertig", art=art, ergebnis={"umsaetze": umsaetze})
        elif art == "lastschriften":
            self.setzen(kennung, stand="warte_auf_freigabe", art=art,
                        ergebnis={"eingereicht": len(daten["posten"])})  # fmt: skip
        elif art == "freigegeben":
            s["stand"] = "fertig"
        elif art in ("fertig", "abbrechen"):
            self.setzen(kennung, art=s["art"])
        elif art == "loeschen":
            self.geloescht.append(kennung)
            self.setzen(kennung)
        return dict(self.staende[kennung])


@pytest.fixture(autouse=True)
def modul_an(settings):
    settings.BANK_SCHLUESSEL = "ein-langer-schluessel-nur-im-test"
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def bank(monkeypatch):
    nachbau = Dienst()
    monkeypatch.setattr(dienst, "_anfrage", nachbau)
    return nachbau


@pytest.fixture
def kasse(benutzer_mit_rolle, recht_geben, anmelden, client):
    """Büro-Konto mit beiden Rechten, angemeldet."""
    recht_geben(rollen.BUERO, "bank.zugang", "bank.umsaetze")
    benutzer = benutzer_mit_rolle("karla", rollen.BUERO)
    benutzer.email = "karla@example.org"
    benutzer.save()
    anmelden(client, benutzer)
    client.benutzer = benutzer
    return client


ANGABEN = {"name": "Musterbank", "blz": "12345678", "adresse": "https://bank.example/fints",
           "anmeldename": "muster", "kunde": "", "pin": PIN}  # fmt: skip


def _eingerichtet(kasse, bank, konten=("2",)) -> Bankzugang:
    kasse.post(reverse("bank:zugang_neu"), ANGABEN)
    zugang = Bankzugang.objects.get()
    seite = reverse("bank:zugang", args=[zugang.pk])
    kasse.get(seite)
    kasse.post(seite, {"aktion": "verfahren", "verfahren": "7946", "pin": PIN})
    kasse.post(reverse("bank:zugang_stand", args=[zugang.pk]), {"aktion": "freigegeben"})
    daten = {"aktion": "konten", "konto": list(konten)} | {
        f"name_{k}": "Spendenkonto" for k in konten
    }
    kasse.post(seite, daten)
    zugang.refresh_from_db()
    return zugang


# --- Einrichten ----------------------------------------------------------------------------------


def test_einrichten_in_drei_schritten(kasse, bank):
    antwort = kasse.post(reverse("bank:zugang_neu"), ANGABEN)
    zugang = Bankzugang.objects.get()
    seite = reverse("bank:zugang", args=[zugang.pk])
    assert antwort.url == seite and zugang.benutzer == kasse.benutzer
    assert (
        bank.auftraege[0][0] == "einrichten" and bank.auftraege[0][1]["kennung"] == zugang.kennung
    )
    assert not zugang.pin_gespeichert  # die PIN wird ohne ausdrücklichen Wunsch nicht gespeichert
    # Schritt 2: nur die verfügbaren Verfahren stehen zur Wahl
    html = kasse.get(seite).content.decode()
    assert "App-Freigabe" in html and "mobile TAN" not in html
    kasse.post(seite, {"aktion": "verfahren", "verfahren": "7946", "pin": PIN})
    html = kasse.get(seite).content.decode()
    assert "in Ihrer Banking-App frei" in html and "hx-trigger" in html
    kasse.post(reverse("bank:zugang_stand", args=[zugang.pk]), {"aktion": "freigegeben"})
    # Schritt 3: alle Konten des Zugangs zur Wahl, gespeichert wird nur das angehakte
    html = kasse.get(seite).content.decode()
    assert "DE02120300000000202051" in html and "DE02500105170137075030" in html
    assert Bankkonto.objects.count() == 0
    kasse.post(seite, {"aktion": "konten", "konto": ["2"], "name_2": "Spendenkonto"})
    zugang.refresh_from_db()
    assert zugang.eingerichtet and zugang.verfahren == "7946"
    konto = Bankkonto.objects.get()
    assert (konto.aq_id, konto.bezeichnung, konto.iban_kurz) == ("2", "Spendenkonto", "…2051")
    # Der Dienst hat das Ergebnis verworfen; das andere Konto steht nirgends mehr
    assert bank.staende[zugang.kennung]["ergebnis"] == {}
    html = kasse.get(seite).content.decode()
    assert "DE02500105170137075030" not in html and "Umsätze jetzt abrufen" in html


def test_falsche_pin_zeigt_die_meldung_der_bank(kasse, bank):
    kasse.post(reverse("bank:zugang_neu"), ANGABEN | {"pin": "falsch"})
    zugang = Bankzugang.objects.get()
    html = kasse.get(reverse("bank:zugang", args=[zugang.pk])).content.decode()
    assert "PIN falsch" in html and zugang.stand == Bankzugang.Stand.NEU


def test_angaben_werden_geprueft(kasse, bank):
    for feld, wert, meldung in (("blz", "1234", "acht Ziffern"),
                                ("adresse", "http://bank.example/fints", "https://")):  # fmt: skip
        html = kasse.post(reverse("bank:zugang_neu"), ANGABEN | {feld: wert}).content.decode()
        assert meldung in html
    assert not Bankzugang.objects.exists() and not bank.auftraege


def test_fremdes_verfahren_und_fremdes_konto_abgelehnt(kasse, bank):
    kasse.post(reverse("bank:zugang_neu"), ANGABEN)
    zugang = Bankzugang.objects.get()
    seite = reverse("bank:zugang", args=[zugang.pk])
    kasse.get(seite)
    kasse.post(seite, {"aktion": "verfahren", "verfahren": "6942", "pin": PIN})  # nicht verfügbar
    assert [a for a, _ in bank.auftraege] == ["einrichten"]
    kasse.post(seite, {"aktion": "verfahren", "verfahren": "7946", "pin": PIN})
    kasse.post(reverse("bank:zugang_stand", args=[zugang.pk]), {"aktion": "freigegeben"})
    kasse.get(seite)
    kasse.post(seite, {"aktion": "konten", "konto": ["9"]})
    kasse.post(seite, {"aktion": "konten"})
    assert not Bankkonto.objects.exists()


# --- Der Zugang ist persönlich -------------------------------------------------------------------


def test_niemand_sonst_kommt_an_den_zugang(kasse, bank, admin, client, anmelden,
                                           django_user_model):  # fmt: skip
    zugang = _eingerichtet(kasse, bank)
    vorher = len(bank.auftraege)
    # der Admin hat alle Rechte – und kommt trotzdem nicht an den Zugang einer anderen Person
    anmelden(client, admin)
    for name in ("bank:zugang", "bank:zugang_stand"):
        assert client.get(reverse(name, args=[zugang.pk])).status_code == 404
        assert client.post(reverse(name, args=[zugang.pk]),
                           {"aktion": "abrufen", "pin": PIN}).status_code == 404  # fmt: skip
    assert client.post(reverse("bank:zugang", args=[zugang.pk]),
                       {"aktion": "loeschen"}).status_code == 404  # fmt: skip
    assert len(bank.auftraege) == vorher and Bankzugang.objects.filter(pk=zugang.pk).exists()
    # auf „Mein Konto“ des Admins steht der fremde Zugang nicht
    html = client.get(reverse("konten:mein_konto")).content.decode()
    assert "Bankzugang für Kontoumsätze" in html and "Musterbank" not in html


def test_ohne_recht_und_ohne_modul(benutzer_mit_rolle, anmelden, client, bank):
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    for name in ("bank:umsaetze", "bank:zugang_neu", "bank:einstellungen"):
        assert client.get(reverse(name)).status_code == 403
    assert "Bankzugang" not in client.get(reverse("konten:mein_konto")).content.decode()
    t = TafelEinstellungen.laden()
    t.module = []
    t.save()
    assert client.get(reverse("bank:umsaetze")).status_code in (403, 404)


def test_mein_konto_menue_und_handbuch(kasse, bank):
    zugang = _eingerichtet(kasse, bank)
    html = kasse.get(reverse("konten:mein_konto")).content.decode()
    assert "Musterbank" in html and reverse("bank:zugang", args=[zugang.pk]) in html
    assert reverse("bank:umsaetze") in kasse.get(reverse("core:start")).content.decode()
    assert "Der Bankzugang ist persönlich" in kasse.get(reverse("core:hilfe")).content.decode()


# --- PIN und automatischer Abruf -----------------------------------------------------------------


def test_pin_speichern_ist_eine_entscheidung(kasse, bank):
    zugang = _eingerichtet(kasse, bank)
    seite = reverse("bank:zugang", args=[zugang.pk])
    # automatisch ohne gespeicherte PIN geht nicht
    kasse.post(seite, {"aktion": "speichern", "naechtlich": "on"})
    zugang.refresh_from_db()
    assert not zugang.naechtlich and not zugang.pin_gespeichert
    kasse.post(seite, {"aktion": "speichern", "pin_speichern": "on"})  # ohne PIN: nichts
    zugang.refresh_from_db()
    assert not zugang.pin_gespeichert
    kasse.post(
        seite, {"aktion": "speichern", "pin_speichern": "on", "naechtlich": "on", "pin": PIN}
    )
    zugang.refresh_from_db()
    assert zugang.naechtlich and PIN not in zugang.pin_verschluesselt
    assert geheimnis.entschluesseln(zugang.pin_verschluesselt) == PIN
    assert PIN not in kasse.get(seite).content.decode()
    # Haken weg: PIN gelöscht, automatischer Abruf aus
    kasse.post(seite, {"aktion": "speichern"})
    zugang.refresh_from_db()
    assert not zugang.pin_gespeichert and not zugang.naechtlich


# --- Abrufen und einlesen ------------------------------------------------------------------------


def _nur_eingaenge():
    """Wie früher in der Vorgabe: Abbuchungen werden nicht gespeichert."""
    BankEinstellungen.laden()
    BankEinstellungen.objects.update(nur_eingaenge=True)


def test_abruf_liest_nur_eingaenge_und_nichts_doppelt(kasse, bank):
    _nur_eingaenge()
    zugang = _eingerichtet(kasse, bank)
    seite = reverse("bank:zugang", args=[zugang.pk])
    kasse.post(seite, {"aktion": "abrufen"})  # ohne PIN
    assert not Abruf.objects.exists()
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN})
    art, daten = bank.auftraege[-1]
    heute = timezone.localdate()
    assert art == "abrufen" and daten["konten"] == ["2"] and daten["allein"] is False
    assert daten["ab"] == f"{heute - dt.timedelta(days=30):%Y%m%d}"
    kasse.get(seite)  # der fertige Abruf wird beim Öffnen eingelesen
    # zwei gleiche Spenden desselben Tages sind zwei Umsätze; die Abbuchung bleibt draußen
    assert [(u.betrag, u.name) for u in Umsatz.objects.all()] == [
        (Decimal("50.00"), "Erika Beispiel"), (Decimal("50.00"), "Erika Beispiel")]  # fmt: skip
    abruf = Abruf.objects.get()
    assert (abruf.stand, abruf.neu, abruf.doppelt, abruf.wer) == ("eingelesen", 2, 0, "karla")
    assert bank.staende[zugang.kennung]["ergebnis"] == {}  # im Dienst verworfen
    # zweiter Abruf schließt kurz vor dem letzten an und legt nichts doppelt an
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN})
    assert bank.auftraege[-1][1]["ab"] == f"{heute - dt.timedelta(days=3):%Y%m%d}"
    kasse.get(seite)
    assert Umsatz.objects.count() == 2
    assert Abruf.objects.first().doppelt == 2


def test_ausgaenge_werden_in_der_vorgabe_gespeichert(kasse, bank):
    assert BankEinstellungen.laden().nur_eingaenge is False
    zugang = _eingerichtet(kasse, bank)
    ablauf.abrufen(zugang, "karla", PIN)
    ablauf.fortschreiben(zugang)
    assert Umsatz.objects.filter(betrag=Decimal("-12.50")).exists()


def test_betrag_und_datum_lesen():
    assert ablauf.betrag_lesen("50.00") == Decimal("50.00")
    assert ablauf.betrag_lesen("-1234.5") == Decimal("-1234.50")
    assert ablauf.betrag_lesen("1.234,56 EUR") == Decimal("1234.56")
    assert ablauf.betrag_lesen("12.50:EUR") == Decimal("12.50")
    assert ablauf.betrag_lesen("viel") is None
    assert ablauf.datum_lesen("12.11.2026") == dt.date(2026, 11, 12)
    assert ablauf.datum_lesen("gestern") is None


def test_automatischer_abruf(kasse, bank, settings):
    _nur_eingaenge()
    zugang = _eingerichtet(kasse, bank)
    bank.freigabe = False
    call_command("bank_abrufen")
    assert not Abruf.objects.exists()  # nicht eingeschaltet
    ablauf.pin_speichern(zugang, PIN)
    zugang.naechtlich = True
    zugang.save()
    e = BankEinstellungen.laden()
    e.nachts_um = 0
    e.save()
    call_command("bank_abrufen")
    abruf = Abruf.objects.get()
    assert (abruf.stand, abruf.allein, abruf.wer, abruf.neu) == (
        "eingelesen",
        True,
        "automatisch",
        2,
    )
    assert bank.auftraege[-2][1]["allein"] is True and bank.auftraege[-2][1]["pin"] == PIN
    call_command("bank_abrufen")  # heute nicht noch einmal
    assert Abruf.objects.count() == 1


def test_automatischer_abruf_ruht_bei_noetiger_freigabe(kasse, bank, settings):
    from apps.core.models import MailEinstellungen

    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    e = MailEinstellungen.laden()
    e.server, e.absender = "smtp.example.org", "tafel@example.org"
    e.save()
    zugang = _eingerichtet(kasse, bank)
    ablauf.pin_speichern(zugang, PIN)
    Bankzugang.objects.update(naechtlich=True)
    BankEinstellungen.objects.update_or_create(pk=1, defaults={"nachts_um": 0})
    bank.freigabe = True
    mail.outbox.clear()
    assert ablauf.nachts(warten=lambda s: None) == 1
    zugang.refresh_from_db()
    assert zugang.freigabe_noetig and Abruf.objects.get().stand == "freigabe"
    assert [m.to for m in mail.outbox] == [["karla@example.org"]]
    assert "Musterbank" in mail.outbox[0].subject and PIN not in mail.outbox[0].body
    # ruht, bis die Person selbst abruft und freigibt
    Bankzugang.objects.update(nachts_am=None)
    assert ablauf.faellige() == []
    html = kasse.get(reverse("bank:zugang", args=[zugang.pk])).content.decode()
    assert "Der automatische Abruf ruht" in html
    bank.freigabe = False
    kasse.post(reverse("bank:zugang", args=[zugang.pk]), {"aktion": "abrufen"})
    kasse.get(reverse("bank:zugang", args=[zugang.pk]))
    zugang.refresh_from_db()
    assert not zugang.freigabe_noetig and len(ablauf.faellige()) == 1


def test_automatisch_nur_ab_der_eingestellten_stunde(kasse, bank):
    zugang = _eingerichtet(kasse, bank)
    ablauf.pin_speichern(zugang, PIN)
    Bankzugang.objects.update(naechtlich=True)
    tag = timezone.localtime().replace(hour=4, minute=0)
    assert ablauf.faellige(tag) == []
    assert len(ablauf.faellige(tag.replace(hour=5))) == 1


# --- Löschen -------------------------------------------------------------------------------------


def test_loeschen_entfernt_zugang_und_einstellungen_im_dienst(kasse, bank):
    _nur_eingaenge()
    zugang = _eingerichtet(kasse, bank)
    ablauf.abrufen(zugang, "karla", PIN)
    ablauf.fortschreiben(zugang)
    kasse.post(reverse("bank:zugang", args=[zugang.pk]), {"aktion": "loeschen"})
    assert not Bankzugang.objects.exists() and not Bankkonto.objects.exists()
    assert bank.geloescht == [zugang.kennung]
    # die Umsätze der Tafel bleiben, mit dem Namen des Kontos als Text
    assert Umsatz.objects.count() == 2
    assert {u.konto_name for u in Umsatz.objects.all()} == {"Spendenkonto"}


# --- Liste der Umsätze ---------------------------------------------------------------------------


def test_liste_filter_und_uebergehen(kasse, bank):
    _nur_eingaenge()
    zugang = _eingerichtet(kasse, bank)
    ablauf.abrufen(zugang, "karla", PIN)
    ablauf.fortschreiben(zugang)
    liste = reverse("bank:umsaetze")
    html = kasse.get(liste).content.decode()
    assert html.count("Erika Beispiel") == 2 and "2 Umsätze, zusammen 100,00 €" in html
    assert "Abrufen: Musterbank" in html
    erster = Umsatz.objects.first()
    antwort = kasse.post(reverse("bank:umsatz", args=[erster.pk]),
                         {"stand": "uebergangen", "zurueck": "https://boese.example/"})  # fmt: skip
    assert antwort.url == liste
    erster.refresh_from_db()
    assert erster.stand == "uebergangen" and erster.bearbeitet_von == "karla"
    # die Liste zeigt alle Umsätze, erledigte bleiben stehen; „offen“ grenzt ein
    assert kasse.get(liste).content.decode().count("Erika Beispiel") == 2
    assert kasse.get(liste + "?stand=offen").content.decode().count("Erika Beispiel") == 1
    assert kasse.get(liste + "?stand=uebergangen").content.decode().count("Erika Beispiel") == 1
    assert kasse.get(liste + "?stand=alle&q=erika").content.decode().count("Erika Beispiel") == 2
    assert "Keine Umsätze gefunden" in kasse.get(liste + "?q=niemand").content.decode()
    kasse.post(reverse("bank:umsatz", args=[erster.pk]), {"stand": "offen"})
    kasse.post(reverse("bank:umsatz", args=[erster.pk]), {"stand": "spende"})  # nicht von Hand
    erster.refresh_from_db()
    assert erster.stand == "offen"


def test_einstellungen_und_umsaetze_bleiben(kasse, bank):
    from apps.core import module

    seite = reverse("bank:einstellungen")
    html = kasse.post(seite, {"tage_zurueck": 120, "nachts_um": 30}).content.decode()
    assert "1 bis 90" in html and "0 bis 23" in html
    assert "löschen nach" not in kasse.get(seite).content.decode()
    kasse.post(seite, {"tage_zurueck": 60, "nachts_um": 3})
    e = BankEinstellungen.laden()
    assert (e.tage_zurueck, e.nachts_um, e.nur_eingaenge) == (60, 3, False)
    # Kontoumsätze werden nie von selbst gelöscht (Finanzmodul, Aufbewahrung)
    alt = timezone.localdate() - dt.timedelta(days=20 * 366)
    for nr, stand in enumerate(("offen", "uebergangen", "spende")):
        Umsatz.objects.create(schluessel=f"s{nr}", datum=alt, betrag=5, stand=stand)
    module.fristen_anwenden()
    assert Umsatz.objects.count() == 3


def test_ohne_dienst_erklaert_die_seite_das(kasse, settings):
    settings.BANK_SCHLUESSEL = ""
    assert "noch nicht eingeschaltet" in kasse.get(reverse("bank:zugang_neu")).content.decode()
    assert "nicht eingeschaltet" in kasse.get(reverse("bank:umsaetze")).content.decode()
    assert ablauf.nachts() == 0


def test_auskunft_nennt_den_zugang_ohne_pin(kasse, bank, pdf_text):
    from apps.konten import auskunft

    zugang = _eingerichtet(kasse, bank)
    ablauf.pin_speichern(zugang, PIN)
    antwort = HttpResponse(auskunft.mitarbeiter_pdf(kasse.benutzer), "application/pdf")
    text = pdf_text(antwort)
    assert "Bankzugang für Kontoumsätze" in text and "Musterbank" in text
    assert "PIN verschlüsselt gespeichert" in text and PIN not in text


# --- Als Spende übernehmen (ADR 0188) ------------------------------------------------------------


@pytest.fixture
def eingang(kasse, bank, recht_geben):
    recht_geben(rollen.BUERO, "spenden.erfassen", "spenden.sehen", "adressen.bearbeiten")
    zugang = _eingerichtet(kasse, bank)
    bank.umsaetze = {"2": [UMSAETZE["2"][0]]}
    ablauf.abrufen(zugang, "karla", PIN)
    ablauf.fortschreiben(zugang)
    return Umsatz.objects.get()


def _adresse(**werte):
    from apps.adressen.models import Adresse

    return Adresse.objects.create(**({"art": "person", "vorname": "Erika", "nachname": "Beispiel",
                                      "plz": "54321", "ort": "Beispieldorf"} | werte))  # fmt: skip


def test_als_spende_mit_vorschlag_aus_dem_adressbuch(kasse, eingang):
    from apps.spenden.models import Spende

    erika = _adresse()
    _adresse(vorname="Max", nachname="Muster")
    seite = reverse("bank:spende", args=[eingang.pk])
    assert seite in kasse.get(reverse("bank:umsaetze")).content.decode()
    html = kasse.get(seite).content.decode()
    assert "Erika Beispiel" in html and "Max Muster" not in html and "50,00 €" in html
    assert "Max Muster" in kasse.get(seite + "?q=muster").content.decode()
    assert "Bitte einen Spender wählen" in kasse.post(seite, {}).content.decode()
    antwort = kasse.post(seite, {"adresse": erika.pk})
    assert antwort.url == reverse("bank:umsaetze")
    spende = Spende.objects.get()
    assert (spende.adresse, spende.betrag, spende.datum, spende.art, spende.zahlungsweg) == (
        erika, Decimal("50.00"), dt.date(2026, 11, 12), "geld", "Überweisung")  # fmt: skip
    assert spende.zweck == "Spende" and spende.eingetragen_von == "karla"
    eingang.refresh_from_db()
    assert eingang.stand == "spende" and eingang.spende == spende
    # erledigt: nicht noch einmal, und nicht mehr von Hand umzustellen
    kasse.post(seite, {"adresse": erika.pk})
    kasse.post(reverse("bank:umsatz", args=[eingang.pk]), {"stand": "offen"})
    eingang.refresh_from_db()
    assert Spende.objects.count() == 1 and eingang.stand == "spende"
    html = kasse.get(reverse("bank:umsaetze") + "?stand=spende").content.decode()
    assert reverse("adressen:adresse", args=[erika.pk]) in html and seite not in html


def test_vorhandene_spende_wird_zugeordnet_statt_doppelt_angelegt(kasse, eingang):
    from apps.spenden.models import Spende

    erika = _adresse()
    # dieselbe Spende kam schon über ein anderes Programm herein, zwei Tage später gebucht
    vorhanden = Spende.objects.create(adresse=erika, datum=dt.date(2026, 11, 14), betrag=50,
                                      belegnummer="000123", fremdbeleg="offen")  # fmt: skip
    Spende.objects.create(adresse=erika, datum=dt.date(2026, 11, 14), betrag=20)  # anderer Betrag
    seite = reverse("bank:spende", args=[eingang.pk])
    html = kasse.post(seite, {"adresse": erika.pk}).content.decode()
    assert "gibt es vermutlich schon" in html and "Beleg 000123" in html
    assert Spende.objects.count() == 2
    kasse.post(seite, {"aktion": "zuordnen", "spende": vorhanden.pk})
    eingang.refresh_from_db()
    assert eingang.spende == vorhanden and Spende.objects.count() == 2
    assert vorhanden.kontoumsaetze.count() == 1


def test_trotzdem_neu_und_spende_nur_einmal_zuordnen(kasse, eingang):
    from apps.bank import spenden as bankspenden
    from apps.spenden.models import Spende

    erika = _adresse()
    vorhanden = Spende.objects.create(adresse=erika, datum=eingang.datum, betrag=50)
    seite = reverse("bank:spende", args=[eingang.pk])
    kasse.post(seite, {"adresse": erika.pk, "trotzdem": "1"})
    assert Spende.objects.count() == 2
    # ein zweiter Umsatz kann der schon zugeordneten Spende nicht auch noch zugeordnet werden
    zweiter = Umsatz.objects.create(schluessel="zwei", datum=eingang.datum, betrag=50, name="E")
    neue = Spende.objects.exclude(pk=vorhanden.pk).get()
    with pytest.raises(ablauf.BankFehler):
        bankspenden.zuordnen(zweiter, neue, "karla")
    with pytest.raises(ablauf.BankFehler):
        bankspenden.zuordnen(zweiter, Spende.objects.create(adresse=erika, datum=eingang.datum,
                                                            betrag=7), "karla")  # fmt: skip
    assert bankspenden.aehnliche(zweiter, erika) == [vorhanden]


def test_neuer_spender_aus_dem_umsatz(kasse, eingang, recht_nehmen):
    from apps.adressen.models import Adresse
    from apps.bank import spenden as bankspenden
    from apps.spenden.models import Spende

    seite = reverse("bank:spende", args=[eingang.pk])
    html = kasse.get(seite).content.decode()
    assert "niemand mit diesem Namen" in html and 'value="Beispiel"' in html
    html = kasse.post(seite, {"aktion": "neu", "art": "person"}).content.decode()
    assert "Bitte einen Namen eintragen" in html and not Adresse.objects.exists()
    kasse.post(seite, {"aktion": "neu", "art": "person", "vorname": "Erika",
                       "nachname": "Beispiel", "plz": "54321", "ort": "Beispieldorf"})  # fmt: skip
    adresse = Adresse.objects.get()
    assert Spende.objects.get().adresse == adresse and adresse.nummer
    # „Nachname, Vorname“, wie Banken oft schreiben
    assert bankspenden.namensteile("BEISPIEL, ERIKA") == {
        "art": "person", "vorname": "Erika", "nachname": "Beispiel"}  # fmt: skip
    assert bankspenden.namensteile("ERIKA BEISPIEL")["nachname"] == "Beispiel"
    assert bankspenden.namensteile("Bäckerei Probe GmbH")["organisation"] == "Bäckerei Probe GmbH"
    # ohne das Recht, Adressen anzulegen, gibt es den Abschnitt nicht
    recht_nehmen(rollen.BUERO, "adressen.bearbeiten")
    zweiter = Umsatz.objects.create(schluessel="zwei", datum=eingang.datum, betrag=5, name="X Y")
    seite = reverse("bank:spende", args=[zweiter.pk])
    assert "Neuen Spender anlegen" not in kasse.get(seite).content.decode()
    assert kasse.post(seite, {"aktion": "neu", "art": "person", "nachname": "Y"}).status_code == 403


def test_fruehere_zuordnung_derselben_iban_wird_vorgeschlagen(kasse, eingang):
    from apps.bank import spenden as bankspenden

    firma = _adresse(
        art="organisation", organisation="Bäckerei Probe GmbH", vorname="", nachname=""
    )
    bankspenden.uebernehmen(eingang, firma, "karla")
    # nächster Monat: gleiche IBAN, der Name passt zu niemandem im Adressbuch
    naechster = Umsatz.objects.create(schluessel="dez", datum=dt.date(2026, 12, 12), betrag=50,
                                      name="E. B.", iban=eingang.iban)  # fmt: skip
    assert bankspenden.vorschlaege(naechster) == [firma]


def test_nur_eingaenge_und_nur_mit_recht(kasse, eingang, recht_nehmen):
    from apps.spenden.models import Spende

    erika = _adresse()
    ausgang = Umsatz.objects.create(schluessel="aus", datum=eingang.datum, betrag=-5, name="X")
    antwort = kasse.post(reverse("bank:spende", args=[ausgang.pk]), {"adresse": erika.pk})
    assert antwort.url == reverse("bank:umsaetze") and not Spende.objects.exists()
    recht_nehmen(rollen.BUERO, "spenden.erfassen")
    seite = reverse("bank:spende", args=[eingang.pk])
    assert kasse.get(seite).status_code == 403
    assert kasse.post(seite, {"adresse": erika.pk}).status_code == 403
    assert seite not in kasse.get(reverse("bank:umsaetze")).content.decode()


def test_geloeschte_spende_gibt_den_umsatz_wieder_frei(kasse, eingang):
    from apps.bank import spenden as bankspenden

    spende = bankspenden.uebernehmen(eingang, _adresse(), "karla")
    spende.delete()
    eingang.refresh_from_db()
    assert eingang.stand == "spende" and eingang.spende is None
    html = kasse.get(reverse("bank:umsaetze") + "?stand=spende").content.decode()
    assert (
        "Spende inzwischen gelöscht" in html and reverse("bank:spende", args=[eingang.pk]) in html
    )
    kasse.post(reverse("bank:umsatz", args=[eingang.pk]), {"stand": "offen"})
    eingang.refresh_from_db()
    assert eingang.stand == "offen"


# --- Bank-Dienst aus der Oberfläche einrichten --------- -----------------------------------------


def test_dienst_aus_der_oberflaeche_schalten(kasse, admin, anmelden, settings, tmp_path):
    from django.test import Client

    admin_client = anmelden(Client(), admin)
    settings.BETRIEB_ORDNER = tmp_path
    settings.BANK_SCHLUESSEL = ""
    seite = reverse("bank:einstellungen")
    zeit = timezone.localtime().strftime("%Y-%m-%dT%H:%M:%S%z")
    # ohne das Recht zum Aktualisieren: kein Knopf, kein Auftrag
    html = kasse.get(seite).content.decode()
    assert "Noch nicht eingerichtet" in html and 'value="an"' not in html
    assert kasse.post(seite, {"dienst": "an"}).status_code == 403
    # Admin ohne laufenden Update-Dienst: Hinweis auf den Befehl
    assert "sudo ./betrieb bank" in admin_client.get(seite).content.decode()
    (tmp_path / "lebenszeichen.txt").write_text(f"zeit={zeit}\n")
    assert 'value="an"' in admin_client.get(seite).content.decode()
    admin_client.post(seite, {"dienst": "an"})
    assert (tmp_path / "dienst_auftrag.txt").read_text().startswith("dienst=bank\naktion=an\n")
    html = admin_client.get(seite).content.decode()
    assert "wird gerade eingerichtet" in html and 'value="an"' not in html
    # eingerichtet: kein Knopf mehr; ausgeschaltet wird das Modul unter „Tafel und Module“
    (tmp_path / "dienst_auftrag.txt").unlink()
    settings.BANK_SCHLUESSEL = "ein-langer-schluessel-nur-im-test"
    html = admin_client.get(seite).content.decode()
    assert "Eingerichtet." in html and 'name="dienst"' not in html
    admin_client.post(seite, {"dienst": "aus"})
    assert not (tmp_path / "dienst_auftrag.txt").exists()
    # die Einstellungen selbst speichern weiter wie bisher
    kasse.post(seite, {"tage_zurueck": 45, "nachts_um": 4})
    assert BankEinstellungen.laden().tage_zurueck == 45


def test_seite_zeigt_was_gerade_laeuft_und_das_ergebnis(kasse, bank):
    _nur_eingaenge()
    zugang = _eingerichtet(kasse, bank)
    seite = reverse("bank:zugang", args=[zugang.pk])
    stand = reverse("bank:zugang_stand", args=[zugang.pk])
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN})
    # der Abruf läuft noch: Schritt, Dauer und Abbrechen sind zu sehen, die Anzeige lädt nach
    bank.setzen(zugang.kennung, stand="laeuft", art="abrufen", schritt="Hole Umsätze …",
                verlauf=["17:14:02  Starte …", "17:14:05  Hole Umsätze …"])  # fmt: skip
    Abruf.objects.update(gestartet_am=timezone.now() - dt.timedelta(seconds=75))
    html = kasse.get(seite).content.decode()
    assert "spricht gerade mit der Bank" in html and "Hole Umsätze …" in html
    assert "läuft seit 1 min" in html and "Abbrechen" in html and "every 2s" in html
    assert "länger als üblich" not in html
    assert 'class="bank-konsole"' in html and "17:14:02  Starte …" in html
    Abruf.objects.update(gestartet_am=timezone.now() - dt.timedelta(minutes=5))
    assert "länger als üblich" in kasse.get(stand).content.decode()
    # fertig: das Nachladen meldet das Ergebnis und erneuert auch die Liste der Abrufe
    bank.setzen(zugang.kennung, stand="fertig", art="abrufen",
                ergebnis={"umsaetze": bank.umsaetze})  # fmt: skip
    html = kasse.get(stand).content.decode()
    assert "2 neue Umsätze" in html and "Zu den Kontoumsätzen" in html
    assert 'id="bank-abrufe" hx-swap-oob="true"' in html and "eingelesen" in html
    assert "every 2s" not in html and "spricht gerade" not in html
    # abgebrochen und fehlgeschlagen stehen ebenfalls da
    Abruf.objects.update(stand="abgebrochen")
    assert "wurde abgebrochen" in kasse.get(seite).content.decode()
    Abruf.objects.update(stand="fehler", meldung="Die Bank antwortet nicht.")
    assert "fehlgeschlagen: Die Bank antwortet nicht." in kasse.get(seite).content.decode()


# --- Umsatzliste: suchen, eingrenzen, exportieren, Zuordnung ändern ------------------------------


@pytest.fixture
def buchungen():
    heute = timezone.localdate()
    werte = [
        ("a", heute, "50.00", "Erika Beispiel", "Spende November"),
        ("b", heute - dt.timedelta(days=40), "120.50", "Max Probe", "Jahresspende"),
        ("c", heute - dt.timedelta(days=10), "-89.90", "Stadtwerke Musterstadt", "Abschlag"),
    ]
    return [Umsatz.objects.create(schluessel=s, datum=d, betrag=Decimal(b), name=n, zweck=z,
                                  iban="DE89370400440532013000", konto_name="Girokonto")
            for s, d, b, n, z in werte]  # fmt: skip


def _namen(antwort):
    return sorted(u.name for u in antwort.context["seite"])


def test_umsaetze_suchen_eingrenzen_und_exportieren(kasse, buchungen):
    seite = reverse("bank:umsaetze")
    heute = timezone.localdate()
    alle = {"stand": "alle"}
    assert len(_namen(kasse.get(seite, alle))) == 3
    # Betrag: mit Komma, ohne Nachkommastellen, auch die Abbuchung ohne Minus
    assert _namen(kasse.get(seite, alle | {"q": "120,50"})) == ["Max Probe"]
    assert _namen(kasse.get(seite, alle | {"q": "50"})) == ["Erika Beispiel"]
    assert _namen(kasse.get(seite, alle | {"q": "89,90"})) == ["Stadtwerke Musterstadt"]
    # Auftraggeber und Verwendungszweck, mehrere Wörter müssen alle vorkommen
    assert _namen(kasse.get(seite, alle | {"q": "probe jahresspende"})) == ["Max Probe"]
    assert _namen(kasse.get(seite, alle | {"q": "probe november"})) == []
    # Zeitraum und Richtung
    von = (heute - dt.timedelta(days=15)).isoformat()
    antwort = kasse.get(seite, alle | {"von": von, "bis": heute.isoformat()})
    assert _namen(antwort) == ["Erika Beispiel", "Stadtwerke Musterstadt"]
    assert _namen(kasse.get(seite, alle | {"richtung": "aus"})) == ["Stadtwerke Musterstadt"]
    html = kasse.get(seite, alle).content.decode()
    assert "Eingänge 170,50" in html and "Ausgänge -89,90" in html
    # CSV: genau die gefilterten Zeilen, mit allen Angaben
    antwort = kasse.get(seite, alle | {"richtung": "ein", "export": "csv"})
    assert antwort["Content-Type"].startswith("text/csv")
    zeilen = antwort.content.decode("utf-8-sig").splitlines()
    assert zeilen[0].startswith("Datum;Konto;Auftraggeber / Empfänger;IBAN;Verwendungszweck;Betrag")
    assert len(zeilen) == 3 and "Erika Beispiel" in zeilen[1] and ";50,00;" in zeilen[1]


def test_zuordnung_nachtraeglich_aendern(kasse, buchungen, recht_geben):
    from apps.core.models import PapierkorbEintrag

    recht_geben(rollen.BUERO, "spenden.erfassen", "adressen.sehen")
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    max_ = Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    u = buchungen[0]
    u.zweck = "Spende " + "x" * 300
    u.save()
    bankspenden.uebernehmen(u, max_, "karla")  # versehentlich dem Falschen zugeordnet
    spende = Spende.objects.get()
    assert len(spende.zweck) == 200 and spende.zweck.endswith("…")  # vollständig am Umsatz
    liste = kasse.get(reverse("bank:umsaetze"), {"stand": "spende"}).content.decode()
    assert "Zuordnung ändern" not in liste  # steht auf der Seite „ändern“, kein eigener Knopf
    assert reverse("bank:umsatz_aendern", args=[u.pk]) in liste
    aendern = reverse("bank:umsatz_aendern", args=[u.pk])
    assert "Falscher Spender" in kasse.get(aendern).content.decode()
    seite = reverse("bank:loesen", args=[u.pk])
    assert kasse.get(seite).url == aendern + "#zuordnung"
    # falscher Spender: Spende in den Papierkorb, weiter zur Wahl des richtigen
    antwort = kasse.post(seite, {"aktion": "loeschen", "weiter": "neu"})
    assert antwort.url == reverse("bank:spende", args=[u.pk])
    u.refresh_from_db()
    assert u.stand == "offen" and u.spende_id is None and not Spende.objects.exists()
    assert PapierkorbEintrag.objects.filter(art="Spende").exists()
    bankspenden.uebernehmen(u, erika, "karla")
    # nur lösen: die Spende bleibt
    kasse.post(seite, {"aktion": "loesen"})
    u.refresh_from_db()
    assert u.stand == "offen" and Spende.objects.filter(adresse=erika).count() == 1
    # ohne Zuordnung gibt es nichts zu ändern
    assert kasse.get(seite).status_code == 302


def test_bestaetigte_spende_wird_nicht_geloescht(kasse, buchungen, recht_geben, admin):
    from apps.spenden.models import Zuwendungsbestaetigung

    recht_geben(rollen.BUERO, "spenden.erfassen")
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    u = buchungen[0]
    spende = bankspenden.uebernehmen(u, erika, "karla")
    spende.bestaetigung = Zuwendungsbestaetigung.objects.create(
        nummer=1, art="geld", adresse=erika, ausgestellt_am=timezone.localdate(), betrag=50
    )
    spende.save()
    seite = reverse("bank:loesen", args=[u.pk])
    aendern = reverse("bank:umsatz_aendern", args=[u.pk])
    assert "Zuwendungsbestätigung Nr. 1" in kasse.get(aendern).content.decode()
    html = kasse.post(seite, {"aktion": "loeschen"}, follow=True).content.decode()
    assert "zuerst die Bestätigung stornieren" in html
    u.refresh_from_db()
    assert u.stand == "spende" and Spende.objects.count() == 1


# --- Spenden erkennen: IBAN, „hat schon gespendet“, Anschrift im Verwendungszweck -----------------


def test_anschrift_im_verwendungszweck():
    lesen = bankspenden.anschrift_im_zweck
    assert lesen("Spende Erika Beispiel Musterweg 12a 12345 Musterstadt") == {
        "strasse": "Musterweg 12a", "plz": "12345", "ort": "Musterstadt"}  # fmt: skip
    assert lesen("SPENDE BITTE QUITTUNG AN HAUPTSTR. 5 54321 BEISPIELDORF DANKE") == {
        "strasse": "Hauptstr. 5", "plz": "54321", "ort": "Beispieldorf"}  # fmt: skip
    assert (
        lesen("Bescheinigung an: Am Markt 3, 54321 Bad Beispiel bitte")["strasse"] == "Am Markt 3"
    )
    assert lesen("Spende November") is None and lesen("Rechnung 12345 vom 3.11.") is None
    # mit Kommas getrennt: der Abschnitt vor der PLZ ist die Straße, vollständig
    assert lesen("Spende 2026, Erika Beispiel, Erstes Musterfeld 3, 12345 Musterstadt") == {
        "strasse": "Erstes Musterfeld 3", "plz": "12345", "ort": "Musterstadt"}  # fmt: skip
    # ohne Kommas: Vorsätze wie „Erstes“, „Alte“, „Zum“ gehören zum Straßennamen, Namen nicht
    assert lesen("Spende Erstes Musterfeld 3 12345 Musterstadt")["strasse"] == "Erstes Musterfeld 3"
    assert lesen("Erika Beispiel Zum Mustertal 9 12345 Musterstadt")["strasse"] == "Zum Mustertal 9"
    assert lesen("Erika Beispiel Musterfeld 3 12345 Musterstadt")["strasse"] == "Musterfeld 3"
    a = Adresse(strasse="Musterweg 12 a", plz="12345", ort="Musterstadt")
    gleich = {"strasse": "Musterweg 12A", "plz": "12345", "ort": "Musterstadt"}
    assert not bankspenden.anschrift_weicht_ab(a, gleich)
    assert not bankspenden.anschrift_weicht_ab(a, None)
    assert bankspenden.anschrift_weicht_ab(a, gleich | {"plz": "54321"})
    assert bankspenden.anschrift_weicht_ab(a, gleich | {"strasse": "Hauptstr. 5"})
    a.strasse = "Hauptstraße 5"
    assert not bankspenden.anschrift_weicht_ab(a, gleich | {"strasse": "Hauptstr. 5"})
    # dieselbe Straße, einmal mit, einmal ohne Vorsatz: keine Rückfrage
    a.strasse = "Musterfeld 3"
    assert not bankspenden.anschrift_weicht_ab(a, gleich | {"strasse": "Erstes Musterfeld 3"})
    a.strasse = "Erstes Musterfeld 3"
    assert not bankspenden.anschrift_weicht_ab(a, gleich | {"strasse": "Musterfeld 3"})
    assert bankspenden.anschrift_weicht_ab(a, gleich | {"strasse": "Zweites Musterfeld 3"})


def test_vorschlag_ueber_iban_und_vermutliche_spenden(kasse, buchungen, recht_geben):
    from apps.adressen.models import Bankverbindung

    recht_geben(rollen.BUERO, "spenden.erfassen")
    erika, max_, werke = buchungen
    # Eine IBAN im Adressbuch, die anders heißt als der Auftraggeber (Konto des Ehemanns)
    kontoinhaber = Adresse.objects.create(art="person", vorname="Horst", nachname="Anders")
    Bankverbindung.objects.create(adresse=kontoinhaber, iban="DE89 3704 0044 0532 0130 00")
    namensgleich = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    vorschlaege = bankspenden.vorschlaege(erika)
    assert [a.pk for a in vorschlaege] == [kontoinhaber.pk, namensgleich.pk]
    assert vorschlaege[0].grund == "gleiche IBAN im Adressbuch"
    assert vorschlaege[0].spenden_bisher == 0
    html = kasse.get(reverse("bank:spende", args=[erika.pk])).content.decode()
    assert "gleiche IBAN im Adressbuch" in html and "noch keine Spende" in html
    # „vermutlich Spende“: das Wort im Zweck – die IBAN allein genügt nicht
    werke.betrag, werke.zweck = Decimal("12.00"), "Gutschrift Jahresabrechnung"
    werke.save()
    liste = bankspenden.mit_vermutung(Umsatz.objects.all())
    assert {u.name: u.vermutlich for u in liste} == {
        "Erika Beispiel": True, "Max Probe": True, "Stadtwerke Musterstadt": False}  # fmt: skip
    # hat von diesem Konto schon jemand gespendet, gilt auch die Gutschrift als vermutliche Spende
    bankspenden.uebernehmen(erika, kontoinhaber, "karla")
    liste = {u.name: u for u in bankspenden.mit_vermutung(Umsatz.objects.all())}
    assert liste["Stadtwerke Musterstadt"].vermutlich and liste["Max Probe"].schon_gespendet
    antwort = kasse.get(reverse("bank:umsaetze"), {"stand": "offen"})
    assert "vermutlich Spende" in antwort.content.decode()
    assert "von diesem Konto wurde schon gespendet" in antwort.content.decode()
    max_.zweck = "Beitrag"
    max_.iban = ""
    max_.save()
    antwort = kasse.get(reverse("bank:umsaetze"), {"stand": "alle", "vermutlich": "1"})
    assert "Max Probe" not in _namen(antwort)
    # eine Abbuchung ist nie eine vermutliche Spende
    werke.betrag = Decimal("-12.00")
    werke.save()
    assert not bankspenden.mit_vermutung(Umsatz.objects.filter(pk=werke.pk)).get().vermutlich


def test_andere_anschrift_im_zweck_fragt_nach(kasse, buchungen, recht_geben):
    recht_geben(rollen.BUERO, "spenden.erfassen", "adressen.bearbeiten")
    u = buchungen[0]
    u.zweck = "Spende, Bescheinigung an Neuweg 7 54321 Beispieldorf"
    u.save()
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                                   strasse="Altweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    seite = reverse("bank:spende", args=[u.pk])
    html = kasse.post(seite, {"adresse": erika.pk}).content.decode()
    assert "andere Anschrift als im Adressbuch" in html and 'value="Neuweg 7"' in html
    assert not Spende.objects.exists()  # erst entscheiden
    # übernehmen, dabei berichtigt
    kasse.post(seite, {"adresse": erika.pk, "anschrift": "uebernehmen", "strasse": "Neuweg 7a",
                       "plz": "54321", "ort": "Beispieldorf"})  # fmt: skip
    erika.refresh_from_db()
    assert (erika.strasse, erika.plz, erika.ort) == ("Neuweg 7a", "54321", "Beispieldorf")
    assert Spende.objects.get().adresse == erika
    # behalten: die Anschrift bleibt
    bankspenden.loesen(u, kasse.benutzer, spende_loeschen=True)
    erika.strasse, erika.plz = "Altweg 1", "12345"
    erika.save()
    kasse.post(seite, {"adresse": erika.pk, "anschrift": "behalten"})
    erika.refresh_from_db()
    assert erika.strasse == "Altweg 1" and Spende.objects.count() == 1


# --- Sammellastschrift auf die Spenden-Abos aufteilen (ADR 0192) ----------------------------------


@pytest.fixture
def abos():
    """Drei monatliche Abos (10 + 15 + 25 €), ein jährliches (120 €), eines ohne Betrag."""
    from apps.adressen.models import Bankverbindung

    angaben = [("Anna", "Abel", "monat", "10.00"), ("Bert", "Bauer", "monat", "15.00"),
               ("Cora", "Conrad", "monat", "25.00"), ("Dora", "Dreher", "jahr", "120.00"),
               ("Emil", "Ohne", "", None)]  # fmt: skip
    liste = {}
    for vorname, nachname, abo, betrag in angaben:
        a = Adresse.objects.create(art="person", vorname=vorname, nachname=nachname)
        liste[nachname] = Bankverbindung.objects.create(
            adresse=a, abo=abo, abo_betrag=Decimal(betrag) if betrag else None)  # fmt: skip
    return liste


def _lastschrift(betrag, zweck=None, schluessel="sammel"):
    # Einzug und Buchung am selben Tag; sonst gälte der Monat des Einzugsdatums im Verwendungszweck
    if zweck is None:
        zweck = f"DATUM {timezone.localdate():%d.%m.%Y}, 11.27 UHR ANZAHL 3"
    return Umsatz.objects.create(schluessel=schluessel, datum=timezone.localdate(),
                                 betrag=Decimal(betrag), name="", zweck=zweck)  # fmt: skip


def test_sammellastschrift_vorschlag(abos):
    from apps.bank import sammel

    liste = sammel.abos()
    assert [b.adresse.nachname for b in liste] == ["Abel", "Bauer", "Conrad", "Dreher"]
    u = _lastschrift("50.00")
    assert sammel.anzahl(u) == 3
    v = sammel.vorschlagen(u, liste)
    assert v.passt and v.gewaehlt == {str(abos[n].pk) for n in ("Abel", "Bauer", "Conrad")}
    # im Monat, in dem auch das jährliche Abo fällig ist
    jahr = _lastschrift("170.00", "DATUM 02.01.2027 ANZAHL 4", "s2")
    assert sammel.vorschlagen(jahr, liste).gewaehlt == {b.wahl for b in liste}
    # die Summe stimmt, die Anzahl nicht: kein sicherer Vorschlag
    falsch = _lastschrift("50.00", "ANZAHL 2", "s3")
    assert not sammel.vorschlagen(falsch, liste).passt
    # kein „ANZAHL“ und keine Abbuchung
    assert sammel.anzahl(_lastschrift("50.00", "Spende", "s4")) is None
    assert sammel.anzahl(_lastschrift("-50.00", "ANZAHL 3", "s5")) is None


def _einzug(datum, zweck, betrag="50.00", schluessel="einzug"):
    return Umsatz.objects.create(schluessel=schluessel, datum=datum, betrag=Decimal(betrag),
                                 name="", zweck=zweck)  # fmt: skip


def test_sammellastschrift_zaehlt_im_monat_des_einzugs(db):
    """Der Einzug vom 27.02. wird erst am 03.03. gebucht: Es gelten die Abos vom Februar."""
    from apps.adressen.models import AdressEinstellungen
    from apps.bank import sammel

    u = _einzug(dt.date(2025, 3, 3), "DATUM 27.02.2025, 15.01 UHR ANZAHL 70")
    assert sammel.einzugsmonat(u) == dt.date(2025, 2, 1)
    assert sammel.monate(u) == [dt.date(2025, 3, 1), dt.date(2025, 2, 1), dt.date(2025, 1, 1)]
    # im selben Monat gebucht
    gleich = _einzug(dt.date(2025, 2, 28), "DATUM 27.02.2025 ANZAHL 70", schluessel="e2")
    assert sammel.einzugsmonat(gleich) == dt.date(2025, 2, 1)
    # ein Datum, das nicht zum Einzug passen kann (nach der Buchung, lange davor, kein Datum)
    for nr, zweck in enumerate(("DATUM 27.04.2025 ANZAHL 3", "DATUM 27.02.2024 ANZAHL 3",
                                "DATUM 31.02.2025 ANZAHL 3", "ANZAHL 3")):  # fmt: skip
        assert sammel.einzugsmonat(_einzug(dt.date(2025, 3, 3), zweck, schluessel=f"x{nr}")) == (
            dt.date(2025, 3, 1))  # fmt: skip
    # ohne Datum im Verwendungszweck: vor dem Abbuchungstag der Tafel gebucht → Vormonat
    einstellungen = AdressEinstellungen.laden()
    einstellungen.abo_einzugstag = 27
    einstellungen.save()
    ohne = _einzug(dt.date(2025, 1, 2), "ANZAHL 3", schluessel="o1")
    assert sammel.einzugsmonat(ohne) == dt.date(2024, 12, 1)
    spaet = _einzug(dt.date(2025, 1, 28), "ANZAHL 3", schluessel="o2")
    assert sammel.einzugsmonat(spaet) == dt.date(2025, 1, 1)
    # gewählter Monat: nur einer, der zur Wahl steht
    assert sammel.monat_lesen(u, "2025-01") == dt.date(2025, 1, 1)
    assert sammel.monat_lesen(u, "2024-06") == dt.date(2025, 2, 1)
    assert sammel.monat_lesen(u, None) == dt.date(2025, 2, 1)


def test_sammellastschrift_bietet_die_abos_des_einzugsmonats(admin, anmelden):
    """Im Februar endet ein Abo, im März beginnt eines: Der Einzug vom 27.02., gebucht am 03.03.,
    bietet den Februar an und teilt mit dessen Beträgen auf; der Monat lässt sich umstellen."""
    from apps.adressen.models import Bankverbindung
    from apps.bank import sammel

    def abo(nachname, betrag, **felder):
        a = Adresse.objects.create(art="person", vorname="Erika", nachname=nachname)
        return Bankverbindung.objects.create(adresse=a, abo="monat", abo_betrag=Decimal(betrag),
                                             **felder)  # fmt: skip

    bleibt = abo("Bleibt", "10.00")
    endet = abo("Endet", "10.00", abo_letzte_zahlung=dt.date(2025, 2, 27))
    neu = abo("Neu", "50.00", abo_erste_zahlung=dt.date(2025, 3, 27))
    u = _einzug(dt.date(2025, 3, 3), "DATUM 27.02.2025, 15.01 UHR ANZAHL 2", betrag="20.00")
    from django.test import Client

    client = anmelden(Client(), admin)
    adresse = reverse("bank:sammellastschrift", args=[u.pk])
    antwort = client.get(adresse)
    assert antwort.context["monat"] == dt.date(2025, 2, 1)
    assert {b.pk for b in antwort.context["abos"]} == {bleibt.pk, endet.pk}
    assert antwort.context["gewaehlt"] == {str(bleibt.pk), str(endet.pk)}
    assert antwort.context["differenz"] == 0
    assert "Der Einzug gehört zum Februar 2025" in antwort.content.decode()
    # auf März umstellen: der Stand des März, die alten Haken zählen nicht mehr
    antwort = client.post(adresse, {"monat": "2025-03", "monat_vorher": "2025-02",
                                    "abo": [str(bleibt.pk), str(endet.pk)]})  # fmt: skip
    assert antwort.context["monat"] == dt.date(2025, 3, 1)
    assert {b.pk for b in antwort.context["abos"]} == {bleibt.pk, neu.pk}
    assert antwort.context["gewaehlt"] == {str(bleibt.pk), str(neu.pk)}
    assert "Der Einzug gehört zum" not in antwort.content.decode()
    # aufteilen mit dem Februar
    antwort = client.post(adresse, {"monat": "2025-02", "monat_vorher": "2025-02",
                                    "aktion": "aufteilen",
                                    "rhythmus": "monat", "rhythmus_vorher": "monat",
                                    "abo": [str(bleibt.pk), str(endet.pk)]})  # fmt: skip
    assert antwort.status_code == 302
    spenden = Spende.objects.order_by("adresse__nachname")
    assert [(s.adresse.nachname, s.datum) for s in spenden] == [
        ("Bleibt", dt.date(2025, 3, 3)), ("Endet", dt.date(2025, 3, 3))]  # fmt: skip
    assert sammel.einzugsmonat(u) == dt.date(2025, 2, 1)


def test_sammellastschrift_mit_zwei_abos_einer_adresse(abos):
    """Monatlich und jährlich zugleich (aus einer Dauerspender-Liste): zwei Zeilen mit eigenem
    Haken, je angehakter Zeile eine Spende – auch bei gleich hohen Beträgen nie dieselbe."""
    from apps.adressen.models import AboAbschnitt, AboZeitraum
    from apps.bank import sammel
    from apps.spenden.models import Spende

    heute = timezone.localdate()
    von, bis = heute.replace(month=1, day=1), heute.replace(month=12, day=31)
    AboZeitraum.objects.create(von=von, bis=bis)
    abel = abos["Abel"]
    for rhythmus in ("monat", "jahr"):
        AboAbschnitt.objects.create(bankverbindung=abel, von=von, bis=bis, rhythmus=rhythmus,
                                    betrag=Decimal("10.00"))  # fmt: skip
    liste = sammel.abos()
    assert [(b.wahl, b.abo) for b in liste] == [
        (str(abel.pk), "monat"),
        (f"{abel.pk}-jahr", "jahr"),
    ]
    u = _lastschrift("20.00", "ANZAHL 2")
    v = sammel.vorschlagen(u, liste)
    assert v.passt and v.gewaehlt == {str(abel.pk), f"{abel.pk}-jahr"}
    assert sammel.summe(liste, {f"{abel.pk}-jahr"}) == Decimal("10.00")
    assert sammel.aufteilen(u, v.gewaehlt, "Test") == (2, 0)
    assert Spende.objects.filter(adresse=abel.adresse, betrag=Decimal("10.00")).count() == 2
    assert u.teile.count() == 2 and len({t.spende_id for t in u.teile.all()}) == 2


def test_sammellastschrift_ohne_gekuendigte_abos(abos):
    """Ein Abo mit letzter Zahlung vor dem Monat des Eingangs ist nicht mehr dabei."""
    import datetime as dt

    from apps.bank import sammel

    heute = timezone.localdate()
    abos["Conrad"].abo_letzte_zahlung = heute.replace(day=1) - dt.timedelta(days=1)
    abos["Conrad"].save()
    v = sammel.vorschlagen(_lastschrift("25.00", "ANZAHL 2"), sammel.abos())
    assert v.passt and v.gewaehlt == {str(abos[n].pk) for n in ("Abel", "Bauer")}


def test_sammellastschrift_beendetes_abo_steht_nicht_zur_wahl(abos):
    """Ein beendetes Abo wird nur bis zum Monat der letzten Zahlung angeboten."""
    import datetime as dt

    import pytest

    from apps.bank import sammel
    from apps.bank.dienst import BankFehler

    abos["Conrad"].abo_letzte_zahlung = dt.date(2026, 4, 27)
    abos["Conrad"].save()
    april = {b.adresse.nachname for b in sammel.abos(dt.date(2026, 4, 27))}
    oktober = {b.adresse.nachname for b in sammel.abos(dt.date(2026, 10, 27))}
    anfang = {b.adresse.nachname for b in sammel.abos(dt.date(2026, 4, 2))}
    assert "Conrad" in april and "Conrad" in anfang
    assert "Conrad" not in oktober and {"Abel", "Bauer"} <= oktober
    assert "Conrad" not in {b.adresse.nachname for b in sammel.abos(dt.date(2026, 5, 2))}
    # auch von Hand angehakt wird es für einen späteren Monat nicht mehr aufgeteilt
    u = _lastschrift("50.00", schluessel="s20")
    u.datum = dt.date(2026, 10, 27)
    u.save()
    with pytest.raises(BankFehler):
        sammel.aufteilen(u, {str(abos[n].pk) for n in ("Abel", "Bauer", "Conrad")}, "Test")
    assert not u.teile.exists()
    # im Monat der letzten Zahlung geht es noch
    u.datum = dt.date(2026, 4, 27)
    u.save()
    neu, _ = sammel.aufteilen(u, {str(abos[n].pk) for n in ("Abel", "Bauer", "Conrad")}, "Test")
    assert neu == 3


def test_sammellastschrift_mit_neuem_betrag(abos, admin_client):
    """Ab dem Monat des Stichtags rechnet die Aufteilung mit dem neuen Betrag."""
    import datetime as dt

    from apps.bank import sammel

    heute = timezone.localdate()
    abos["Conrad"].abo_betrag_neu = Decimal("30.00")
    abos["Conrad"].abo_betrag_ab = heute.replace(day=1)
    abos["Conrad"].save()
    v = sammel.vorschlagen(_lastschrift("55.00"), sammel.abos(heute))
    assert v.passt and v.gewaehlt == {str(abos[n].pk) for n in ("Abel", "Bauer", "Conrad")}
    # im Monat davor noch der bisherige Betrag
    frueher = heute.replace(day=1) - dt.timedelta(days=1)
    assert sammel.vorschlagen(_lastschrift("50.00", schluessel="s9"), sammel.abos(frueher)).passt
    u = _lastschrift("55.00", schluessel="s10")
    neu, _ = sammel.aufteilen(u, {str(abos[n].pk) for n in ("Abel", "Bauer", "Conrad")}, "Test")
    assert neu == 3
    assert u.teile.get(spende__adresse=abos["Conrad"].adresse).betrag == Decimal("30.00")


def test_sammellastschrift_aufteilen_und_zuruecknehmen(admin, anmelden, abos, kasse, recht_geben):
    from django.test import Client

    from apps.bank.models import Sammelteil
    from apps.core.models import PapierkorbEintrag

    chefin = anmelden(Client(), admin)
    u = _lastschrift("50.00")
    seite = reverse("bank:sammellastschrift", args=[u.pk])
    # ohne das Recht auf die Bankdaten: kein Knopf, keine Seite
    recht_geben(rollen.BUERO, "spenden.erfassen")
    liste = kasse.get(reverse("bank:umsaetze")).content.decode()
    assert "Auf Spenden-Abos aufteilen" not in liste and kasse.get(seite).status_code == 403
    assert "Auf Spenden-Abos aufteilen" in chefin.get(reverse("bank:umsaetze")).content.decode()
    html = chefin.get(seite).content.decode()
    assert "ergeben genau diesen Betrag" in html and "stimmt genau" in html
    # 4 Abos, angehakt die 3 monatlichen und der Rhythmus „monatlich“
    assert html.count('name="abo" value') == 4 and html.count("checked") == 4
    # Cora hatte die Spende schon (aus einem anderen Programm): zuordnen, nicht doppelt anlegen
    cora = abos["Conrad"].adresse
    vorhanden = Spende.objects.create(art="geld", adresse=cora, datum=u.datum,
                                      betrag=Decimal("25.00"), fremdbeleg="versendet")  # fmt: skip
    drei = [abos[n].pk for n in ("Abel", "Bauer", "Conrad")]
    # zu wenig angehakt: nichts passiert, die Seite nennt den Unterschied
    html = chefin.post(seite, {"aktion": "pruefen", "abo": drei[:2]}).content.decode()
    assert "25,00 € Unterschied" in html
    html = chefin.post(seite, {"aktion": "aufteilen", "abo": drei[:2]}).content.decode()
    assert "nur, wenn die Summe genau stimmt" in html and not Sammelteil.objects.exists()
    chefin.post(seite, {"aktion": "aufteilen", "abo": drei})
    u.refresh_from_db()
    assert u.stand == "spende" and u.teile.count() == 3
    assert Spende.objects.count() == 3 and Spende.objects.filter(adresse=cora).get() == vorhanden
    # nach dem Aufteilen steht unten ein Knopf zurück zur Liste, vorher nicht
    assert "Zurück zu den Kontoumsätzen" in chefin.get(seite).content.decode()
    assert "Zurück zu den Kontoumsätzen" not in html
    neu = Spende.objects.get(adresse=abos["Abel"].adresse)
    assert (neu.betrag, neu.datum, neu.zahlungsweg) == (Decimal("10.00"), u.datum, "Lastschrift")
    # der Umsatz gilt als erledigt: weder „Als Spende“ noch „Wieder offen“
    assert not bankspenden.moeglich(u)
    with pytest.raises(dienst.BankFehler):
        ablauf.bearbeiten(u, "offen", "karla")
    html = chefin.get(reverse("bank:umsaetze"), {"stand": "spende"}).content.decode()
    assert "auf 3 Spenden aufgeteilt" in html and "Aufteilung ansehen" in html
    assert "war schon vorhanden" in chefin.get(seite).content.decode()
    # zurücknehmen: die angelegten in den Papierkorb, die vorhandene bleibt
    chefin.post(seite)
    u.refresh_from_db()
    assert u.stand == "offen" and not u.teile.exists()
    assert list(Spende.objects.all()) == [vorhanden]
    assert PapierkorbEintrag.objects.filter(art="Spenden").exists()


def test_sammellastschrift_nach_rhythmus_waehlen(admin, anmelden, abos):
    from django.test import Client

    chefin = anmelden(Client(), admin)
    u = _lastschrift("170.00", "ANZAHL 4")
    seite = reverse("bank:sammellastschrift", args=[u.pk])
    html = chefin.get(seite).content.decode()
    # nur die Rhythmen, die es gibt; der Vorschlag hakt beide an
    assert 'value="monat" checked' in html and 'value="jahr" checked' in html
    assert 'value="quartal"' not in html and "data-sortierbar" in html
    # nur „jährlich“: genau die jährlichen Abos sind angehakt, gleich welche Haken vorher standen
    alle = [b.pk for b in abos.values() if b.abo]
    antwort = chefin.post(seite, {"aktion": "pruefen", "abo": alle, "rhythmus": ["jahr"],
                                  "rhythmus_vorher": ["monat", "jahr"]})  # fmt: skip
    assert antwort.context["gewaehlt"] == {str(abos["Dreher"].pk)}
    assert antwort.context["rhythmen_gewaehlt"] == {"jahr"}
    # Rhythmus unverändert: es gelten die einzelnen Haken
    # (die Seite schickt für jeden nicht gewählten Rhythmus ein leeres „vorher“ mit)
    antwort = chefin.post(seite, {"aktion": "pruefen", "abo": [abos["Abel"].pk],
                                  "rhythmus": ["jahr"],
                                  "rhythmus_vorher": ["", "jahr"]})  # fmt: skip
    assert antwort.context["gewaehlt"] == {str(abos["Abel"].pk)}
    # unbekannte Rhythmen zählen nicht
    antwort = chefin.post(seite, {"rhythmus": ["monat", "woche"], "rhythmus_vorher": ["jahr"]})
    assert antwort.context["gewaehlt"] == {str(abos[n].pk) for n in ("Abel", "Bauer", "Conrad")}
    # Sortieren nach Rhythmus: monatlich vor jährlich
    assert [b.rhythmus_folge for b in antwort.context["abos"]] == [0, 0, 0, 3]


def test_aufteilung_mit_bestaetigter_spende_bleibt(admin, abos):
    from apps.bank import sammel
    from apps.spenden.models import Zuwendungsbestaetigung

    u = _lastschrift("50.00")
    sammel.aufteilen(u, {str(abos[n].pk) for n in ("Abel", "Bauer", "Conrad")}, "karla")
    spende = Spende.objects.get(adresse=abos["Abel"].adresse)
    spende.bestaetigung = Zuwendungsbestaetigung.objects.create(
        nummer=7, art="geld", adresse=spende.adresse, ausgestellt_am=u.datum, betrag=10
    )
    spende.save()
    with pytest.raises(dienst.BankFehler, match="zuerst stornieren: Anna Abel"):
        sammel.zuruecknehmen(u, admin)
    assert Spende.objects.count() == 3 and u.teile.count() == 3
    with pytest.raises(dienst.BankFehler, match="nicht aufteilen"):
        sammel.aufteilen(u, {abos["Abel"].pk}, "karla")


def test_vorschlag_bei_ehepaaren_und_gemeinschaftskonten(buchungen):
    paar = Adresse.objects.create(art="person", anrede="Eheleute", vorname="Irena und Horst",
                                  nachname="Mustermann", plz="12345")  # fmt: skip
    einzeln = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    u = buchungen[0]
    # nur ein Name im Umsatz, im Adressbuch stehen beide: dieselben Spender
    u.name, u.iban = "HORST MUSTERMANN", ""
    vorschlaege = bankspenden.vorschlaege(u)
    assert [a.pk for a in vorschlaege] == [paar.pk]
    assert vorschlaege[0].grund == "Name steht in dieser Adresse (mehrere Personen)"
    u.name = "Mustermann, Horst"  # Banken schreiben auch so
    assert [a.pk for a in bankspenden.vorschlaege(u)] == [paar.pk]
    # zwei Namen im Umsatz (Gemeinschaftskonto), im Adressbuch steht nur eine der Personen
    u.name = "Horst Mueller und Erika Beispiel"
    vorschlaege = bankspenden.vorschlaege(u)
    assert [a.pk for a in vorschlaege] == [einzeln.pk]
    assert vorschlaege[0].grund == "eine der Personen aus dem Umsatz"
    # ein fremder Vorname mit gleichem Nachnamen ist kein Treffer
    u.name = "Klaus Mustermann"
    assert bankspenden.vorschlaege(u) == []


def test_abruf_mit_selbst_gewaehltem_beginn(kasse, bank):
    _nur_eingaenge()
    zugang = _eingerichtet(kasse, bank)
    seite = reverse("bank:zugang", args=[zugang.pk])
    heute = timezone.localdate()
    html = kasse.get(seite).content.decode()
    assert 'name="ab"' in html and f'value="{heute - dt.timedelta(days=30):%Y-%m-%d}"' in html
    # ein Jahr zurück
    ab = heute - dt.timedelta(days=365)
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN, "ab": ab.isoformat()})
    assert bank.auftraege[-1][1]["ab"] == f"{ab:%Y%m%d}" and Abruf.objects.get().ab == ab
    kasse.get(seite)  # einlesen
    # derselbe Zeitraum noch einmal: nichts doppelt
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN, "ab": ab.isoformat()})
    kasse.get(seite)
    assert Umsatz.objects.count() == 2 and Abruf.objects.first().doppelt == 2
    # Zukunft und mehr als drei Jahre zurück gehen nicht; ohne Angabe gilt die Vorgabe
    anzahl = Abruf.objects.count()
    for tag in (heute + dt.timedelta(days=1), heute - dt.timedelta(days=4 * 366)):
        antwort = kasse.post(seite, {"aktion": "abrufen", "pin": PIN, "ab": tag.isoformat()},
                             follow=True)  # fmt: skip
        assert "Zukunft" in antwort.content.decode() or "drei Jahre" in antwort.content.decode()
    assert Abruf.objects.count() == anzahl
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN, "ab": ""})
    assert bank.auftraege[-1][1]["ab"] == f"{heute - dt.timedelta(days=3):%Y%m%d}"


def test_vom_bankzugang_zurueck_zu_den_kontoumsaetzen(kasse, bank, benutzer_mit_rolle, anmelden,
                                                      recht_geben):  # fmt: skip
    from django.test import Client

    zugang = _eingerichtet(kasse, bank)
    html = kasse.get(reverse("bank:zugang", args=[zugang.pk])).content.decode()
    assert f'class="zurueck-knopf" href="{reverse("bank:umsaetze")}"' in html
    # wer die Umsätze nicht sehen darf, kommt zurück zu „Mein Konto“
    recht_geben(rollen.AUSGABESTELLE, "bank.zugang")
    nur_zugang = anmelden(Client(), benutzer_mit_rolle("otto", rollen.AUSGABESTELLE))
    html = nur_zugang.get(reverse("bank:zugang_neu")).content.decode()
    assert "← Mein Konto" in html and "← Kontoumsätze" not in html


# --- Konten: Kontostand, Verlauf, Filter nach Bank und Konto, Zeilen je Seite ---------------------


@pytest.fixture
def zwei_konten(kasse, bank, django_user_model):
    """Zwei Banken: Girokonto (Stand laut Bank 1.000 €) und Spendenkonto (Stand von Hand)."""
    heute = timezone.localdate()
    zugang = _eingerichtet(kasse, bank)
    giro = zugang.konten.get()
    giro.bezeichnung, giro.saldo, giro.saldo_am = "Girokonto", Decimal("1000.00"), heute
    giro.save()
    andere = Bankzugang.objects.create(
        benutzer=kasse.benutzer,
        name="Zweitbank",
        blz="87654321",
        adresse="https://zweitbank.example/fints",
        anmeldename="muster2",
        stand="fertig",
    )
    spenden = Bankkonto.objects.create(
        zugang=andere,
        aq_id="5",
        iban="DE02500105170137075030",
        bezeichnung="Spendenkonto",
        stand_von_hand=Decimal("200.00"),
        stand_von_hand_am=heute - dt.timedelta(days=20),
    )
    for nr, (konto, tage, betrag, name) in enumerate(
        [
            (giro, 0, "50.00", "Erika Beispiel"),
            (giro, 10, "-300.00", "Vermieter Probe"),
            (giro, 40, "100.00", "Max Probe"),
            (spenden, 5, "25.00", "Cora Conrad"),
            (spenden, 30, "999.00", "vor dem Stand"),
        ]
    ):
        Umsatz.objects.create(
            schluessel=f"k{nr}",
            konto=konto,
            konto_name=str(konto),
            name=name,
            datum=heute - dt.timedelta(days=tage),
            betrag=Decimal(betrag),
        )
    return giro, spenden


def test_kontostand_und_verlauf(zwei_konten):
    from apps.bank import konten

    giro, spenden = zwei_konten
    heute = timezone.localdate()
    # laut Bank heute 1.000 €: rückwärts gerechnet
    assert konten.stand_am(giro, heute) == Decimal("1000.00")
    assert konten.stand_am(giro, heute - dt.timedelta(days=1)) == Decimal("950.00")
    assert konten.stand_am(giro, heute - dt.timedelta(days=11)) == Decimal("1250.00")
    # von Hand vor 20 Tagen 200 €: die Buchung danach kommt dazu, die davor zählt nicht doppelt
    assert konten.stand_am(spenden, heute) == Decimal("225.00")
    assert konten.stand_am(spenden, heute - dt.timedelta(days=31)) == Decimal("-799.00")
    staende = konten.uebersicht()
    assert [(s.konto.bezeichnung, s.betrag, s.quelle) for s in staende] == [
        ("Girokonto", Decimal("1000.00"), "bank"),
        ("Spendenkonto", Decimal("225.00"), "hand"),
    ]
    assert konten.gesamt(staende) == Decimal("1225.00")
    namen, werte = konten.verlauf([giro, spenden], heute - dt.timedelta(days=15), heute)
    assert len(namen) == 16 and werte[-1] == 1225.0 and werte[0] == 1450.0
    assert konten.verlauf([], heute - dt.timedelta(days=15), heute) == ([], [])
    # ohne Bezugspunkt kein Stand
    Bankkonto.objects.filter(pk=spenden.pk).update(stand_von_hand=None)
    spenden.refresh_from_db()
    assert konten.stand_am(spenden, heute) is None
    assert konten.gesamt(konten.uebersicht()) == Decimal("1000.00")


def test_reihenfolge_der_kontokarten(zwei_konten, kasse):
    """Die Karten auf den Kontoumsätzen folgen der Reihenfolge aus den Einstellungen; neue
    Konten kommen ans Ende."""
    from apps.bank import konten

    giro, spenden = zwei_konten
    assert giro.reihenfolge < spenden.reihenfolge  # neue Konten ans Ende
    seite = kasse.get(reverse("bank:einstellungen")).content.decode()
    assert "Reihenfolge der Konten" in seite
    assert 'data-reihenfolge-adresse="/reihenfolge/bank.konten/"' in seite
    adresse = reverse("core:reihenfolge", args=["bank.konten"])
    assert kasse.post(adresse, {"pk": [spenden.pk, giro.pk]}).status_code == 204
    assert [s.konto.pk for s in konten.uebersicht()] == [spenden.pk, giro.pk]
    umsaetze = kasse.get(reverse("bank:umsaetze")).content.decode()
    assert umsaetze.index("Spendenkonto") < umsaetze.index("Girokonto")
    barkasse = Bankkonto.objects.create(bezeichnung="Barkasse")
    assert [s.konto.pk for s in konten.uebersicht()] == [spenden.pk, giro.pk, barkasse.pk]


def test_kontokarten_filter_und_zeilen(kasse, zwei_konten):
    giro, spenden = zwei_konten
    seite = reverse("bank:umsaetze")
    antwort = kasse.get(seite, {"stand": "alle"})
    html = antwort.content.decode()
    assert "Alle Konten" in html and "1.225,00 €" in html and "1.000,00 €" in html
    assert "laut Bank am" in html and "gerechnet ab" in html
    assert 'id="bank-verlauf"' in html and "<svg" in html
    assert len(_namen(antwort)) == 5
    # ein Konto, eine Bank
    antwort = kasse.get(seite, {"stand": "alle", "konto": spenden.pk})
    assert _namen(antwort) == ["Cora Conrad", "vor dem Stand"]
    assert "Kontostand Spendenkonto" in antwort.content.decode()
    assert "Kontostand von Hand eintragen" in antwort.content.decode()
    antwort = kasse.get(seite, {"stand": "alle", "bank": giro.zugang_id})
    assert _namen(antwort) == ["Erika Beispiel", "Max Probe", "Vermieter Probe"]
    assert '<select name="bank"' in antwort.content.decode()
    # Zeilen je Seite: 25, 50, 100, 500 oder alle
    for i in range(30):
        Umsatz.objects.create(
            schluessel=f"viele{i}",
            konto=giro,
            konto_name="Girokonto",
            datum=timezone.localdate(),
            betrag=Decimal("1.00"),
            name=f"N{i}",
        )
    assert len(kasse.get(seite, {"stand": "alle", "zeilen": "25"}).context["seite"]) == 25
    assert len(kasse.get(seite, {"stand": "alle", "zeilen": "alle"}).context["seite"]) == 35
    assert len(kasse.get(seite, {"stand": "alle", "zeilen": "7"}).context["seite"]) == 35
    html = kasse.get(seite, {"stand": "alle", "zeilen": "500"}).content.decode()
    assert '<option value="500" selected>' in html


def test_kontostand_von_hand_eintragen(kasse, zwei_konten):
    giro, spenden = zwei_konten
    seite = reverse("bank:konto_stand", args=[spenden.pk])
    assert (
        "Die Bank liefert für dieses Konto keinen Kontostand" in kasse.get(seite).content.decode()
    )
    heute = timezone.localdate()
    html = kasse.post(seite, {"stand_von_hand": "1500,25", "stand_von_hand_am": ""})
    assert "zusammen angeben" in html.content.decode()
    kasse.post(seite, {"stand_von_hand": "1500,25", "stand_von_hand_am": f"{heute:%d.%m.%Y}"})
    spenden.refresh_from_db()
    assert (spenden.stand_von_hand, spenden.stand_von_hand_am) == (Decimal("1500.25"), heute)
    assert "meldet" in kasse.get(reverse("bank:konto_stand", args=[giro.pk])).content.decode()


def test_abruf_bringt_den_kontostand_mit(kasse, bank):
    zugang = _eingerichtet(kasse, bank)
    konto = zugang.konten.get()
    bank.setzen(
        zugang.kennung,
        stand="fertig",
        art="abrufen",
        ergebnis={
            "umsaetze": bank.umsaetze,
            "salden": {konto.aq_id: {"datum": "30.11.2026", "betrag": "1234.56"}},
        },
    )
    Abruf.objects.create(zugang=zugang, ab=timezone.localdate())
    ablauf.fortschreiben(zugang)
    konto.refresh_from_db()
    assert (konto.saldo, konto.saldo_am) == (Decimal("1234.56"), dt.date(2026, 11, 30))
    # ein Abruf ohne Kontostand lässt den bekannten stehen
    bank.setzen(zugang.kennung, stand="fertig", art="abrufen", ergebnis={"umsaetze": {}})
    Abruf.objects.create(zugang=zugang, ab=timezone.localdate())
    ablauf.fortschreiben(zugang)
    konto.refresh_from_db()
    assert konto.saldo == Decimal("1234.56")


def test_kontoumsaetze_stehen_unter_finanzen_konten(kasse, rf):
    from apps.core import menue

    anfrage = rf.get("/")
    anfrage.user = kasse.benutzer
    finanzen = next(b for b in menue.menue(anfrage) if b["titel"] == "Finanzen")
    gruppen = finanzen["gruppen"]
    assert [g["titel"] for g in gruppen] == ["Konten", "Spenden", "Einstellungen"]
    assert [e["titel"] for e in gruppen[0]["eintraege"]] == ["Kontoumsätze",
                                                             "Rechnungen und Belege"]  # fmt: skip
    # „Zuletzt entschieden“ steht dezent unter den Einstellungen
    assert "Zuletzt entschieden" in [e["titel"] for e in gruppen[2]["eintraege"]]
    assert "Kontoumsätze" not in [e["titel"] for e in gruppen[1]["eintraege"]]


# --- Eindeutige Spenden gesammelt oder von selbst übernehmen (ADR 0194) ---------------------------


@pytest.fixture
def stammspender():
    """Erika hat ihre IBAN im Adressbuch und schon einmal gespendet."""
    from apps.adressen.models import Bankverbindung

    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel",
                                   strasse="Altweg 1", plz="12345", ort="Musterstadt")  # fmt: skip
    Bankverbindung.objects.create(adresse=erika, iban="DE89370400440532013000")
    Spende.objects.create(art="geld", adresse=erika, datum=dt.date(2025, 3, 1),
                          betrag=Decimal("20.00"))  # fmt: skip
    return erika


def _eingang(schluessel, betrag="50.00", iban="DE89370400440532013000", zweck="Spende", tage=0):
    return Umsatz.objects.create(
        schluessel=schluessel, datum=timezone.localdate() - dt.timedelta(days=tage),
        betrag=Decimal(betrag), name="ERIKA BEISPIEL", iban=iban, zweck=zweck)  # fmt: skip


def test_was_als_eindeutig_gilt(stammspender):
    from apps.adressen.models import Bankverbindung

    erika = stammspender
    assert bankspenden.eindeutig(_eingang("e1")) == erika
    # nicht eindeutig: Abbuchung, Sammellastschrift
    assert bankspenden.eindeutig(_eingang("e2", betrag="-50.00")) is None
    assert bankspenden.eindeutig(_eingang("e4", zweck="DATUM 27.11.2026 ANZAHL 3")) is None
    # unbekanntes Konto, aber der Name passt auf genau eine Adresse, die schon gespendet hat
    assert bankspenden.eindeutig(_eingang("e3", iban="DE02120300000000202051")) == erika
    # im Zweck steht eine andere Anschrift, an der niemand Passendes wohnt: nachfragen
    assert bankspenden.eindeutig(_eingang("e5", zweck="Spende Neuweg 7 54321 Beispieldorf")) is None
    # genau eine gleiche Spende gibt es schon (z. B. aus WISO MeinVerein): eindeutig, sie wird
    # zugeordnet statt doppelt angelegt
    vorhanden = Spende.objects.create(art="geld", adresse=erika, datum=timezone.localdate(),
                                      betrag=Decimal("77.00"))  # fmt: skip
    e6 = _eingang("e6", betrag="77.00")
    pruefung = bankspenden.pruefen_eindeutig(e6)
    assert pruefung.adresse == erika and pruefung.vorhanden == vorhanden
    assert bankspenden.eindeutige_uebernehmen([e6], "karla") == 1
    e6.refresh_from_db()
    assert e6.spende == vorhanden and Spende.objects.filter(betrag=Decimal("77.00")).count() == 1
    # zwei gleiche Spenden: welche es ist, entscheidet ein Mensch
    for tage in (1, 2):
        Spende.objects.create(art="geld", adresse=erika, betrag=Decimal("66.00"),
                              datum=timezone.localdate() - dt.timedelta(days=tage))  # fmt: skip
    pruefung = bankspenden.pruefen_eindeutig(_eingang("e7", betrag="66.00"))
    assert pruefung.adresse is None and "2 gleiche Spenden" in pruefung.grund
    # dieselbe IBAN bei zwei Adressen (Gemeinschaftskonto doppelt erfasst)
    zweite = Adresse.objects.create(art="person", vorname="Horst", nachname="Beispiel")
    bank = Bankverbindung.objects.create(adresse=zweite, iban="DE89370400440532013000")
    pruefung = bankspenden.pruefen_eindeutig(Umsatz.objects.get(schluessel="e1"))
    assert pruefung.adresse is None and "mehreren im Adressbuch" in pruefung.grund
    assert "Horst Beispiel" in pruefung.grund
    bank.delete()


def test_namen_mit_fuellwoertern_und_paaren(stammspender):
    """„Eheleute“, „und“, „Herrn“ im Namen laut Bank verhindern den Treffer nicht mehr."""
    erika = stammspender
    for nr, name in enumerate(["Eheleute Erika Beispiel", "Herrn und Frau Erika Beispiel",
                               "ERIKA + BEISPIEL"]):  # fmt: skip
        u = Umsatz.objects.create(schluessel=f"p{nr}", datum=timezone.localdate(), betrag=9,
                                  name=name, zweck="Spende")  # fmt: skip
        assert bankspenden.eindeutig(u) == erika, name
    # zwei Namen im Umsatz, im Adressbuch steht nur einer davon
    u = Umsatz.objects.create(schluessel="p9", datum=timezone.localdate(), betrag=8,
                              name="Horst und Erika Beispiel", zweck="Spende")  # fmt: skip
    assert bankspenden.eindeutig(u) == erika


def test_grund_in_der_liste(kasse, stammspender, recht_geben):
    recht_geben(rollen.BUERO, "spenden.erfassen")
    Umsatz.objects.create(schluessel="g1", datum=timezone.localdate(), betrag=5,
                          name="Unbekannt Niemand", zweck="Spende")  # fmt: skip
    _eingang("g2")
    html = kasse.get(reverse("bank:umsaetze"), {"stand": "offen"}).content.decode()
    assert "Nicht eindeutig: Kein passender Spender im Adressbuch" in html
    assert "eindeutig</span>" in html


def test_spende_im_zweck_und_gelernte_zahler(stammspender):
    from apps.adressen.models import Bankverbindung

    # Nina hat ihre IBAN im Adressbuch, aber noch nie gespendet
    nina = Adresse.objects.create(art="person", vorname="Nina", nachname="Neu")
    Bankverbindung.objects.create(adresse=nina, iban="DE02500105170137075030")
    konto = {"iban": "DE02500105170137075030"}
    # die IBAN allein genügt nicht (eine Gutschrift ist keine Spende) …
    assert bankspenden.eindeutig(_eingang("n1", zweck="Erstattung Rechnung 4711", **konto)) is None
    # … mit „Spende“ im Verwendungszweck, in jeder Schreibweise, schon
    for nr, zweck in enumerate(["SPENDE", "monatliche Spende", "Spendenabo November",
                                "Weihnachtsspende"]):  # fmt: skip
        assert bankspenden.eindeutig(_eingang(f"n2{nr}", zweck=zweck, tage=nr, **konto)) == nina
    # gelernt: Ist der erste Eingang zugeordnet, gelten spätere von diesem Konto als Spende,
    # auch ohne das Wort
    erster = _eingang("n3", zweck="Spende", betrag="15.00", tage=60, **konto)
    bankspenden.uebernehmen(erster, nina, "karla")
    assert (
        bankspenden.eindeutig(_eingang("n4", zweck="Dauerauftrag", betrag="15.00", **konto)) == nina
    )
    # gelernt: Wurde von einem Konto schon etwas als „keine Spende“ übergangen, wird ohne das Wort
    # nachgefragt
    Umsatz.objects.filter(schluessel="n1").update(stand="uebergangen")
    assert bankspenden.eindeutig(_eingang("n5", zweck="Gutschrift", betrag="9.00", **konto)) is None
    assert bankspenden.eindeutig(_eingang("n6", zweck="Spende", betrag="9.00", **konto)) == nina
    # ein unbekannter Name mit „Spende“: Wer es ist, steht nicht fest
    fremd = Umsatz.objects.create(schluessel="f1", datum=timezone.localdate(), betrag=5,
                                  name="Unbekannt Niemand", zweck="Spende")  # fmt: skip
    assert bankspenden.eindeutig(fremd) is None


def test_anschrift_im_zweck_bestimmt_die_adresse(stammspender):
    # Im Adressbuch stehen zwei Erika Beispiel; die im Verwendungszweck genannte Anschrift
    # entscheidet – dorthin geht die Bestätigung
    andere = Adresse.objects.create(
        art="person",
        vorname="Erika",
        nachname="Beispiel",
        strasse="Neuweg 7",
        plz="54321",
        ort="Beispieldorf",
    )
    u = _eingang("z1", iban="", zweck="Spende Erika Beispiel Neuweg 7 54321 Beispieldorf")
    assert bankspenden.eindeutig(u) == andere
    # auch wenn die IBAN auf die andere Erika zeigt: Die genannte Anschrift geht vor
    u2 = _eingang(
        "z2", betrag="12.00", zweck="Spende, Bescheinigung an Neuweg 7 54321 Beispieldorf"
    )
    assert bankspenden.eindeutig(u2) == andere
    # an der genannten Anschrift wohnt niemand mit diesem Namen: nachfragen
    u3 = _eingang("z3", betrag="13.00", zweck="Spende Hauptstr. 5 54321 Beispieldorf")
    assert bankspenden.eindeutig(u3) is None


def test_eindeutige_gesammelt_uebernehmen(kasse, stammspender, recht_geben):
    recht_geben(rollen.BUERO, "spenden.erfassen")
    a, b = _eingang("s1", "50.00", tage=3), _eingang("s2", "30.00", tage=40)
    zweifel = _eingang("s3", "10.00", zweck="Spende Neuweg 7 54321 Beispieldorf")
    liste = reverse("bank:umsaetze")
    assert 'id="bank-hinweise"' in kasse.get(liste).content.decode()  # wird nachgeladen
    html = kasse.get(reverse("bank:hinweise")).content.decode()
    assert "2 offene Eingänge sind eindeutig eine Spende" in html
    seite = reverse("bank:eindeutige")
    html = kasse.get(seite).content.decode()
    assert html.count('name="umsatz"') == 2 and "80,00 €" in html
    # nur den angehakten übernehmen; der andere bleibt offen und eindeutig
    antwort = kasse.post(seite, {"umsatz": [a.pk, zweifel.pk]})
    assert antwort.url == seite
    a.refresh_from_db()
    b.refresh_from_db()
    zweifel.refresh_from_db()
    assert (a.stand, b.stand, zweifel.stand) == ("spende", "offen", "offen")
    assert a.spende.adresse == stammspender and a.bearbeitet_von == "karla"
    assert kasse.post(seite, {"umsatz": [b.pk]}).url == liste
    assert Spende.objects.filter(zahlungsweg="Überweisung").count() == 2
    assert "eindeutig eine Spende" not in kasse.get(reverse("bank:hinweise")).content.decode()


def test_eindeutige_beim_abruf_von_selbst(kasse, bank, stammspender):
    zugang = _eingerichtet(kasse, bank)
    seite = reverse("bank:zugang", args=[zugang.pk])
    # ohne den Haken bleiben alle Eingänge offen (Ausgänge sind gleich erledigt)
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN})
    kasse.get(seite)
    assert set(Umsatz.objects.filter(betrag__gt=0).values_list("stand", flat=True)) == {"offen"}
    assert set(Umsatz.objects.filter(betrag__lte=0).values_list("stand", flat=True)) <= {
        "uebergangen"
    }
    Umsatz.objects.all().delete()
    # mit dem Haken: Der Nachbau liefert zwei gleiche Eingänge von Erika am selben Tag – das sind
    # zwei Spenden
    kasse.post(reverse("bank:einstellungen"), {
        "tage_zurueck": 30, "nachts_um": 5, "nur_eingaenge": "on",
        "eindeutige_automatisch": "on"})  # fmt: skip
    assert BankEinstellungen.laden().eindeutige_automatisch
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN})
    kasse.get(seite)
    staende = set(Umsatz.objects.values_list("stand", "bearbeitet_von"))
    assert staende == {("spende", "automatisch")} and Umsatz.objects.count() == 2
    spenden = Spende.objects.filter(eingetragen_von="automatisch")
    assert spenden.count() == 2 and {s.adresse for s in spenden} == {stammspender}
    assert (
        "automatisch" in kasse.get(reverse("bank:umsaetze"), {"stand": "spende"}).content.decode()
    )


# --- Doppelte Spenden bereinigen (ADR 0196) -------------------------------------------------------


def test_doppelte_spenden_bereinigen(kasse, recht_geben):
    from apps.bank import doppelte
    from apps.core.models import PapierkorbEintrag

    recht_geben(rollen.BUERO, "spenden.erfassen")
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    tag = dt.date(2025, 6, 2)
    # aus dem Kontoumsatz angelegt …
    umsatz = Umsatz.objects.create(schluessel="d1", datum=tag, betrag=Decimal("30"),
                                   name="ERIKA BEISPIEL", zweck="Spende Juni")  # fmt: skip
    aus_bank = bankspenden.uebernehmen(umsatz, erika, "karla")
    # … und aus WISO MeinVerein mit anderem Datum eingelesen
    wiso = Spende.objects.create(adresse=erika, datum=tag - dt.timedelta(days=4),
                                 betrag=Decimal("30"), belegnummer="17",
                                 fremdbeleg=Spende.Fremdbeleg.VERSENDET)  # fmt: skip
    # Vormonat (zu weit weg) und anderer Betrag sind keine Doppelten
    Spende.objects.create(adresse=erika, datum=tag - dt.timedelta(days=30), betrag=Decimal("30"))
    Spende.objects.create(adresse=erika, datum=tag, betrag=Decimal("31"))
    paare = doppelte.paare()
    assert [(p.weg, p.bleibt, p.abstand) for p in paare] == [(aus_bank, wiso, 4)]
    seite = reverse("bank:umsaetze")
    assert "1 Spende steht doppelt" in kasse.get(reverse("bank:hinweise")).content.decode()
    html = kasse.get(reverse("bank:doppelte_spenden")).content.decode()
    assert "Beleg 17" in html and "4 Tage" in html
    antwort = kasse.post(reverse("bank:doppelte_spenden"), {"paar": f"{aus_bank.pk}-{wiso.pk}"})
    assert antwort.url == seite
    # der Kontoumsatz bleibt und gehört jetzt zur WISO-Spende, die andere liegt im Papierkorb
    umsatz.refresh_from_db()
    assert umsatz.stand == "spende" and umsatz.spende == wiso
    assert not Spende.objects.filter(pk=aus_bank.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Spende").count() == 1
    wiso.refresh_from_db()
    assert wiso.zweck == "Spende Juni" and wiso.fremdbeleg == "versendet"
    assert doppelte.paare() == []


def test_spenden_ohne_kontoumsatz(kasse, recht_geben):
    """Je Geldspende ohne Kontoumsatz der nächstliegende Umsatz und der Grund; zugeordnet wird
    nur, was angehakt ist."""
    from apps.bank import ohne_umsatz

    recht_geben(rollen.BUERO, "spenden.erfassen")
    tag = dt.date(2025, 6, 2)

    def person(vor, nach):
        return Adresse.objects.create(art="person", vorname=vor, nachname=nach)

    def umsatz(nr, name, betrag, datum=tag, **mehr):
        return Umsatz.objects.create(schluessel=f"o{nr}", datum=datum, betrag=Decimal(betrag),
                                     name=name, **mehr)  # fmt: skip

    def spende(adresse, betrag, **mehr):
        return Spende.objects.create(adresse=adresse, datum=tag, betrag=Decimal(betrag), **mehr)

    erika, otto, paula = (
        person("Erika", "Beispiel"),
        person("Otto", "Muster"),
        person("Paula", "Probe"),
    )
    eva, max_, bar = person("Eva", "Müller"), person("Max", "Mustermann"), person("Berta", "Bar")
    passt = spende(erika, "30")
    u_passt = umsatz(1, "BEISPIEL, ERIKA", "30", tag + dt.timedelta(days=2))
    spaet = spende(otto, "40")
    u_spaet = umsatz(2, "Otto Muster", "40", tag + dt.timedelta(days=20))
    anderer_betrag = spende(paula, "48.40")
    u_voll = umsatz(3, "Paula Probe", "50", zweck="Spende PayPal 3")
    umsatz(4, "", "-1.60", zweck="Gebühr zu PayPal 3", gebuehr_zu=u_voll)
    # derselbe Spender zweimal im Adressbuch: der Umsatz hängt an der Spende des anderen Eintrags
    eva2 = person("Eva", "Mueller")
    u_eva = umsatz(5, "EVA MUELLER", "25")
    bankspenden.uebernehmen(u_eva, eva2, "karla")
    zweiter_eintrag = spende(eva, "25")
    nichts = spende(max_, "77")
    bargeld = spende(bar, "5", zahlungsweg="Bar")
    # nie dabei: Verzicht (kein Geldfluss) und Spenden, die schon an einem Umsatz hängen
    spende(erika, "99", verzicht_aufwand=True)
    zeilen = {z.spende.pk: z for z in ohne_umsatz.zeilen(2025)}
    assert set(zeilen) == {passt.pk, spaet.pk, anderer_betrag.pk, zweiter_eintrag.pk, nichts.pk,
                           bargeld.pk}  # fmt: skip
    z = zeilen[passt.pk]
    assert (z.umsatz, z.zuordnen, z.sicher) == (u_passt, True, True)
    z = zeilen[spaet.pk]
    assert (z.umsatz, z.zuordnen, z.sicher) == (u_spaet, True, False) and "20 Tage" in z.grund
    z = zeilen[anderer_betrag.pk]
    assert (z.umsatz, z.zuordnen) == (u_voll, False) and "PayPal-Gebühr" in z.grund
    z = zeilen[zweiter_eintrag.pk]
    assert (z.umsatz, z.zuordnen) == (u_eva, False) and "zwei Einträgen im Adressbuch" in z.grund
    assert zeilen[nichts.pk].umsatz is None and "Kein passender" in zeilen[nichts.pk].grund
    assert "Bar gezahlt" in zeilen[bargeld.pk].grund
    adresse = reverse("bank:spenden_ohne_umsatz")
    html = kasse.get(adresse, {"jahr": 2025}).content.decode()
    assert "6 Geldspenden ohne Kontoumsatz" in html and "Bei 2 lässt sich" in html
    assert f'value="{passt.pk}-{u_passt.pk}" checked' in html
    assert f'value="{spaet.pk}-{u_spaet.pk}" aria-label' in html  # ohne Haken
    # ein nicht angebotenes Paar wird nicht zugeordnet, das angehakte schon
    kasse.post(f"{adresse}?jahr=2025", {"paar": [f"{passt.pk}-{u_passt.pk}",
                                                 f"{nichts.pk}-{u_spaet.pk}"]})  # fmt: skip
    u_passt.refresh_from_db(), u_spaet.refresh_from_db()
    assert (u_passt.spende, u_passt.stand, u_spaet.spende) == (passt, "spende", None)
    assert passt.pk not in {z.spende.pk for z in ohne_umsatz.zeilen(2025)}
    assert ohne_umsatz.zeilen(2024) == []
    assert "Spenden ohne Kontoumsatz" in kasse.get(reverse("bank:hinweise")).content.decode()


def test_doppelte_paypal_mit_und_ohne_gebuehr(kasse, recht_geben):
    """PayPal: aus dem Kontoumsatz über den vollen Betrag, anderswo über den Betrag nach Gebühr –
    dieselbe Spende. Die bleibende bekommt den vollen Betrag, außer sie ist schon bescheinigt."""
    from apps.bank import doppelte

    recht_geben(rollen.BUERO, "spenden.erfassen")
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    otto = Adresse.objects.create(art="person", vorname="Otto", nachname="Muster")
    tag = dt.date(2025, 6, 2)

    def zahlung(nr, adresse, **netto):
        u = Umsatz.objects.create(schluessel=f"p{nr}", datum=tag, betrag=Decimal("50"),
                                  name="E", zweck=f"Spende PayPal {nr}")  # fmt: skip
        Umsatz.objects.create(schluessel=f"g{nr}", datum=tag, betrag=Decimal("-1.60"),
                              zweck=f"Gebühr zu PayPal {nr}", gebuehr_zu=u)  # fmt: skip
        voll = bankspenden.uebernehmen(u, adresse, "karla")
        ohne = Spende.objects.create(adresse=adresse, datum=tag, betrag=Decimal("48.40"), **netto)
        return u, voll, ohne

    u1, voll1, ohne1 = zahlung(1, erika)
    u2, voll2, ohne2 = zahlung(2, otto, fremdbeleg=Spende.Fremdbeleg.VERSENDET)
    # ein anderer Unterschied als die Gebühr ist kein Paar
    Spende.objects.create(adresse=erika, datum=tag, betrag=Decimal("48.00"))
    paare = {p.weg.pk: p for p in doppelte.paare()}
    assert set(paare) == {voll1.pk, voll2.pk}
    assert paare[voll1.pk].gebuehr == Decimal("1.60")
    assert (paare[voll1.pk].betrag_danach, paare[voll2.pk].betrag_danach) == (
        Decimal("50"), Decimal("48.40"))  # fmt: skip
    html = kasse.get(reverse("bank:doppelte_spenden")).content.decode()
    assert "ohne die PayPal-Gebühr von 1,60 €" in html and "bleibt wie bescheinigt" in html
    assert doppelte.zusammenfuehren(list(paare.values()), kasse.benutzer) == 2
    ohne1.refresh_from_db(), ohne2.refresh_from_db(), u1.refresh_from_db(), u2.refresh_from_db()
    assert (ohne1.betrag, u1.spende) == (Decimal("50"), ohne1)
    assert (ohne2.betrag, u2.spende) == (Decimal("48.40"), ohne2)  # schon verschickt: bleibt
    assert not Spende.objects.filter(pk__in=[voll1.pk, voll2.pk]).exists()
    assert doppelte.paare() == []


def test_doppelte_mit_bestaetigung_und_ohne_haken(kasse, recht_geben):
    from apps.bank import doppelte

    recht_geben(rollen.BUERO, "spenden.erfassen")
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    tag = dt.date(2025, 6, 2)
    u1 = Umsatz.objects.create(schluessel="x1", datum=tag, betrag=Decimal("40"), name="E")
    s1 = bankspenden.uebernehmen(u1, erika, "karla")
    Spende.objects.create(adresse=erika, datum=tag, betrag=Decimal("40"))
    u2 = Umsatz.objects.create(schluessel="x2", datum=tag, betrag=Decimal("41"), name="E")
    s2 = bankspenden.uebernehmen(u2, erika, "karla")
    Spende.objects.create(adresse=erika, datum=tag, betrag=Decimal("41"))
    Spende.objects.filter(pk=s1.pk).update(bestaetigung=_bestaetigung(erika))
    blockiert = {p.weg.pk: p.blockiert for p in doppelte.paare()}
    assert "Zuwendungsbestätigung" in blockiert[s1.pk] and not blockiert[s2.pk]
    # ohne Haken passiert nichts; auch erzwungen nicht bei der bestätigten
    kasse.post(reverse("bank:doppelte_spenden"), {})
    assert len(doppelte.paare()) == 2
    assert doppelte.zusammenfuehren(doppelte.paare(), kasse.benutzer) == 1
    assert Spende.objects.filter(pk=s1.pk).exists() and not Spende.objects.filter(pk=s2.pk).exists()


def _bestaetigung(adresse):
    from apps.spenden.models import Zuwendungsbestaetigung

    return Zuwendungsbestaetigung.objects.create(
        nummer=990001,
        art=Zuwendungsbestaetigung.Art.choices[0][0],
        adresse=adresse,
        ausgestellt_am=dt.date(2025, 7, 1),
        betrag=Decimal("40"),
    )


def test_als_spende_uebernommene_bleiben_in_der_liste(kasse, buchungen):
    """Eine übernommene Spende bleibt ein Kontoumsatz – an derselben Stelle der Liste."""
    erika, max_, werke = buchungen
    seite = reverse("bank:umsaetze")
    vorher = [u.pk for u in kasse.get(seite).context["seite"]]
    adresse = Adresse.objects.create(nachname="Beispiel", vorname="Erika")
    bankspenden.uebernehmen(erika, adresse, "karla")
    antwort = kasse.get(seite)
    assert [u.pk for u in antwort.context["seite"]] == vorher
    assert "Erika Beispiel" in antwort.content.decode()
    assert [u.pk for u in kasse.get(seite, {"stand": "spende"}).context["seite"]] == [erika.pk]


# --- Kategorien der Kontoumsätze (ADR 0195) -------------------------------------------------------


def _kategorie(name):
    from apps.bank.models import Kategorie

    return Kategorie.objects.get(name=name)


def test_vorgaben_und_pflegen(kasse):
    from apps.bank.models import Kategorie
    from apps.core.models import PapierkorbEintrag

    namen = list(Kategorie.objects.values_list("name", flat=True))
    assert "Einkäufe" in namen and "Gehälter" in namen and "Versicherungen" in namen
    seite = reverse("bank:kategorien")
    kasse.post(seite, {"name": "  Lebensmittel  Einkauf ", "reihenfolge": 5, "aktiv": "on"})
    neu = Kategorie.objects.get(name="Lebensmittel Einkauf")
    html = kasse.post(seite, {"name": "einkäufe", "reihenfolge": 1, "aktiv": "on"})
    assert "gibt es schon" in html.content.decode()
    kasse.post(reverse("bank:kategorie", args=[neu.pk]),
               {"name": "Lebensmittel", "reihenfolge": 5})  # fmt: skip
    neu.refresh_from_db()
    assert neu.name == "Lebensmittel" and not neu.aktiv
    kasse.post(reverse("bank:kategorie", args=[neu.pk]), {"aktion": "loeschen"})
    assert not Kategorie.objects.filter(pk=neu.pk).exists()
    assert PapierkorbEintrag.objects.filter(art="Kategorie der Kontoumsätze").exists()


def test_einordnen_filtern_summen_und_csv(kasse, buchungen):
    erika, max_, werke = buchungen
    weitere = Umsatz.objects.create(
        schluessel="w2",
        datum=werke.datum,
        betrag=Decimal("-45.10"),
        name=werke.name,
        iban=werke.iban,
        zweck="Abschlag Dezember",
    )
    andere_richtung = Umsatz.objects.create(
        schluessel="w3",
        datum=werke.datum,
        betrag=12,
        name=werke.name,
        iban=werke.iban,
        zweck="Gutschrift",
    )
    seite = reverse("bank:umsaetze")
    strom = _kategorie("Strom, Gas, Wasser")
    kasse.post(reverse("bank:kategorie_setzen", args=[werke.pk]),
               {"kategorie": strom.pk, "zurueck": seite + "?stand=alle"})  # fmt: skip
    werke.refresh_from_db()
    assert werke.kategorie == strom and werke.stand == "uebergangen"  # keine Spende mehr offen
    # gilt gleich für die weiteren vom selben Konto in dieselbe Richtung (ohne Nachfrage)
    html = kasse.get(seite, {"stand": "alle"}).content.decode()
    assert "Auch 1 weiterer Umsatz mit demselben Empfänger als „Strom, Gas, Wasser“" in html
    weitere.refresh_from_db()
    andere_richtung.refresh_from_db()
    assert weitere.kategorie == strom and andere_richtung.kategorie is None
    # filtern
    antwort = kasse.get(seite, {"stand": "alle", "kategorie": strom.pk})
    assert _namen(antwort) == ["Stadtwerke Musterstadt", "Stadtwerke Musterstadt"]
    antwort = kasse.get(seite, {"stand": "alle", "kategorie": "ohne"})
    assert "Erika Beispiel" in _namen(antwort) and len(_namen(antwort)) == 3
    # Summen je Kategorie
    html = kasse.get(seite, {"stand": "alle"}).content.decode()
    assert "Summen je Kategorie" in html and "-135,00 €" in html
    # CSV mit Kategorie
    zeilen = kasse.get(seite, {"stand": "alle", "kategorie": strom.pk, "export": "csv"})
    text = zeilen.content.decode("utf-8-sig")
    assert ";Kategorie;" in text.splitlines()[0] and text.count("Strom, Gas, Wasser") == 2
    # Kategorie wieder entfernen
    kasse.post(reverse("bank:kategorie_setzen", args=[werke.pk]), {"kategorie": ""})
    werke.refresh_from_db()
    assert werke.kategorie is None


def test_kategorie_wird_beim_abruf_gelernt(kasse, bank):
    from apps.bank import kategorien

    zugang = _eingerichtet(kasse, bank)
    seite = reverse("bank:zugang", args=[zugang.pk])
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN})
    kasse.get(seite)
    # Abschlag der Stadtwerke (Ausgang) wird nur mit „nur Eingänge“ aus gar nicht gespeichert
    BankEinstellungen.objects.update(nur_eingaenge=False)
    Umsatz.objects.all().delete()
    kasse.post(seite, {"aktion": "abrufen", "pin": PIN})
    kasse.get(seite)
    ausgang = Umsatz.objects.get(betrag__lt=0)
    kategorien.setzen(ausgang, _kategorie("Strom, Gas, Wasser"), "karla")
    # ein späterer Ausgang an denselben Empfänger (gleicher Name, Groß-/Kleinschreibung egal)
    # bekommt die Kategorie – auch von einem anderen Konto
    spaeter = Umsatz.objects.create(
        schluessel="spaeter",
        konto=ausgang.konto,
        iban="DE11",
        datum=ausgang.datum,
        betrag=Decimal("-50.00"),
        name=ausgang.name.upper(),
    )
    anderer = Umsatz.objects.create(schluessel="anders", iban=ausgang.iban, datum=ausgang.datum,
                                    betrag=Decimal("-7.00"), name="Ganz Anderer")  # fmt: skip
    assert kategorien.lernen(Umsatz.objects.filter(pk__in=[spaeter.pk, anderer.pk])) == 1
    spaeter.refresh_from_db()
    assert spaeter.kategorie.name == "Strom, Gas, Wasser" and spaeter.kategorie_gelernt
    assert spaeter.stand == "uebergangen"
    # ein Eingang vom selben Empfänger lernt nichts aus einem Ausgang und bleibt offen
    gutschrift = Umsatz.objects.create(
        schluessel="gut",
        iban="DE11",
        datum=ausgang.datum,
        betrag=Decimal("5.00"),
        name=ausgang.name,
    )
    assert kategorien.lernen(Umsatz.objects.filter(pk=gutschrift.pk)) == 0
    html = kasse.get(reverse("bank:umsaetze"), {"stand": "alle"}).content.decode()
    assert "gelernt" in html


# --- Viele Spenden auf einmal auswählen (ADR 0197) ------------------------------------------------


def test_spenden_auswaehlen_vorbelegung(kasse, stammspender, recht_geben):
    from apps.bank import auswahl

    recht_geben(rollen.BUERO, "spenden.erfassen", "adressen.bearbeiten")
    erika = stammspender
    eindeutig = _eingang("w1", "50.00")
    neu = Umsatz.objects.create(
        schluessel="w2",
        datum=timezone.localdate(),
        betrag=Decimal("15"),
        name="NEUMANN, PAULA",
        zweck="Spende Feldweg 4 54321 Beispieldorf",
    )
    # zwei mögliche Spender mit demselben Namen
    for vorname in ("Max", "Max"):
        Adresse.objects.create(art="person", vorname=vorname, nachname="Zweifach")
    zweifel = Umsatz.objects.create(schluessel="w3", datum=timezone.localdate(), betrag=7,
                                    name="Max Zweifach", zweck="Spende")  # fmt: skip
    Umsatz.objects.create(schluessel="w4", datum=timezone.localdate(), betrag=9, name="X",
                          zweck="Rechnung")  # ohne „Spende“: nicht dabei  # fmt: skip
    zeilen, anzahl, _ = auswahl.zeilen()
    nach = {z.umsatz.pk: z for z in zeilen}
    assert anzahl == 3 and set(nach) == {eindeutig.pk, neu.pk, zweifel.pk}
    assert (nach[eindeutig.pk].vorwahl, nach[eindeutig.pk].angehakt) == (str(erika.pk), True)
    assert (nach[neu.pk].vorwahl, nach[neu.pk].angehakt) == (auswahl.NEU, True)
    assert nach[neu.pk].neu_name == "Paula Neumann"
    assert nach[zweifel.pk].vorwahl != auswahl.NEU and not nach[zweifel.pk].angehakt
    seite = reverse("bank:spenden_auswaehlen")
    html = kasse.get(seite).content.decode()
    assert (
        "<strong>Neu anlegen:</strong> Paula Neumann" in html and html.count('name="umsatz"') == 3
    )
    # mehrere mögliche Spender: zum Antippen statt eines Auswahlmenüs
    assert f'name="spender_{zweifel.pk}" value="' in html and 'type="radio"' in html
    assert "„Spende“ im Verwendungszweck" in kasse.get(reverse("bank:hinweise")).content.decode()
    # übernehmen: der Zweifelsfall bleibt ohne Haken offen
    antwort = kasse.post(seite, {
        "umsatz": [eindeutig.pk, neu.pk], f"spender_{eindeutig.pk}": erika.pk,
        f"spender_{neu.pk}": auswahl.NEU, f"spender_{zweifel.pk}": nach[zweifel.pk].vorwahl,
    })  # fmt: skip
    assert antwort.url == seite
    for u in (eindeutig, neu, zweifel):
        u.refresh_from_db()
    assert eindeutig.spende.adresse == erika and zweifel.stand == "offen"
    paula = neu.spende.adresse
    assert (paula.vorname, paula.nachname, paula.strasse, paula.plz) == (
        "Paula", "Neumann", "Feldweg 4", "54321")  # fmt: skip


def test_spenden_auswaehlen_zeigt_die_anschrift_aus_dem_adressbuch(kasse, stammspender,
                                                                    recht_geben):  # fmt: skip
    """Weicht die Anschrift im Verwendungszweck ab, steht die aus dem Adressbuch daneben – sonst
    lässt sich nicht entscheiden, ob es dieselbe Person ist."""
    recht_geben(rollen.BUERO, "spenden.erfassen", "adressen.bearbeiten")
    Umsatz.objects.create(schluessel="an1", datum=timezone.localdate(), betrag=Decimal("30"),
                          name="Erika Beispiel", iban="DE02120300000000202051",
                          zweck="Spende Erika Beispiel, Neuweg 9, 54321 Anderswo")  # fmt: skip
    html = kasse.get(reverse("bank:spenden_auswaehlen")).content.decode()
    assert "Im Adressbuch: Altweg 1, 12345 Musterstadt" in html
    assert "weicht vom Adressbuch ab (Erika Beispiel: Altweg 1, 12345 Musterstadt)" in html
    assert "Neuweg 9, 54321 Anderswo</span>" in html  # was „Neu anlegen“ eintragen würde


def test_spenden_auswaehlen_ordnet_vorhandene_zu_und_braucht_recht(
    kasse, stammspender, recht_geben
):
    from apps.bank import auswahl
    from apps.konten.models import Rolle

    recht_geben(rollen.BUERO, "spenden.erfassen")
    rolle = Rolle.objects.get(gruppe__name=rollen.BUERO)
    rolle.rechte = [r for r in rolle.rechte if r != "adressen.bearbeiten"]
    rolle.save()
    erika = stammspender
    vorhanden = Spende.objects.create(art="geld", adresse=erika, datum=timezone.localdate(),
                                      betrag=Decimal("44"))  # fmt: skip
    u = _eingang("v1", "44.00")
    fremd = Umsatz.objects.create(schluessel="v2", datum=timezone.localdate(), betrag=3,
                                  name="Niemand Bekannt", zweck="Spende")  # fmt: skip
    html = kasse.get(reverse("bank:spenden_auswaehlen")).content.decode()
    assert "steht schon in der Spendenliste" in html and "kein Recht" not in html
    assert "Recht, Adressen zu bearbeiten" in html
    kasse.post(reverse("bank:spenden_auswaehlen"), {
        "umsatz": [u.pk, fremd.pk], f"spender_{u.pk}": erika.pk, f"spender_{fremd.pk}": auswahl.NEU,
    })  # fmt: skip
    u.refresh_from_db()
    fremd.refresh_from_db()
    assert u.spende == vorhanden and Spende.objects.filter(betrag=Decimal("44")).count() == 1
    assert fremd.stand == "offen" and not Adresse.objects.filter(nachname="Bekannt").exists()


def test_filter_der_kontoumsaetze_bleiben_gemerkt(kasse, buchungen):
    seite = reverse("bank:umsaetze")
    kasse.get(seite, {"stand": "offen", "richtung": "ein", "q": "erika"})
    # nach „Übergehen“, „Als Spende“ usw. geht es ohne Angaben zur Liste zurück: dieselbe Auswahl
    antwort = kasse.get(seite)
    assert antwort.status_code == 302 and "richtung=ein" in antwort.url and "q=erika" in antwort.url
    assert "stand=offen" in antwort.url
    # CSV und Blättern ändern nichts am Gemerkten
    assert kasse.get(seite, {"export": "csv"}).status_code == 200
    # „Zurücksetzen“ vergisst sie
    kasse.get(seite, {"filter": "zuruecksetzen"})
    assert kasse.get(seite).status_code == 200


def test_hinweise_erneut_pruefen(kasse, recht_geben):
    recht_geben(rollen.BUERO, "spenden.erfassen")
    html = kasse.get(reverse("bank:hinweise")).content.decode()
    assert 'id="bank-erneut-pruefen"' in html and "Keine eindeutigen oder doppelten" in html


def test_hinweise_werden_gemerkt(kasse, stammspender, recht_geben):
    """Das letzte Ergebnis steht sofort über der Liste, mit Stand; neu geprüft wird erst, wenn
    neue Umsätze dazukommen, viele auf einmal übernommen wurden oder auf „Erneut prüfen“."""
    from apps.bank import hinweise

    recht_geben(rollen.BUERO, "spenden.erfassen")
    a = _eingang("g1", "50.00")
    liste = reverse("bank:umsaetze")
    # noch nie geprüft: wird nachgeladen
    html = kasse.get(liste).content.decode()
    assert "Prüfe eindeutige und doppelte Spenden" in html
    assert "1 offener Eingang ist eindeutig" in kasse.get(reverse("bank:hinweise")).content.decode()
    # danach sofort da, ohne neu zu prüfen
    html = kasse.get(liste).content.decode()
    assert "1 offener Eingang ist eindeutig" in html and "Stand:" in html
    assert 'hx-trigger="load"' not in html and "1 offener Eingang hat „Spende“" in html
    # ein Eingang ohne „Spende“ im Zweck von Hand erledigt: das alte Ergebnis bleibt stehen
    ohne = _eingang("g0", "20.00", zweck="Danke")
    hinweise.pruefen()
    ohne.stand = Umsatz.Stand.UEBERGANGEN
    ohne.save()
    assert 'hx-trigger="load"' not in kasse.get(liste).content.decode()
    # der offene Eingang mit „Spende“ ist erledigt: dieser Hinweis verschwindet sofort, der Rest
    # wird neu geprüft
    a.stand = Umsatz.Stand.UEBERGANGEN
    a.save()
    html = kasse.get(liste).content.decode()
    assert "hat „Spende“ im Verwendungszweck" not in html and 'hx-trigger="load"' in html
    assert "eindeutig" in html  # das übrige alte Ergebnis bleibt sichtbar, bis neu geprüft ist
    hinweise.pruefen()
    # ein neuer Umsatz: das alte bleibt sichtbar, daneben wird neu geprüft
    _eingang("g2", "30.00")
    html = kasse.get(liste).content.decode()
    assert 'hx-trigger="load"' in html
    hinweise.pruefen()
    assert 'hx-trigger="load"' not in kasse.get(liste).content.decode()
    # viele auf einmal übernommen: beim nächsten Öffnen neu prüfen
    kasse.post(reverse("bank:eindeutige"), {"umsatz": []})
    assert 'hx-trigger="load"' in kasse.get(liste).content.decode()
    # zu alt: neu prüfen
    hinweise.pruefen()
    alt = timezone.now() - hinweise.GUELTIG - dt.timedelta(minutes=1)
    with mock.patch.object(hinweise.timezone, "now", return_value=alt):
        hinweise.pruefen()
    assert 'hx-trigger="load"' in kasse.get(liste).content.decode()
    hinweise.veraltet()  # schadet ohne Ergebnis nicht
    from django.core.cache import cache

    cache.clear()
    hinweise.veraltet()
    assert hinweise.gemerkt() is None


def test_vorrat_prueft_wie_einzeln(stammspender):
    """Beim Prüfen vieler Eingänge (``Vorrat``) kommt dasselbe heraus wie bei der Einzelprüfung."""
    from apps.adressen.models import Bankverbindung

    max_ = Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    Spende.objects.create(art="geld", adresse=max_, datum=dt.date(2025, 3, 1), betrag=Decimal("5"))
    Adresse.objects.create(art="person", vorname="Clara", nachname="Muster")
    Adresse.objects.create(art="person", vorname="Clara", nachname="Muster", ort="Anderswo")
    Adresse.objects.create(art="organisation", organisation="Förderkreis Musterstadt")
    anna = Adresse.objects.create(art="person", vorname="Anna", nachname="Abel")
    Bankverbindung.objects.create(adresse=anna, iban="DE02120300000000202051")
    Bankverbindung.objects.create(
        adresse=Adresse.objects.create(art="person", vorname="Paul", nachname="Abel"),
        iban="DE02120300000000202051",
    )
    eingaenge = [
        _eingang("v1"),  # IBAN im Adressbuch, schon gespendet
        _eingang("v2", iban="", zweck="Danke"),  # Name passt, kein Wort
        _eingang("v3", iban="DE02120300000000202051"),  # IBAN bei zwei Adressen
        _eingang("v4", iban="DE75512108001245126199", zweck="Miete"),
    ]
    for nr, (name, zweck) in enumerate([
        ("PROBE, MAX", "Gutschrift"), ("Clara Muster", "Spende"), ("Max Probe", "Spende"),
        ("Irena und Max Probe", "Spende"), ("Hans Unbekannt", "Spende"),
        ("Förderkreis Musterstadt e.V.", "Spende"), ("Muster Clara", "Danke"),
    ]):  # fmt: skip
        u = _eingang(f"n{nr}", iban="DE44500105175407324931", zweck=zweck)
        u.name = name
        u.iban = "" if nr % 2 else u.iban
        u.save()
        eingaenge.append(u)
    # früher als „keine Spende“ übergangen
    weg = _eingang("v5", iban="DE89370400440532013000", zweck="Rückzahlung")
    weg.stand = Umsatz.Stand.UEBERGANGEN
    weg.save()
    eingaenge.append(_eingang("v6", zweck="Rückzahlung"))
    vorrat = bankspenden.Vorrat()
    for u in eingaenge:
        assert bankspenden.pruefen_eindeutig(u, vorrat) == bankspenden.pruefen_eindeutig(u), u.name


def test_umbuchung_von_eigenem_konto_ist_nie_eine_spende(kasse, stammspender, recht_geben):
    """Ein Eingang vom eigenen Konto der Tafel (oder mit ihrem Namen) ist keine Spende – auch wenn
    dieselbe IBAN im Adressbuch bei jemandem steht, der schon gespendet hat."""
    from apps.bank import auswahl
    from apps.core.models import TafelEinstellungen

    recht_geben(rollen.BUERO, "spenden.erfassen")
    t = TafelEinstellungen.laden()
    t.name = "Beispieltafel e.V."
    t.save()
    eigenes = "DE02120300000000202051"
    Bankkonto.objects.create(
        zugang=Bankzugang.objects.create(
            benutzer=kasse.benutzer, name="Musterbank", blz="12345678", anmeldename="muster"
        ),
        nummer="9",
        iban=eigenes,
    )
    # versehentlich hat die IBAN des eigenen Kontos eine Spenderin im Adressbuch
    from apps.adressen.models import Bankverbindung

    Bankverbindung.objects.filter(adresse=stammspender).update(iban=eigenes)
    umbuchung = Umsatz.objects.create(schluessel="ub1", datum=timezone.localdate(),
                                      betrag=Decimal("10000"), name="Sonstwer", iban=eigenes,
                                      zweck="Umbuchung")  # fmt: skip
    mit_namen = Umsatz.objects.create(
        schluessel="ub2",
        datum=timezone.localdate(),
        betrag=5,
        name="BEISPIELTAFEL EV",
        zweck="Spende weitergeleitet",
    )
    for u in (umbuchung, mit_namen):
        p = bankspenden.pruefen_eindeutig(u)
        assert p.adresse is None and "eigenen Konto" in p.grund
    assert bankspenden.eindeutige() == []
    assert not bankspenden.mit_vermutung(Umsatz.objects.filter(pk=umbuchung.pk)).get().vermutlich
    assert [z.umsatz for z in auswahl.zeilen()[0]] == []
    assert auswahl.uebernehmen({mit_namen.pk: str(stammspender.pk)}, "karla", True) == (0, 1)


def test_ss_und_umlaute_wie_bei_der_bank(db):
    """Banken schreiben ohne ß und Umlaute: „FLOSSDORF“ ist Floßdorf, „MUELLER“ ist Müller."""
    flossdorf = Adresse.objects.create(art="person", vorname="Jürgen", nachname="Floßdorf",
                                       strasse="Lindenstraße 3", plz="12345")  # fmt: skip
    mueller = Adresse.objects.create(art="person", vorname="Käthe", nachname="Müller")
    assert bankspenden.nach_namen("JUERGEN FLOSSDORF") == [flossdorf]
    assert bankspenden.nach_namen("Floßdorf") == [flossdorf]
    assert bankspenden.nach_namen("MUELLER, KAETHE") == [mueller]
    assert bankspenden.nach_paar("Kaethe und Hans Mueller") == [mueller]
    u = Umsatz.objects.create(
        schluessel="fl1",
        datum=timezone.localdate(),
        betrag=20,
        name="X",
        zweck="Spende Flossdorf Lindenstrasse 3 12345 Musterstadt",
    )
    assert bankspenden.nach_anschrift(u, bankspenden.anschrift_im_zweck(u.zweck)) == flossdorf
    assert bankspenden.schreibweise("Größe") == bankspenden.schreibweise("Groesse") == "grosse"


def test_spende_und_bekannter_name_ist_eindeutig(kasse, recht_geben):
    """„Spende“ im Verwendungszweck und ein Name, der auf genau eine Adresse passt (auch mit
    weiteren Vornamen laut Bank), genügt – auch wenn die Adresse noch nie gespendet hat. Die
    Auswahlseite zeigt solche Eingänge unter „Spender steht fest“."""
    recht_geben(rollen.BUERO, "spenden.erfassen")
    karla = Adresse.objects.create(art="person", vorname="Karla", nachname="Brennecke-Roos")
    heute = timezone.localdate()
    u = Umsatz.objects.create(
        schluessel="k1",
        datum=heute,
        betrag=Decimal("100"),
        name="Karla Gertrud Katharina Brennecke-Roos",
        zweck="SPENDE",
    )
    assert bankspenden.eindeutig(u) == karla
    ohne_wort = Umsatz.objects.create(
        schluessel="k2", datum=heute, betrag=7, name="Karla Brennecke-Roos", zweck="Rueckzahlung"
    )
    assert bankspenden.eindeutig(ohne_wort) is None
    html = kasse.get(reverse("bank:spenden_auswaehlen")).content.decode()
    assert "Spender steht fest" in html and "Brennecke-Roos" in html


def test_listen_nach_spalten_sortieren(kasse, buchungen, recht_geben):
    recht_geben(rollen.BUERO, "spenden.erfassen")

    def _reihe(antwort):
        return [u.name for u in antwort.context["seite"]]

    seite = reverse("bank:umsaetze")
    # Vorgabe: neueste oben
    assert _reihe(kasse.get(seite, {"stand": "alle"}))[0] == "Erika Beispiel"
    antwort = kasse.get(seite, {"stand": "alle", "sort": "name"})
    assert _reihe(antwort) == ["Erika Beispiel", "Max Probe", "Stadtwerke Musterstadt"]
    antwort = kasse.get(seite, {"stand": "alle", "sort": "-betrag"})
    assert _reihe(antwort) == ["Max Probe", "Erika Beispiel", "Stadtwerke Musterstadt"]
    assert 'aria-sort="descending"' in antwort.content.decode()
    # die Sortierung bleibt gemerkt
    assert "sort=-betrag" in kasse.get(seite).url
    # unbekannte Spalte: Vorgabe
    assert _reihe(kasse.get(seite, {"stand": "alle", "sort": "pk; drop"}))[0] == "Erika Beispiel"
    # „Spenden auswählen“ und „Eindeutige Spenden“ lassen sich ebenso sortieren
    Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    for name in ("spenden_auswaehlen", "eindeutige"):
        html = kasse.get(reverse(f"bank:{name}"), {"sort": "-name"}).content.decode()
        assert 'class="sortieren' in html


def test_kategorie_bei_eingang_und_wieder_entfernen(kasse, buchungen, recht_geben):
    """Ein Eingang mit Kategorie (z. B. Erstattung) ist keine Spende: kein „Als Spende“ mehr.
    Wird die Kategorie entfernt, ist er wieder offen."""
    from apps.bank import kategorien

    recht_geben(rollen.BUERO, "spenden.erfassen")
    erika, max_, werke = buchungen
    seite = reverse("bank:umsaetze")
    erstattung = _kategorie("Erstattungen")
    kasse.post(reverse("bank:kategorie_setzen", args=[max_.pk]), {"kategorie": erstattung.pk})
    max_.refresh_from_db()
    erika.refresh_from_db()
    assert max_.stand == "uebergangen"
    # vom selben Konto, aber „Spende“ im Verwendungszweck: nicht mit eingeordnet
    assert erika.kategorie is None and erika.stand == "offen"
    html = kasse.get(seite, {"stand": "alle", "q": "Probe"}).content.decode()
    assert reverse("bank:spende", args=[max_.pk]) not in html and "Zurück zu „offen“" not in html
    kasse.post(reverse("bank:kategorie_setzen", args=[max_.pk]), {"kategorie": ""})
    max_.refresh_from_db()
    assert max_.stand == "offen" and max_.kategorie is None
    # gelernt: ein späterer Eingang vom selben Konto bekommt die Kategorie und ist erledigt –
    # außer „Spende“ steht im Verwendungszweck
    kategorien.setzen(max_, erstattung, "karla")
    neu = Umsatz.objects.create(schluessel="m2", datum=max_.datum, betrag=Decimal("9"),
                                iban=max_.iban, name=max_.name, zweck="Erstattung Mai")  # fmt: skip
    mit_wort = Umsatz.objects.create(schluessel="m3", datum=max_.datum, betrag=Decimal("8"),
                                     iban=max_.iban, name=max_.name, zweck="Spende")  # fmt: skip
    kategorien.lernen(Umsatz.objects.filter(pk__in=[neu.pk, mit_wort.pk]))
    neu.refresh_from_db()
    mit_wort.refresh_from_db()
    assert (neu.kategorie, neu.stand) == (erstattung, "uebergangen")
    assert (mit_wort.kategorie, mit_wort.stand) == (erstattung, "offen")


def test_glaeubiger_id_und_mandatsreferenz():
    """Grundlagen der Lastschriften: Gläubiger-ID mit Prüfziffer, Mandatsreferenz eindeutig."""
    from django.core.exceptions import ValidationError
    from django.db import IntegrityError, transaction

    from apps.adressen.models import Bankverbindung
    from apps.bank import lastschriften
    from apps.bank.forms import EinstellungenForm

    assert lastschriften.glaeubiger_id_gueltig("DE98ZZZ09999999999")
    assert lastschriften.glaeubiger_id_gueltig("de98 zzz0 9999 9999 99")
    assert not lastschriften.glaeubiger_id_gueltig("DE97ZZZ09999999999")
    daten = {"tage_zurueck": 30, "nachts_um": 5,
             "glaeubiger_id": "de98zzz09999999999"}  # fmt: skip
    form = EinstellungenForm(daten, instance=BankEinstellungen.laden())
    assert form.is_valid() and form.cleaned_data["glaeubiger_id"] == "DE98ZZZ09999999999"
    assert not EinstellungenForm(daten | {"glaeubiger_id": "DE97ZZZ09999999999"},
                                 instance=BankEinstellungen.laden()).is_valid()  # fmt: skip
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    max_ = Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    bv = Bankverbindung(adresse=erika, mandatsreferenz="Ü-1")
    try:
        bv.full_clean()
        raise AssertionError("Umlaut in der Mandatsreferenz muss abgelehnt werden")
    except ValidationError as fehler:
        assert "mandatsreferenz" in fehler.message_dict
    Bankverbindung.objects.create(adresse=erika, mandatsreferenz="WISO-17")
    with transaction.atomic():
        try:
            Bankverbindung.objects.create(adresse=max_, mandatsreferenz="WISO-17")
            raise AssertionError("doppelte Mandatsreferenz")
        except IntegrityError:
            pass
    assert lastschriften.mandatsreferenz_vorschlag(max_) == f"BT-{max_.nummer}"


# --- Lastschriften (ADR 0199) ----------------------------------------------------------------


def test_lastschriften_erstellen_und_einreichen(kasse, bank, recht_geben, monkeypatch):
    import datetime as dt2

    from django.utils import timezone

    from apps.adressen.models import Bankverbindung
    from apps.bank import lastschriften as ls
    from apps.bank.models import Lastschriftlauf

    # Uhr anhalten: Der Test rechnet mit festen Tagen rund um den Jahreswechsel 2026/27.
    fest = timezone.make_aware(dt2.datetime(2026, 12, 10, 12, 0))
    monkeypatch.setattr(timezone, "now", lambda: fest)
    recht_geben(rollen.BUERO, "bank.lastschriften")
    zugang = _eingerichtet(kasse, bank)
    e = BankEinstellungen.laden()
    seite = reverse("bank:lastschriften_neu")
    # ohne Gläubiger-ID geht es nicht
    assert "Gläubiger-Identifikationsnummer" in kasse.get(seite).content.decode()
    e.glaeubiger_id = "DE98ZZZ09999999999"
    e.save()
    faellig = dt2.date(2027, 1, 1)
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    Bankverbindung.objects.create(adresse=erika, iban="DE89370400440532013000",
                                  mandat_erteilt_am=dt2.date(2025, 2, 3), abo="monat",
                                  abo_betrag=Decimal("12.50"), mandatsreferenz="MV-17")  # fmt: skip
    max_ = Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    bv_max = Bankverbindung.objects.create(adresse=max_, iban="DE02120300000000202051",
                                           mandat_erteilt_am=dt2.date(2025, 1, 1),
                                           abo="quartal", abo_betrag=Decimal("30"))  # fmt: skip
    ohne = Adresse.objects.create(art="person", vorname="Ohne", nachname="Mandat")
    Bankverbindung.objects.create(adresse=ohne, iban="DE02500105170137075030")
    abgelaufen = Adresse.objects.create(art="person", vorname="Alt", nachname="Mandat")
    Bankverbindung.objects.create(adresse=abgelaufen, iban="DE02500105170137075030",
                                  mandat_erteilt_am=dt2.date(2020, 1, 1),
                                  mandat_gueltig_bis=dt2.date(2026, 6, 30))  # fmt: skip
    zeilen = ls.kandidaten(faellig)
    assert [(z["adresse"], z["abo_faellig"]) for z in zeilen] == [(erika, True), (max_, True)]
    assert [z["adresse"] for z in ls.kandidaten(dt2.date(2027, 2, 1)) if z["abo_faellig"]] == [
        erika]  # fmt: skip
    assert ls.faellig_vorschlag(dt2.date(2026, 12, 30)) == dt2.date(2027, 1, 1)
    assert ls.faellig_vorschlag(dt2.date(2026, 12, 31)) == dt2.date(2027, 2, 1)
    assert ls.faellig_vorschlag(dt2.date(2026, 12, 10)) == dt2.date(2027, 1, 1)
    html = kasse.get(seite, {"faellig": "2027-01-01"}).content.decode()
    assert "Erika Beispiel" in html and "Ohne Mandat" not in html and "Alt Mandat" not in html
    # nichts ist von selbst angehakt, es gibt auch kein „alle anhaken“
    assert " checked" not in html.split('id="bank-lastschrift-auswahl"')[1].split("</table>")[0]
    assert 'data-alle="bank"' not in html and "fällig</span>" in html
    # Entwurf anlegen: Max bekommt eine Mandatsreferenz
    antwort = kasse.post(seite, {"faellig": "2027-01-01", "bank": [erika.bank.pk, bv_max.pk],
                                 f"betrag_{erika.bank.pk}": "12,50", f"zweck_{erika.bank.pk}":
                                 "Spende Januar – Dank für Ihre Hilfe", f"betrag_{bv_max.pk}": "30",
                                 f"zweck_{bv_max.pk}": "Spende Quartal"})  # fmt: skip
    lauf = Lastschriftlauf.objects.get()
    assert antwort.url == reverse("bank:lastschriftlauf", args=[lauf.pk])
    bv_max.refresh_from_db()
    assert bv_max.mandatsreferenz == f"BT-{max_.nummer}"
    assert lauf.stand == "entwurf" and lauf.summe == Decimal("42.50")
    assert [p.zweck for p in lauf.posten.order_by("name")] == [
        "Spende Januar - Dank fuer Ihre Hilfe", "Spende Quartal"]  # fmt: skip
    # einreichen über den eigenen Zugang
    konto = zugang.konten.get()
    seite_lauf = reverse("bank:lastschriftlauf", args=[lauf.pk])
    kasse.post(seite_lauf, {"aktion": "einreichen", "konto": konto.pk, "pin": PIN})
    art, daten = bank.auftraege[-1]
    assert art == "lastschriften" and daten["konto"] == konto.aq_id
    assert daten["glaeubiger"] == "DE98ZZZ09999999999" and daten["faellig"] == "20270101"
    assert {p["mandat"] for p in daten["posten"]} == {"MV-17", f"BT-{max_.nummer}"}
    lauf.refresh_from_db()
    assert lauf.stand == "laeuft" and lauf.eingereicht_von == "karla"
    assert "Bitte jetzt in der Banking-App freigeben" in kasse.get(seite_lauf).content.decode()
    kasse.post(seite_lauf, {"aktion": "freigegeben"})
    kasse.get(seite_lauf)
    lauf.refresh_from_db()
    assert lauf.stand == "eingereicht" and lauf.meldung == ""
    assert "bei der Bank eingereicht" in kasse.get(reverse("bank:lastschriften")).content.decode()


def test_lastschrift_ohne_bestaetigung_der_bank_bleibt_sichtbar(admin, admin_client, monkeypatch):
    """Sagt die Bank nichts zum Auftrag, steht er als eingereicht da, aber mit Warnung."""
    import datetime as dt2

    from apps.bank import dienst
    from apps.bank import lastschriften as ls
    from apps.bank.models import Bankzugang, Lastschriftlauf

    zugang = Bankzugang.objects.create(benutzer=admin, name="Testbank")
    lauf = Lastschriftlauf.objects.create(faellig_am=dt2.date(2027, 1, 1), zugang=zugang,
                                          glaeubiger_id="DE98ZZZ09999999999",
                                          stand=Lastschriftlauf.Stand.LAEUFT)  # fmt: skip
    hinweis = "Die Bank hat den Eingang nicht ausdrücklich bestätigt – bitte nachsehen."
    monkeypatch.setattr(dienst, "stand", lambda k: {
        "art": "lastschriften", "stand": "fertig",
        "ergebnis": {"eingereicht": 1, "bestaetigt": False, "hinweis": hinweis}})  # fmt: skip
    monkeypatch.setattr(dienst, "auftrag", lambda *a, **k: {})
    ls.fortschreiben(lauf)
    lauf.refresh_from_db()
    assert lauf.stand == "eingereicht" and lauf.meldung == hinweis
    html = admin_client.get(reverse("bank:lastschriftlauf", args=[lauf.pk])).content.decode()
    assert hinweis in html and 'class="marke-warnung"' in html


def test_lastschrift_steht_in_der_auskunft(admin_client, pdf_text):
    import datetime as dt2

    from apps.bank.models import Lastschriftlauf, Lastschriftposten

    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    lauf = Lastschriftlauf.objects.create(faellig_am=dt2.date(2027, 1, 1),
                                          glaeubiger_id="DE98ZZZ09999999999")  # fmt: skip
    Lastschriftposten.objects.create(lauf=lauf, adresse=erika, name="Erika Beispiel",
                                     iban="DE89370400440532013000", mandatsreferenz="MV-17",
                                     mandat_datum=dt2.date(2025, 2, 3), betrag=Decimal("12.50"),
                                     zweck="Spende Januar")  # fmt: skip
    text = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[erika.pk])))
    assert "Lastschriften" in text and "01.01.2027" in text and "MV-17" in text


def test_eingereichter_lauf_in_den_papierkorb_und_im_adressbuch(admin_client):
    """Eingereichte Läufe lassen sich löschen (nur in bintafeln), laufende nicht; die
    Lastschriften einer Adresse stehen auf ihrer Seite im Adressbuch."""
    import datetime as dt2

    from apps.bank.models import Lastschriftlauf, Lastschriftposten
    from apps.core.models import PapierkorbEintrag

    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    lauf = Lastschriftlauf.objects.create(faellig_am=dt2.date(2027, 1, 1),
                                          glaeubiger_id="DE98ZZZ09999999999",
                                          stand=Lastschriftlauf.Stand.EINGEREICHT)  # fmt: skip
    Lastschriftposten.objects.create(lauf=lauf, adresse=erika, name="Erika Beispiel",
                                     iban="DE89370400440532013000", mandatsreferenz="MV-17",
                                     mandat_datum=dt2.date(2025, 2, 3), betrag=Decimal("12.50"),
                                     zweck="Spende Januar")  # fmt: skip
    html = admin_client.get(reverse("adressen:adresse", args=[erika.pk])).content.decode()
    teil = html.split('id="lastschriften"')[1]
    assert "01.01.2027" in teil and "12,50 €" in teil and "Spende Januar" in teil
    assert reverse("bank:lastschriftlauf", args=[lauf.pk]) in teil
    seite = reverse("bank:lastschriftlauf", args=[lauf.pk])
    assert "In den Papierkorb legen" in admin_client.get(seite).content.decode()
    # während des Einreichens nicht
    Lastschriftlauf.objects.filter(pk=lauf.pk).update(stand=Lastschriftlauf.Stand.LAEUFT)
    admin_client.post(seite, {"aktion": "verwerfen"})
    assert Lastschriftlauf.objects.filter(pk=lauf.pk).exists()
    Lastschriftlauf.objects.filter(pk=lauf.pk).update(stand=Lastschriftlauf.Stand.EINGEREICHT)
    antwort = admin_client.post(seite, {"aktion": "verwerfen"})
    assert antwort.url == reverse("bank:lastschriften")
    assert not Lastschriftlauf.objects.exists() and not Lastschriftposten.objects.exists()
    assert PapierkorbEintrag.objects.filter(art="Lastschriftlauf").count() == 1
    html = admin_client.get(reverse("adressen:adresse", args=[erika.pk])).content.decode()
    assert "Noch keine Lastschriften." in html


def test_lastschriften_nur_mit_recht_und_eigenem_zugang(kasse, bank):
    assert kasse.get(reverse("bank:lastschriften")).status_code == 403


def test_ausgaenge_sind_nie_offen(kasse, buchungen):
    """Abbuchungen sind nie Spenden: kein „offen“, kein „Keine Spende“, nur die Kategorie."""
    erika, max_, werke = buchungen
    html = kasse.get(
        reverse("bank:umsaetze"), {"stand": "alle", "q": "Stadtwerke"}
    ).content.decode()
    assert "Ausgang" in html and ">Keine Spende</button>" not in html
    html = kasse.get(reverse("bank:umsaetze"), {"stand": "alle", "q": "Erika"}).content.decode()
    assert ">Keine Spende</button>" in html
    # Kategorie entfernen macht einen Ausgang nicht wieder offen
    from apps.bank import kategorien

    Umsatz.objects.filter(pk=werke.pk).update(stand="uebergangen")
    werke.refresh_from_db()
    kategorien.setzen(werke, None, "karla")
    werke.refresh_from_db()
    assert werke.stand == "uebergangen"


def test_vorschlag_mit_titel_und_ganzer_anschrift(kasse, recht_geben):
    """Vorschläge zeigen den Titel und die ganze Anschrift; nennt die Bank einen Titel, der im
    Adressbuch fehlt, lässt er sich beim Übernehmen dorthin übertragen."""
    recht_geben(rollen.BUERO, "spenden.erfassen", "adressen.bearbeiten")
    paul = Adresse.objects.create(art="person", vorname="Paul Rüdiger", nachname="Beispiel",
                                  strasse="Feldweg 2", plz="12345", ort="Musterstadt")  # fmt: skip
    heute = timezone.localdate()
    u = Umsatz.objects.create(
        schluessel="t1",
        datum=heute,
        betrag=Decimal("20"),
        name="Dr. Paul Rüdiger Beispiel",
        zweck="Spende und Dank",
    )
    assert bankspenden.titel_laut_bank(u.name) == "Dr."
    assert bankspenden.titel_laut_bank("Prof. Dr. med. Erika Muster") == "Prof. Dr. med."
    assert bankspenden.titel_laut_bank("Drago Muster") == ""
    seite = reverse("bank:spende", args=[u.pk])
    html = kasse.get(seite).content.decode()
    assert "Paul Rüdiger Beispiel</strong>, Feldweg 2, 12345 Musterstadt" in html
    assert "Laut Bank „Dr.“ – im Adressbuch steht kein Titel" in html
    kasse.post(seite, {"adresse": paul.pk, f"titel_{paul.pk}": "Dr.", "anschrift": "behalten"})
    paul.refresh_from_db()
    u.refresh_from_db()
    assert paul.titel == "Dr." and u.stand == "spende"
    # steht der Titel im Adressbuch, wird er angezeigt
    u2 = Umsatz.objects.create(
        schluessel="t2",
        datum=heute,
        betrag=Decimal("21"),
        name="Dr. Paul Rüdiger Beispiel",
        zweck="Spende",
    )
    html = kasse.get(reverse("bank:spende", args=[u2.pk])).content.decode()
    assert "Dr. Paul Rüdiger Beispiel</strong>" in html and "steht kein Titel" not in html


def _mitarbeitende():
    from apps.personal.models import Arbeitsvertrag

    leute = []
    for benutzername, vor, nach in (("ute", "Ute", "Beispiel"), ("jan", "Jan", "Probe")):
        p = Benutzer.objects.create_user(benutzername, first_name=vor, last_name=nach)
        Arbeitsvertrag.objects.create(benutzer=p, beginn=dt.date(2025, 1, 1), wochenstunden=20,
                                      urlaubstage=24)  # fmt: skip
        leute.append(p)
    return leute


def test_personalkosten_zuordnen_vorschlagen_und_auswerten(kasse, recht_geben, pdf_text):
    """Gehälter und Krankenkasse den Mitarbeitenden zuordnen (ADR 0201): nur in Kategorien mit
    „Wird Mitarbeitenden zugeordnet“, Summe auf den Cent, Vorschläge nach Name und nach dem letzten
    Mal, Übersicht je Person und Monat, Abschnitt auf der Seite der Person, Auskunft."""
    from apps.bank import personalkosten
    from apps.bank.models import Personalposten
    from apps.konten import auskunft

    ute, jan = _mitarbeitende()
    gehalt, kasse_kat = _kategorie("Gehälter"), _kategorie("Krankenversicherung")
    assert gehalt.personen and kasse_kat.personen and not _kategorie("Einkäufe").personen
    u1 = Umsatz.objects.create(
        schluessel="g1",
        datum=dt.date(2026, 3, 31),
        betrag=Decimal("-1500"),
        name="UTE BEISPIEL",
        zweck="Gehalt März",
        kategorie=gehalt,
    )
    kk = Umsatz.objects.create(
        schluessel="k1",
        datum=dt.date(2026, 3, 15),
        betrag=Decimal("-700"),
        name="AOK Musterland",
        zweck="Beitrag 03",
        kategorie=kasse_kat,
    )
    seite = reverse("bank:personen_zuordnen", args=[u1.pk])
    # ohne das Recht „Personal“ weder Seite noch Namen in der Liste
    assert kasse.get(seite).status_code == 403
    assert "Personen zuordnen" not in kasse.get(reverse("bank:umsaetze")).content.decode()
    recht_geben(rollen.BUERO, "personal.sehen")
    assert "Personen zuordnen" in kasse.get(reverse("bank:umsaetze")).content.decode()
    # Vorschlag nach dem Namen laut Bank
    antwort = kasse.get(seite)
    assert "Name laut Bank" in antwort.content.decode()
    assert antwort.context["zeilen"][0] == (ute.pk, Decimal("1500"))
    kasse.post(seite, {"person_0": ute.pk, "betrag_0": "1500,00"})
    assert [(p.person, p.betrag) for p in u1.personalposten.all()] == [(ute, Decimal("-1500"))]
    # Krankenkasse aufgeteilt: Summe muss stimmen
    seite_kk = reverse("bank:personen_zuordnen", args=[kk.pk])
    antwort = kasse.post(seite_kk, {"person_0": ute.pk, "betrag_0": "400",
                                    "person_1": jan.pk, "betrag_1": "200"})  # fmt: skip
    assert "ergeben 600,00 €" in antwort.content.decode() and not kk.personalposten.exists()
    assert len(antwort.context["zeilen"]) == 4  # zwei eingetragene, zwei leere mehr
    kasse.post(seite_kk, {"person_0": ute.pk, "betrag_0": "400", "person_1": jan.pk,
                          "betrag_1": "300"})  # fmt: skip
    assert kk.personalposten.count() == 2
    # im nächsten Monat: gleicher Empfänger, gleicher Betrag → Vorschlag wie damals
    kk2 = Umsatz.objects.create(
        schluessel="k2",
        datum=dt.date(2026, 4, 15),
        betrag=Decimal("-700"),
        name="AOK Musterland",
        zweck="Beitrag 04",
        kategorie=kasse_kat,
    )
    vorschlag, herkunft = personalkosten.vorschlag(kk2)
    assert {(p, b) for p, b in vorschlag} == {(ute, Decimal("400")), (jan, Decimal("300"))}
    assert "15.03.2026" in herkunft
    # nur Personen mit Arbeitsvertrag, nur passende Kategorien
    fremd = Benutzer.objects.create_user("fremd")
    antwort = kasse.post(reverse("bank:personen_zuordnen", args=[kk2.pk]),
                         {"person_0": fremd.pk, "betrag_0": "700"})  # fmt: skip
    assert "Arbeitsvertrag" in antwort.content.decode()
    strom = Umsatz.objects.create(schluessel="s1", datum=dt.date(2026, 3, 1), betrag=Decimal("-9"),
                                  name="Stadtwerke", kategorie=_kategorie("Einkäufe"))  # fmt: skip
    antwort = kasse.post(reverse("bank:personen_zuordnen", args=[strom.pk]),
                         {"person_0": ute.pk, "betrag_0": "9"})  # fmt: skip
    assert not strom.personalposten.exists()
    # Liste zeigt die Namen, Übersicht rechnet je Person und Monat
    html = kasse.get(reverse("bank:umsaetze")).content.decode()
    assert "Ute Beispiel, Jan Probe" in html or "Jan Probe, Ute Beispiel" in html
    daten = personalkosten.uebersicht(2026)
    zeilen = {z["person"]: z for z in daten["zeilen"]}
    assert zeilen[ute]["summe"] == Decimal("1900") and zeilen[ute]["monate"][2] == Decimal("1900")
    assert dict(zeilen[ute]["kategorien"]) == {"Gehälter": Decimal("1500"),
                                               "Krankenversicherung": Decimal("400")}  # fmt: skip
    assert daten["summe"] == Decimal("2200")
    html = kasse.get(reverse("bank:personalkosten"), {"jahr": "2026"}).content.decode()
    assert "Personalkosten 2026" in html and "2200,00" in html
    html = kasse.get(reverse("personal:person", args=[ute.pk]), {"jahr": "2026"}).content.decode()
    assert 'id="personalkosten"' in html and "1900,00" in html
    # dort auch die einzelnen Zahlungen, die aufgeteilte mit dem Gesamtbetrag
    zahlungen = html.split('id="personalkosten-zahlungen"')[1].split("</table>")[0]
    assert "31.03.2026" in zahlungen and "Gehalt März" in zahlungen and "1500,00" in zahlungen
    assert "15.03.2026" in zahlungen and "AOK Musterland" in zahlungen
    assert "Anteil an 700,00" in zahlungen and zahlungen.count("Anteil an") == 1
    assert zahlungen.index("15.03.2026") < zahlungen.index("31.03.2026")
    assert reverse("bank:umsatz", args=[u1.pk]) in zahlungen
    assert [p["kosten"] for p in personalkosten.uebersicht(2026, ute)["posten"]] == [
        Decimal("400"),
        Decimal("1500"),
    ]
    assert personalkosten.uebersicht(2026)["posten"] == []
    # Zuordnung aufheben
    kasse.post(seite_kk, {"aufheben": "1"})
    assert not kk.personalposten.exists()
    # Auskunft der Person
    antwort = HttpResponse(auskunft.mitarbeiter_pdf(ute), "application/pdf")
    text = pdf_text(antwort)
    assert "Personalkosten aus den Kontoumsätzen" in text and "1500,00" in text
    assert Personalposten.objects.filter(person=jan).count() == 0


def test_personen_zuordnen_ganzer_betrag_und_gleicher_empfaenger(kasse, recht_geben):
    """Ohne Vorschlag steht der ganze Betrag in der ersten Zeile; ging an denselben Empfänger schon
    einmal ein anderer Betrag, sind die Personen von damals vorgewählt – eine allein mit dem ganzen
    Betrag, mehrere ohne Beträge."""
    from apps.bank import personalkosten

    recht_geben(rollen.BUERO, "personal.sehen")
    ute, jan = _mitarbeitende()
    kk = _kategorie("Krankenversicherung")

    def umsatz(schluessel, tag, betrag, name="Kasse Erfunden"):
        return Umsatz.objects.create(schluessel=schluessel, datum=dt.date(2026, 3, tag),
                                     betrag=Decimal(betrag), name=name, kategorie=kk)  # fmt: skip

    erster = umsatz("e1", 1, "-250")
    antwort = kasse.get(reverse("bank:personen_zuordnen", args=[erster.pk]))
    html = antwort.content.decode()
    assert antwort.context["zeilen"][0] == (None, Decimal("250"))
    assert "data-auto" in html and "data-aufteilen" in html
    assert "aufteilen_rechner.js" in html
    kasse.post(reverse("bank:personen_zuordnen", args=[erster.pk]),
               {"person_0": ute.pk, "betrag_0": "250,00"})  # fmt: skip
    # gleicher Empfänger, anderer Betrag: dieselbe Person mit dem ganzen Betrag
    zweiter = umsatz("e2", 15, "-260")
    vorschlag, herkunft = personalkosten.vorschlag(zweiter)
    assert vorschlag == [(ute, Decimal("260"))] and "01.03.2026" in herkunft
    antwort = kasse.get(reverse("bank:personen_zuordnen", args=[zweiter.pk]))
    assert antwort.context["zeilen"][0] == (ute.pk, Decimal("260"))
    # zwei Personen beim letzten Mal: beide vorgewählt, Beträge offen, nichts rechnet vor
    personalkosten.zuordnen(zweiter, [(ute.pk, Decimal("200")), (jan.pk, Decimal("60"))], "Test")
    dritter = umsatz("e3", 28, "-300")
    vorschlag, herkunft = personalkosten.vorschlag(dritter)
    assert vorschlag == [(ute, None), (jan, None)] and "Beträge bitte eintragen" in herkunft
    antwort = kasse.get(reverse("bank:personen_zuordnen", args=[dritter.pk]))
    assert antwort.context["zeilen"][:2] == [(ute.pk, None), (jan.pk, None)]
    assert not antwort.context["auto"]
    # anderer Empfänger: kein Vorschlag aus diesen Zuordnungen
    assert personalkosten.vorschlag(umsatz("e4", 29, "-300", name="Andere Kasse"))[0] == []
    # schon zugeordnet: die gespeicherte Zuordnung, nichts wird vorgerechnet
    antwort = kasse.get(reverse("bank:personen_zuordnen", args=[zweiter.pk]))
    assert not antwort.context["auto"]
    # Seite „ändern“: nur die Aufteilung auf Personen, kein Aufteilen auf Kategorien (ADR 0247)
    from apps.bank import aufteilen

    aendern = reverse("bank:umsatz_aendern", args=[zweiter.pk])
    html = kasse.get(aendern).content.decode()
    assert "Auf Personen aufgeteilt" in html and "Zuordnung ändern" in html
    assert "200,00 €" in html and "Auf mehrere Kategorien oder Spender aufteilen" not in html
    assert not aufteilen.aufteilbar(zweiter)
    # noch nicht zugeordnet: Knopf „Personen zuordnen“, Kategorien aufteilen geht
    html = kasse.get(reverse("bank:umsatz_aendern", args=[dritter.pk])).content.decode()
    assert "Personen zuordnen" in html and "Auf mehrere Kategorien oder Spender aufteilen" in html
    # „Zuordnung ändern“ von dort führt dorthin zurück
    zurueck = f"{aendern}?zurueck=%2Fbank%2F"
    antwort = kasse.post(reverse("bank:personen_zuordnen", args=[zweiter.pk]), {
        "zurueck": zurueck, "person_0": ute.pk, "betrag_0": "260,00"})  # fmt: skip
    assert antwort.status_code == 302 and antwort.url == zurueck


CLIENT_ID = "AbCdEf-erfundene_Client-ID-0123456789"
SECRET = "EfGh_erfundenes-Secret-0123456789"


def test_paypal_zugang_einrichten_und_abrufen(kasse, bank):
    """PayPal über die REST-API (ADR 0207): Client-ID und Secret statt Bank und PIN; das eine Konto
    wird ohne Auswahl übernommen; das Secret liegt verschlüsselt und wird nie angezeigt."""
    bank.umsaetze = {"1": [{"datum": "20.11.2026", "betrag": "15.00", "name": "Max Probe",
                            "iban": "", "zweck": "Spende · PayPal ERFUNDEN0001"}]}  # fmt: skip
    seite = reverse("bank:zugang_neu") + "?art=paypal"
    html = kasse.get(seite).content.decode()
    assert "PayPal-Zugang einrichten" in html and "Client-ID" in html and "Sandbox" in html
    assert "Bankleitzahl" not in html and "Online-Banking-PIN" not in html
    assert "API-Benutzername" not in html and "Signatur" not in html
    antwort = kasse.post(seite, {"name": "PayPal", "anmeldename": "-x x", "secret": SECRET})
    assert antwort.status_code == 200 and not Bankzugang.objects.exists()
    antwort = kasse.post(seite, {"name": "PayPal", "anmeldename": CLIENT_ID, "secret": SECRET,
                                 "sandbox": "on"})  # fmt: skip
    zugang = Bankzugang.objects.get()
    assert antwort.url == reverse("bank:zugang", args=[zugang.pk])
    art, daten = bank.auftraege[-1]
    assert art == "paypal" and daten["client_id"] == CLIENT_ID and daten["pin"] == SECRET
    assert daten["umgebung"] == "sandbox"
    assert zugang.paypal and geheimnis.entschluesseln(zugang.pin_verschluesselt) == SECRET
    assert SECRET not in zugang.pin_verschluesselt
    url = reverse("bank:zugang", args=[zugang.pk])
    html = kasse.get(url).content.decode()
    zugang.refresh_from_db()
    assert zugang.eingerichtet and zugang.konten.get().bezeichnung == "PayPal"
    assert "Andere Konten wählen" not in html and "Automatischer Abruf" in html
    assert "Verbindung testen" in html and SECRET not in html  # nie wieder angezeigt
    assert "Die Verbindung zu PayPal steht" in html
    # nächtlicher Abruf ohne PIN-Frage
    kasse.post(url, {"aktion": "speichern", "naechtlich": "on"})
    zugang.refresh_from_db()
    assert zugang.naechtlich and zugang.pin_gespeichert
    kasse.post(url, {"aktion": "abrufen"})
    art, daten = bank.auftraege[-1]
    assert art == "abrufen" and daten["paypal"] is True and daten["konten"] == ["1"]
    assert daten["client_id"] == CLIENT_ID and daten["pin"] == SECRET
    kasse.get(url)
    assert Umsatz.objects.get().name == "Max Probe"
    # „Verbindung testen“ mit dem gespeicherten Secret; Konto und Umsätze bleiben
    kasse.post(url, {"aktion": "testen"})
    art, daten = bank.auftraege[-1]
    assert art == "paypal" and daten["pin"] == SECRET
    assert "Die Verbindung zu PayPal steht" in kasse.get(url).content.decode()
    assert zugang.konten.count() == 1 and Umsatz.objects.count() == 1
    # auf „Live“ umstellen, Secret leer lassen: das gespeicherte gilt weiter
    kasse.post(url, {"aktion": "verbinden", "name": "PayPal", "anmeldename": CLIENT_ID,
                     "secret": ""})  # fmt: skip
    art, daten = bank.auftraege[-1]
    assert daten["umgebung"] == "live" and daten["pin"] == SECRET
    kasse.get(url)
    # abgelehnte Zugangsdaten: Meldung von PayPal
    kasse.post(url, {"aktion": "verbinden", "name": "PayPal", "anmeldename": CLIENT_ID,
                     "secret": "Abgelehnt-erfunden-0123456789"})  # fmt: skip
    assert "lehnt Client-ID oder Secret ab" in kasse.get(url).content.decode()


def test_paypal_alter_zugang_wird_neu_verbunden(kasse, bank):
    """Ein Zugang der alten Schnittstelle behält Konto und Umsätze; das Konto entsteht beim neuen
    Verbinden nicht doppelt."""
    zugang = Bankzugang.objects.create(benutzer=kasse.benutzer, art="paypal", name="PayPal",
                                       anmeldename="verein_api1.example.org")  # fmt: skip
    alt = Bankkonto.objects.create(zugang=zugang, aq_id="2", nummer="PayPal", bezeichnung="PayPal")
    Umsatz.objects.create(schluessel="alt", konto=alt, datum=dt.date(2026, 11, 1), betrag=5)
    url = reverse("bank:zugang", args=[zugang.pk])
    assert "noch nicht mit PayPal verbunden" in kasse.get(url).content.decode()
    with pytest.raises(dienst.BankFehler):  # ohne Secret kein Verbinden
        ablauf.paypal_verbinden(zugang)
    kasse.post(url, {"aktion": "verbinden", "name": "PayPal", "anmeldename": CLIENT_ID,
                     "secret": SECRET})  # fmt: skip
    kasse.get(url)
    konto = zugang.konten.get()
    assert konto.pk == alt.pk and konto.aq_id == "1" and konto.umsaetze.count() == 1


def test_bescheinigte_spende_steht_gruen_in_der_liste(kasse, eingang):
    """„als Spende übernommen und bescheinigt“ grün, ohne Bescheinigung wie bisher."""
    from apps.spenden.models import Spende

    spende = Spende.objects.create(adresse=_adresse(), datum=eingang.datum, betrag=eingang.betrag)
    Umsatz.objects.filter(pk=eingang.pk).update(stand="spende", spende=spende)
    html = kasse.get(reverse("bank:umsaetze")).content.decode()
    assert "marke-bescheinigt" not in html
    Spende.objects.filter(pk=spende.pk).update(verschickt_von_hand=True)
    html = kasse.get(reverse("bank:umsaetze")).content.decode()
    assert 'class="marke-ok marke-bescheinigt"' in html and "und bescheinigt" in html
