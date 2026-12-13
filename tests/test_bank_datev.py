"""DATEV-Export der Buchungen für das Steuerbüro (ADR 0242). Alle Daten erfunden."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.abrechnung.models import Monatsabrechnung, Posten
from apps.adressen.models import Adresse
from apps.bank import datev, einnahmen
from apps.bank.models import Bankkonto, Bankzugang, DatevEinstellungen, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.kunden.models import Ausgabestelle
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
VON, BIS = dt.date(2026, 3, 1), dt.date(2026, 3, 31)
_n = iter(range(1, 10_000))


@pytest.fixture(autouse=True)
def modul_an(admin_user):
    t = TafelEinstellungen.laden()
    t.module = ["bank", "abrechnung"]
    t.save()


@pytest.fixture
def kasse():
    return Bankkonto.objects.create(bezeichnung="Barkasse", datev_konto="1000",
                                    stand_von_hand=D("0"), stand_von_hand_am=VON)  # fmt: skip


@pytest.fixture
def bank(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678",
                                       anmeldename="muster")  # fmt: skip
    return Bankkonto.objects.create(zugang=zugang, nummer="9", bezeichnung="Girokonto", aq_id="1",
                                    datev_konto="1200")  # fmt: skip


@pytest.fixture
def einst():
    e = DatevEinstellungen.laden()
    e.berater, e.mandant = 1234567, 12345
    e.konto_spenden, e.konto_geldtransit = "8100", "1360"
    e.kost_ideell, e.kost_zweck = "1", "3"
    e.save()
    return e


def _umsatz(konto, betrag, tag=12, **mehr):
    mehr.setdefault("stand", Umsatz.Stand.UEBERGANGEN)
    return Umsatz.objects.create(konto=konto, konto_name=str(konto), schluessel=f"t{next(_n)}",
                                 datum=dt.date(2026, 3, tag), betrag=D(betrag), **mehr)  # fmt: skip


def test_gegenkonten_nach_regel(kasse, bank, einst):
    miete = Kategorie.objects.create(name="Raummiete Test", datev_konto="4210", sphaere="zweck")
    unter = Kategorie.objects.create(name="Nebenkosten Test", ober=miete)  # erbt Konto und Sphäre
    _umsatz(bank, "-500.00", name="Vermietung Muster", zweck="Miete März", kategorie=miete)
    _umsatz(bank, "-40.00", kategorie=unter)
    _umsatz(bank, "25.00", stand=Umsatz.Stand.SPENDE, name="Erika Mustermann")
    _umsatz(kasse, "-200.00", umbuchung=True)
    _umsatz(bank, "200.00", umbuchung=True)
    erg = datev.zusammenstellen(VON, BIS)
    paare = [(z.konto, z.gegenkonto, z.betrag, z.kost1) for z in erg.zeilen]
    assert ("1200", "4210", D("-500.00"), "3") in paare
    assert ("1200", "4210", D("-40.00"), "3") in paare
    assert ("1200", "8100", D("25.00"), "1") in paare  # Spende: ideeller Bereich
    assert ("1000", "1360", D("-200.00"), "") in paare
    assert ("1200", "1360", D("200.00"), "") in paare
    assert not erg.fehlerhafte
    assert erg.summe_ein == D("225.00") and erg.summe_aus == D("740.00")


def test_mitgliedsbeitrag_eigenes_konto(bank, einst):
    adresse = Adresse.objects.create(nachname="Musterverein")
    spende = Spende.objects.create(adresse=adresse, datum=dt.date(2026, 3, 2), betrag=24,
                                   mitgliedsbeitrag=True)  # fmt: skip
    _umsatz(bank, "24.00", spende=spende, stand=Umsatz.Stand.SPENDE)
    (z,) = datev.zusammenstellen(VON, BIS).zeilen
    assert z.gegenkonto == "8100"  # ohne eigenes Konto wie Spenden
    einst.konto_beitraege = "8000"
    einst.save()
    (z,) = datev.zusammenstellen(VON, BIS).zeilen
    assert z.gegenkonto == "8000"


def test_fehlendes_konto_verhindert_datei(bank, einst):
    _umsatz(bank, "-12.00", name="Unbekannt")
    erg = datev.zusammenstellen(VON, BIS)
    assert erg.fehlerhafte and "Kategorie" in erg.fehlerhafte[0].fehlt[0]
    with pytest.raises(datev.DatevFehler):
        datev.datei(erg, "admin")
    einst.konto_ungeklaert = "1590"
    einst.save()
    erg = datev.zusammenstellen(VON, BIS)
    assert not erg.fehlerhafte and erg.zeilen[0].gegenkonto == "1590"
    bank.datev_konto = ""
    bank.save()
    assert "Girokonto" in datev.zusammenstellen(VON, BIS).fehlerhafte[0].fehlt[0]


def test_nur_ein_geschaeftsjahr(einst):
    with pytest.raises(datev.DatevFehler):
        datev.zusammenstellen(dt.date(2025, 12, 1), dt.date(2026, 1, 31))
    einst.wj_beginn = 7
    einst.save()
    datev.zusammenstellen(dt.date(2025, 12, 1), dt.date(2026, 1, 31))  # gleiches Geschäftsjahr
    assert datev.wj_beginn(dt.date(2026, 3, 5), 7) == dt.date(2025, 7, 1)


def test_datei_aufbau(kasse, einst):
    k = Kategorie.objects.create(name="Büro Test", datev_konto="4930")
    _umsatz(kasse, "-12.34", tag=5, name='Laden "Muster"', zweck="Papier;Stifte", kategorie=k)
    _umsatz(kasse, "50.00", tag=6, stand=Umsatz.Stand.SPENDE, name="Zoë Beispiel")
    inhalt = datev.datei(datev.zusammenstellen(VON, BIS), "admin")
    assert inhalt.endswith(b"\r\n")
    zeilen = inhalt.decode("cp1252").split("\r\n")[:-1]
    kopf = zeilen[0].split(";")
    assert len(kopf) == 31
    assert kopf[:5] == ['"EXTF"', "700", "21", '"Buchungsstapel"', "13"]
    assert kopf[10:16] == ["1234567", "12345", "20260101", "4", "20260301", "20260331"]
    assert kopf[26] == '"03"'
    assert len(zeilen[1].split(";")) == 125
    assert zeilen[1].startswith("Umsatz (ohne Soll/Haben-Kz);Soll/Haben-Kennzeichen")
    ausgabe = zeilen[2]
    assert ausgabe.startswith('12,34;"H";"EUR";;;;1000;4930;;0503;"U')
    assert '"Laden ""Muster"" Papier;Stifte"' in ausgabe
    assert zeilen[3].startswith('50,00;"S";"EUR";;;;1000;8100;;0603;')
    assert "Zoë" in zeilen[3]  # Windows-1252 kennt ë
    werte = zeilen[3].split(";")
    assert werte[36] == '"1"' and werte[113] == "0"  # KOST1, Festschreibung


def test_datei_braucht_berater_und_mandant(kasse):
    _umsatz(kasse, "50.00", stand=Umsatz.Stand.SPENDE)
    e = DatevEinstellungen.laden()
    e.konto_spenden = "8100"
    e.save()
    with pytest.raises(datev.DatevFehler, match="Beraternummer"):
        datev.datei(datev.zusammenstellen(VON, BIS), "admin")


def _abrechnung(kasse):
    stelle = Ausgabestelle.objects.create(name="Ausgabe Musterstadt")
    werte = {"beitraege_bar": "90.00", "einzahlungen": "30.00", "bar_gesamt": "120.00",
             "abholungen": 3, "beitraege": "90.00", "vom_konto": "0.00",
             "angeschrieben": "0.00"}  # fmt: skip
    abr = Monatsabrechnung.objects.create(stelle=stelle, monat=dt.date(2026, 2, 1),
                                          status="bestaetigt", einnahmen=werte,
                                          bestaetigt_am=timezone.now())  # fmt: skip
    Posten.objects.create(abrechnung=abr, datum=dt.date(2026, 2, 3), betrag=D("8.00"),
                          art="Müllsäcke", empfaenger="Markt Beispiel")  # fmt: skip
    Posten.objects.create(abrechnung=abr, datum=dt.date(2026, 2, 9), betrag=D("4.50"),
                          art="Putzmittel")  # fmt: skip
    return abr


def test_abrechnung_einzeln_statt_summe(kasse, einst):
    abr = _abrechnung(kasse)
    einnahmen.buchen(kasse, abr.pk, "admin")
    Umsatz.objects.filter(konto=kasse).update(datum=dt.date(2026, 3, 2))
    einst.konto_abrechnung_ein, einst.konto_abrechnung_aus = "8200", "4900"
    einst.art_konten = {"Müllsäcke": "4250"}
    einst.sphaere_abrechnung = "zweck"
    einst.save()
    erg = datev.zusammenstellen(VON, BIS)
    zeilen = [(z.betrag, z.gegenkonto, z.beleg, z.kost1) for z in erg.zeilen]
    assert zeilen == [
        (D("90.00"), "8200", f"A{abr.pk}", "3"),
        (D("30.00"), "8200", f"A{abr.pk}", "3"),
        (D("-8.00"), "4250", f"A{abr.pk}-{abr.posten.get(art='Müllsäcke').pk}", "3"),
        (D("-4.50"), "4900", f"A{abr.pk}-{abr.posten.get(art='Putzmittel').pk}", "3"),
    ]
    assert "Ausgabe Musterstadt" in erg.zeilen[2].text and "Müllsäcke" in erg.zeilen[2].text
    assert all(z.konto == "1000" for z in erg.zeilen)


def test_abrechnung_noch_nicht_gebucht_als_hinweis(kasse, einst):
    _abrechnung(kasse)
    erg = datev.zusammenstellen(dt.date(2026, 2, 1), dt.date(2026, 2, 28))
    assert any("Ausgabe Musterstadt" in h for h in erg.hinweise)


def test_vorschlaege_eintragen(kasse, bank):
    kasse.datev_konto = bank.datev_konto = ""
    kasse.save()
    bank.save()
    zweite = Bankkonto.objects.create(
        zugang=bank.zugang, nummer="10", bezeichnung="Sparkonto", aq_id="2"
    )
    e = DatevEinstellungen.laden()
    e.kontenrahmen = "04"
    e.konto_geldtransit = "9999"  # Eingetragenes bleibt
    e.save()
    assert datev.vorschlaege_eintragen() == 4
    kasse.refresh_from_db()
    bank.refresh_from_db()
    zweite.refresh_from_db()
    e.refresh_from_db()
    assert (kasse.datev_konto, bank.datev_konto, zweite.datev_konto) == ("1600", "1800", "1810")
    assert (e.konto_geldtransit, e.konto_ungeklaert) == ("9999", "1370")
    e.kontenrahmen = "42"
    e.save()
    assert datev.vorschlaege_eintragen() == 0


def test_seiten_und_download(admin_client, kasse, einst):
    k = Kategorie.objects.create(name="Büro Test")
    _umsatz(kasse, "-9.99", kategorie=k)
    seite = reverse("bank:datev")
    html = admin_client.get(seite, {"von": "2026-03-01", "bis": "2026-03-31"}).content.decode()
    assert "Bei 1 Buchung fehlt noch ein Konto" in html and "Datei herunterladen" not in html
    antwort = admin_client.post(reverse("bank:datev_einstellungen"),
                                {"teil": "zuordnung", f"konto_{kasse.pk}": "1000",
                                 f"kat_{k.pk}": "49x", f"sph_{k.pk}": ""})  # fmt: skip
    assert antwort.status_code == 200 and "Nur Ziffern" in antwort.content.decode()
    antwort = admin_client.post(reverse("bank:datev_einstellungen"),
                                {"teil": "zuordnung", f"konto_{kasse.pk}": "1000",
                                 f"kat_{k.pk}": "4930", f"sph_{k.pk}": "ideell"})  # fmt: skip
    assert antwort.status_code == 302
    k.refresh_from_db()
    assert (k.datev_konto, k.sphaere) == ("4930", "ideell")
    html = admin_client.get(seite, {"von": "2026-03-01", "bis": "2026-03-31"}).content.decode()
    assert "Datei herunterladen" in html
    datei = admin_client.get(seite, {"von": "2026-03-01", "bis": "2026-03-31", "datei": "1"})
    assert datei["Content-Disposition"] == (
        'attachment; filename="EXTF_Buchungsstapel_20260301_20260331.csv"'
    )
    assert b";1000;4930;" in datei.content


def test_grundangaben_pruefen(admin_client):
    url = reverse("bank:datev_einstellungen")
    daten = {"teil": "grund", "berater": "99", "mandant": "12", "kontenrahmen": "49",
             "sachkontenlaenge": "4", "wj_beginn": "1", "sphaere_abrechnung": ""}  # fmt: skip
    assert "4 bis 7 Ziffern" in admin_client.post(url, daten).content.decode()
    assert admin_client.post(url, {**daten, "berater": "1001"}).status_code == 302
    assert DatevEinstellungen.laden().kontenrahmen == "49"


def test_nur_mit_recht(client, benutzer_mit_rolle, anmelden, recht_geben):
    anmelden(client, benutzer_mit_rolle("vorstand", rollen.BUERO))
    assert client.get(reverse("bank:datev")).status_code == 403
    assert client.get(reverse("bank:datev_einstellungen")).status_code == 403
    recht_geben(rollen.BUERO, "bank.datev")
    assert client.get(reverse("bank:datev")).status_code == 200


def test_belege_als_zip(admin_client, kasse, einst, settings, tmp_path):
    """Die Belege zu den Buchungen des Zeitraums: Dateiname beginnt mit dem Belegfeld, dazu eine
    Liste. Umbuchungen, Gebühren und Spenden brauchen keinen Beleg."""
    import io
    import zipfile

    from apps.bank import datev_belege
    from apps.bank.models import Beleg
    from apps.core import privatdateien

    settings.MEDIA_ROOT = str(tmp_path)
    k = Kategorie.objects.create(name="Büro Test", datev_konto="4930")
    mit = _umsatz(kasse, "-12.34", tag=5, name="Musterhandel GmbH", zweck="Papier", kategorie=k)
    ohne = _umsatz(kasse, "-20.00", tag=6, name="Werkstatt Beispiel", kategorie=k)
    _umsatz(kasse, "-50.00", tag=7, umbuchung=True)  # braucht keinen Beleg
    _umsatz(kasse, "50.00", tag=8, stand=Umsatz.Stand.SPENDE, name="Erika Beispiel")
    spaeter = Umsatz.objects.create(konto=kasse, konto_name="Barkasse", schluessel="t-april",
                                    datum=dt.date(2026, 4, 2), betrag=D("-5.00"))  # fmt: skip

    def beleg(umsatz, name, inhalt=b"%PDF-1.4 erfunden"):
        datei = privatdateien.ablegen(Beleg.ORDNER, inhalt)
        return Beleg.objects.create(umsatz=umsatz, datei=datei, datei_typ="application/pdf",
                                    dateiname=name, groesse=len(inhalt))  # fmt: skip

    beleg(mit, "Musterhandel 2026-03-05 12,34 EUR Nr 565001.pdf")
    beleg(mit, "Musterhandel 2026-03-05 12,34 EUR Nr 565001.pdf", b"%PDF-1.4 zweite Seite")
    beleg(spaeter, "April.pdf")  # anderer Zeitraum
    Beleg.objects.create(umsatz=mit, datei="gibt-es-nicht", datei_typ="application/pdf",
                         dateiname="Verloren.pdf")  # fmt: skip
    ergebnis = datev.zusammenstellen(VON, BIS)
    u = datev_belege.uebersicht(ergebnis)
    assert (u.belege, u.mit, u.ohne) == (3, 1, 1)
    inhalt, anzahl, fehlen = datev_belege.archiv(ergebnis)
    assert (anzahl, fehlen) == (2, 1)
    with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
        namen = z.namelist()
        liste = z.read("belege.csv").decode("utf-8-sig")
        erste = z.read(namen[0])
    stamm = f"U{mit.pk} Musterhandel 2026-03-05 12,34 EUR Nr 565001"
    assert namen == [f"{stamm}.pdf", f"{stamm} (2).pdf", "belege.csv"]
    assert erste == b"%PDF-1.4 erfunden"
    assert f"U{mit.pk};05.03.2026;-12,34;Musterhandel GmbH;Papier;Barkasse;{stamm}.pdf" in liste
    assert "Datei nicht lesbar" in liste and "April" not in liste
    # Seite: Zahlen, Link zu den Buchungen ohne Beleg, Download
    adresse = reverse("bank:datev")
    zeitraum = {"von": VON.isoformat(), "bis": BIS.isoformat()}
    seite = admin_client.get(adresse, zeitraum).content.decode()
    assert "<strong>3</strong> Belege zu 1 Buchung." in seite
    assert "<strong>1</strong> Buchung hat noch keinen Beleg" in seite
    assert "beleg=ohne&amp;stand=alle&amp;von=2026-03-01&amp;bis=2026-03-31" in seite
    antwort = admin_client.get(adresse, {**zeitraum, "belege": "1"})
    assert antwort["Content-Type"] == "application/zip"
    assert antwort["Content-Disposition"] == 'attachment; filename="Belege_20260301_20260331.zip"'
    assert ohne.belege.count() == 0
    # ein Zeitraum ohne Belege: kein leeres ZIP
    Beleg.objects.filter(umsatz=mit).delete()
    antwort = admin_client.get(adresse, {**zeitraum, "belege": "1"})
    assert "gibt es keine Belege" in antwort.content.decode()
