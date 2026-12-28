"""Serienbriefe (ADR 0047). Alle Daten sind erfunden."""

import datetime as dt
import re
from decimal import Decimal

import pytest
from django.core import mail as django_mail
from django.urls import reverse

from apps.adressen.models import Adresse, AdressKategorie
from apps.core.models import MailEinstellungen
from apps.konten import rollen
from apps.kunden.models import Haushalt, Person
from apps.mitglieder.models import Mitglied
from apps.serienbriefe import empfaenger as emp
from apps.serienbriefe.models import Versand, Vorlage
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db
URL = reverse("serienbriefe:erstellen")
JAHR = dt.date.today().year


@pytest.fixture
def daten():
    spender = AdressKategorie.objects.get(name="Spender")
    erika = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname="Muster",
                                   strasse="Weg 1", plz="12345", ort="Musterstadt",
                                   email="erika@example.org", einwilligung_post=dt.date(2026, 1, 1),
                                   einwilligung_email=dt.date(2026, 1, 1))  # fmt: skip
    erika.kategorien.add(spender)
    baeckerei = Adresse.objects.create(
        organisation="Bäckerei Probe", strasse="Markt 2", plz="12345", ort="Musterstadt"
    )  # ohne Einwilligung
    baeckerei.kategorien.add(spender)
    Spende.objects.create(adresse=erika, datum=dt.date(JAHR, 2, 1), betrag=Decimal("150"))
    Spende.objects.create(adresse=baeckerei, datum=dt.date(JAHR, 3, 1), betrag=Decimal("20"))
    Mitglied.objects.create(adresse=baeckerei, nummer="7", art="Fördermitglied",
                            eintritt=dt.date(2020, 1, 1), jahresbeitrag=Decimal("60"))  # fmt: skip
    h = Haushalt.objects.create(kundennummer="1001", strasse="Kundenweg 3", plz="12345",
                                ort="Musterstadt")  # fmt: skip
    Person.objects.create(haushalt=h, ist_hauptperson=True, anrede="Herr", vorname="Max",
                          nachname="Kunde")  # fmt: skip
    return erika, baeckerei


def test_anrede_und_platzhalter():
    assert emp.briefanrede("Frau", "Erika", "Muster", False) == "Sehr geehrte Frau Muster,"
    assert emp.briefanrede("Herr", "", "Probe", False) == "Sehr geehrter Herr Probe,"
    assert emp.briefanrede("", "Kim", "Test", False) == "Guten Tag Kim Test,"
    assert emp.briefanrede("", "", "", True) == "Sehr geehrte Damen und Herren,"
    # der Titel gehört zum Namen und steht immer dabei
    assert emp.briefanrede("Herr", "Max", "Probe", False, "Prof. Dr.") == (
        "Sehr geehrter Herr Prof. Dr. Probe,")  # fmt: skip
    assert (
        emp.briefanrede("Frau", "Erika", "Muster", False, "Dr.") == "Sehr geehrte Frau Dr. Muster,"
    )
    assert emp.briefanrede("", "Kim", "Test", False, "Dr.") == "Guten Tag Dr. Kim Test,"
    assert emp.briefanrede("", "", "", True, "Dr.") == "Sehr geehrte Damen und Herren,"
    assert emp.anrede_du("Herr", "", "Probe", False, "Dr.") == "Sehr geehrter Herr Dr. Probe,"
    # persönliche Anrede: Liebe/Lieber richtet sich nach der Anrede
    assert emp.anrede_du("Frau", "Erika", "Muster", False) == "Liebe Erika,"
    assert emp.anrede_du("Herr", " Max ", "Probe", False) == "Lieber Max,"
    assert emp.anrede_du("", "Kim", "Test", False) == "Hallo Kim,"  # Anrede unbekannt
    assert emp.anrede_du("Divers", "Kim", "Test", False) == "Hallo Kim,"
    assert emp.anrede_du("Herr", "", "Probe", False) == "Sehr geehrter Herr Probe,"  # kein Vorname
    assert emp.anrede_du("", "Erika", "", True) == "Sehr geehrte Damen und Herren,"
    e = emp.Empfaenger("a:1", "X", [], werte={"name": "Erika"})
    assert emp.einsetzen("Hallo {name}, {unbekannt} {", e, {"jahr": 2026}) == (
        "Hallo Erika, {unbekannt} {")  # fmt: skip


def test_quellen(daten, admin):
    erika, baeckerei = daten
    d = {"jahr": JAHR, "versandart": "brief", "nur_einwilligung": True,
         "kategorien": [AdressKategorie.objects.get(name="Spender")]}  # fmt: skip
    assert [e.name for e in emp.suchen("adressen", d)] == ["Erika Muster"]
    assert len(emp.suchen("adressen", d | {"nur_einwilligung": False})) == 2
    spender = emp.suchen("spender", d | {"mindestbetrag": Decimal("100")})
    assert [e.name for e in spender] == ["Erika Muster"]
    assert spender[0].werte["spendensumme"] == "150,00 €"
    mitglieder = emp.suchen("mitglieder", d | {"nur_offen": True})
    assert [e.werte["mitgliedsnummer"] for e in mitglieder] == ["7"]
    assert mitglieder[0].werte["beitrag_offen"] == "60,00 €"
    assert mitglieder[0].werte["anrede"] == "Sehr geehrte Damen und Herren,"
    kunden = emp.suchen("kunden", d, admin)
    assert kunden[0].werte["anrede"] == "Sehr geehrter Herr Kunde,"
    assert kunden[0].werte["anrede_du"].startswith("Lieber ")
    assert mitglieder[0].werte["anrede_du"] == "Sehr geehrte Damen und Herren,"
    assert ("anrede_du", "Liebe/Lieber + Vorname") in [(k, n) for k, n, _ in emp.karten()]
    assert kunden[0].anschrift == ["Herr Max Kunde", "Kundenweg 3", "12345 Musterstadt"]
    ok, ohne = emp.aufteilen(kunden, "email")
    assert not ok and ohne


def test_pdf_und_vermerk(admin_client, daten, pdf_text):
    vorlage = Vorlage.objects.get(name="Dank für Spenden")
    daten_form = {"vorlage": vorlage.pk, "quelle": "spender", "versandart": "brief",
                  "jahr": JAHR, "nur_einwilligung": "on"}  # fmt: skip
    vorschau = admin_client.post(URL, daten_form).content.decode()
    assert "</span> von 1 Empfängern" in vorschau and "Sehr geehrte Frau Muster," in vorschau
    assert "150,00 €" in vorschau and "PDF mit Briefen erzeugen" in vorschau
    antwort = admin_client.post(URL, daten_form | {"schritt": "pdf"})
    text = pdf_text(antwort)
    assert "Sehr geehrte Frau Muster," in text and "Weg 1" in text and "150,00" in text
    v = Versand.objects.get()
    assert (v.art, v.anzahl, v.empfaenger) == ("brief", 1, [f"a:{daten[0].pk}"])
    auskunft = pdf_text(admin_client.get(reverse("adressen:auskunft", args=[daten[0].pk])))
    assert "Serienbriefe" in auskunft and "Herzlichen Dank" in auskunft
    seite = admin_client.get(reverse("serienbriefe:vorlagen")).content.decode()
    assert "Spender eines Jahres" in seite


def test_email(admin_client, daten):
    m = MailEinstellungen.laden()
    m.server, m.absender = "smtp.example.org", "tafel@example.org"
    m.save()
    vorlage = Vorlage.objects.get(name="Dank für Spenden")
    form = {"vorlage": vorlage.pk, "quelle": "spender", "versandart": "email", "jahr": JAHR,
            "nur_einwilligung": "on", "schritt": "senden"}  # fmt: skip
    antwort = admin_client.post(URL, form, follow=True)
    assert "1 E-Mail gesendet" in antwort.content.decode()
    assert len(django_mail.outbox) == 1 and django_mail.outbox[0].to == ["erika@example.org"]
    assert "Sehr geehrte Frau Muster," in django_mail.outbox[0].body
    assert Versand.objects.get().art == "email"


def test_vorlagen_pflegen(admin_client):
    neu = reverse("serienbriefe:vorlage_neu")
    assert "{spendensumme}" in admin_client.get(neu).content.decode()
    admin_client.post(neu, {"name": "Test", "betreff": "Hallo", "text": "{anrede}\n\nText"})
    v = Vorlage.objects.get(name="Test")
    admin_client.post(reverse("serienbriefe:vorlage_loeschen", args=[v.pk]))
    assert not Vorlage.objects.filter(name="Test").exists()


def test_rechte(client, admin, benutzer_mit_rolle, anmelden, daten):
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    seite = client.get(URL).content.decode()
    assert "Spender eines Jahres" in seite and "Kunden (Haushalte)" not in seite
    client.logout()
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert client.get(URL).status_code == 403


# --- Ehrenamtliche, einzelne Empfänger abhaken, Einwilligungs-Haken merken ----------------------


def _helfer(django_user_model, vorname, nachname, *, aktiv=True, art="ehrenamtlich"):
    konto = django_user_model.objects.create_user(
        username=nachname.lower(), is_active=aktiv, beschaeftigung=art
    )
    return Adresse.objects.create(art="person", vorname=vorname, nachname=nachname, konto=konto,
                                  strasse="Weg 5", plz="12345", ort="Musterstadt",
                                  email=f"{nachname.lower()}@example.org")  # fmt: skip


def test_ehrenamtliche_und_ehemalige_als_empfaenger(daten, admin, django_user_model):
    from apps.konten.verwaltung import EHEMALIGE_KATEGORIE

    _helfer(django_user_model, "Anna", "Aktiv")
    _helfer(django_user_model, "Fritz", "Fest", art="fest")
    _helfer(django_user_model, "Gerd", "Gesperrt", aktiv=False)
    gewesen = _helfer(django_user_model, "Eva", "Ehemals")
    ehemalige, _ = AdressKategorie.objects.get_or_create(name=EHEMALIGE_KATEGORIE)
    gewesen.kategorien.add(ehemalige)
    # ohne Konto, aber als ehemalig geführt
    otto = Adresse.objects.create(art="person", vorname="Otto", nachname="Ohnekonto",
                                  strasse="Weg 6", plz="12345", ort="Musterstadt")  # fmt: skip
    otto.kategorien.add(ehemalige)
    d = {"jahr": JAHR, "versandart": "brief", "nur_einwilligung": True}
    assert [e.name for e in emp.suchen("ehrenamtliche", d)] == ["Anna Aktiv"]
    assert [e.name for e in emp.suchen("ehemalige", d)] == [
        "Eva Ehemals", "Gerd Gesperrt", "Otto Ohnekonto",
    ]  # fmt: skip
    assert dict(emp.QUELLEN)["ehrenamtliche"] == "Ehrenamtliche"
    # Angestellte als eigener Kreis; gesperrte Konten zählen nicht
    _helfer(django_user_model, "Greta", "Gegangen", art="fest", aktiv=False)
    assert [e.name for e in emp.suchen("angestellte", d)] == ["Fritz Fest"]
    assert dict(emp.QUELLEN)["angestellte"] == "Angestellte"


def test_einzelne_empfaenger_abhaken(admin_client, daten, pdf_text):
    erika, baeckerei = daten
    vorlage = Vorlage.objects.get(name="Dank für Spenden")
    form = {"vorlage": vorlage.pk, "quelle": "spender", "versandart": "brief", "jahr": JAHR}
    antwort = admin_client.post(URL, form)
    seite = antwort.content.decode()
    # beide stehen angehakt in der Liste
    assert seite.count('name="an"') == 2 and seite.count(" checked>") >= 2
    assert "</span> von 2 Empfängern" in seite
    kennung = antwort.context["auswahl_fuer"]
    nur_erika = form | {"auswahl_fuer": kennung, "an": [f"a:{erika.pk}"]}
    vorschau = admin_client.post(URL, nur_erika)
    angehakt = {e.name: an for e, an in vorschau.context["liste"]}
    assert angehakt == {"Erika Muster": True, "Bäckerei Probe": False}
    nur_erika_pdf = admin_client.post(URL, nur_erika | {"schritt": "pdf"})
    text = pdf_text(nur_erika_pdf)
    assert "Frau Muster" in text and "Bäckerei" not in text
    # Das PDF heißt nach der Person und dem Jahr
    assert f'filename="Erika Muster {JAHR}.pdf"' in nur_erika_pdf["Content-Disposition"]
    assert Versand.objects.get().empfaenger == [f"a:{erika.pk}"]
    # niemand angehakt: nichts wird erzeugt
    keiner = admin_client.post(URL, form | {"auswahl_fuer": kennung, "schritt": "pdf"})
    assert "mindestens einen Empfänger" in keiner.content.decode()
    assert Versand.objects.count() == 1
    # andere Auswahl darüber: das alte Abhaken gilt nicht mehr, alle sind wieder angehakt
    anders = admin_client.post(URL, nur_erika | {"mindestbetrag": "10"})
    assert all(an for _, an in anders.context["liste"])


def test_aus_einem_anderen_bereich_und_text_aendern(admin_client, daten):
    """Aus einem Ablauf woanders im Menü geöffnet (``?von=``): Dessen Eintrag bleibt aktiv, es
    gibt den Weg zurück – und aus der Vorschau lässt sich der Brieftext ändern, ohne die Auswahl
    und die Häkchen zu verlieren."""
    from urllib.parse import quote

    erika, baeckerei = daten
    vorlage = Vorlage.objects.get(name="Dank für Spenden")
    woher = reverse("mitglieder:versammlung") + "?datum=2026-03-10#einladung"
    hier = f"{URL}?von={quote(woher)}"
    seite = admin_client.get(hier)
    html = seite.content.decode()
    assert f'href="{woher}">← Zurück zu „Jahreshauptversammlung“' in html

    def aktiv(antwort):
        return [e["titel"] for b in antwort.context["menue"] for e in b["eintraege"]
                if e.get("aktiv")]  # fmt: skip

    assert aktiv(seite) == ["Jahreshauptversammlung"]
    assert aktiv(admin_client.get(URL)) == ["Serienbrief erstellen"]
    # eine fremde Adresse als Herkunft zählt nicht
    assert "← Zurück" not in admin_client.get(f"{URL}?von=https://example.org/").content.decode()
    assert "← Zurück" not in admin_client.get(f"{URL}?von=//example.org/").content.decode()

    form = {"vorlage": vorlage.pk, "quelle": "spender", "versandart": "brief", "jahr": JAHR}
    kennung = admin_client.post(hier, form).context["auswahl_fuer"]
    nur_erika = form | {"auswahl_fuer": kennung, "an": [f"a:{erika.pk}"]}
    assert "Text des Briefs ändern" in admin_client.post(hier, nur_erika).content.decode()
    zum_text = admin_client.post(hier, nur_erika | {"schritt": "text"})
    assert zum_text.status_code == 302
    assert zum_text.url.startswith(reverse("serienbriefe:vorlage", args=[vorlage.pk]) + "?")
    editor = admin_client.get(zum_text.url)
    assert "Zurück zum Serienbrief" in editor.content.decode()
    assert aktiv(editor) == ["Jahreshauptversammlung"]
    zurueck = editor.context["zurueck"]
    assert zurueck.startswith(URL + "?weiter=1")
    neu = {"name": vorlage.name, "betreff": "Neuer Betreff", "text": "<p>Ganz neuer Text</p>",
           "fusszeile": "", "freie_grafiken": "[]", "verwendung": vorlage.verwendung}  # fmt: skip
    gespeichert = admin_client.post(zum_text.url, neu)
    assert gespeichert.status_code == 302 and gespeichert.url == zurueck
    # das sofortige Speichern bleibt bei der Vorlage
    selbst = admin_client.post(zum_text.url, neu, headers={"X-Requested-With": "XMLHttpRequest"})
    assert selbst.url == reverse("serienbriefe:vorlagen")
    wieder = admin_client.get(zurueck)
    assert "Ganz neuer Text" in wieder.content.decode()
    assert {e.name: an for e, an in wieder.context["liste"]} == {
        "Erika Muster": True, "Bäckerei Probe": False}  # fmt: skip
    assert aktiv(wieder) == ["Jahreshauptversammlung"]
    # die Vorlagen-Seite geht nur zum Serienbrief zurück, nirgendwohin sonst
    fremd = reverse("serienbriefe:vorlage", args=[vorlage.pk]) + "?zurueck=/konto/"
    assert admin_client.get(fremd).context["zurueck"] == ""


def test_liste_aus_dem_adressbuch_als_empfaenger(
    admin_client, client, anmelden, benutzer_mit_rolle, daten, django_user_model, pdf_text
):
    """„Liste zusammenstellen“ im Adressbuch → „Serienbrief an diese Personen“: genau die
    Angehakten sind die Empfänger. Die Liste liegt nur in der Sitzung."""
    anna = _helfer(django_user_model, "Anna", "Aktiv")
    fritz = _helfer(django_user_model, "Fritz", "Fest", art="fest")
    _helfer(django_user_model, "Gerd", "Gesperrt")
    druckliste = reverse("adressen:druckliste")
    vorlage = Vorlage.objects.get(name="Dank für Spenden")
    # ohne mitgebrachte Liste steht der Empfängerkreis nicht zur Wahl
    assert "Zusammengestellte Liste" not in admin_client.get(URL).content.decode()
    assert 'value="serienbrief"' in admin_client.get(druckliste).content.decode()
    antwort = admin_client.get(druckliste, {"aktion": "serienbrief", "id": [anna.pk, fritz.pk]})
    assert antwort.status_code == 302 and antwort.url.startswith(URL + "?liste=1&von=")
    seite = admin_client.get(antwort.url).content.decode()
    assert "Zusammengestellte Liste aus dem Adressbuch (2 Adressen)" in seite
    assert re.search(r'value="liste"[^>]*checked', seite)
    form = {"vorlage": vorlage.pk, "quelle": "liste", "versandart": "brief", "jahr": JAHR}
    vorschau = admin_client.post(URL, form)
    assert [e.name for e, _ in vorschau.context["liste"]] == ["Anna Aktiv", "Fritz Fest"]
    text = pdf_text(admin_client.post(URL, form | {"schritt": "pdf"}))
    assert "Anna Aktiv" in text and "Fritz Fest" in text and "Gesperrt" not in text
    assert Versand.objects.get().auswahl == "Zusammengestellte Liste aus dem Adressbuch"
    # „Nur mit Einwilligung“ gilt auch hier, wenn der Haken sitzt
    mit = admin_client.post(URL, form | {"nur_einwilligung": "on"})
    assert mit.context["liste"] == []
    # ohne Haken: die ganze gefilterte Liste
    admin_client.get(druckliste, {"aktion": "serienbrief", "suche": "Gesperrt"})
    assert [e.name for e, _ in admin_client.post(URL, form).context["liste"]] == ["Gerd Gesperrt"]
    # nichts gefunden: zurück zur Liste, die alte Auswahl bleibt
    leer = admin_client.get(druckliste, {"aktion": "serienbrief", "suche": "gibtesnicht"})
    assert leer.status_code == 302 and leer.url.startswith(druckliste)
    assert "aktion" not in leer.url
    # eine andere Sitzung hat die Liste nicht; eine gebaute Anfrage findet ohne sie niemanden
    anmelden(client, benutzer_mit_rolle("zweite", rollen.ADMIN))
    assert "Zusammengestellte Liste" not in client.get(URL).content.decode()
    assert "Bitte eine gültige Auswahl" in client.post(URL, form).content.decode()
    # ohne das Recht für Serienbriefe: kein Knopf, kein Weg
    anmelden(client, benutzer_mit_rolle("nurlesen", rollen.AUSGABESTELLE))
    recht_seite = client.get(druckliste)
    if recht_seite.status_code == 200:
        assert 'value="serienbrief"' not in recht_seite.content.decode()
    assert client.get(druckliste, {"aktion": "serienbrief"}).status_code == 403


def test_ein_feld_fuer_alle_empfaenger(admin, admin_client, daten):
    """Gruppen und Adresskategorien stehen in einem Feld zum Anhaken; mehrere Häkchen ergeben
    eine Liste, in der jede Person nur einmal steht."""
    erika, baeckerei = daten
    markt = AdressKategorie.objects.create(name="Märkte und Lieferanten")
    laden = Adresse.objects.create(
        organisation="Laden Beispiel", strasse="Ring 4", plz="12345", ort="Musterstadt"
    )
    laden.kategorien.add(markt)
    baeckerei.kategorien.add(markt)
    AdressKategorie.objects.create(name="Abgelegt", aktiv=False)
    wahl = dict(emp.wahl())
    assert wahl[f"kat:{markt.pk}"] == "Märkte und Lieferanten"
    # „Spender“ und „Mitglieder“ gibt es schon als feste Gruppe, Kunden nur mit dem Recht dazu
    assert list(wahl.values()).count("Spender") == 0 and "Abgelegt" not in wahl.values()
    assert "kunden" not in wahl and "kunden" in dict(emp.wahl(kunden=True))
    d = {"jahr": JAHR, "versandart": "brief"}
    namen = lambda gewaehlt: [e.name for e in emp.zusammen(gewaehlt, d)]  # noqa: E731
    assert namen([f"kat:{markt.pk}"]) == ["Bäckerei Probe", "Laden Beispiel"]
    # die Bäckerei ist Mitglied, Spenderin und Markt – sie steht einmal da, als Mitglied
    alle = emp.zusammen(["spender", f"kat:{markt.pk}", "mitglieder"], d)
    assert sorted(e.name for e in alle) == ["Bäckerei Probe", "Erika Muster", "Laden Beispiel"]
    assert alle[0].name == "Bäckerei Probe" and alle[0].werte["mitgliedsnummer"] == "7"
    assert namen([]) == [] and namen(["kat:x"]) == []
    # auf der Seite: ein Feld, kein zweites für Kategorien; der Einwilligungs-Haken ist aus
    antwort = admin_client.get(URL)
    seite = antwort.content.decode()
    assert "Märkte und Lieferanten" in seite and 'name="kategorien"' not in seite
    assert not antwort.context["form"]["nur_einwilligung"].value()
    vorlage = Vorlage.objects.get(name="Dank für Spenden")
    form = {"vorlage": vorlage.pk, "versandart": "brief", "jahr": JAHR}
    vorschau = admin_client.post(URL, form | {"quelle": ["spender", f"kat:{markt.pk}"]})
    assert len(vorschau.context["liste"]) == 3
    assert "Bitte" in admin_client.post(URL, form).content.decode()  # nichts angehakt
    admin_client.post(URL, form | {"quelle": ["spender", f"kat:{markt.pk}"], "schritt": "pdf"})
    assert Versand.objects.get().auswahl == (
        f"Spender eines Jahres, Märkte und Lieferanten · {JAHR}"
    )
    # mit Haken nur, wer eingewilligt hat
    mit = admin_client.post(URL, form | {"quelle": ["spender"], "nur_einwilligung": "on"})
    assert [e.name for e, _ in mit.context["liste"]] == ["Erika Muster"]


# --- Einzelne Empfänger aus dem Adressbuch dazunehmen --------------------------------------------


def test_einzelne_empfaenger_suchen_und_dazunehmen(admin_client, daten, pdf_text):
    erika, baeckerei = daten
    paula = Adresse.objects.create(art="person", anrede="Frau", vorname="Paula",
                                   nachname="Beispiel", strasse="Gasse 4", plz="12345",
                                   ort="Musterstadt")  # fmt: skip
    # Suche ab zwei Zeichen, alle Wörter müssen passen
    treffer = admin_client.get(reverse("serienbriefe:empfaenger_suchen"), {"q": "pa beis"})
    assert f'data-sb-dazu="{paula.pk}"' in treffer.content.decode()
    leer = admin_client.get(reverse("serienbriefe:empfaenger_suchen"), {"q": "p"})
    assert "data-sb-dazu" not in leer.content.decode()
    vorlage = Vorlage.objects.get(name="Dank für Spenden")
    form = {"vorlage": vorlage.pk, "versandart": "brief", "jahr": JAHR}
    # ganz ohne Häkchen, nur einzeln gewählt
    antwort = admin_client.post(URL, form | {"einzelne": [paula.pk]})
    assert [e.name for e, _ in antwort.context["liste"]] == ["Paula Beispiel"]
    assert f'name="einzelne" value="{paula.pk}"' in antwort.content.decode()
    # zusammen mit den Spendern: Erika nur einmal, ihre Spendensumme wird eingesetzt
    beide = admin_client.post(URL, form | {"quelle": "spender", "einzelne": [paula.pk, erika.pk]})
    namen = [e.name for e, _ in beide.context["liste"]]
    assert sorted(namen) == ["Bäckerei Probe", "Erika Muster", "Paula Beispiel"]
    pdf = admin_client.post(URL, form | {"quelle": "spender", "einzelne": [paula.pk],
                                         "schritt": "pdf"})  # fmt: skip
    text = pdf_text(pdf)
    assert "Frau Beispiel" in text and "150,00" in text
    assert "1 einzeln gewählt" in Versand.objects.get().auswahl
    # weder Häkchen noch einzelne: Fehler
    nichts = admin_client.post(URL, form)
    assert "oder einzelne Empfänger dazunehmen" in nichts.content.decode()


def test_einzelne_empfaenger_nur_mit_adressbuch(client, benutzer_mit_rolle, anmelden):
    from apps.konten.models import Rolle

    rolle = Rolle.objects.get(gruppe__name=rollen.BUERO)
    rolle.rechte = sorted(set(rolle.rechte) - {"adressen.sehen"} | {"serienbriefe.erstellen"})
    rolle.save()
    anmelden(client, benutzer_mit_rolle("nora", rollen.BUERO))
    assert "sb-einzelne" not in client.get(URL).content.decode()
    adresse = reverse("serienbriefe:empfaenger_suchen")
    assert client.get(adresse, {"q": "Muster"}).status_code == 403
