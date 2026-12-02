"""Modul Gebäude: Rufnummern der Türfreigabe (ADR 0214) – die Liste führt Home Assistant;
bintafeln zeigt, was es meldet, und schickt Aufträge über die zugeordneten Geräte.

Alle Kennungen, Rufnummern und Namen sind erfunden."""

import pytest
from django.db import transaction
from django.urls import reverse

from apps.core.models import TafelEinstellungen
from apps.gebaeude import ablauf
from apps.gebaeude.forms import TuerfreigabeForm
from apps.gebaeude.models import Auftrag, GebaeudeEinstellungen, Geraet
from apps.konten import rollen

pytestmark = pytest.mark.django_db
SEITE = reverse("gebaeude:tuerfreigabe")
EINRICHTEN = reverse("gebaeude:einrichten")
OPTIONEN = ["+4920155501 - Erika Muster", "020155502", "Keine Nummer gewählt"]
KENNUNGEN = {
    "tuer_liste": "select.muster_nummern", "tuer_nummer": "text.muster_neue_nummer",
    "tuer_name": "text.muster_name", "tuer_speichern": "button.muster_speichern",
    "tuer_entfernen": "button.muster_entfernen", "tuer_automatik": "switch.muster_automatik",
    "tuer_ziel": "text.muster_ziel", "tuer_status": "sensor.muster_status",
}  # fmt: skip


@pytest.fixture(autouse=True)
def modul_an(admin_user):  # ohne Admin leitet jede Adresse zur Ersteinrichtung
    t = TafelEinstellungen.laden()
    t.module = ["gebaeude"]
    t.save()


def _melden(optionen=OPTIONEN, **mehr):
    """Home Assistant meldet die Geräte der Türfreigabe (keins davon „zeigen“ oder „schaltbar“)."""
    zeilen = [{"id": k, "zustand": "unknown", "name": k} for k in KENNUNGEN.values()]
    zeilen[0] |= {"zustand": optionen[0] if optionen else "", "optionen": optionen}
    zeilen[5]["zustand"], zeilen[6]["zustand"], zeilen[7]["zustand"] = "on", "0201555000", "bereit"
    for z in zeilen:
        z.update(mehr.get(z["id"], {}))
    return ablauf.melden(zeilen)


@pytest.fixture
def tuer():
    _melden()
    e = GebaeudeEinstellungen.laden()
    for feld, kennung in KENNUNGEN.items():
        setattr(e, feld, Geraet.objects.get(kennung=kennung))
    e.save()
    return e


def test_optionen_nur_als_liste_aus_kurzen_texten():
    _melden()
    liste = Geraet.objects.get(kennung=KENNUNGEN["tuer_liste"])
    assert liste.werte["optionen"] == OPTIONEN
    for kaputt in ("text", {"a": 1}, [1, 2], ["x" * 101], ["a"] * 201, None):
        _melden(**{KENNUNGEN["tuer_liste"]: {"optionen": kaputt}})
        liste.refresh_from_db()
        assert "optionen" not in liste.werte, kaputt
    # andere Geräte ohne Auswahl bekommen keinen Eintrag
    assert "optionen" not in Geraet.objects.get(kennung=KENNUNGEN["tuer_name"]).werte


def test_ohne_zuordnung_gibt_es_die_seite_nicht(admin_client, admin_user):
    from django.test import RequestFactory

    from apps.core.menue import menue

    def im_menue():
        anfrage = RequestFactory().get("/")
        anfrage.user = admin_user
        return any(e["titel"] == "Rufnummern der Türfreigabe"
                   for b in menue(anfrage) for e in b["eintraege"])  # fmt: skip

    assert admin_client.get(SEITE).status_code == 404 and not im_menue()
    assert ablauf.tuerfreigabe() is None
    with pytest.raises(ablauf.GebaeudeFehler, match="noch nicht eingerichtet"):
        ablauf.tuer_hinzufuegen("020155503", "", "Admin")
    with pytest.raises(ablauf.GebaeudeFehler, match="noch nicht eingerichtet"):
        ablauf.tuer_entfernen(OPTIONEN[0], "Admin")
    # nur ein Teil zugeordnet: weiterhin nicht
    _melden()
    e = GebaeudeEinstellungen.laden()
    e.tuer_liste = Geraet.objects.get(kennung=KENNUNGEN["tuer_liste"])
    e.save()
    assert admin_client.get(SEITE).status_code == 404 and not im_menue()


def test_zuordnen_auf_der_einrichten_seite(admin_client):
    _melden()
    html = admin_client.get(EINRICHTEN).content.decode()
    assert 'id="tuerfreigabe"' in html and "– nicht zugeordnet –" in html
    pk = {feld: Geraet.objects.get(kennung=k).pk for feld, k in KENNUNGEN.items()}
    # je Aufgabe nur Geräte aus dem passenden Bereich
    form = TuerfreigabeForm(instance=GebaeudeEinstellungen.laden(), prefix="tuer")
    assert {g.kennung for g in form.fields["tuer_speichern"].queryset} == {
        KENNUNGEN["tuer_speichern"], KENNUNGEN["tuer_entfernen"]}  # fmt: skip
    assert [g.kennung for g in form.fields["tuer_liste"].queryset] == [KENNUNGEN["tuer_liste"]]
    daten = {"tuerfreigabe": "1", **{f"tuer-{feld}": nr for feld, nr in pk.items()}}
    falsch = {**daten, "tuer-tuer_nummer": pk["tuer_speichern"]}  # Taste als Textfeld
    assert "Bitte eine gültige Auswahl" in admin_client.post(EINRICHTEN, falsch).content.decode()
    doppelt = {**daten, "tuer-tuer_name": pk["tuer_nummer"]}
    antwort = admin_client.post(EINRICHTEN, doppelt).content.decode()
    assert "Jedes Gerät kann nur eine Aufgabe haben." in antwort
    assert not ablauf.tuer_eingerichtet()
    assert admin_client.post(EINRICHTEN, daten).status_code == 302
    assert ablauf.tuer_eingerichtet() and len(ablauf.tuer_geraete()) == 8
    assert "Zu den Rufnummern der Türfreigabe" in admin_client.get(EINRICHTEN).content.decode()
    # die Geräteliste darunter speichert weiter für sich
    assert admin_client.get(SEITE).status_code == 200


def test_seite_zeigt_liste_status_und_ziel(admin_client, tuer):
    stand = ablauf.tuerfreigabe()
    assert stand.eintraege == [
        {"option": OPTIONEN[0], "nummer": "+4920155501", "name": "Erika Muster"},
        {"option": OPTIONEN[1], "nummer": "020155502", "name": ""},
    ]  # der Platzhalter der Auswahl ist kein Eintrag
    assert (stand.status, stand.automatik, stand.ziel) == ("bereit", True, "0201555000")
    html = admin_client.get(SEITE).content.decode()
    assert "+4920155501" in html and "Erika Muster" in html and "020155502" in html
    assert "Keine Nummer gewählt" not in html
    assert "Automatik:" in html and "Reagiert auf Anrufe an <strong>0201555000</strong>" in html
    teil = admin_client.get(SEITE, headers={"HX-Request": "true"}).content.decode()
    assert "<h1>" not in teil and "+4920155501" in teil
    # nicht gemeldete Anzeige-Geräte: nichts dazu, keine Fehler
    _melden(**{KENNUNGEN["tuer_automatik"]: {"zustand": "unavailable"},
               KENNUNGEN["tuer_status"]: {"zustand": "unknown"}})  # fmt: skip
    stand = ablauf.tuerfreigabe()
    assert (stand.status, stand.automatik) == ("", None)
    assert "Automatik:" not in admin_client.get(SEITE).content.decode()


@pytest.mark.parametrize(("eingabe", "nummer"), [
    ("0201 555-03", "020155503"), ("+49 201 55503", "+4920155503"), (" 1234 ", "1234"),
    ("12345678901234567890", "12345678901234567890"),
])  # fmt: skip
def test_nummer_wird_bereinigt(eingabe, nummer):
    assert ablauf.nummer_pruefen(eingabe) == nummer


@pytest.mark.parametrize("eingabe", [
    "", "123", "123456789012345678901", "0201/55503", "0201 555 03 a", "++4920155503",
    "49+20155503", "(0201) 55503", None,
])  # fmt: skip
def test_falsche_nummern_werden_abgelehnt(eingabe):
    with pytest.raises(ablauf.GebaeudeFehler, match="4 bis 20 Ziffern"):
        ablauf.nummer_pruefen(eingabe)


def test_name_ohne_steuerzeichen_und_begrenzt():
    assert ablauf.name_bereinigen("  Erika\tMuster\n\x00\x1b ") == "Erika Muster"
    assert len(ablauf.name_bereinigen("x" * 80)) == 50
    assert ablauf.name_bereinigen(None) == ""


def test_hinzufuegen_drei_auftraege_in_reihenfolge(tuer):
    auftraege = ablauf.tuer_hinzufuegen("0201 555-03", "Max\nBeispiel", "Erika Admin")
    assert [(a.geraet.kennung, a.dienst, a.daten) for a in auftraege] == [
        (KENNUNGEN["tuer_nummer"], "text.set_value", {"value": "020155503"}),
        (KENNUNGEN["tuer_name"], "text.set_value", {"value": "Max Beispiel"}),
        (KENNUNGEN["tuer_speichern"], "button.press", {}),
    ]
    assert all(a.tuer and a.von == "Erika Admin" for a in auftraege)
    # in der Auftragsliste steht die Nummer nur gekürzt, der Name gar nicht
    texte = " | ".join(a.text for a in auftraege)
    assert "…5503" in texte and "020155503" not in texte and "Beispiel" not in texte
    # Home Assistant holt alle drei zusammen und in dieser Reihenfolge – obwohl keins der
    # Geräte „schaltbar“ ist
    assert not Geraet.objects.filter(schaltbar=True).exists()
    geholt = _melden()
    assert [(z["dienst"], z["ziel"]) for z in geholt] == [
        ("text.set_value", KENNUNGEN["tuer_nummer"]), ("text.set_value", KENNUNGEN["tuer_name"]),
        ("button.press", KENNUNGEN["tuer_speichern"]),
    ]  # fmt: skip
    assert geholt[0]["daten"] == {"value": "020155503"} and _melden() == []


def test_hinzufuegen_ganz_oder_gar_nicht(tuer, monkeypatch):
    """Scheitert das Anlegen mittendrin, bleibt kein halber Vorgang stehen – sonst würde Home
    Assistant eine Nummer eintragen, ohne sie zu speichern."""
    echt, zaehler = Auftrag.objects.create, {"n": 0}

    def scheitert_beim_dritten(**werte):
        zaehler["n"] += 1
        if zaehler["n"] == 3:
            raise RuntimeError("Datenbank weg")
        return echt(**werte)

    monkeypatch.setattr(Auftrag.objects, "create", scheitert_beim_dritten)
    with pytest.raises(RuntimeError), transaction.atomic():
        ablauf.tuer_hinzufuegen("020155503", "", "Admin")
    assert not Auftrag.objects.exists()
    with pytest.raises(ablauf.GebaeudeFehler):
        ablauf.tuer_hinzufuegen("12", "", "Admin")
    assert not Auftrag.objects.exists()


def test_entfernen_nur_gemeldete_eintraege(tuer):
    for fremd in ("+4920155599 - Fremd", "Keine Nummer gewählt", "", "020155502 "):
        with pytest.raises(ablauf.GebaeudeFehler, match="steht nicht mehr in der Liste"):
            ablauf.tuer_entfernen(fremd, "Admin")
    assert not Auftrag.objects.exists()
    auftraege = ablauf.tuer_entfernen(OPTIONEN[0], "Admin")
    assert [(a.geraet.kennung, a.dienst, a.daten) for a in auftraege] == [
        (KENNUNGEN["tuer_liste"], "select.select_option", {"option": OPTIONEN[0]}),
        (KENNUNGEN["tuer_entfernen"], "button.press", {}),
    ]
    assert "…5501" in auftraege[1].text and "Erika" not in auftraege[1].text
    assert [z["dienst"] for z in _melden()] == ["select.select_option", "button.press"]


def test_auftraege_gehen_nur_an_zugeordnete_geraete(tuer):
    ablauf.tuer_hinzufuegen("020155503", "", "Admin")
    tuer.tuer_speichern = None  # Zuordnung zurückgenommen: die Taste bekommt nichts mehr
    tuer.save()
    assert [z["dienst"] for z in ablauf.melden([])] == ["text.set_value", "text.set_value"]
    # ein gewöhnlicher Auftrag an ein nicht schaltbares Gerät wird weiterhin nicht ausgeliefert
    taste = Geraet.objects.get(kennung=KENNUNGEN["tuer_entfernen"])
    Auftrag.objects.create(geraet=taste, dienst="button.press", text="x", von="x")
    assert ablauf.melden([]) == []


def test_seite_hinzufuegen_entfernen_und_wartet(admin_client, tuer):
    antwort = admin_client.post(SEITE, {"nummer": "0201 555 03", "name": "Max Beispiel"},
                                follow=True)  # fmt: skip
    html = antwort.content.decode()
    assert "Die Rufnummer wird eingetragen" in html and 'id="gebaeude-tuer-wartet"' in html
    assert "Türfreigabe: …5503 hinzufügen" in html
    assert Auftrag.objects.filter(tuer=True).count() == 3
    _melden([*OPTIONEN[:2], "020155503 - Max Beispiel"])  # Home Assistant hat es übernommen
    html = admin_client.get(SEITE).content.decode()
    assert 'id="gebaeude-tuer-wartet"' not in html and "Max Beispiel" in html
    admin_client.post(SEITE, {"entfernen": "020155503 - Max Beispiel"})
    assert list(Auftrag.objects.filter(abgeholt_am__isnull=True)
                .order_by("pk").values_list("dienst", flat=True)) == [
        "select.select_option", "button.press"]  # fmt: skip
    # falsche Eingabe: Meldung, die Eingabe bleibt zum Berichtigen stehen, kein Auftrag
    vorher = Auftrag.objects.count()
    html = admin_client.post(SEITE, {"nummer": "0201/55503", "name": "Max"},
                             follow=True).content.decode()  # fmt: skip
    assert "4 bis 20 Ziffern" in html and 'value="0201/55503"' in html
    assert Auftrag.objects.count() == vorher
    html = admin_client.post(SEITE, {"entfernen": "gibt es nicht"}, follow=True).content.decode()
    assert "steht nicht mehr in der Liste" in html and Auftrag.objects.count() == vorher


def test_nicht_in_der_liste_der_uebersicht(admin_client, tuer):
    ablauf.tuer_hinzufuegen("020155503", "Max Beispiel", "Admin")
    assert not list(ablauf.letzte_auftraege())
    assert "…5503" not in admin_client.get(reverse("gebaeude:uebersicht")).content.decode()


def test_rechte(client, benutzer_mit_rolle, anmelden, recht_geben, tuer):
    anmelden(client, benutzer_mit_rolle("buero", rollen.BUERO))
    recht_geben(rollen.BUERO, "gebaeude.sehen", "gebaeude.schalten", "gebaeude.fenster")
    assert client.get(SEITE).status_code == 403
    assert client.post(SEITE, {"nummer": "020155503"}).status_code == 403
    assert client.post(SEITE, {"entfernen": OPTIONEN[0]}).status_code == 403
    assert not Auftrag.objects.exists()
    recht_geben(rollen.BUERO, "gebaeude.einrichten")
    assert client.get(SEITE).status_code == 200
