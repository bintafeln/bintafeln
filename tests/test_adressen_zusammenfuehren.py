"""Doppelte Adressen zusammenführen (ADR 0202): Vorschau, Wahl je Feld, Umziehen von allem, was
an den Adressen hängt, doppelte Spenden, Hindernisse und Rechte."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.adressen import zusammenfuehren as zf
from apps.adressen.models import Adresse, AdressKategorie, Bankverbindung
from apps.core.models import PapierkorbEintrag
from apps.konten import rollen
from apps.spenden.models import Spende, Zuwendungsbestaetigung

pytestmark = pytest.mark.django_db
SEITE = reverse("adressen:zusammenfuehren")


def _person(vor, nach, **mehr):
    return Adresse.objects.create(art="person", vorname=vor, nachname=nach, **mehr)


def _geld(adresse, tag, betrag="50", **mehr):
    return Spende.objects.create(art="geld", adresse=adresse, datum=tag, betrag=Decimal(betrag),
                                 **mehr)  # fmt: skip


def test_zwei_adressen_werden_eine(admin_client):
    a = _person("Clara", "Mustermann", strasse="Altweg 1", plz="12345", ort="Musterstadt",
                email="clara@example.org", notiz="ruft zurück")  # fmt: skip
    b = _person("", "Clara Mustermann", strasse="Neuweg 9", plz="12345", ort="Musterstadt",
                email="c.mustermann@example.org", telefon="0123 456", notiz="mag Post")  # fmt: skip
    presse = AdressKategorie.objects.get(name="Presse")
    b.kategorien.add(presse)
    spenden = [_geld(a, dt.date(2026, 3, 1)), _geld(b, dt.date(2026, 6, 1), "20"),
               _geld(b, dt.date(2026, 9, 1), "30")]  # fmt: skip
    Bankverbindung.objects.create(adresse=b, iban="DE89370400440532013000", abo="monat",
                                  abo_betrag=Decimal("10"), mandatsreferenz="MV-7",
                                  abo_naechster_einzug=dt.date(2027, 3, 1))  # fmt: skip
    # auch was aus einem Modul an der Adresse hängt, zieht um (hier: eine Lastschrift)
    from apps.bank.models import Lastschriftlauf, Lastschriftposten

    lauf = Lastschriftlauf.objects.create(faellig_am=dt.date(2027, 1, 1),
                                          glaeubiger_id="DE98ZZZ09999999999")  # fmt: skip
    posten = Lastschriftposten.objects.create(
        lauf=lauf, adresse=b, name="Clara Mustermann", iban="DE89370400440532013000",
        mandatsreferenz="MV-7", mandat_datum=dt.date(2025, 2, 3), betrag=Decimal("10"),
    )  # fmt: skip
    # Vorschau: Unterschiede zur Wahl, vorgewählt bleibt die Adresse mit den meisten Spenden
    antwort = admin_client.get(SEITE, {"id": [a.pk, b.pk]})
    html = antwort.content.decode()
    assert antwort.context["bleibt"] == b
    felder = {z["feld"] for z in antwort.context["unterschiede"]}
    assert {"strasse", "email", "nachname"} <= felder and "telefon" not in felder
    assert "3 × Spenden" in html and "Bankverbindung" in html
    # a bleibt, aber mit der Straße von b
    antwort = admin_client.post(SEITE, {"id": [a.pk, b.pk], "bleibt": a.pk,
                                        "feld_strasse": b.pk, "feld_email": a.pk,
                                        "feld_nachname": a.pk})  # fmt: skip
    assert antwort.url == reverse("adressen:adresse", args=[a.pk])
    a.refresh_from_db()
    assert (a.vorname, a.nachname, a.strasse) == ("Clara", "Mustermann", "Neuweg 9")
    assert a.telefon == "0123 456"  # nur bei einer ausgefüllt: von selbst übernommen
    assert a.email == "clara@example.org" and a.email_weitere == "c.mustermann@example.org"
    assert "ruft zurück" in a.notiz and "mag Post" in a.notiz
    assert presse in a.kategorien.all()
    assert {s.adresse_id for s in Spende.objects.filter(pk__in=[s.pk for s in spenden])} == {a.pk}
    assert a.bank.iban == "DE89370400440532013000" and a.bank.mandatsreferenz == "MV-7"
    assert a.bank.abo_naechster_einzug == dt.date(2027, 3, 1)
    posten.refresh_from_db()
    assert posten.adresse_id == a.pk
    assert not Adresse.objects.filter(pk=b.pk).exists()
    assert "zusammengeführt mit Clara Mustermann" in PapierkorbEintrag.objects.get().bezeichnung


def test_doppelte_spenden_nur_eine_bleibt(admin_client):
    a, b = _person("Max", "Probe"), _person("", "Max Probe")
    eins = _geld(a, dt.date(2026, 5, 1), "100")
    zwei = _geld(b, dt.date(2026, 5, 3), "100", belegnummer="B-17")  # 2 Tage: dieselbe Spende
    fern = _geld(b, dt.date(2026, 5, 5), "100")  # 4 Tage nach der ersten: eine andere
    zb = Zuwendungsbestaetigung.objects.create(nummer=1, art="geld", adresse=a,
                                               ausgestellt_am=dt.date(2026, 2, 1),
                                               betrag=Decimal("7"))  # fmt: skip
    bestaetigt = _geld(a, dt.date(2026, 1, 10), "7", bestaetigung=zb)
    zwilling = _geld(b, dt.date(2026, 1, 11), "7")
    paare = {(p.bleibt.pk, p.weg.pk) for p in zf.doppelte_spenden([a, b])}
    # die mit Beleg bleibt, die bestätigte bleibt immer
    assert paare == {(zwei.pk, eins.pk), (bestaetigt.pk, zwilling.pk)}
    html = admin_client.get(SEITE, {"id": [a.pk, b.pk]}).content.decode()
    assert "Doppelte Spenden" in html and html.count('name="spende_weg"') == 2
    # nur das erste Paar bestätigt; eine nicht vorgeschlagene Spende lässt sich nicht entfernen
    admin_client.post(SEITE, {"id": [a.pk, b.pk], "bleibt": a.pk,
                              "spende_weg": [eins.pk, fern.pk]})  # fmt: skip
    uebrig = set(Spende.objects.values_list("pk", flat=True))
    assert uebrig == {zwei.pk, fern.pk, bestaetigt.pk, zwilling.pk}
    assert set(Spende.objects.values_list("adresse_id", flat=True)) == {a.pk}
    zb.refresh_from_db()
    assert zb.adresse_id == a.pk
    assert PapierkorbEintrag.objects.filter(art="Spende").count() == 1


def test_hindernisse_und_rechte(admin_client, client, benutzer_mit_rolle, recht_geben, anmelden):
    a, b = _person("Ute", "Beispiel"), _person("", "Ute Beispiel")
    Bankverbindung.objects.create(adresse=a, iban="DE89370400440532013000")
    Bankverbindung.objects.create(adresse=b, iban="DE02120300000000202051")
    html = admin_client.get(SEITE, {"id": [a.pk, b.pk]}).content.decode()
    assert "verschiedene Bankverbindungen" in html and 'name="bleibt"' not in html
    admin_client.post(SEITE, {"id": [a.pk, b.pk], "bleibt": a.pk})
    assert Adresse.objects.filter(pk__in=[a.pk, b.pk]).count() == 2  # nichts passiert
    assert "zwei bis" in admin_client.get(SEITE, {"id": [a.pk]}).content.decode()
    liste = reverse("adressen:liste")
    assert "Angehakte zusammenführen" in admin_client.get(liste).content.decode()
    # ohne das Recht zu löschen gibt es weder Seite noch Knopf (derselbe Browser, neu angemeldet)
    recht_geben(rollen.BUERO, "adressen.sehen", "adressen.bearbeiten")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    assert client.get(SEITE, {"id": [a.pk, b.pk]}).status_code == 403
    assert "Angehakte zusammenführen" not in client.get(liste).content.decode()


def test_benutzerkonto_und_mitgliedschaft_ziehen_um(admin_client, benutzer_mit_rolle):
    from apps.mitglieder.models import Mitglied

    konto = benutzer_mit_rolle("ria", rollen.BUERO)
    a = _person("Ria", "Beispiel", konto=konto)
    b = _person("", "Ria Beispiel")
    mitglied = Mitglied.objects.create(adresse=b, nummer="77", eintritt=dt.date(2020, 1, 1))
    antwort = admin_client.get(SEITE, {"id": [a.pk, b.pk]})
    assert antwort.context["bleibt"] == a  # die mit dem Benutzerkonto
    admin_client.post(SEITE, {"id": [a.pk, b.pk], "bleibt": b.pk})
    b.refresh_from_db()
    mitglied.refresh_from_db()
    assert b.konto == konto and mitglied.adresse == b
    assert not Adresse.objects.filter(pk=a.pk).exists()
