"""Spenden-Abo: Art und nächster Einzug an der Adresse; der Tag rückt nach einem eingereichten
Lastschriftlauf weiter."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse, Bankverbindung
from apps.bank import lastschriften as ls
from apps.bank.models import Lastschriftlauf, Lastschriftposten

pytestmark = pytest.mark.django_db
IBAN = "DE89370400440532013000"


def _abo(abo, **mehr):
    a = Adresse.objects.create(art="person", vorname="Erika", nachname=f"Beispiel-{abo}")
    return Bankverbindung.objects.create(adresse=a, iban=IBAN if abo == "monat" else "",
                                         mandat_erteilt_am=dt.date(2025, 1, 1), abo=abo,
                                         abo_betrag=Decimal("12.50"), **mehr)  # fmt: skip


def test_naechster_einzug_nach_rhythmus_und_eingetragen():
    heute = dt.date(2026, 12, 1)
    assert _abo("monat").naechster_einzug(heute) == dt.date(2026, 12, 1)
    assert _abo("monat").naechster_einzug(dt.date(2026, 12, 2)) == dt.date(2027, 1, 1)
    assert _abo("quartal").naechster_einzug(dt.date(2027, 2, 10)) == dt.date(2027, 4, 1)
    assert _abo("halbjahr").naechster_einzug(dt.date(2027, 2, 10)) == dt.date(2027, 7, 1)
    assert _abo("jahr").naechster_einzug(dt.date(2027, 2, 10)) == dt.date(2028, 1, 1)
    # ein eingetragener Tag gilt, auch wenn er schon vorbei ist (überfällig)
    eigen = _abo("jahr", abo_naechster_einzug=dt.date(2026, 6, 1))
    assert eigen.naechster_einzug(heute) == dt.date(2026, 6, 1)
    eigen.einzug_weiter(dt.date(2026, 6, 1))
    assert eigen.abo_naechster_einzug == dt.date(2027, 6, 1)
    ohne = Bankverbindung(abo="", abo_betrag=None)
    assert ohne.naechster_einzug(heute) is None


def test_adressseite_zeigt_abo_und_naechsten_einzug(admin_client):
    bank = _abo("quartal", abo_naechster_einzug=dt.date(2027, 4, 1))
    html = admin_client.get(reverse("adressen:adresse", args=[bank.adresse_id])).content.decode()
    assert "je Quartal" in html and "Nächster Einzug" in html and "01.04.2027" in html
    nur_iban = Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    Bankverbindung.objects.create(adresse=nur_iban, iban=IBAN)
    html = admin_client.get(reverse("adressen:adresse", args=[nur_iban.pk])).content.decode()
    assert "kein Spenden-Abo eingetragen" in html and "Nächster Einzug" not in html
    # das Feld steht im Formular der Bankverbindung
    html = admin_client.get(reverse("adressen:bankdaten", args=[bank.adresse_id])).content.decode()
    assert "Nächster Einzug am" in html


def test_faellig_nach_eingetragenem_tag_und_weiter_nach_dem_einreichen():
    jahr = _abo("monat")
    jahr.abo, jahr.abo_naechster_einzug = "jahr", dt.date(2027, 3, 1)
    jahr.save()
    # Jahres-Abo mit Termin im März: im Januar nicht fällig, im März schon
    assert [z["abo_faellig"] for z in ls.kandidaten(dt.date(2027, 1, 1))] == [False]
    zeile = ls.kandidaten(dt.date(2027, 3, 1))[0]
    assert zeile["abo_faellig"] and zeile["naechster"] == dt.date(2027, 3, 1)
    lauf = Lastschriftlauf.objects.create(faellig_am=dt.date(2027, 3, 1),
                                          glaeubiger_id="DE98ZZZ09999999999")  # fmt: skip
    Lastschriftposten.objects.create(lauf=lauf, adresse=jahr.adresse, name="Erika", iban=IBAN,
                                     mandatsreferenz="MV-1", mandat_datum=dt.date(2025, 1, 1),
                                     betrag=Decimal("12.50"))  # fmt: skip
    ls._abos_weiter(lauf)
    jahr.refresh_from_db()
    assert jahr.abo_naechster_einzug == dt.date(2028, 3, 1)
    # ein anderer Betrag war nicht das Abo: der Termin bleibt
    Lastschriftposten.objects.filter(lauf=lauf).update(betrag=Decimal("99"))
    ls._abos_weiter(lauf)
    jahr.refresh_from_db()
    assert jahr.abo_naechster_einzug == dt.date(2028, 3, 1)


def test_faelligkeit_heute_oder_frueher_wird_abgelehnt():
    """Für heute nimmt die Bank keine Lastschrift an; AqBanking verwirft sie dann stillschweigend
    vor dem Senden (keine Freigabe in der App). bintafeln lehnt das deshalb vorher ab."""
    from django.utils import timezone

    from apps.bank.dienst import BankFehler
    from apps.bank.models import BankEinstellungen

    e = BankEinstellungen.laden()
    e.glaeubiger_id = "DE98ZZZ09999999999"
    e.save()
    bank = _abo("monat")
    heute = timezone.localdate()
    for tag in (heute, heute - dt.timedelta(days=3)):
        with pytest.raises(BankFehler, match="zu früh"):
            ls.entwurf_anlegen([{"bank": bank, "betrag": "12.50"}], tag, "Test")
    lauf = ls.entwurf_anlegen([{"bank": bank, "betrag": "12.50"}],
                              heute + dt.timedelta(days=2), "Test")  # fmt: skip
    # ein älterer Entwurf, dessen Tag inzwischen erreicht ist, geht nicht mehr an die Bank
    Lastschriftlauf.objects.filter(pk=lauf.pk).update(faellig_am=heute)
    lauf.refresh_from_db()

    class Zugang:
        pk = 1

    class Konto:
        zugang_id = 1

    with pytest.raises(BankFehler, match="Papierkorb"):
        ls.einreichen(lauf, Zugang(), Konto(), "Test")


def test_gekuendigtes_abo_nach_der_letzten_zahlung_nicht_mehr_einziehen(admin_client, monkeypatch):
    """Kündigung zum 30.09.: im September noch einziehen, ab Oktober nichts mehr."""
    from apps.bank.dienst import BankFehler
    from apps.bank.models import BankEinstellungen

    bank = _abo("monat", abo_letzte_zahlung=dt.date(2026, 9, 30))
    assert bank.naechster_einzug(dt.date(2026, 9, 1)) == dt.date(2026, 9, 1)
    assert bank.naechster_einzug(dt.date(2026, 9, 2)) is None
    assert [z["abo_faellig"] for z in ls.kandidaten(dt.date(2026, 9, 1))] == [True]
    assert ls.kandidaten(dt.date(2026, 10, 1)) == []
    e = BankEinstellungen.laden()
    e.glaeubiger_id = "DE98ZZZ09999999999"
    e.save()
    monkeypatch.setattr(ls, "faellig_pruefen", lambda faellig: None)  # Tage liegen in 2026
    with pytest.raises(BankFehler, match="gekündigt"):
        ls.entwurf_anlegen([{"bank": bank, "betrag": "12.50"}], dt.date(2026, 10, 1), "Test")
    # eingetragener nächster Einzug nach der letzten Zahlung gilt auch nicht mehr
    bank.abo_naechster_einzug = dt.date(2026, 10, 1)
    bank.save()
    assert bank.naechster_einzug(dt.date(2026, 9, 15)) is None
    html = admin_client.get(reverse("adressen:adresse", args=[bank.adresse_id])).content.decode()
    assert "Letzte Zahlung" in html and "30.09.2026" in html and "gekündigt" in html
    # das Feld steht in der Maske und wird gespeichert
    seite = reverse("adressen:bankdaten", args=[bank.adresse_id])
    assert "Letzte Zahlung am" in admin_client.get(seite).content.decode()
    admin_client.post(seite, {"iban": IBAN, "abo": "monat", "abo_betrag": "12,50",
                              "mandat_erteilt_am": "01.01.2025",
                              "abo_letzte_zahlung": "31.12.2026"})  # fmt: skip
    bank.refresh_from_db()
    assert bank.abo_letzte_zahlung == dt.date(2026, 12, 31)
    # ohne Abo bleibt auch keine letzte Zahlung stehen
    admin_client.post(seite, {"iban": IBAN, "abo": "", "abo_letzte_zahlung": "31.12.2026"})
    bank.refresh_from_db()
    assert bank.abo_letzte_zahlung is None


def test_neuer_betrag_ab_stichtag(admin_client):
    """Ein neuer Betrag gilt ab dem Stichtag – vorher der bisherige; in Lastschriften, auf der
    Seite der Adresse und nach Erreichen des Tages als Betrag im Formular."""
    from django.utils import timezone

    morgen = timezone.localdate() + dt.timedelta(days=1)
    bank = _abo("monat", abo_betrag_neu=Decimal("20.00"), abo_betrag_ab=morgen)
    assert bank.abo_betrag_am(morgen - dt.timedelta(days=1)) == Decimal("12.50")
    assert bank.abo_betrag_am(morgen) == Decimal("20.00")
    assert bank.abo_betrag_heute == Decimal("12.50")
    vorher = {z["bank"].pk: z["betrag"] for z in ls.kandidaten(morgen - dt.timedelta(days=1))}
    nachher = {z["bank"].pk: z["betrag"] for z in ls.kandidaten(morgen)}
    assert (vorher[bank.pk], nachher[bank.pk]) == (Decimal("12.50"), Decimal("20.00"))
    html = admin_client.get(reverse("adressen:adresse", args=[bank.adresse_id])).content.decode()
    assert "12,50 €" in html and f"ab {morgen:%d.%m.%Y} 20,00 €" in html
    # ein Lauf zum Stichtag mit dem neuen Betrag rückt das Abo weiter
    from apps.bank.models import BankEinstellungen

    e = BankEinstellungen.laden()
    e.glaeubiger_id = "DE98ZZZ09999999999"
    e.save()
    lauf = ls.entwurf_anlegen([{"bank": bank, "betrag": "20.00", "zweck": "Spende"}], morgen,
                              "Test")  # fmt: skip
    ls._abos_weiter(lauf)
    bank.refresh_from_db()
    assert bank.abo_naechster_einzug is not None
    # Stichtag erreicht: der neue Betrag wird zum Betrag
    assert bank.betrag_umstellen(morgen)
    assert (bank.abo_betrag, bank.abo_betrag_neu, bank.abo_betrag_ab) == (Decimal("20.00"),
                                                                          None, None)  # fmt: skip


def test_neuer_betrag_in_der_maske(admin_client):
    bank = _abo("monat")
    seite = reverse("adressen:bankdaten", args=[bank.adresse_id])
    html = admin_client.get(seite).content.decode()
    assert "Neuer Betrag" in html and "Neuer Betrag gilt ab" in html
    angaben = {"iban": IBAN, "abo": "monat", "abo_betrag": "12,50",
               "mandat_erteilt_am": "01.01.2025"}  # fmt: skip
    # nur eines von beiden: Fehler am Feld
    html = admin_client.post(seite, angaben | {"abo_betrag_neu": "15,00"}).content.decode()
    assert "ab wann der neue Betrag gilt" in html
    html = admin_client.post(seite, angaben | {"abo_betrag_ab": "01.01.2027"}).content.decode()
    assert "Bitte den neuen Betrag angeben" in html
    admin_client.post(seite, angaben | {"abo_betrag_neu": "15,00", "abo_betrag_ab": "01.01.2099"})
    bank.refresh_from_db()
    assert (bank.abo_betrag_neu, bank.abo_betrag_ab) == (Decimal("15.00"), dt.date(2099, 1, 1))
    # ist der Tag erreicht, steht der neue Betrag beim Öffnen als Betrag im Formular
    bank.abo_betrag_ab = dt.date(2025, 1, 1)
    bank.save()
    html = admin_client.get(seite).content.decode()
    assert 'value="15,00"' in html
    # ohne Abo bleibt kein neuer Betrag stehen
    admin_client.post(seite, {"iban": IBAN, "abo": "", "abo_betrag_neu": "15,00",
                              "abo_betrag_ab": "01.01.2099"})  # fmt: skip
    bank.refresh_from_db()
    assert (bank.abo_betrag_neu, bank.abo_betrag_ab) == (None, None)
