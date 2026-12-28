"""Menü links: Bereiche mit Abschnitten; Einstellungen stehen bei ihrem Bereich (ADR 0218)."""

import pytest
from django.test import RequestFactory
from django.urls import reverse

from apps.core.menue import menue
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db


def einstellungen(benutzer, pfad="/"):
    anfrage = RequestFactory().get(pfad)
    anfrage.user = benutzer
    return next((b for b in menue(anfrage) if b["titel"] == "Einstellungen"), None)


def titel(bereich):
    """Abschnitte eines Bereichs mit ihren Einträgen – ob aufklappbare Gruppen oder Abschnitte."""
    teile = bereich.get("gruppen") or bereich.get("abschnitte") or []
    return {g["titel"]: [e["titel"] for e in g["eintraege"]] for g in teile}


def bereich_von(benutzer, name, pfad="/"):
    anfrage = RequestFactory().get(pfad)
    anfrage.user = benutzer
    return next((b for b in menue(anfrage) if b["titel"] == name), None)


def _team(benutzer):
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    verein = next((b for b in menue(anfrage) if b["titel"] == "Verein"), None)
    return next((g for g in verein["gruppen"] if g["titel"] == "Team"), None)


def test_vertraege_und_zeiten_als_unterpunkt_von_angestellte(admin):
    team = _team(admin)
    # „Verträge & Zeiten“ ist kein eigener Team-Eintrag, sondern Unterpunkt von „Angestellte“.
    # „Geburtstage“ steht daneben (eigenes Recht, Admin hat es).
    titel = [e["titel"] for e in team["eintraege"]]
    # Rollen, Rechte, Fristen und Arbeitszeit stehen unter „Verein → Einstellungen“
    assert titel == ["Ehrenamtliche", "Angestellte", "Geburtstage"]
    angestellte = next(e for e in team["eintraege"] if e["titel"] == "Angestellte")
    assert [k["titel"] for k in angestellte.get("kinder", [])] == ["Verträge & Zeiten"]


def test_vertraege_und_zeiten_eigenstaendig_ohne_verwaltung(benutzer_mit_rolle):
    # Rolle Angestellte darf „Verträge & Zeiten“, aber nicht Mitarbeitende verwalten: eigener
    # Eintrag, damit sie überhaupt hinkommt.
    team = _team(benutzer_mit_rolle("hr", rollen.PERSONAL))
    assert [e["titel"] for e in team["eintraege"]] == ["Verträge & Zeiten"]


def test_admin_sieht_alle_untermenues(admin):
    gruppen = titel(einstellungen(admin))
    # nur noch, was zu keinem Bereich des Menüs gehört (ADR 0218)
    assert list(gruppen) == ["Systemsteuerung", "Protokolle"]
    # „Tafel“ ist in der Systemsteuerung aufgegangen – die Grundeinstellungen stehen vorn
    assert gruppen["Systemsteuerung"][:2] == ["Tafel und Module", "Rechtstexte"]
    assert gruppen["Protokolle"] == ["Änderungsprotokoll", "Anmeldeprotokoll"]
    assert "Sicherungen" in gruppen["Systemsteuerung"]
    assert "Monitore" not in gruppen  # Modul aus: die Gruppe erscheint gar nicht
    assert "Kundengruppen" in titel(bereich_von(admin, "Kunden"))["Einstellungen"]
    assert titel(bereich_von(admin, "Statistik und Listen"))["Einstellungen"] == ["Statistik"]
    t = TafelEinstellungen.laden()
    t.module = ["touren", "fahrdienst", "aushang"]
    t.save()
    assert list(titel(einstellungen(admin))) == ["Systemsteuerung", "Monitore", "Protokolle"]


def test_modul_haengt_sich_ins_passende_untermenue(admin):
    t = TafelEinstellungen.laden()
    t.module = ["aufruf"]
    t.save()
    assert "Aufruf, Monitor und Kiosk" in titel(einstellungen(admin))["Monitore"]


def test_aktive_seite_oeffnet_ihr_untermenue(admin):
    bereich = einstellungen(admin, reverse("core:protokoll"))
    assert bereich["offen"]
    offen = [g["titel"] for g in bereich["gruppen"] if g["offen"]]
    assert offen == ["Protokolle"]


def test_nur_untermenues_mit_rechten(benutzer_mit_rolle, recht_geben):
    recht_geben(rollen.AUSGABESTELLE, "einstellungen.ausgabe")
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    # die Einstellungen der Ausgabe stehen bei der Ausgabestelle, „Einstellungen“ gibt es nicht
    assert einstellungen(anton) is None
    assert titel(bereich_von(anton, "Ausgabestelle"))["Einstellungen"] == [
        "Ausgabe, Ampel und Beiträge"
    ]
    assert einstellungen(benutzer_mit_rolle("berta", rollen.KIOSK)) is None


def test_untermenues_auf_der_seite(admin_client):
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert (
        '<details class="menue-gruppe" name="menue-gruppe">' in seite
        and "<summary>Systemsteuerung</summary>" in seite
    )


def test_nur_ein_bereich_offen(admin_client):
    """Gleicher ``name`` an den <details>: Der Browser schließt beim Öffnen die anderen."""
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert seite.count('name="menue-bereich"') > 3 and 'name="menue-gruppe"' in seite


def alle_bereiche(benutzer, module=()):
    t = TafelEinstellungen.laden()
    t.module = list(module)
    t.save()
    benutzer.__dict__.pop("_bintafeln_rechte", None)  # Rechte hängen an den Modulen
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    return {b["titel"]: b for b in menue(anfrage)}


def test_neue_ordnung_fuer_die_verwaltung(admin):
    """Start, Ausgabestelle, Kunden, Finanzen, Verein, Statistik und Listen, Anträge, Post, …"""
    b = alle_bereiche(admin, ["abrechnung", "wochenuebersicht", "listen", "warteliste"])
    assert list(b) == ["Start", "Ausgabestelle", "Kunden", "Finanzen", "Verein",
                       "Statistik und Listen", "Anträge und Warteliste", "Post und Formulare",
                       "Einstellungen", "Hilfe"]  # fmt: skip
    abschnitte = {a["titel"]: [e["titel"] for e in a["eintraege"]]
                  for a in b["Ausgabestelle"]["abschnitte"]}  # fmt: skip
    assert abschnitte[""][:2] == ["Einlass", "Kasse"]
    # Auch die Verwaltung hat hier die Kundenliste: die der oben gewählten Ausgabestelle
    assert "Abrechnung" in abschnitte[""] and "Kundenliste" in abschnitte[""]
    assert "Selbstabholer" in abschnitte["Wochenübersicht"]
    assert "Verwaltung" not in abschnitte
    # laufende Arbeit direkt im Bereich, das Einrichten im Abschnitt „Einstellungen“ ganz unten
    assert {"Sonderaktionen", "Korrekturwünsche", "Schließzeiten"} <= set(abschnitte[""])
    assert list(abschnitte)[-1] == "Einstellungen"
    assert "Abrechnung" in abschnitte["Einstellungen"]
    assert "Schließzeiten" not in abschnitte["Einstellungen"]
    assert not {"Sonderaktionen", "Korrekturwünsche"} & set(abschnitte["Einstellungen"])
    assert abschnitte["Einstellungen"][:2] == ["Ausgabestellen", "Ausgabestellen-Konten"]
    # „Anträge und Warteliste“ ist ein eigener Hauptbereich (direkt unter „Kunden“)
    aw = titel(b["Anträge und Warteliste"])
    assert "Anträge" in aw[""] and "Warteliste" in aw[""]
    assert aw["Einstellungen"] == ["Anträge", "Warteliste und Einladungen"]
    assert [g["titel"] for g in b["Verein"]["gruppen"]] == ["Mitglieder", "Adressen", "Team",
                                                            "Einstellungen"]  # fmt: skip
    assert [g["titel"] for g in b["Finanzen"]["gruppen"]] == ["Spenden", "Einstellungen"]
    assert titel(b["Statistik und Listen"]) == {
        "": ["Statistik", "Verbandsstatistik", "Listen"],
        "Einstellungen": ["Statistik"],
    }
    assert "Mein Konto" not in b  # über den Namen oben rechts
    # jede Adresse nur einmal im ganzen Menü – bis auf die eine Seite der Schließzeiten, die von
    # der Ausgabestelle und von den Touren aus erreichbar ist (ADR 0289)
    urls = [e["url"] for x in b.values() for e in x["eintraege"]]
    doppelt = sorted({u for u in urls if urls.count(u) > 1})
    assert doppelt in ([], [reverse("touren:schliesszeiten")])


def aktive_bereiche(benutzer, pfad):
    anfrage = RequestFactory().get(pfad)
    anfrage.user = benutzer
    return {b["titel"]: b for b in menue(anfrage)}


def test_tiefe_einstellungsseite_leuchtet_nur_in_einstellungen(admin):
    """Auf einer Einstellungsseite (z. B. „Anträge und Warteliste → Einstellungen → Anträge“) ist
    nur der Einstellungs-Eintrag aktiv – nicht der kürzere Listen-Eintrag „Anträge“ mit gleichem
    Anfang – und nur der Abschnitt „Einstellungen“ ist aufgeklappt."""
    b = aktive_bereiche(admin, reverse("antraege:einstellungen"))
    assert not b["Kunden"]["offen"] and not b["Einstellungen"]["offen"]
    bereich = b["Anträge und Warteliste"]
    assert bereich["offen"]
    aktiv = [e["url"] for e in bereich["eintraege"] if e["aktiv"]]
    assert aktiv == [reverse("antraege:einstellungen")]
    assert [a["titel"] for a in bereich["abschnitte"] if a["offen"]] == ["Einstellungen"]


def test_noch_tiefere_seite_leuchtet_nur_in_einstellungen(admin):
    """Auch unterhalb der Einstellungsseite (Texte je Sprache) bleibt der Abschnitt offen."""
    b = aktive_bereiche(admin, reverse("antraege:texte", args=["bg"]))
    bereich = b["Anträge und Warteliste"]
    assert bereich["offen"] and not b["Einstellungen"]["offen"]
    assert [a["titel"] for a in bereich["abschnitte"] if a["offen"]] == ["Einstellungen"]


def test_liste_leuchtet_auf_ihrer_eigenen_seite(admin):
    """Die Antragsliste öffnet den Bereich „Anträge und Warteliste“, nicht Einstellungen."""
    b = aktive_bereiche(admin, reverse("antraege:liste"))
    assert b["Anträge und Warteliste"]["offen"] and not b["Einstellungen"]["offen"]


def test_dienstplaene_unter_einem_punkt(admin):
    """Fahrdienst und Dienstplan der Verteilung stehen ohne Zwischenüberschrift unter „Dienstpläne
    und Touren“ (ADR 0282), ihre Einstellungen unter „Dienstpläne und Touren → Einstellungen“."""
    b = alle_bereiche(admin, ["fahrdienst", "dienstplan"])
    assert "Fahrdienst" not in b
    teile = {
        a["titel"]: [e["titel"] for e in a["eintraege"]]
        for a in b["Dienstpläne und Touren"]["abschnitte"]
    }
    # „Meine Einsätze“ steht nur einmal oben, nicht je Dienstplan
    assert teile == {
        "": ["Meine Einsätze", "Plan Verteilung", "Plan Fahrdienst"],
        "Einstellungen": ["Fahrdienst: Touren und Springer", "Verteilung: Aufgaben und Besetzung"],
    }
    # Alles rund um Bildschirme steht an einem Ort: „Einstellungen → Monitore“
    b = alle_bereiche(admin, ["fahrdienst", "dienstplan", "aushang"])
    gruppen = {g["titel"]: [e["titel"] for e in g["eintraege"]]
               for g in b["Einstellungen"]["gruppen"]}  # fmt: skip
    assert "Aushang-Monitore" in gruppen["Monitore"]
    assert "Aushang-Monitore" not in titel(b["Ausgabestelle"])["Einstellungen"]
    assert "Aushang-Monitore" not in titel(b["Dienstpläne und Touren"])["Einstellungen"]
    # Die Dienstpläne stehen gleich nach den Finanzen, vor Statistik und Verein
    folge = list(b)
    assert folge.index("Verein") == folge.index("Finanzen") + 1
    assert folge.index("Dienstpläne und Touren") == folge.index("Verein") + 1
    assert folge.index("Dienstpläne und Touren") > folge.index("Verein")


def test_ausgabe_sieht_keine_warteliste_und_stempeln_nur_wer_stempelt(benutzer_mit_rolle):
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    b = alle_bereiche(anton, ["warteliste", "abrechnung"])
    alles = [e["titel"] for x in b.values() for e in x["eintraege"]]
    assert "Ausgabestelle" in b and "Meine Arbeitszeit" not in alles
    assert "Warteliste" not in alles and "Abrechnung" in alles


def test_name_oben_rechts_oeffnet_mein_konto(admin_client):
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert f'class="angemeldet" href="{reverse("konten:mein_konto")}"' in seite
    # Bereich → Untergruppe → Einträge: Untergruppen sind zu, bis man sie wählt
    assert '<details class="menue-gruppe" name="menue-gruppe">' in seite
    assert "<summary>Systemsteuerung</summary>" in seite  # Untergruppe der Einstellungen
    assert seite.count("<summary>Einstellungen</summary>") > 3  # Abschnitt in jedem Bereich


def test_fest_angestellte_stempeln_im_menue(benutzer_mit_rolle):
    berta = benutzer_mit_rolle("berta", rollen.AUSGABESTELLE)
    berta.beschaeftigung = berta.Beschaeftigung.FEST
    berta.save()
    # unter „Dienstpläne und Touren“, kein eigener Bereich mehr – auch ohne Dienstplan-Module
    b = alle_bereiche(berta)
    assert "Meine Arbeitszeit" not in b
    assert "Meine Arbeitszeit" in [e["titel"] for e in b["Dienstpläne und Touren"]["eintraege"]]
    b = alle_bereiche(berta, ["dienstplan"])
    titel = [e["titel"] for e in b["Dienstpläne und Touren"]["eintraege"]]
    assert titel.index("Meine Arbeitszeit") == titel.index("Meine Einsätze") + 1


def test_mitarbeitende_sammelliste_oeffnet_verein(admin):
    # /konten/mitarbeitende/ (Sammel-Liste und Detailseiten, ohne eigenen Eintrag) öffnet den
    # Bereich Verein über „Ehrenamtliche“ – sonst klappt das Menü dort komplett zu.
    anfrage = RequestFactory().get(reverse("konten:mitarbeitende"))
    anfrage.user = admin
    verein = next(b for b in menue(anfrage) if b["titel"] == "Verein")
    assert verein["offen"]
    ehren = next(e for g in verein["gruppen"] if g["titel"] == "Team"
                 for e in g["eintraege"] if e["titel"] == "Ehrenamtliche")  # fmt: skip
    assert ehren["aktiv"]


def test_spenden_zweite_ebene_heisst_spendenliste(admin):
    gruppen = titel(next(b for b in _bereiche(admin) if b["titel"] == "Finanzen"))
    assert "Spendenliste" in gruppen["Spenden"] and "Spenden" not in gruppen["Spenden"]


def _bereiche(benutzer):
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    return menue(anfrage)


def test_menue_zahl_ids_stabil_und_eindeutig(admin):
    """Jeder Bereich/Eintrag bekommt eine stabile, eindeutige zahl_id – Grundlage fürs Live-
    Nachladen der Abzeichen per htmx (OOB). Zwei Aufrufe liefern dieselben IDs."""
    from apps.core.menue import zahlen_flach

    bereiche = _bereiche(admin)
    assert all(b.get("zahl_id") for b in bereiche)
    flach = zahlen_flach(bereiche)
    ids = [z["zahl_id"] for z in flach]
    assert ids and len(ids) == len(set(ids))  # eindeutig
    assert [z["zahl_id"] for z in zahlen_flach(_bereiche(admin))] == ids  # deterministisch


def test_meine_einsaetze_auf_einer_seite(admin, client, anmelden, benutzer_mit_rolle):
    """Wer in Ausgabe und Fahrdienst hilft, sieht alle Einsätze auf einer Seite; jedes Modul zeigt
    seinen Abschnitt nur mit dem eigenen Recht, und die alten Adressen führen dorthin."""
    from apps.konten import rollen

    alle_bereiche(admin, ["fahrdienst", "dienstplan"])  # schaltet die Module ein
    url = reverse("core:meine_einsaetze")
    c = anmelden(client, admin)
    seite = c.get(url).content.decode()
    assert 'id="einsaetze-ausgabe"' in seite and 'id="einsaetze-fahrdienst"' in seite
    assert c.get(reverse("dienstplan:meine")).url == url + "#einsaetze-ausgabe"
    assert c.get(reverse("fahrdienst:meine")).url == url + "#einsaetze-fahrdienst"
    # Rolle Ausgabestelle: nur der Dienstplan der Verteilung, im Menü trotzdem genau ein Eintrag
    helfer = benutzer_mit_rolle("helga", rollen.AUSGABESTELLE)
    seite = anmelden(client, helfer).get(url).content.decode()
    assert 'id="einsaetze-ausgabe"' in seite and 'id="einsaetze-fahrdienst"' not in seite
    b = alle_bereiche(helfer, ["fahrdienst", "dienstplan"])
    oben = [e["titel"] for e in b["Dienstpläne und Touren"]["eintraege"]]
    assert oben == ["Meine Einsätze", "Plan Verteilung"]
    # Ohne Dienstplan-Module: kein Eintrag, die Seite sagt es
    b = alle_bereiche(admin, [])
    assert "Dienstpläne und Touren" not in b
    assert "keinen Dienstplan" in anmelden(client, admin).get(url).content.decode()


def menue_fuer(benutzer):
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    return menue(anfrage)


def test_touren_im_bereich_der_dienstplaene(admin, benutzer_mit_rolle):
    """Dienstpläne und Touren sind ein Hauptbereich (ADR 0282): oben die Pläne, darunter der
    Abschnitt „Touren“ mit Planung und Einrichten; unter „Einstellungen“ nur, was der Admin
    entscheidet."""
    t = TafelEinstellungen.laden()
    t.module = ["touren", "fahrdienst"]
    t.save()
    alle = menue_fuer(admin)
    assert "Touren" not in [b["titel"] for b in alle]
    bereich = titel(next(b for b in alle if b["titel"] == "Dienstpläne und Touren"))
    assert list(bereich) == ["", "Touren", "Einstellungen"]
    assert bereich[""] == ["Meine Einsätze", "Plan Fahrdienst"]
    assert bereich["Touren"] == ["Touren heute", "Mein Fahrzeug", "Touren planen", "Stationen",
                                 "Schließzeiten", "Lieferscheine", "Fahrtenbuch",
                                 "Meldungen zum Fahrzeug", "Statistik",
                                 "Einrichten: Warengruppen, Fahrzeuge, Zentrale"]  # fmt: skip
    assert bereich["Einstellungen"] == ["Fahrdienst: Touren und Springer",
                                        "Touren: Mailversand, Karte und Aufbewahrung"]  # fmt: skip
    assert "Touren" not in titel(einstellungen(admin))
    # die Fahrdienstleitung (Büro) hat alles zu den Touren, aber nicht die Einstellungen des Admins
    bernd = benutzer_mit_rolle("bernd", "Büro")
    buero = next(b for b in menue_fuer(bernd) if b["titel"] == "Dienstpläne und Touren")
    eigene = [e["titel"] for e in buero["eintraege"]]
    assert "Touren planen" in eigene and "Einrichten: Warengruppen, Fahrzeuge, Zentrale" in eigene
    assert "Touren: Mailversand, Karte und Aufbewahrung" not in eigene


def test_post_steht_direkt_vor_den_einstellungen(admin):
    """Verein direkt unter den Finanzen, dann Kalender, Dienstpläne und Touren, Gebäude; „Post und
    Formulare“ zuletzt."""
    from django.conf import settings

    t = TafelEinstellungen.laden()
    t.module = [m.rsplit(".", 1)[-1] for m in settings.BINTAFELN_MODULE]
    t.save()
    namen = [b["titel"] for b in menue_fuer(admin)]
    i = namen.index("Finanzen")
    assert namen[i + 1 : i + 6] == ["Verein", "Kalender", "Dienstpläne und Touren", "Gebäude",
                                    "Statistik und Listen"]  # fmt: skip
    assert namen[namen.index("Einstellungen") - 1] == "Post und Formulare"


def test_ohne_modul_kein_abschnitt_touren(admin):
    assert not any("Touren" in b["titel"] for b in menue_fuer(admin))


# ── Klick-Folgen in Handbuch und Meldungen stimmen mit dem Menü überein ───────────────────────

# Menüs anderer Programme und Einträge, die nur manche Konten oder Installationen haben
FREMDE_PFADE = (
    "Einstellungen → Spalten",  # „Erweiterte Einstellungen → Spalten“ in WISO MeinVerein
    "Einstellungen → Sicherheit",  # Nextcloud
    "Dienstpläne und Touren → Meine Arbeitszeit",  # nur, wer selbst stempelt
    "Einstellungen → Systemsteuerung → Gemeldete Tafeln",  # nur beim Herausgeber (ADR 0089)
)


def _menuepfade(benutzer) -> set[tuple[str, ...]]:
    """Alle Wege durchs Menü als („Einstellungen“, „Verein“, „Adresskategorien“)."""
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    wege = set()

    def eintraege(liste, weg):
        for e in liste:
            wege.add((*weg, e["titel"]))
            eintraege(e.get("kinder") or [], (*weg, e["titel"]))

    for bereich in menue(anfrage):
        gruppen = bereich.get("gruppen") or bereich.get("abschnitte") or []
        if not gruppen:
            eintraege(bereich.get("eintraege") or [], (bereich["titel"],))
        for g in gruppen:
            weg = (bereich["titel"], g["titel"]) if g.get("titel") else (bereich["titel"],)
            eintraege(g.get("eintraege") or [], weg)
            if g.get("titel") and "abschnitte" in bereich:
                # eine bloße Zwischenüberschrift klickt man nicht: „Bereich → Eintrag“ gilt auch
                eintraege(g.get("eintraege") or [], (bereich["titel"],))
    return wege


def _tuerfreigabe_zuordnen():
    """Den Eintrag „Rufnummern der Türfreigabe“ gibt es erst, wenn die Tafel die Geräte dazu
    zugeordnet hat (Modul Gebäude, ADR 0214) – für den Vergleich mit den Texten muss er da sein."""
    from apps.gebaeude.models import GebaeudeEinstellungen, Geraet

    e = GebaeudeEinstellungen.laden()
    for feld in e.TUER_NOETIG:
        bereich = e.TUER_FELDER[feld]
        setattr(e, feld, Geraet.objects.create(kennung=f"{bereich}.muster_{feld}", name=feld))
    # ebenso „Gebäude → Energie“ erst mit einem Stromzähler (ADR 0232)
    e.energie_gesamt = Geraet.objects.create(kennung="sensor.muster_energie", name="Zähler")
    # und „Gebäude → Schranke“ erst mit einer Taste auf dieser Seite (ADR 0244)
    Geraet.objects.create(kennung="button.muster_schranke", name="Schranke", art="taste",
                          anzeigen=True, schalterseite="schranke")  # fmt: skip
    # und „Gebäude → Raum vorheizen“ erst mit einem schaltbaren Heizkörper (ADR 0252)
    Geraet.objects.create(kennung="climate.muster_vorheizen", name="Heizkörper", art="heizung",
                          anzeigen=True, schaltbar=True)  # fmt: skip
    e.save()


def test_klickfolgen_in_texten_stimmen_mit_dem_menue(admin, monkeypatch):
    """Steht irgendwo „Einstellungen → Adresskategorien“, findet man es nicht: Im Menü heißt der
    Weg „Verein → Einstellungen → Adresskategorien“. Jede Klick-Folge in Vorlagen, Handbuch und
    Meldungen muss deshalb – ab dem Hauptbereich – ein Weg durchs Menü sein. Hinter dem Eintrag
    darf es auf der Seite weitergehen („… → Tafel und Module → Zusätzliche Module“), und ein
    Eintrag darf abgekürzt sein („Dienstpläne und Touren → Einrichten“)."""
    import re
    from pathlib import Path

    from django.conf import settings

    # „Notfall-Kopie“ steht nur im Menü, wo eine eingerichtet ist (ADR 0270)
    monkeypatch.setattr(settings, "SPIEGEL_BEREIT", True)
    t = TafelEinstellungen.laden()
    t.module = [m.rsplit(".", 1)[-1] for m in settings.BINTAFELN_MODULE]
    t.save()
    _tuerfreigabe_zuordnen()
    wege = _menuepfade(admin)
    bereiche = {w[0] for w in wege}
    # Abgekürzt bis zum Doppelpunkt oder zur Klammer: „Einrichten: Warengruppen, …“ → „Einrichten“
    wege |= {(*w[:-1], re.split(r":| \(", w[-1])[0]) for w in wege}
    vorsilben = {w[:n] for w in wege for n in range(2, len(w) + 1)}
    texte = sorted((" → ".join(w) for w in vorsilben), key=len, reverse=True)
    eintraege = {" → ".join(w) for w in wege}

    wurzel = Path(settings.BASE_DIR)
    dateien = [*wurzel.glob("templates/**/*.html"), *wurzel.glob("apps/**/*.html"),
               *wurzel.glob("apps/**/*.py")]  # fmt: skip
    falsch = []
    for datei in dateien:
        name = datei.relative_to(wurzel).as_posix()
        if "/migrations/" in name or name == "apps/core/menue.py":
            continue
        text = datei.read_text(encoding="utf-8")
        if "→" not in text:
            continue
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r'"\s*f?"', "", text)  # zusammengesetzte Zeichenketten im Code
        text = re.sub(r"</?(strong|em|b|i|code)>", "", text).replace("&amp;", "&")
        for bereich in bereiche:
            muster = r"(?<![\wäöüÄÖÜß-])(?<!→ )" + re.escape(bereich) + " → "
            for treffer in re.finditer(muster, text):
                rest = text[treffer.start() : treffer.start() + 140]
                if rest.startswith(FREMDE_PFADE):
                    continue
                weg = next((x for x in texte if rest.startswith(x)), None)
                # kein Weg – oder nur eine Gruppe, hinter der es mit etwas Unbekanntem weitergeht
                if weg is None or (weg not in eintraege and rest[len(weg) :].startswith(" → ")):
                    falsch.append(f"{name}: {rest[:80]}")
    assert not falsch, "Klick-Folgen, die es im Menü so nicht gibt:\n" + "\n".join(falsch)


def test_finanzen_ist_ein_eigener_hauptbereich(admin):
    """Alles mit Geld steht unter „Finanzen“ (ADR 0208): „Konten“ vom Modul Kontoumsätze und
    „Spenden“; unter „Verein“ bleibt davon nichts, die Einstellungen ziehen mit."""
    b = alle_bereiche(admin, ["bank", "vereinsportal"])
    finanzen = titel(next(x for x in _bereiche(admin) if x["titel"] == "Finanzen"))
    assert list(finanzen) == ["Konten", "Spenden", "Einstellungen"]
    assert finanzen["Konten"] == ["Kontoumsätze", "Rechnungen und Belege",
                                  "Umsätze aus Datei einlesen", "Personalkosten",
                                  "Lastschriften", "DATEV-Export", "Finanzbericht"]  # fmt: skip
    assert finanzen["Spenden"] == [
        "Spendenliste", "Spendenentwicklung", "Spende erfassen", "Bescheinigungen verschicken",
        "Zuwendungsbestätigungen",
        "Dankesbriefe", "Spenden importieren", "Dauerspender", "Dauerspender einlesen",
        "Belege hochladen", "Aus WISO MeinVerein einlesen",
    ]  # fmt: skip
    verein = titel(next(x for x in _bereiche(admin) if x["titel"] == "Verein"))
    assert list(verein) == ["Mitglieder", "Adressen", "Team", "Einstellungen"]
    assert "Finanzen" not in titel(einstellungen(admin))
    assert finanzen["Einstellungen"] == [
        "Spenden und Zuwendungsbestätigungen", "WISO MeinVerein", "Kontoumsätze",
        "Kategorien der Kontoumsätze", "Zuletzt entschieden", "Konten ohne Bank", "DATEV-Export",
        "DATEV-Konten",
    ]  # fmt: skip
    assert verein["Einstellungen"] == ["Adresskategorien", "Mitglieder", "Rollen und Rechte",
                                       "Wer darf was?", "Fristen und Dokumente",
                                       "Arbeitszeiterfassung"]  # fmt: skip
    # Finanzen steht gleich nach „Kunden“, vor Auswertungen und Verein
    assert list(b).index("Finanzen") == list(b).index("Kunden") + 1
    assert list(b).index("Verein") == list(b).index("Finanzen") + 1
