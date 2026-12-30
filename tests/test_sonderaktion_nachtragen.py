"""Teilnahmen an einer Sonderaktion nachtragen (ADR 0241). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.ausgabe import sonderaktion_nachtragen as nachtragen
from apps.ausgabe.models import Ausgabestelle, Sonderaktion, SonderaktionAuswahl, Teilnahme
from apps.konten.models import Rolle
from apps.kunden.models import Abholung, Haushalt, Kundengruppe, Person

pytestmark = pytest.mark.django_db


@pytest.fixture
def welt():
    heute = timezone.localdate()
    nord = Ausgabestelle.objects.create(name="Nordstadt")
    sued = Ausgabestelle.objects.create(name="Südstadt")
    gn = Kundengruppe.objects.create(
        name="Nord A", ausgabestelle=nord, wochentage="Mo Di Mi Do Fr Sa So"
    )
    gs = Kundengruppe.objects.create(
        name="Süd A", ausgabestelle=sued, wochentage="Mo Di Mi Do Fr Sa So"
    )
    haushalte = {}
    gueltig = dt.date(2099, 1, 1)
    for nummer, gruppe, ausweis in (("101", gn, gueltig), ("102", gn, gueltig), ("103", gn, None),
                                    ("201", gs, gueltig)):  # fmt: skip
        h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=gruppe,
                                    ausweis_gueltig_bis=ausweis)  # fmt: skip
        Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Probe",
                              geburtsdatum=dt.date(1980, 1, 1))  # fmt: skip
        haushalte[nummer] = h
    a = Sonderaktion.objects.create(bezeichnung="Wintergutschein", von=heute - dt.timedelta(days=3),
                                    bis=heute + dt.timedelta(days=3))  # fmt: skip
    gestern = heute - dt.timedelta(days=1)
    for nummer, stelle in (("101", nord), ("103", nord), ("201", sued)):
        Abholung.objects.create(haushalt=haushalte[nummer], datum=gestern, ausgabestelle=stelle)
    return {"a": a, "nord": nord, "sued": sued, "gn": gn, "h": haushalte, "gestern": gestern,
            "heute": heute}  # fmt: skip


def _url(a):
    return reverse("ausgabe:sonderaktion_nachtragen", args=[a.pk])


def test_liste_am_tag_abgeholt(admin, welt):
    zeilen = nachtragen.liste(admin, welt["a"], welt["gestern"])
    assert [z.h.kundennummer for z in zeilen] == ["101", "103", "201"]
    gruende = {z.h.kundennummer: z.grund for z in zeilen}
    assert gruende["101"] == "" and "Ausweis" in gruende["103"]
    nur_nord = nachtragen.liste(admin, welt["a"], welt["gestern"], stelle=welt["nord"])
    assert [z.h.kundennummer for z in nur_nord] == ["101", "103"]
    assert nachtragen.liste(admin, welt["a"], welt["heute"]) == []


def test_liste_alle_der_gruppe(admin, welt):
    zeilen = nachtragen.liste(
        admin, welt["a"], welt["heute"], wer=nachtragen.ALLE, gruppe=welt["gn"]
    )
    assert [z.h.kundennummer for z in zeilen] == ["101", "102", "103"]
    assert nachtragen.liste(admin, welt["a"], welt["heute"], wer=nachtragen.ALLE) == []


def test_tag_liegt_im_zeitraum(welt):
    a, heute = welt["a"], welt["heute"]
    assert nachtragen.tag_waehlen(a, "") == heute
    assert nachtragen.tag_waehlen(a, "2000-01-01") == a.von
    assert nachtragen.tag_waehlen(a, (heute + dt.timedelta(days=2)).isoformat()) == heute
    spaeter = Sonderaktion.objects.create(bezeichnung="Ostern", von=heute + dt.timedelta(days=5),
                                          bis=heute + dt.timedelta(days=9))  # fmt: skip
    assert nachtragen.tag_waehlen(spaeter, "") is None


def test_seite_zeigt_haken_nur_fuer_erlaubte(admin_client, welt):
    html = admin_client.get(
        _url(welt["a"]), {"datum": welt["gestern"].isoformat(), "zeigen": "alle"}
    ).content.decode()
    assert 'name="nummer" value="101"' in html and 'name="nummer" value="201"' in html
    assert 'name="nummer" value="103"' not in html  # ohne Ausweis: nur mit Grund
    assert "Nur mit gültigem Ausweis" in html
    assert 'data-alle="nummer"' in html


def test_eintragen_alle_angehakten_einmal(admin_client, welt):
    a, gestern = welt["a"], welt["gestern"]
    daten = {"datum": gestern.isoformat(), "wer": "abgeholt", "nummer": ["101", "201", "103"]}
    antwort = admin_client.post(_url(a), daten, follow=True)
    text = antwort.content.decode()
    assert "2 Haushalte nachgetragen" in text and "103: Nur mit gültigem Ausweis" in text
    teilnahmen = {t.kundennummer: t for t in Teilnahme.objects.filter(aktion=a)}
    assert set(teilnahmen) == {"101", "201"}
    assert teilnahmen["101"].ausgabestelle == welt["nord"]  # dort abgeholt
    assert teilnahmen["201"].ausgabestelle == welt["sued"]
    admin_client.post(_url(a), daten)  # noch einmal abgeschickt
    assert Teilnahme.objects.filter(aktion=a).count() == 2
    html = admin_client.get(_url(a), {"datum": gestern.isoformat()}).content.decode()
    assert "schon eingetragen" in html and 'name="nummer" value="101"' not in html


def test_auswahl_ist_pflicht(admin_client, welt):
    a = welt["a"]
    gut = SonderaktionAuswahl.objects.create(aktion=a, bezeichnung="Spielzeug")
    daten = {"datum": welt["gestern"].isoformat(), "nummer": ["101"]}
    admin_client.post(_url(a), daten)
    assert not Teilnahme.objects.exists()
    admin_client.post(_url(a), {**daten, "auswahl": gut.pk})
    assert Teilnahme.objects.get().auswahl == gut


def test_aktion_vor_beginn(admin_client, welt):
    heute = welt["heute"]
    spaeter = Sonderaktion.objects.create(bezeichnung="Ostern", von=heute + dt.timedelta(days=5),
                                          bis=heute + dt.timedelta(days=9))  # fmt: skip
    assert "vorher lässt sich nichts nachtragen" in admin_client.get(_url(spaeter)).content.decode()
    admin_client.post(_url(spaeter), {"nummer": ["101"]})
    assert not Teilnahme.objects.exists()


def test_nur_eigene_ausgabestellen(welt, django_user_model, anmelden):
    gruppe = Group.objects.create(name="Nur Sonderaktionen")
    Rolle.objects.update_or_create(gruppe=gruppe, defaults={"rechte": ["sonderaktionen.verwalten"]})
    konto = django_user_model.objects.create_user(username="nord", password="Sicher-genug-123")
    konto.groups.add(gruppe)
    konto.ausgabestellen.set([welt["nord"]])
    client = anmelden(Client(), konto)
    a = welt["a"]
    html = client.get(_url(a), {"datum": welt["gestern"].isoformat()}).content.decode()
    assert 'value="101"' in html and 'value="201"' not in html
    client.post(_url(a), {"datum": welt["gestern"].isoformat(), "nummer": ["101", "201"]})
    assert set(Teilnahme.objects.values_list("kundennummer", flat=True)) == {"101"}


def test_knopf_auf_der_seite_der_aktion(admin_client, welt):
    html = admin_client.get(reverse("ausgabe:sonderaktion", args=[welt["a"].pk])).content.decode()
    assert _url(welt["a"]) in html and "Teilnahmen nachtragen" in html


def test_karte_auf_der_kundenseite(admin_client, welt):
    """Die Kundenseite zeigt, was der Haushalt erhalten hat und was sich nachtragen lässt."""
    vor = lambda tage: welt["heute"] - dt.timedelta(days=tage)  # noqa: E731
    alt = Sonderaktion.objects.create(bezeichnung="Ostertüte", von=vor(200), bis=vor(190))
    vorbei = Sonderaktion.objects.create(bezeichnung="Herbstgutschein", von=vor(20), bis=vor(10))
    Teilnahme.objects.create(aktion=alt, kundennummer="101", ausgabestelle=welt["nord"])
    zeilen = nachtragen.am_kunden(welt["h"]["101"])
    assert [(z.aktion.bezeichnung, bool(z.teilnahme)) for z in zeilen] == [
        ("Wintergutschein", False), ("Herbstgutschein", False), ("Ostertüte", True)]  # fmt: skip
    assert zeilen[1].grenzen == (vorbei.von, vorbei.bis)  # vorbei: nur Tage der Aktion
    # ohne Teilnahme steht eine lange beendete Aktion nicht da
    assert "Ostertüte" not in [z.aktion.bezeichnung for z in nachtragen.am_kunden(welt["h"]["102"])]
    seite = admin_client.get(reverse("kunden:haushalt", args=["101"])).content.decode()
    assert 'id="sonderaktionen"' in seite and "✓ erhalten" in seite and "nicht erhalten" in seite
    assert reverse("ausgabe:sonderaktion_nachtragen_einzeln", args=[welt["a"].pk, "101"]) in seite


def test_einzeln_nachtragen(admin_client, welt, anmelden, django_user_model):
    adresse = reverse("ausgabe:sonderaktion_nachtragen_einzeln", args=[welt["a"].pk, "101"])
    antwort = admin_client.post(adresse, {"datum": f"{welt['gestern']:%Y-%m-%d}"})
    assert antwort.status_code == 302 and antwort["Location"].endswith("#sonderaktionen")
    t = Teilnahme.objects.get(aktion=welt["a"], kundennummer="101")
    assert t.ausgabestelle == welt["nord"]
    # ein zweites Mal trägt nichts doppelt ein
    admin_client.post(adresse, {"datum": f"{welt['gestern']:%Y-%m-%d}"})
    assert Teilnahme.objects.filter(aktion=welt["a"]).count() == 1
    # ohne gültigen Ausweis: nicht eingetragen, mit Grund
    ohne_ausweis = reverse("ausgabe:sonderaktion_nachtragen_einzeln", args=[welt["a"].pk, "103"])
    antwort = admin_client.post(ohne_ausweis, follow=True)
    assert not Teilnahme.objects.filter(kundennummer="103").exists()
    assert "Nicht nachgetragen" in antwort.content.decode()
    # Aktion mit Auswahl: ohne Auswahl nichts
    SonderaktionAuswahl.objects.create(aktion=welt["a"], bezeichnung="Spielzeug")
    admin_client.post(
        reverse("ausgabe:sonderaktion_nachtragen_einzeln", args=[welt["a"].pk, "102"])
    )
    assert not Teilnahme.objects.filter(kundennummer="102").exists()
    # ohne das Recht kein Zugriff, und die Karte bietet es nicht an
    wer = django_user_model.objects.create_user("ohne", password="x")
    wer.groups.add(Group.objects.get(name="Ausgabestelle"))
    client = anmelden(Client(), wer)
    assert client.post(adresse).status_code == 403
    seite = client.get(reverse("kunden:haushalt", args=["102"]))
    if seite.status_code == 200:
        assert "aktion-nachtragen" not in seite.content.decode()
