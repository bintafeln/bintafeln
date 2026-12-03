"""Papierkorb für gelöschte Daten (ADR 0073). Nur erfundene Daten."""

import datetime as dt
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.db.models import ProtectedError
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.ausgabe import konto
from apps.ausgabe.models import Buchung
from apps.core import papierkorb, privatdateien
from apps.core.forms import EinstellungenForm
from apps.core.models import PapierkorbEintrag, TafelEinstellungen
from apps.konten import rollen
from apps.konten.models import Rolle
from apps.kunden.models import (
    Ausgabestelle,
    Haushalt,
    HaushaltDokument,
    Kundengruppe,
    Notiz,
    Person,
)

pytestmark = pytest.mark.django_db
KORB = reverse("core:papierkorb")


@pytest.fixture
def stellen():
    mitte = Ausgabestelle.objects.create(name="Mitte")
    nord = Ausgabestelle.objects.create(name="Nord")
    return {
        s.name: Kundengruppe.objects.create(name=f"{s.name} Mo", ausgabestelle=s, wochentage="Mo")
        for s in (mitte, nord)
    }


def haushalt(nummer, gruppe=None):
    h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=gruppe)
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster")
    Person.objects.create(haushalt=h, vorname="Kim", nachname="Muster")
    return h


def test_haushalt_mit_allem_wiederherstellen(admin, admin_client, stellen):
    h = haushalt("4711", stellen["Mitte"])
    Notiz.objects.create(kundennummer="4711", text="Bringt Tasche mit", verfasst_von="chefin")
    buchung = konto.einzahlen(h, Decimal("5"), None, "chefin")
    admin_client.post(reverse("kunden:haushalt_loeschen", args=["4711"]))
    assert not Haushalt.objects.exists() and not Notiz.objects.exists()
    assert Buchung.objects.get(pk=buchung.pk).haushalt_id is None  # bleibt für die Kasse
    e = PapierkorbEintrag.objects.get()
    assert (e.art, e.bezeichnung, e.recht) == ("Haushalt", "4711 – Erika Muster", "kunden.loeschen")
    assert e.stelle_id == stellen["Mitte"].ausgabestelle_id and e.geloescht_von == "chefin"

    seite = admin_client.get(KORB).content.decode()
    assert "4711 – Erika Muster" in seite and "Wiederherstellen" in seite
    assert "Papierkorb leeren nach" in seite  # Weg zur Einstellung
    # Einzeln sofort endgültig löschen gibt es direkt in der Liste, mit deutlicher Nachfrage
    assert reverse("core:papierkorb_loeschen", args=[e.pk]) in seite
    assert "Endgültig löschen" in seite and "ENDGÜLTIG löschen" in seite
    detail = admin_client.get(reverse("core:papierkorb_eintrag", args=[e.pk])).content.decode()
    assert "Bringt Tasche mit" in detail and "Kim" in detail

    admin_client.post(reverse("core:papierkorb_wiederherstellen", args=[e.pk]))
    h2 = Haushalt.objects.get(kundennummer="4711")
    assert h2.pk == h.pk and h2.personen.count() == 2 and Notiz.objects.count() == 1
    assert Buchung.objects.get(pk=buchung.pk).haushalt_id == h.pk
    assert not PapierkorbEintrag.objects.exists()
    assert "Der Papierkorb ist leer" in admin_client.get(KORB).content.decode()


def test_konflikt_laesst_eintrag_liegen(admin, admin_client, stellen):
    h = haushalt("4712", stellen["Mitte"])
    e = papierkorb.loeschen(admin, "Haushalt", "4712", h, recht="kunden.loeschen",
                            kundennummer="4712")  # fmt: skip
    Haushalt.objects.create(kundennummer="4712")  # Nummer inzwischen neu vergeben
    antwort = admin_client.post(reverse("core:papierkorb_wiederherstellen", args=[e.pk]),
                                follow=True)  # fmt: skip
    assert "neu vergebene Kundennummer" in antwort.content.decode()
    assert PapierkorbEintrag.objects.filter(pk=e.pk).exists()
    assert Person.objects.count() == 0  # nichts halb wiederhergestellt

    # Fehlt etwas, auf das verwiesen wird, auch: Kundengruppe inzwischen weg
    Haushalt.objects.all().delete()
    stellen["Mitte"].delete()
    with pytest.raises(papierkorb.PapierkorbFehler, match="gelöschte Kundengruppe"):
        papierkorb.wiederherstellen(e)
    # Gibt es einen Datensatz mit derselben Nummer schon, wird nichts überschrieben
    nord = stellen["Nord"].pk
    e2 = papierkorb.loeschen(admin, "Kundengruppe", "Nord", stellen["Nord"],
                             recht="einstellungen.listen")  # fmt: skip
    Kundengruppe.objects.create(pk=nord, name="Neu", wochentage="Di")
    with pytest.raises(papierkorb.PapierkorbFehler, match="gibt es schon"):
        papierkorb.wiederherstellen(e2)


def test_sichtbar_nur_mit_recht_und_eigener_stelle(admin, client, benutzer_mit_rolle, anmelden,
                                                  stellen, recht_geben):  # fmt: skip
    papierkorb.loeschen(admin, "Haushalt", "Mitte", haushalt("1", stellen["Mitte"]),
                        recht="kunden.loeschen", kundennummer="1")  # fmt: skip
    papierkorb.loeschen(admin, "Haushalt", "Nord", haushalt("2", stellen["Nord"]),
                        recht="kunden.loeschen", kundennummer="2")  # fmt: skip
    a = Adresse.objects.create(nachname="Spender", vorname="Sam")
    papierkorb.loeschen(admin, "Adresse", "Sam Spender", a, recht="adressen.loeschen")

    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    anmelden(client, anton)
    assert client.get(KORB).status_code == 200
    assert "Der Papierkorb ist leer" in client.get(KORB).content.decode()
    assert "Papierkorb" not in client.get(reverse("core:start")).content.decode()  # kein Menü
    eintrag = PapierkorbEintrag.objects.get(bezeichnung="Mitte")
    assert client.get(reverse("core:papierkorb_eintrag", args=[eintrag.pk])).status_code == 404
    assert client.post(reverse("core:papierkorb_loeschen", args=[eintrag.pk])).status_code == 404

    recht_geben(rollen.AUSGABESTELLE, "kunden.loeschen")
    anton.ausgabestellen.add(stellen["Mitte"].ausgabestelle)
    sichtbar = list(papierkorb.sichtbar(anton).values_list("bezeichnung", flat=True))
    assert sichtbar == ["Mitte"]  # nur die eigene Ausgabestelle, keine Adresse
    seite = client.get(reverse("core:start")).content.decode()
    # Der Papierkorb steht im Menü, aber ohne Zahl – auch bei neuen Einträgen
    assert "Papierkorb</a>" in seite and "neu im Papierkorb" not in seite
    assert papierkorb.sichtbar(anton).count() == 1
    papierkorb.loeschen(admin, "Haushalt", "Mitte 2", haushalt("3", stellen["Mitte"]),
                        recht="kunden.loeschen", kundennummer="3")  # fmt: skip
    seite = client.get(reverse("core:start")).content.decode()
    assert "Papierkorb</a>" in seite and "neu im Papierkorb" not in seite
    from apps.core import menue as menue_

    anfrage = RequestFactory().get("/")
    anfrage.user = anton
    korb = next(b_ for b_ in menue_.menue(anfrage) if b_["titel"] == "Papierkorb")
    assert korb["zahl"] is None and not korb["eintraege"][0].get("zahl")
    # Filter nach Art (Admin sieht alles)
    assert set(papierkorb.sichtbar(admin).values_list("art", flat=True)) == {"Haushalt", "Adresse"}


def test_frist_und_dateien(admin, stellen, django_capture_on_commit_callbacks):
    h = haushalt("3001", stellen["Mitte"])

    class Datei:
        name, size, content_type = "b.pdf", 4, "application/pdf"

        def read(self):
            return b"%PDF"

    from apps.kunden.models import Dokumentart

    art, _ = Dokumentart.objects.get_or_create(bezeichnung="Bescheid")
    d = HaushaltDokument.objects.create(
        kundennummer="3001", art=art, titel="Bescheid",
        datei=privatdateien.speichern(HaushaltDokument.ORDNER, Datei()), typ="application/pdf",
    )  # fmt: skip
    datei = privatdateien.pfad(HaushaltDokument.ORDNER, d.datei)
    e = papierkorb.loeschen(admin, "Haushalt", "3001", h,
                            HaushaltDokument.objects.filter(kundennummer="3001"),
                            recht="kunden.loeschen", kundennummer="3001")  # fmt: skip
    assert e.dateien == [[HaushaltDokument.ORDNER, d.datei]] and datei.exists()
    jetzt = timezone.now()
    assert papierkorb.fristen_anwenden(jetzt + dt.timedelta(days=29)) == 0
    t = TafelEinstellungen.laden()
    t.papierkorb_tage = 60
    t.save()
    assert papierkorb.fristen_anwenden(jetzt + dt.timedelta(days=31)) == 0
    assert papierkorb.endgueltig_am(e, 60) == timezone.localdate(e.geloescht_am) + dt.timedelta(60)
    with django_capture_on_commit_callbacks(execute=True):
        assert papierkorb.fristen_anwenden(jetzt + dt.timedelta(days=61)) == 1
    assert not PapierkorbEintrag.objects.exists() and not datei.exists()


def test_einstellung_tage():
    form = EinstellungenForm(instance=TafelEinstellungen.laden())
    assert [w for w, _ in form.fields["papierkorb_tage"].choices if w] == [30, 60, 90, 365]
    form = EinstellungenForm({"name": "Tafel", "papierkorb_tage": "365"},
                             instance=TafelEinstellungen.laden())  # fmt: skip
    assert form.is_valid(), form.errors
    assert form.save().papierkorb_tage == 365
    form = EinstellungenForm({"name": "Tafel"}, instance=TafelEinstellungen.laden())
    assert form.is_valid() and form.save().papierkorb_tage == 365  # fehlt: bleibt


def test_rolle_mit_konten_und_rechten(admin, admin_client, benutzer_mit_rolle, recht_geben):
    gruppe = Group.objects.create(name="Fahrdienst")
    Rolle.objects.filter(gruppe=gruppe).update(rechte=["kunden.liste", "system.update"])
    benutzer_mit_rolle("fritz", "Fahrdienst")
    admin_client.post(reverse("konten:rolle_loeschen", args=[gruppe.rolle.pk]))
    assert not Group.objects.filter(name="Fahrdienst").exists()
    e = PapierkorbEintrag.objects.get(art="Rolle")
    # Wer nicht alle Rechte der Rolle hat, holt sie nicht zurück
    buero = benutzer_mit_rolle("berta", rollen.BUERO)
    recht_geben(rollen.BUERO, "einstellungen.rollen")
    with pytest.raises(papierkorb.PapierkorbFehler, match="Rechte, die Sie nicht haben"):
        papierkorb.wiederherstellen(e, buero)
    papierkorb.wiederherstellen(e, admin)
    assert list(Group.objects.get(name="Fahrdienst").user_set.values_list("username", flat=True)
                ) == ["fritz"]  # fmt: skip


def test_listeneintrag_und_geschuetzt(admin, admin_client, stellen):
    url = reverse(
        "kunden:listeneintrag_loeschen", args=["ausgabestellen", stellen["Nord"].ausgabestelle_id]
    )
    admin_client.post(url)  # Kundengruppe verweist noch darauf: bleibt
    assert Ausgabestelle.objects.filter(name="Nord").exists()
    assert not PapierkorbEintrag.objects.exists()
    with pytest.raises(ProtectedError):
        papierkorb.loeschen(admin, "Ausgabestelle", "Nord", stellen["Nord"].ausgabestelle,
                            recht="einstellungen.listen")  # fmt: skip
    url = reverse("kunden:listeneintrag_loeschen", args=["kundengruppen", stellen["Nord"].pk])
    admin_client.post(url)
    assert PapierkorbEintrag.objects.get().art == "Kundengruppe"


def test_endgueltig_und_unlesbare_daten(admin, admin_client):
    a = Adresse.objects.create(nachname="Spender", vorname="Sam")
    admin_client.post(reverse("adressen:loeschen", args=[a.pk]))
    e = PapierkorbEintrag.objects.get()
    assert e.art == "Adresse" and not Adresse.objects.exists()
    # Felder nach einem Update weg: lesbare Meldung statt Fehler
    e.daten[0]["fields"]["gibt_es_nicht"] = 1
    e.save()
    inhalt = papierkorb.inhalt(e)
    assert inhalt[0]["art"] == "Adresse" and ("Gibt_es_nicht", 1) in inhalt[0]["felder"]
    with pytest.raises(papierkorb.PapierkorbFehler, match="nach einem Update"):
        papierkorb.wiederherstellen(e)
    e.daten = [{"model": "alt.weg", "pk": 1, "fields": {"name": "x"}}]
    e.save()
    assert papierkorb.inhalt(e) == [{"art": "alt.weg", "pk": 1, "felder": [("Name", "x")]}]
    admin_client.post(reverse("core:papierkorb_loeschen", args=[e.pk]))
    assert not PapierkorbEintrag.objects.exists()


def test_auskunft_nennt_papierkorb(admin_client, stellen, pdf_text):
    haushalt("5001", stellen["Mitte"])
    n = Notiz.objects.create(kundennummer="5001", text="Ruft vorher an")
    admin_client.post(reverse("kunden:notiz_loeschen", args=[n.pk]))
    text = pdf_text(admin_client.get(reverse("kunden:auskunft", args=["5001"])))
    assert "Gelöscht, noch im Papierkorb" in text and "Ruft vorher an" in text


def test_zuordnungen_und_inhalt_nur_mit_recht(admin, client, benutzer_mit_rolle, anmelden,
                                             stellen, recht_geben):  # fmt: skip
    from apps.ausgabe.models import Sonderausgabe
    from apps.kunden.models import Zugriff

    s = Sonderausgabe.objects.create(datum=dt.date(2026, 12, 23),
                                     ausgabestelle=stellen["Mitte"].ausgabestelle)  # fmt: skip
    s.kundengruppen.set([stellen["Mitte"], stellen["Nord"]])
    e = papierkorb.loeschen(admin, "Zusätzliche Ausgabe", str(s), s, recht="einstellungen.listen")
    papierkorb.wiederherstellen(e)
    assert set(Sonderausgabe.objects.get().kundengruppen.all()) == set(stellen.values())

    h = haushalt("6001", stellen["Mitte"])
    h.personen.update(zusatz={"schwerbehindert": True})
    e = papierkorb.loeschen(admin, "Haushalt", "6001", h, recht="kunden.loeschen",
                            kundennummer="6001")  # fmt: skip
    url = reverse("core:papierkorb_eintrag", args=[e.pk])
    berta = benutzer_mit_rolle("berta", rollen.BUERO)
    recht_geben(rollen.BUERO, "kunden.loeschen")
    Rolle.objects.filter(gruppe__name=rollen.BUERO).update(rechte=["kunden.loeschen"])
    anmelden(client, berta)
    seite = client.get(url).content.decode()
    assert "<li>Person</li>" in seite and "schwerbehindert" not in seite
    assert not Zugriff.objects.filter(benutzername="berta").exists()
    recht_geben(rollen.BUERO, "kunden.besondere_kategorie")
    assert "schwerbehindert" in client.get(url).content.decode()
    assert Zugriff.objects.get(benutzername="berta").kundennummer == "6001"


def test_inhalt_lesbar(admin, admin_client):
    """Datum deutsch, ja/nein, Verweise mit Namen statt roher Werte."""
    import datetime as dt

    from apps.kunden.models import Haushalt, Kundengruppe

    gruppe = Kundengruppe.objects.create(name="Gruppe A")
    h = Haushalt.objects.create(kundennummer="00057", kundengruppe=gruppe,
                                ausweis_gueltig_bis=dt.date(2027, 3, 28))  # fmt: skip
    admin_client.post(reverse("kunden:haushalt_loeschen", args=["00057"]))
    e = PapierkorbEintrag.objects.get()
    felder = dict(papierkorb.inhalt(e)[0]["felder"])
    assert felder["Ausweis gültig bis"] == "28.03.2027"
    assert felder["Kundengruppe"] == "Gruppe A"
    assert felder["Status"] == h.get_status_display()
    nummer = gruppe.pk
    gruppe.delete()
    assert dict(papierkorb.inhalt(e)[0]["felder"])["Kundengruppe"] == f"Nr. {nummer}"


def test_notizen_still_im_papierkorb_auch_automatisch(admin, admin_client, stellen):
    """Gelöschte Notizen lassen sich wiederherstellen, zählen aber nicht als „neu“ im Menü – auch
    die automatisch gelöschten (Krankmeldung nach der Abholung, Kundennummer gibt es nicht mehr)."""
    from apps.kunden.models import Abholung, verwaiste_notizen_loeschen

    h = haushalt("5", stellen["Mitte"])
    heute = timezone.localdate()
    hand = Notiz.objects.create(kundennummer="5", text="Bringt Bescheid mit")
    krank = Notiz.objects.create(kundennummer="5", text="krank", krank_grund="krank",
                                 krank_von=heute - dt.timedelta(days=3),
                                 krank_bis=heute - dt.timedelta(days=3))  # fmt: skip
    Notiz.objects.create(kundennummer="999", text="zu gelöschtem Haushalt")
    admin_client.get(KORB)  # alles bisher gesehen
    admin_client.post(reverse("kunden:notiz_loeschen", args=[hand.pk]))
    Abholung.objects.create(haushalt=h, datum=heute)
    assert verwaiste_notizen_loeschen() == 2
    assert not Notiz.objects.exists()
    eintraege = PapierkorbEintrag.objects.filter(art="Notiz")
    assert eintraege.count() == 3 and all(e.still for e in eintraege)
    assert set(eintraege.values_list("geloescht_von", flat=True)) == {admin.username, "automatisch"}
    papierkorb.wiederherstellen(eintraege.get(bezeichnung__startswith="krank"))
    assert Notiz.objects.filter(pk=krank.pk).exists()


def test_liste_filter_nach_art_und_suche(admin, admin_client):
    """Die Auswahl „Art“ wirkt sofort (data-sofort am Formular), die Suche findet nach
    Bezeichnung, Kundennummer und „gelöscht von“."""
    for art, was, nummer, von in (
        ("Haushalt", "Familie Beispiel", "K-100", "erika"),
        ("Notiz", "Notiz zu Probe", "K-200", "otto"),
        ("Adresse", "Bäckerei Muster", "", "erika"),
    ):
        PapierkorbEintrag.objects.create(
            art=art, bezeichnung=was, recht="kunden.loeschen", kundennummer=nummer,
            geloescht_von=von,
        )  # fmt: skip

    def zeilen(**filter):
        antwort = admin_client.get(KORB, filter)
        return sorted(e.bezeichnung for e in antwort.context["eintraege"])

    seite = admin_client.get(KORB).content.decode()
    assert '<form method="get" class="filter" data-sofort>' in seite
    assert 'name="q"' in seite and '<option value="Notiz">Notiz</option>' in seite
    assert 'id="ergebnis"' in seite
    assert zeilen() == ["Bäckerei Muster", "Familie Beispiel", "Notiz zu Probe"]
    assert zeilen(art="Notiz") == ["Notiz zu Probe"]
    assert zeilen(q="beispiel") == ["Familie Beispiel"]
    assert zeilen(q="K-200") == ["Notiz zu Probe"]
    assert zeilen(q="erika") == ["Bäckerei Muster", "Familie Beispiel"]
    assert zeilen(q="erika bäck") == ["Bäckerei Muster"]  # jedes Wort muss vorkommen
    assert zeilen(q="erika", art="Haushalt") == ["Familie Beispiel"]
    leer = admin_client.get(KORB, {"q": "gibtesnicht"}).content.decode()
    assert "Dazu liegt nichts im Papierkorb" in leer and "Der Papierkorb ist leer" not in leer
    assert 'name="q"' in leer  # das Suchfeld bleibt, auch wenn nichts passt


def test_ansicht_zeigt_keine_anmeldedaten(admin, benutzer_mit_rolle):
    """Ein gelöschtes Konto im Papierkorb: Passwort und Zwei-Faktor-Schlüssel stehen nicht in der
    Ansicht; Personaldaten nur für die, die sie auch sonst sehen."""
    from apps.core.models import PapierkorbEintrag

    eintrag = PapierkorbEintrag(daten=[
        {"model": "konten.benutzer", "pk": 5,
         "fields": {"username": "erika", "password": "pbkdf2_sha256$erfunden"}},
        {"model": "otp_totp.totpdevice", "pk": 1, "fields": {"key": "abc123", "name": "App"}},
        {"model": "personal.abwesenheit", "pk": 2, "fields": {"grund": "krank"}},
    ])  # fmt: skip
    text = str(papierkorb.inhalt(eintrag, benutzer_mit_rolle("bine", rollen.BUERO)))
    assert "erika" in text and papierkorb.VERBORGEN in text
    for geheim in ("pbkdf2", "abc123", "krank"):
        assert geheim not in text
    assert "krank" in str(papierkorb.inhalt(eintrag, admin))


def test_csv_zellen_werden_nicht_als_formel_ausgefuehrt():
    """Freitext, der mit = + - @ beginnt, bekommt in der CSV-Datei ein Hochkomma davor; Zahlen
    und Telefonnummern bleiben."""
    from apps.core import listenexport

    assert listenexport.zelle("=1+1") == "'=1+1" and listenexport.zelle("@summe") == "'@summe"
    assert listenexport.zelle("- ruft zurück") == "'- ruft zurück"
    for bleibt in ("-5,00", "+49 170 1234567", "-12,50 €", "Erika", 7, None, ""):
        assert listenexport.zelle(bleibt) == bleibt
    text = 'Name;Notiz\r\nProbe;"=HYPERLINK(""x"")"\r\n'
    assert listenexport.csv_entschaerfen(text) == 'Name;Notiz\r\nProbe;"\'=HYPERLINK(""x"")"\r\n'
    assert listenexport.csv_entschaerfen("a;b\n1;-2\n") == "a;b\n1;-2\n"
