"""Jahreshauptversammlung vorbereiten (ADR 0262): Seite, Teilnehmerliste, Einladung über den
Serienbrief, Abschnitte der Module."""

import dataclasses
import datetime as dt
import re

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import module
from apps.mitglieder import versammlung
from apps.mitglieder.models import Mitglied, Tagesordnungspunkt
from apps.serienbriefe.models import Vorlage

pytestmark = pytest.mark.django_db
TAG = dt.date(2027, 3, 20)


def _mitglied(nr, vorname, nachname, eintritt, austritt=None, **adresse):
    a = Adresse.objects.create(art="person", vorname=vorname, nachname=nachname, **adresse)
    return Mitglied.objects.create(adresse=a, nummer=nr, art="Aktives Mitglied",
                                   eintritt=eintritt, austritt=austritt)  # fmt: skip


@pytest.fixture
def mitglieder():
    return [
        _mitglied(
            "2",
            "Max",
            "Probe",
            dt.date(2020, 1, 1),
            strasse="Musterweg 1",
            plz="12345",
            ort="Musterstadt",
            email="max@example.org",
        ),  # fmt: skip
        _mitglied("1", "Erika", "Beispiel", dt.date(2021, 5, 1), strasse="Beispielstr. 2"),
        _mitglied("3", "Clara", "Muster", dt.date(2019, 1, 1), austritt=dt.date(2026, 12, 31)),
        _mitglied("4", "Anna", "Abel", dt.date(2027, 6, 1)),  # tritt erst später ein
    ]


def test_mitglieder_am_tag_nach_name(mitglieder):
    namen = [m.adresse.nachname for m in versammlung.mitglieder_am(TAG)]
    assert namen == ["Beispiel", "Probe"]
    zeilen = versammlung.zeilen(TAG)
    assert zeilen[1] == ["2", "Probe, Max", "Musterweg 1, 12345 Musterstadt", "max@example.org",
                         "", ""]  # fmt: skip
    assert zeilen[0][3] == ""  # ohne E-Mail: leeres Feld zum Nachtragen


def test_seite_und_teilnehmerliste(admin_client, mitglieder, pdf_text):
    Vorlage.objects.create(name="Einladung Muster", text="<p>Hallo {anrede}</p>")
    seite = admin_client.get(reverse("mitglieder:versammlung"), {"datum": "20.03.2027"})
    html = seite.content.decode()
    assert "<h1>Jahreshauptversammlung</h1>" in html
    assert "2 Mitglieder" in html
    assert 'name="quelle" value="mitglieder"' in html and "Einladung Muster" in html
    assert "teilnehmerliste/?datum=2027-03-20" in html
    text = pdf_text(admin_client.get(reverse("mitglieder:versammlung_liste"),
                                     {"datum": "2027-03-20"}))  # fmt: skip
    assert "Jahreshauptversammlung am 20.03.2027" in text
    assert "Probe, Max" in text and "Beispiel, Erika" in text
    assert "Muster, Clara" not in text and "Abel" not in text
    assert "Unterschrift" in text and "max@example.org" in text


def test_ohne_recht_gesperrt(client, anmelden, benutzer_mit_rolle):
    anmelden(client, benutzer_mit_rolle("ohne_rechte"))
    assert client.get(reverse("mitglieder:versammlung")).status_code == 403
    assert client.get(reverse("mitglieder:versammlung_liste")).status_code == 403


def test_serienbrief_mit_mitgliedern_vorgewaehlt(admin_client):
    v = Vorlage.objects.create(name="Einladung Muster", text="<p>Hallo</p>")
    html = admin_client.get(reverse("serienbriefe:erstellen"),
                            {"vorlage": v.pk, "quelle": "mitglieder"}).content.decode()  # fmt: skip
    feld = re.search(r'<input[^>]*name="quelle"[^>]*value="mitglieder"[^>]*>', html).group(0)
    assert "checked" in feld
    # nur feste Gruppen lassen sich so vorwählen
    html = admin_client.get(reverse("serienbriefe:erstellen"), {"quelle": "unsinn"})
    assert html.status_code == 200


def test_abschnitte_der_module(admin_client, monkeypatch):
    aufrufe = []

    def abschnitt(request, tag):
        aufrufe.append(tag)
        return "<h2>Muster-Abschnitt</h2>"

    muster = dataclasses.replace(module.alle()[0], versammlung=abschnitt)
    monkeypatch.setattr(module, "alle", lambda: [muster])
    monkeypatch.setattr(module, "eingeschaltet", lambda: {muster.kennung})
    html = admin_client.get(reverse("mitglieder:versammlung"), {"datum": "2027-03-20"})
    assert "Muster-Abschnitt" in html.content.decode() and aufrufe == [TAG]


def _punkte():
    """Drei erfundene Punkte für 2027, einer für ein anderes Jahr."""
    punkte = (("Begrüßung", ""), ("Bericht des Vorstands", "Kassenbericht\n\n Aussprache "),
              ("Verschiedenes", ""))  # fmt: skip
    for titel, unter in punkte:
        Tagesordnungspunkt.objects.create(jahr=2027, titel=titel, unterpunkte=unter)
    Tagesordnungspunkt.objects.create(jahr=2026, titel="Altes Jahr")
    return list(versammlung.tagesordnung(2027))


def test_tagesordnung_des_jahres_in_reihenfolge(admin_client):
    _punkte()
    assert [p.titel for p in versammlung.tagesordnung(2027)] == [
        "Begrüßung", "Bericht des Vorstands", "Verschiedenes",
    ]  # fmt: skip
    assert versammlung.tagesordnung_text(2027) == (
        "TOP 1: Begrüßung\nTOP 2: Bericht des Vorstands\na) Kassenbericht\nb) Aussprache\n"
        "TOP 3: Verschiedenes"
    )
    assert versammlung.tagesordnung_text(2025) == ""
    assert [versammlung.buchstabe(i) for i in (0, 25, 26, 27)] == ["a", "z", "aa", "ab"]
    # Ziehen in der Liste: die Reihenfolge gilt danach überall
    pks = [p.pk for p in versammlung.tagesordnung(2027)]
    antwort = admin_client.post(reverse("core:reihenfolge", args=["mitglieder.tagesordnung"]),
                                {"pk": [pks[2], pks[0], pks[1]]})  # fmt: skip
    assert antwort.status_code < 400
    assert versammlung.tagesordnung_text(2027).startswith("TOP 1: Verschiedenes\nTOP 2: Begrüßung")
    html = admin_client.get(reverse("mitglieder:versammlung"), {"datum": "20.03.2027"})
    html = html.content.decode()
    assert "Tagesordnung 2027</h2>" in html and "Kassenbericht" in html
    # Die Schritte stehen in der Reihenfolge, in der man sie braucht; durchgeführt wird zuletzt
    folge = [html.index(f'id="{k}"') for k in ("tagesordnung", "einladung", "teilnehmerliste",
                                                "durchfuehren")]  # fmt: skip
    assert folge == sorted(folge) and html.count('#inhalte">＋ hinzufügen') == 3
    assert "Altes Jahr" not in html and 'name="jahr" value="2027"' in html


def test_punkt_anlegen_aendern_loeschen(admin_client):
    neu = reverse("mitglieder:punkt_neu") + "?datum=2027-03-20"
    assert "Anlegen" in admin_client.get(neu).content.decode()
    antwort = admin_client.post(neu, {"titel": "Wahlen", "unterpunkte": "Vorsitz"})
    assert antwort.url.endswith("?datum=2027-03-20#tagesordnung")
    p = Tagesordnungspunkt.objects.get()
    assert (p.jahr, p.titel, p.unterpunkt_liste) == (2027, "Wahlen", ["Vorsitz"])
    assert admin_client.post(neu, {"titel": ""}).status_code == 200  # ohne Titel: Fehler am Feld
    seite = reverse("mitglieder:punkt", args=[p.pk])
    assert "data-autosave" in admin_client.get(seite).content.decode()
    antwort = admin_client.post(seite + "?datum=2026-01-05", {"titel": "Neuwahlen"})
    assert antwort.url.endswith("?datum=2027-01-01#tagesordnung")  # der Tag passt nicht zum Jahr
    p.refresh_from_db()
    assert (p.titel, p.unterpunkte) == ("Neuwahlen", "")
    admin_client.post(reverse("mitglieder:punkt_loeschen", args=[p.pk]) + "?datum=2027-03-20")
    assert not Tagesordnungspunkt.objects.exists()  # liegt im Papierkorb


def test_tagesordnung_nur_lesen_ohne_recht_zum_bearbeiten(client, anmelden, benutzer_mit_rolle,
                                                         recht_geben):  # fmt: skip
    _punkte()
    konto = benutzer_mit_rolle("helferin", "Verteilung")
    recht_geben("Verteilung", "mitglieder.sehen")
    anmelden(client, konto)
    html = client.get(reverse("mitglieder:versammlung"), {"datum": "2027-03-20"}).content.decode()
    assert "Begrüßung" in html and "Neuer Punkt" not in html and "data-reihenfolge" not in html
    p = Tagesordnungspunkt.objects.first()
    assert client.get(reverse("mitglieder:punkt_neu")).status_code == 403
    assert client.get(reverse("mitglieder:punkt", args=[p.pk])).status_code == 403
    assert client.post(reverse("mitglieder:punkt_loeschen", args=[p.pk])).status_code == 403
    assert Tagesordnungspunkt.objects.filter(pk=p.pk).exists()


def test_platzhalter_tagesordnung_in_der_einladung(admin_client):
    from django.utils import timezone

    from apps.serienbriefe import empfaenger as emp
    from apps.serienbriefe import gestaltung

    _punkte()
    werte = emp.allgemein(2027)
    html = gestaltung.einsetzen("<p>Tagesordnung:</p><p>{tagesordnung}</p>", werte)
    assert "TOP 1: Begrüßung<br>TOP 2: Bericht des Vorstands<br>a) Kassenbericht" in html
    assert emp.allgemein(2025)["tagesordnung"] == ""
    # Die Einladung geht oft im Vorjahr hinaus: das kommende Jahr lässt sich wählen
    naechstes = timezone.localdate().year + 1
    html = admin_client.get(reverse("serienbriefe:erstellen"), {"jahr": naechstes})
    assert re.search(rf'<option value="{naechstes}"[^>]*selected', html.content.decode())
    html = admin_client.get(reverse("serienbriefe:erstellen")).content.decode()
    assert re.search(rf'<option value="{naechstes - 1}"[^>]*selected', html)


def _zustaende(jahr=2027):
    return [z["zustand"] for z in versammlung.stand(jahr)]


def test_versammlung_schritt_fuer_schritt():
    _punkte()
    assert _zustaende() == ["offen", "offen", "offen"]
    versammlung.schritt(2027, "zurueck")  # vor dem Beginn: nichts
    assert _zustaende() == ["offen", "offen", "offen"]
    versammlung.schritt(2027, "weiter")
    assert _zustaende() == ["aktuell", "offen", "offen"]
    versammlung.schritt(2027, "weiter")
    assert _zustaende() == ["erledigt", "aktuell", "offen"]
    versammlung.schritt(2027, "zurueck")
    assert _zustaende() == ["aktuell", "offen", "offen"]
    versammlung.schritt(2027, "zurueck")  # vom ersten Punkt zurück: noch nicht begonnen
    assert _zustaende() == ["offen", "offen", "offen"]
    letzter = versammlung.tagesordnung(2027)[-1]
    versammlung.schritt(2027, "punkt", letzter.pk)
    assert _zustaende() == ["erledigt", "erledigt", "aktuell"]
    versammlung.schritt(2027, "punkt", 0)  # unbekannter Punkt: nichts
    versammlung.schritt(2027, "unsinn")
    assert _zustaende() == ["erledigt", "erledigt", "aktuell"]
    versammlung.schritt(2027, "weiter")  # nach dem letzten: alles erledigt
    assert _zustaende() == ["erledigt", "erledigt", "erledigt"]
    versammlung.schritt(2027, "weiter")
    assert _zustaende() == ["erledigt", "erledigt", "erledigt"]
    versammlung.schritt(2027, "zurueck")
    assert _zustaende() == ["erledigt", "erledigt", "aktuell"]
    versammlung.schritt(2027, "vorn")
    assert _zustaende() == ["offen", "offen", "offen"]
    assert _zustaende(2026) == ["offen"]  # ein anderes Jahr bleibt für sich
    # Der laufende Punkt wird gelöscht: Die Versammlung steht wieder vor dem Beginn
    versammlung.schritt(2027, "weiter")
    versammlung.tagesordnung(2027)[0].delete()
    assert _zustaende() == ["offen", "offen"]
    versammlung.schritt(2025, "weiter")  # ohne Tagesordnung: nichts
    assert versammlung.stand(2025) == []


def test_seite_zum_durchfuehren(admin_client, client, anmelden, benutzer_mit_rolle, recht_geben):
    _punkte()
    zeigen = reverse("mitglieder:versammlung_zeigen")
    schritt = reverse("mitglieder:versammlung_schritt")
    html = admin_client.get(zeigen, {"jahr": 2027}).content.decode()
    assert html.count("to-offen") == 3 and "Beginnen" in html and "Altes Jahr" not in html
    antwort = admin_client.post(schritt, {"jahr": 2027, "aktion": "weiter"})
    assert antwort.url == zeigen + "?jahr=2027"
    admin_client.post(schritt, {"jahr": 2027, "aktion": "weiter"})
    html = admin_client.get(zeigen, {"jahr": 2027}).content.decode()
    assert html.count("to-erledigt") == 1 and html.count("to-aktuell") == 1
    assert "Weiter" in html and "Kassenbericht" in html
    dritter = versammlung.tagesordnung(2027)[2]
    admin_client.post(schritt, {"jahr": 2027, "aktion": "punkt", "punkt": dritter.pk})
    admin_client.post(schritt, {"jahr": 2027, "aktion": "weiter"})
    html = admin_client.get(zeigen, {"jahr": 2027}).content.decode()
    assert html.count("to-erledigt") == 3 and "Alle Punkte sind erledigt." in html
    leer = admin_client.get(zeigen, {"jahr": 2024}).content.decode()
    assert "noch keine Tagesordnung" in leer and 'id="to-weiter"' not in leer
    assert "Versammlung durchführen" in admin_client.get(
        reverse("mitglieder:versammlung"), {"datum": "2027-03-20"}).content.decode()  # fmt: skip
    # Wer nur sehen darf, schaut zu und steuert nicht
    konto = benutzer_mit_rolle("helferin", "Verteilung")
    recht_geben("Verteilung", "mitglieder.sehen")
    anmelden(client, konto)
    html = client.get(zeigen, {"jahr": 2027}).content.decode()
    assert (
        "Begrüßung" in html
        and 'id="to-weiter"' not in html
        and '<button type="submit" form' not in html
    )
    assert client.post(schritt, {"jahr": 2027, "aktion": "vorn"}).status_code == 403
    assert _zustaende() == ["erledigt", "erledigt", "erledigt"]


def test_tagesordnung_auf_anderem_bildschirm(admin, client, mitglieder, monkeypatch):
    """Ohne Anmeldung, nur mit dem Code: die Punkte mit ihrem Stand, keine Namen, keine Knöpfe."""
    import datetime as dt

    from django.utils import timezone

    from apps.core import bildschirmlink

    # Uhr anhalten: „das laufende Jahr“ ist hier 2026, die Punkte stehen in 2027
    fest = timezone.make_aware(dt.datetime(2026, 12, 15, 12, 0))
    monkeypatch.setattr(timezone, "now", lambda: fest)
    _punkte()
    versammlung.schritt(2027, "weiter")
    inhalt = module.monitorinhalte()["mitglieder.tagesordnung"]
    assert inhalt.zurueck({"jahr": "2027"}).endswith("/zeigen/?jahr=2027")
    b = bildschirmlink.starten(inhalt, {"jahr": "2027"}, 60, admin)
    html = client.get(reverse("core:bildschirm", args=[b.code])).content.decode()
    assert "Begrüßung" in html and html.count("to-aktuell") == 1 and "data-folgen=" in html
    assert "fb-leiste" not in html and "Probe" not in html and "<form" not in html
    # ohne Jahr im Link: das laufende Jahr (dort gibt es keine Punkte)
    Tagesordnungspunkt.objects.filter(jahr=2026).delete()
    b = bildschirmlink.starten(inhalt, {}, 60, admin)
    html = client.get(reverse("core:bildschirm", args=[b.code])).content.decode()
    assert "Begrüßung" not in html


# --- Dateien, Links und Seiten des Programms je Punkt (ADR 0288) ---------------------------------

VIDEO = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40  # sieht aus wie ein MP4


def _png():
    import io

    from PIL import Image

    puffer = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(puffer, "PNG")
    return puffer.getvalue()


def _pdf(seiten=2):
    import io

    from reportlab.pdfgen import canvas

    puffer = io.BytesIO()
    c = canvas.Canvas(puffer)
    for nr in range(seiten):
        c.drawString(72, 720, f"Blatt {nr + 1}")
        c.showPage()
    c.save()
    return puffer.getvalue()


def _hochladen(client, punkt, daten, name, typ, **mehr):
    from django.core.files.uploadedfile import SimpleUploadedFile

    kopf = {k: mehr.pop(k) for k in list(mehr) if k.startswith("HTTP_")}
    return client.post(
        reverse("mitglieder:inhalt_hochladen", args=[punkt.pk]),
        {"stueck": SimpleUploadedFile(name, daten, content_type=typ), **mehr},
        **kopf,
    )


def test_dateien_am_punkt_hochladen(admin_client):
    from apps.core import privatdateien
    from apps.mitglieder.models import PunktInhalt

    p = _punkte()[0]
    # Bild: ein Stück, ohne Skript – verschlüsselt abgelegt
    bild = _png()
    antwort = _hochladen(admin_client, p, bild, "saal.png", "image/png", titel="Der Saal")
    assert antwort.status_code == 302 and "#inhalte" in antwort["Location"]
    eins = PunktInhalt.objects.get()
    assert (eins.titel, eins.sorte, eins.groesse) == ("Der Saal", "bild", len(bild))
    roh = privatdateien.pfad(PunktInhalt.ORDNER, eins.datei).read_bytes()
    assert roh != bild and privatdateien.lesen(PunktInhalt.ORDNER, eins.datei) == bild
    # Video in zwei Stücken, wie das Skript es schickt – unverschlüsselt, Titel = Dateiname
    kopf = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
    gemeinsam = {"kennung": "ab" * 16, "name": "gruss.mp4", "typ": "video/mp4"}
    from django.core.files.uploadedfile import SimpleUploadedFile

    adresse = reverse("mitglieder:inhalt_hochladen", args=[p.pk])
    antwort = admin_client.post(adresse, {
        **gemeinsam, "ab": "0", "letztes": "0",
        "stueck": SimpleUploadedFile("gruss.mp4", VIDEO[:5000], content_type="video/mp4"),
    }, **kopf)  # fmt: skip
    assert antwort.json() == {"fertig": False, "weiter": antwort.json()["weiter"]}
    assert PunktInhalt.objects.count() == 1
    antwort = admin_client.post(adresse, {
        **gemeinsam, "ab": "5000", "letztes": "1",
        "stueck": SimpleUploadedFile("gruss.mp4", VIDEO[5000:], content_type="video/mp4"),
    }, **kopf)  # fmt: skip
    assert antwort.json()["fertig"] is True
    video = PunktInhalt.objects.exclude(pk=eins.pk).get()
    assert (video.titel, video.sorte, video.groesse) == ("gruss.mp4", "video", len(VIDEO))
    assert video.datei.endswith(".video")
    assert privatdateien.pfad(PunktInhalt.ORDNER, video.datei).read_bytes() == VIDEO
    assert not list(privatdateien.pfad(PunktInhalt.ORDNER, "x").parent.glob("*.teil"))
    # Seite des Punkts nennt beide; die Datei selbst gibt es nur mit dem Recht
    html = admin_client.get(reverse("mitglieder:punkt", args=[p.pk])).content.decode()
    assert "Der Saal" in html and "gruss.mp4" in html and "höchstens 500 MB" in html
    antwort = admin_client.get(reverse("mitglieder:inhalt_datei", args=[eins.pk]))
    assert antwort.content == bild and antwort["Content-Type"] == "image/png"


def test_hochladen_weist_ab(admin_client):
    from apps.mitglieder.models import MitgliederEinstellungen, PunktInhalt

    p = _punkte()[0]
    kopf = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
    # falscher Typ, Inhalt passt nicht zum Typ, keine Datei, unsaubere Kennung
    assert _hochladen(admin_client, p, b"MZ...", "x.exe", "application/x-msdownload",
                      **kopf).status_code == 400  # fmt: skip
    antwort = _hochladen(admin_client, p, b"kein pdf", "x.pdf", "application/pdf", **kopf)
    assert "passt nicht" in antwort.json()["fehler"]
    antwort = admin_client.post(reverse("mitglieder:inhalt_hochladen", args=[p.pk]), {})
    assert antwort.status_code == 302
    assert _hochladen(admin_client, p, _png(), "x.png", "image/png", kennung="../../x",
                      **kopf).status_code == 400  # fmt: skip
    # ein Stück an falscher Stelle
    assert _hochladen(admin_client, p, VIDEO, "x.mp4", "video/mp4", kennung="cd" * 16,
                      ab="77", **kopf).status_code == 400  # fmt: skip
    # zu groß
    e = MitgliederEinstellungen.laden()
    e.versammlung_max_mb = 0
    e.save()
    antwort = _hochladen(admin_client, p, _png(), "x.png", "image/png", **kopf)
    assert "größer als 0 MB" in antwort.json()["fehler"]
    assert not PunktInhalt.objects.exists()


def test_link_und_programmseite_am_punkt(admin_client, monkeypatch):
    from apps.core.module import Monitorinhalt
    from apps.mitglieder.models import PunktInhalt

    p = _punkte()[1]
    adresse = reverse("mitglieder:inhalt_neu", args=[p.pk])
    admin_client.post(adresse, {"art": "link", "titel": "Film", "link": "javascript:alert(1)"})
    admin_client.post(adresse, {"art": "link", "titel": "", "link": "https://example.org/a"})
    assert not PunktInhalt.objects.exists()
    admin_client.post(adresse, {"art": "link", "titel": "Film",
                                "link": "https://example.org/film"})  # fmt: skip
    # Seiten des Programms: was die Module als Monitorinhalt anbieten, ohne die Tagesordnung selbst
    monkeypatch.setattr(module, "monitorinhalte", lambda: {
        "mitglieder.tagesordnung": Monitorinhalt(
            kennung="mitglieder.tagesordnung", titel="Tagesordnung", recht="mitglieder.sehen",
            seite=None, zurueck=lambda d: "/t/"),
        "probe.bericht": Monitorinhalt(
            kennung="probe.bericht", titel="Probebericht", recht="mitglieder.sehen", seite=None,
            zurueck=lambda d: f"/probe/?jahr={d['jahr']}"),
    })  # fmt: skip
    assert versammlung.programmseiten() == [("probe.bericht", "Probebericht")]
    admin_client.post(adresse, {"art": "seite", "seite": "gibt.es.nicht"})
    admin_client.post(adresse, {"art": "seite", "seite": "probe.bericht"})
    link, seite = PunktInhalt.objects.order_by("pk")
    assert (link.sorte, seite.sorte, seite.titel) == ("link", "seite", "Probebericht")
    assert versammlung.inhalt_adresse(link) == "https://example.org/film"
    assert versammlung.inhalt_adresse(seite, "/zurueck/?jahr=2027") == (
        "/probe/?jahr=2027&zurueck=%2Fzurueck%2F%3Fjahr%3D2027")  # fmt: skip
    # In der Versammlung stehen beide als Knöpfe unter ihrem Punkt
    html = admin_client.get(reverse("mitglieder:versammlung_zeigen") + "?jahr=2027").content
    html = html.decode()
    assert 'href="https://example.org/film" target="_blank"' in html and "▶ Probebericht" in html
    # Das Modul ist abgeschaltet: Der Knopf fällt weg
    monkeypatch.setattr(module, "monitorinhalte", dict)
    html = admin_client.get(reverse("mitglieder:versammlung_zeigen") + "?jahr=2027").content
    assert "Probebericht" not in html.decode() and versammlung.inhalt_adresse(seite) == ""
    # Entfernen: in den Papierkorb
    admin_client.post(reverse("mitglieder:inhalt_loeschen", args=[link.pk]))
    assert list(PunktInhalt.objects.all()) == [seite]


def test_datei_in_der_versammlung_zeigen(admin_client, client, admin):
    """Eine Datei erscheint auf allen Bildschirmen – auch ohne Anmeldung, aber nur, solange sie
    gezeigt wird."""
    from apps.core import bildschirmlink
    from apps.mitglieder.models import PunktInhalt

    p = _punkte()[0]
    _hochladen(admin_client, p, _pdf(2), "bericht.pdf", "application/pdf", titel="Bericht")
    _hochladen(admin_client, p, VIDEO, "gruss.mp4", "video/mp4")
    pdf, video = PunktInhalt.objects.order_by("pk")
    zeigen = reverse("mitglieder:versammlung_zeigen") + "?jahr=2027"
    steuern = reverse("mitglieder:versammlung_inhalt")
    html = admin_client.get(zeigen).content.decode()
    assert f'name="inhalt" value="{pdf.pk}"' in html and "to-gezeigt" not in html
    marke = versammlung.marke(pdf)
    assert client.get(reverse("mitglieder:gezeigt_datei", args=[marke])).status_code == 404

    admin_client.post(steuern, {"jahr": "2027", "aktion": "inhalt", "inhalt": pdf.pk})
    html = admin_client.get(zeigen).content.decode()
    assert "Bericht · Seite 1 von 2" in html and 'id="to-zu"' in html and "to-liste" in html
    assert 'value="seite_zurueck" id="to-zurueck"' in html and "Begrüßung" not in html
    bild = client.get(reverse("mitglieder:gezeigt_seite", args=[marke, 1]))
    assert bild.status_code == 200 and bild.content.startswith(b"\x89PNG")
    assert client.get(reverse("mitglieder:gezeigt_seite", args=[marke, 3])).status_code == 404
    assert client.get(reverse("mitglieder:gezeigt_datei", args=[marke])).content.startswith(b"%PDF")
    assert client.get(reverse("mitglieder:gezeigt_datei", args=["falsch"])).status_code == 404
    # blättern: nie über das Ende hinaus
    for _ in range(3):
        admin_client.post(steuern, {"jahr": "2027", "aktion": "seite_vor"})
    assert versammlung.gezeigt(2027)["seite"] == 2
    admin_client.post(steuern, {"jahr": "2027", "aktion": "seite_zurueck"})
    assert versammlung.gezeigt(2027)["seite"] == 1
    # ein anderer Bildschirm zeigt dasselbe, ohne Knöpfe
    inhalt = module.monitorinhalte()["mitglieder.tagesordnung"]
    b = bildschirmlink.starten(inhalt, {"jahr": "2027"}, 60, admin)
    html = client.get(reverse("core:bildschirm", args=[b.code])).content.decode()
    assert "Bericht · Seite 1 von 2" in html and "<form" not in html

    # Video: in Stücken, zum Spulen
    admin_client.post(steuern, {"jahr": "2027", "aktion": "inhalt", "inhalt": video.pk})
    assert client.get(reverse("mitglieder:gezeigt_datei", args=[marke])).status_code == 404
    adresse = reverse("mitglieder:gezeigt_datei", args=[versammlung.marke(video)])
    html = client.get(reverse("core:bildschirm", args=[b.code])).content.decode()
    assert f'<video src="{adresse}"' in html and "autoplay" in html
    assert "autoplay" not in admin_client.get(zeigen).content.decode()
    teil = client.get(adresse, HTTP_RANGE="bytes=10-19")
    assert teil.status_code == 206 and teil.content == VIDEO[10:20]
    assert teil["Content-Range"] == f"bytes 10-19/{len(VIDEO)}"
    assert client.get(adresse, HTTP_RANGE="bytes=-5").content == VIDEO[-5:]
    assert client.get(adresse, HTTP_RANGE="bytes=100-").content == VIDEO[100:]
    assert client.get(adresse, HTTP_RANGE=f"bytes={len(VIDEO)}-").status_code == 416
    ganz = client.get(adresse)
    assert b"".join(ganz.streaming_content) == VIDEO and ganz["Accept-Ranges"] == "bytes"
    assert versammlung.bereich(video, "bytes=0-", hoechstens=100)[0] == VIDEO[:100]

    # schließen; der nächste Punkt schließt ebenfalls; unbekannte Datei und Unsinn tun nichts
    admin_client.post(steuern, {"jahr": "2027", "aktion": "inhalt_zu"})
    assert versammlung.gezeigt(2027) is None
    assert client.get(adresse).status_code == 404
    admin_client.post(steuern, {"jahr": "2027", "aktion": "inhalt", "inhalt": "0"})
    admin_client.post(steuern, {"jahr": "2027", "aktion": "unsinn"})
    assert versammlung.gezeigt(2027) is None
    admin_client.post(steuern, {"jahr": "2027", "aktion": "inhalt", "inhalt": video.pk})
    versammlung.schritt(2027, "weiter")
    assert versammlung.gezeigt(2027) is None


def test_inhalte_nur_mit_recht(client, anmelden, benutzer_mit_rolle, recht_geben, admin_client):
    from apps.mitglieder.models import PunktInhalt

    p = _punkte()[0]
    _hochladen(admin_client, p, _png(), "saal.png", "image/png")
    inhalt = PunktInhalt.objects.get()
    recht_geben("Verteilung", "mitglieder.sehen")
    anmelden(client, benutzer_mit_rolle("helferin", "Verteilung"))
    html = client.get(reverse("mitglieder:versammlung_zeigen") + "?jahr=2027").content.decode()
    assert "saal.png" not in html  # sieht die Tagesordnung, aber keine Knöpfe
    for name, args in (("inhalt_datei", [inhalt.pk]), ("inhalt_loeschen", [inhalt.pk]),
                       ("inhalt_hochladen", [p.pk]), ("inhalt_neu", [p.pk])):  # fmt: skip
        assert client.post(reverse(f"mitglieder:{name}", args=args)).status_code == 403
        assert client.get(reverse(f"mitglieder:{name}", args=args)).status_code in (403, 405)
    assert (
        client.post(
            reverse("mitglieder:versammlung_inhalt"),
            {"jahr": "2027", "aktion": "inhalt", "inhalt": inhalt.pk},
        ).status_code
        == 403
    )
    assert versammlung.gezeigt(2027) is None


def test_finanzbericht_fuehrt_zurueck_zur_tagesordnung(admin_client):
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    adresse = reverse("bank:finanzbericht_zeigen")
    html = admin_client.get(adresse + "?zurueck=/mitglieder/versammlung/zeigen/%3Fjahr%3D2027")
    assert 'href="/mitglieder/versammlung/zeigen/?jahr=2027" class="fb-schliessen"' in (
        html.content.decode())  # fmt: skip
    for fremd in ("https://example.org/", "//example.org/"):
        html = admin_client.get(adresse, {"zurueck": fremd}).content.decode()
        assert "example.org" not in html


def test_hoechstgroesse_in_den_einstellungen(admin_client):
    from apps.mitglieder.models import MitgliederEinstellungen

    adresse = reverse("mitglieder:einstellungen")
    assert "Höchstgröße einer Datei" in admin_client.get(adresse).content.decode()
    admin_client.post(adresse, {"naechste_nummer": "7", "versammlung_max_mb": "800"})
    assert MitgliederEinstellungen.laden().versammlung_max_mb == 800
    admin_client.post(adresse, {"naechste_nummer": "7"})  # ohne die Angabe bleibt der Wert
    assert MitgliederEinstellungen.laden().versammlung_max_mb == 800


def test_seite_zeigt_was_am_punkt_haengt(admin_client):
    """In der Tagesordnung steht je Punkt, was zum Zeigen hinterlegt ist, und der Weg dorthin."""
    from apps.core.models import TafelEinstellungen
    from apps.mitglieder.models import PunktInhalt

    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()
    p = _punkte()[1]
    html = admin_client.get(reverse("mitglieder:punkt", args=[p.pk])).content.decode()
    assert 'name="seite" value="bank.finanzbericht"' in html and "Finanzbericht anhängen" in html
    admin_client.post(reverse("mitglieder:inhalt_neu", args=[p.pk]),
                      {"art": "seite", "seite": "bank.finanzbericht"})  # fmt: skip
    assert PunktInhalt.objects.get().titel == "Finanzbericht"
    html = admin_client.get(reverse("mitglieder:versammlung"), {"datum": "20.03.2027"})
    html = html.content.decode()
    assert '<span class="zeig-eintrag">Finanzbericht</span>' in html
    assert f"{reverse('mitglieder:punkt', args=[p.pk])}?datum=2027-03-20#inhalte" in html
    assert html.index('id="finanzbericht"') < html.index('id="durchfuehren"')


def test_einladung_mit_tagesordnung_vorgewaehlt(admin_client):
    """Die mitgelieferte Einladung enthält die Tagesordnung, steht oben und ist vorgewählt;
    Vorlagen ohne den Platzhalter sind als solche gekennzeichnet."""
    from apps.serienbriefe.models import EINLADUNG_JHV, Vorlage

    _punkte()
    einladung = Vorlage.objects.get(verwendung=EINLADUNG_JHV)
    assert "{tagesordnung}" in einladung.text
    andere = Vorlage.objects.create(name="Aaa Rundbrief", betreff="Neues", text="<p>Hallo</p>")
    html = admin_client.get(
        reverse("mitglieder:versammlung"), {"datum": "2027-03-10"}
    ).content.decode()
    auswahl = html.split('id="vorlage"')[1].split("</select>")[0]
    assert auswahl.index(einladung.name) < auswahl.index("Aaa Rundbrief")
    assert f'value="{einladung.pk}" selected' in auswahl
    assert "Aaa Rundbrief – ohne Tagesordnung" in auswahl
    assert f"{einladung.name} – ohne" not in auswahl
    assert "TOP 1: Begrüßung" in html.split("So steht die Tagesordnung in der Einladung")[1]
    assert ">TOP 1</td>" in html
    # eine gemerkte Wahl geht vor
    admin_client.post(reverse("serienbriefe:vorlage_merken"),
                      {"ort": "einladung", "vorlage": andere.pk})  # fmt: skip
    html = admin_client.get(
        reverse("mitglieder:versammlung"), {"datum": "2027-03-10"}
    ).content.decode()
    assert f'value="{andere.pk}" selected' in html
    # ohne Punkte: Hinweis statt Vorschau
    html = admin_client.get(
        reverse("mitglieder:versammlung"), {"datum": "2031-03-10"}
    ).content.decode()
    assert "die Einladung bliebe an dieser Stelle leer" in html


def test_tagesordnung_vom_letzten_jahr_uebernehmen(
    admin_client, client, benutzer_mit_rolle, anmelden
):
    """Ein Jahr ohne Punkte bekommt auf Knopfdruck die Tagesordnung des letzten Jahres mit
    Tagesordnung – mit Unterpunkten, Links und Programmseiten, ohne hochgeladene Dateien."""
    from apps.mitglieder.models import PunktInhalt

    punkte = _punkte()  # 2027 (und ein Punkt 2026)
    PunktInhalt.objects.create(punkt=punkte[1], titel="Satzung", art="link",
                               link="https://example.org/satzung")  # fmt: skip
    PunktInhalt.objects.create(punkt=punkte[1], titel="Altes Protokoll", art="datei",
                               datei="x.pdf", dateiname="x.pdf")  # fmt: skip
    assert versammlung.vorjahr(2029) == 2027 and versammlung.vorjahr(2026) is None
    seite = reverse("mitglieder:versammlung")
    html = admin_client.get(seite, {"datum": "2029-03-10"}).content.decode()
    assert "Tagesordnung aus 2027 übernehmen" in html and "ist nicht\n      weg" in html
    # wer nur ansehen darf, übernimmt nichts
    from django.test import Client

    leser = Client()
    anmelden(leser, benutzer_mit_rolle("leser", "Verteilung"))
    adresse = reverse("mitglieder:tagesordnung_uebernehmen") + "?datum=2029-03-10"
    assert leser.post(adresse).status_code == 403
    assert admin_client.post(adresse).status_code == 302
    neu = versammlung.tagesordnung(2029)
    assert [(p.titel, p.unterpunkte) for p in neu] == [(p.titel, p.unterpunkte) for p in punkte]
    assert [i.titel for i in neu[1].inhalte.all()] == ["Satzung"]
    assert len(versammlung.tagesordnung(2027)) == 3  # das alte Jahr bleibt
    # ein Jahr mit Punkten bekommt nichts dazu, der Knopf fehlt
    assert versammlung.uebernehmen(2027, 2029) == 0 and len(versammlung.tagesordnung(2029)) == 3
    html = admin_client.get(seite, {"datum": "2029-03-10"}).content.decode()
    assert "übernehmen</button>" not in html
    # … aber es lässt sich ersetzen: die bisherigen Punkte gehen in den Papierkorb
    assert "Durch die Tagesordnung aus 2027 ersetzen" in html
    neu[0].titel = "Ganz anders"
    neu[0].save()
    assert admin_client.post(adresse, {"ersetzen": "1"}).status_code == 302
    danach = versammlung.tagesordnung(2029)
    assert [p.titel for p in danach] == [p.titel for p in punkte]
    assert not {p.pk for p in danach} & {p.pk for p in neu}
    assert len(versammlung.tagesordnung(2027)) == 3
