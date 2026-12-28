"""Das Menü links: Bereiche mit Unterpunkten, je nach Rechten (ADR 0033).

Ein Bereich ist aufgeklappt, wenn die aktuelle Seite darin liegt. Einträge ohne Recht fehlen;
ein Bereich ohne Einträge fehlt ganz.
"""

from django.conf import settings
from django.urls import reverse

from apps.core import herkunft, spiegel, uebersetzungen
from apps.datenimport.ziele import ZIELE
from apps.konten import rollen

VEREIN_FOLGE = ("Mitglieder", "Adressen", "Team")
# Post, Serienbriefe und Formulare stehen zusammen (ADR 0216, ADR 0267)
POST = "Post und Formulare"
# Alles, was mit Geld zu tun hat, steht im eigenen Hauptbereich „Finanzen“ (ADR 0208)
FINANZEN_FOLGE = ("Konten", "Spenden")
# Dienstpläne und alles zu den Touren stehen in einem Hauptbereich (ADR 0282)
DIENSTE = "Dienstpläne und Touren"
STATISTIK = "Statistik und Listen"
# Reihenfolge der Hauptbereiche nach „Start“ (ADR 0282); was hier nicht steht (weitere Bereiche
# der Module), folgt dahinter. „Post und Formulare“ steht immer zuletzt, direkt vor
# „Einstellungen“ und „Hilfe“.
HAUPT_FOLGE = (
    "Ausgabestelle",
    "Kunden",
    "Finanzen",
    "Verein",
    "Kalender",
    DIENSTE,
    "Gebäude",
    STATISTIK,
    "Anträge und Warteliste",
)
# Die Einstellungen eines Bereichs stehen in seinem Abschnitt „Einstellungen“ (ADR 0218). Gruppen
# der Einstellungen, die anders heißen als ihr Hauptbereich:
EINSTELLUNGEN = "Einstellungen"
BEREICH_DER_GRUPPE = {
    "Ausgabe": "Ausgabestelle",
    "Anträge": "Anträge und Warteliste",
    "Dienstpläne": DIENSTE,
    "Touren": DIENSTE,
    "Auswertungen": STATISTIK,
}


def _eintrag(titel, name, *args, extern=False, genau=False):
    """genau: nur diese Adresse ist „aktiv“; „auch“: weitere Adressanfänge, die dazugehören."""
    return {"titel": titel, "url": reverse(name, args=args), "extern": extern, "genau": genau,
            "auch": []}  # fmt: skip


def _belege_hochladen():
    """Ob die Tafel Belege aus anderen Programmen hochlädt (abschaltbar unter Finanzen)."""
    from apps.spenden.models import SpendenEinstellungen

    return SpendenEinstellungen.laden().belege_hochladen


def _liste(art):
    return ("kunden:liste", art)


def _schliesszeiten(an) -> dict:
    """„Ausgabestelle → Schließzeiten“: die Liste des Kerns oder die gemeinsame Seite eines Moduls
    (``Modul.liste_ersatz``); die Seite einer einzelnen Schließzeit gehört in beiden Fällen dazu."""
    from apps.kunden.views_bearbeiten import adresse_der_liste

    eintrag = _eintrag("Schließzeiten", *_liste("schliesszeiten"))
    kern = eintrag["url"]
    eintrag["url"] = adresse_der_liste("schliesszeiten", an)
    if eintrag["url"] != kern:
        eintrag["auch"] = [kern]
    return eintrag


def menue(request) -> list[dict]:
    b = request.user
    if not b.is_authenticated:
        return []
    from apps.personal.arbeitszeit import darf_stempeln

    darf = rollen.rechte_von(b)

    def sichtbar_machen(eintraege, adressen):
        """Nur Einträge, für die das Konto das Recht hat (None = ohne Recht sichtbar); dieselbe
        Adresse unter mehreren Rechten erscheint nur einmal."""
        sichtbar = []
        for recht, e in eintraege:
            if (recht is None or recht in darf) and e["url"] not in adressen:
                sichtbar.append(e)
                adressen.add(e["url"])
        # „rang“ am Eintrag (Vorgabe 0) zieht ihn im Abschnitt nach vorn, sonst wie eingetragen
        return sorted(sichtbar, key=lambda e: e.get("rang", 0))

    def zahl_von(eintraege):
        # Zahlen an Einträgen stehen zusammengezählt auch am Bereich (zugeklappt sichtbar)
        gezaehlt = [e for e in eintraege if e.get("zahl") is not None]
        if not gezaehlt:
            return {"zahl": None, "zahl_titel": ""}
        return {
            "zahl": sum(e["zahl"] for e in gezaehlt),
            "zahl_titel": ", ".join(f"{e['zahl']} {e['zahl_titel']}" for e in gezaehlt),
        }

    # Bereiche mit Abschnitten: {bereich: {abschnitt: [(recht, eintrag), …]}}. Abschnitt "" steht
    # oben ohne Überschrift. Module hängen sich mit "Bereich" oder "Bereich/Abschnitt" ein.
    inhalt = {
        "Ausgabestelle": {"": [], "Wochenübersicht": []},
        # „Kunden“ steht direkt unter „Ausgabestelle“, vor den Dienstplänen
        "Kunden": {"": []},
        # „Anträge und Warteliste“ ist ein eigener Hauptbereich (direkt unter „Kunden“); sein
        # Abzeichen zeigt nur die Zahl der aktuellen Anträge, nicht zusätzlich die Abgleich-Fälle.
        "Anträge und Warteliste": {"": []},
        # Dienstpläne aller Art oben ohne Überschrift, darunter der Abschnitt „Touren“
        DIENSTE: {"": [], "Touren": []},
        # Post zwischen Verwaltung und Ausgabestellen (ADR 0216), Serienbriefe und Formulare
        # zum Ausdrucken (ADR 0267)
        POST: {"": [], "Serienbriefe": [], "Formulare": []},
        "Verein": {"Mitglieder": [], "Adressen": [], "Team": []},
        "Finanzen": {"Konten": [], "Spenden": []},
        STATISTIK: {"": []},
    }  # fmt: skip
    # Bereiche, deren Abschnitte sich einzeln auf- und zuklappen (viele Einträge)
    aufklappbar = {"Verein", "Finanzen"}

    def dazu(ziel, eintraege, vorn=False):
        titel, _, abschnitt = ziel.partition("/")
        if titel not in inhalt:
            # Ein Modul bringt einen eigenen Hauptbereich mit: Er steht nach den Dienstplänen
            neu = {}
            for name, abschnitte in inhalt.items():
                neu[name] = abschnitte
                if name == DIENSTE:
                    neu[titel] = {}
            neu.setdefault(titel, {})
            inhalt.clear()
            inhalt.update(neu)
        liste = inhalt[titel].setdefault(abschnitt, [])
        if vorn:
            liste[:0] = eintraege
        else:
            liste.extend(eintraege)

    # Zuschaltbare Module (ADR 0049): in die passenden Bereiche, Einstellungen weiter unten
    from apps.core import module

    an = module.eingeschaltet()
    modul_einstellungen = []
    unten = set()  # eigene Hauptbereiche, die unter „Einstellungen“ stehen (Modul.menue_unten)
    for m in module.alle():
        if m.kennung in an and m.menue:
            unten.update(m.menue_unten)
            for titel, eintraege in m.menue(_eintrag):
                if titel.startswith("Einstellungen"):
                    gruppe = titel.partition("/")[2] or "Module"
                    modul_einstellungen.append((gruppe, eintraege))
                else:
                    dazu(titel, eintraege)
    # Eigene Einsätze aller Dienstpläne auf einer Seite – ein Eintrag, nicht einer je Modul
    if darf & module.einsaetze_rechte():
        einsaetze = _eintrag("Meine Einsätze", "core:meine_einsaetze") | {"rang": -3}
        dazu(DIENSTE, [(None, einsaetze)])

    # Ausgabestelle: was die Ausgabestellen täglich brauchen; Module (z. B. Abrechnung) stehen
    # hinter Einlass, Kasse und Kundenliste
    # Die Kundenliste (mit Suche und Ausgabetag) steht nur einmal im Menü: am Einlass unter
    # „Ausgabestelle“, für die Verwaltung unter „Kunden“
    alle_kunden = _eintrag("Kunden einsehen", "kunden:uebersicht", genau=True)
    alle_kunden["auch"] = [reverse("kunden:uebersicht") + "haushalt/"]
    an_der_stelle = "einlass.nutzen" in darf and "kunden.alle_ausgabestellen" not in darf
    if an_der_stelle:
        alle_kunden["titel"] = "Kundenliste"
    dazu("Ausgabestelle", [
        ("einlass.nutzen", _eintrag("Einlass", "ausgabe:empfang", genau=True)),
        ("kasse.sehen", _eintrag("Kasse", "ausgabe:kasse")),
        ("einlass.nachtragen", _eintrag("Abholungen nachtragen", "ausgabe:nachtragen")),
        # Wer alle Ausgabestellen sieht, bekommt hier die Kundenliste der oben gewählten
        *([("kunden.liste", alle_kunden)] if an_der_stelle
          else [("kunden.liste", _eintrag("Kundenliste", "kunden:stellenliste"))]),
    ], vorn=True)  # fmt: skip
    eingang = _eintrag("Post an uns", "kunden:post_eingang")
    if "kunden.nachrichten" in darf:
        from apps.kunden import an_verwaltung

        eingang["zahl"] = an_verwaltung.offene_anzahl() or None
        eingang["zahl_titel"] = "offene Post von Ausgabestellen"
    dazu(POST, [
        ("kunden.nachrichten", eingang),
        # Eine Seite für die Post an die Ausgabestellen (ADR 0226): die Verwaltung sieht dort
        # alles, was sie geschrieben hat, eine Ausgabestelle die Post an sie
        ("kunden.nachrichten", _eintrag("Post von uns", "kunden:postfach", genau=True)),
        *([] if "kunden.nachrichten" in darf else [
            ("einlass.nutzen", _eintrag("Post der Verwaltung", "kunden:postfach", genau=True))]),
        ("einlass.nutzen", _eintrag("Nachricht an die Verwaltung", "kunden:an_verwaltung")),
    ])  # fmt: skip
    if darf_stempeln(b):  # nur, wer selbst stempelt; steht bei den Dienstplänen
        dazu(DIENSTE, [
            (None, _eintrag("Meine Arbeitszeit", "personal:meine_arbeitszeit") | {"rang": -2}),
        ])  # fmt: skip

    nachrichten = _eintrag("Nachrichten der Ausgabestellen", "kunden:nachrichten")
    if "kunden.nachrichten" in darf:
        from apps.kunden.views_nachrichten import offene

        nachrichten["zahl"] = offene() or None
        nachrichten["zahl_titel"] = "offene Nachrichten"
    verlaengern = _eintrag("Ausweise verlängern", "kunden:verlaengern")
    if "kunden.bearbeiten" in darf:
        from apps.kunden.models import Nachricht

        gemeldet = (Nachricht.objects.filter(anliegen="verlaengern", erledigt_am__isnull=True)
                    .values("kundennummer").distinct().count())  # fmt: skip
        verlaengern["zahl"] = gemeldet or None
        verlaengern["zahl_titel"] = "gemeldete Haushalte"
    wechsel = _eintrag("Wechselwünsche", "kunden:wechselwuensche")
    if "kunden.wechsel_entscheiden" in darf:
        from apps.kunden.models import Wechselwunsch

        wechsel["zahl"] = Wechselwunsch.objects.filter(status="offen").count() or None
        wechsel["zahl_titel"] = "offene Wechselwünsche"
    dazu("Kunden", [
        *([] if an_der_stelle else [("kunden.liste", alle_kunden)]),
        ("kunden.bearbeiten", _eintrag("Neuer Haushalt", "kunden:haushalt_neu")),
        ("kunden.liste", _eintrag("Zuletzt aufgenommen", "kunden:zuletzt_aufgenommen")),
        ("kunden.bearbeiten", verlaengern),
        ("kunden.nachrichten", nachrichten),
        ("kunden.wechsel_entscheiden", wechsel),
        ("kunden.notizen_loeschen", _eintrag("Notizen", "kunden:notizen")),
        ("kunden.anmerkungen", _eintrag("Anmerkungen", "kunden:anmerkungen")),
        ("ausgabe.einladen", _eintrag("Kunden einladen", "ausgabe:einladungen")),
    ], vorn=True)  # fmt: skip
    antraege_zahl = None  # Abzeichen des Bereichs „Anträge und Warteliste“: nur die offenen Anträge
    if "antraege.sehen" in darf:
        from apps.antraege.models import Antrag

        antraege = _eintrag("Anträge", "antraege:liste")
        antraege["zahl"] = Antrag.objects.filter(status__in=Antrag.OFFEN).count()
        antraege["zahl_titel"] = "offene Anträge"
        # Das Abzeichen des Bereichs zeigt nur die Zahl der aktuellen (offenen) Anträge – nicht die
        # Summe mit den Ausweis-Abgleich-Fällen (die stehen weiter am eigenen Untereintrag).
        antraege_zahl = antraege["zahl"] or None
        dazu("Anträge und Warteliste", [
            ("antraege.sehen", antraege),
            ("antraege.sehen", _eintrag("Öffentliches Formular", "antrag:start", extern=True)),
        ], vorn=True)  # fmt: skip
        # Sammel-Prüfseite der Ausweisprüfung – nur bei offenen Fällen, die eine Person ansehen
        # sollte (Abweichung oder unklar; Amtsdokumente zählen nicht; ADR 0107/0112).
        if "antraege.bearbeiten" in darf:
            offen_ausweis = Antrag.objects.filter(
                ausweis_befund__in=["abweichung", "unklar"], ausweis_erledigt=False
            ).count()
            if offen_ausweis:
                ap = _eintrag("Ausweisprüfung", "antraege:ausweis_pruefung_liste")
                ap["zahl"] = offen_ausweis
                ap["zahl_titel"] = "offen (Abweichung/unklar)"
                dazu("Anträge und Warteliste", [("antraege.bearbeiten", ap)])
    mitglieder = _eintrag("Mitglieder", "mitglieder:liste", genau=True)
    mitglieder["auch"] = [reverse("mitglieder:liste")]  # auch die Seite eines Mitglieds
    dazu("Verein/Mitglieder", [
        ("mitglieder.sehen", mitglieder),
        ("mitglieder.bearbeiten", _eintrag("Neues Mitglied", "mitglieder:neu")),
        ("mitglieder.sehen", _eintrag("Jahreshauptversammlung", "mitglieder:versammlung")),
    ])  # fmt: skip
    # Spenden vorn, Einträge der Module (z. B. „Aus WISO MeinVerein einlesen“) danach
    dazu("Finanzen/Spenden", [
        ("spenden.sehen", _eintrag("Spendenliste", "spenden:liste", genau=True)),
        ("spenden.sehen", _eintrag("Spendenentwicklung", "spenden:entwicklung")),
        ("spenden.erfassen", _eintrag("Spende erfassen", "spenden:neu")),
        ("spenden.bestaetigen",
         _eintrag("Bescheinigungen verschicken", "spenden:verschicken")),
        ("spenden.bestaetigen", _eintrag("Zuwendungsbestätigungen", "spenden:bestaetigungen")),
        ("spenden.bestaetigen", _eintrag("Dankesbriefe", "spenden:dank")),
        ("spenden.erfassen", _eintrag("Spenden importieren", "spenden:importieren")),
        ("adressen.bankdaten", _eintrag("Dauerspender", "adressen:dauerspender", genau=True)),
        ("adressen.bankdaten",
         _eintrag("Dauerspender einlesen", "adressen:dauerspender_einlesen")),
    ] + ([("spenden.bestaetigen", _eintrag("Belege hochladen", "spenden:belege"))]
         if _belege_hochladen() else []), vorn=True)  # fmt: skip
    adressbuch = _eintrag("Adressbuch", "adressen:liste", genau=True)
    adressbuch["auch"] = [reverse("adressen:liste")]  # auch die Seite einer Adresse
    dazu("Verein/Adressen", [
        ("adressen.sehen", adressbuch),
        ("adressen.bearbeiten", _eintrag("Neue Adresse", "adressen:neu")),
        ("adressen.sehen", _eintrag("Liste drucken", "adressen:druckliste")),
    ])  # fmt: skip
    dazu(f"{POST}/Serienbriefe", [
        ("serienbriefe.erstellen", _eintrag("Serienbrief erstellen", "serienbriefe:erstellen",
                                            genau=True)),
        ("serienbriefe.erstellen", _eintrag("Vorlagen und Versände", "serienbriefe:vorlagen")),
    ])  # fmt: skip
    dazu(f"{POST}/Formulare", [
        ("formulare.drucken", _eintrag("Formulare", "core:formulare")),
    ])  # fmt: skip
    # „Verträge & Zeiten“ ist ein Unterpunkt von „Angestellte“ (eine Ebene tiefer). Wer nur
    # „Verträge & Zeiten“ darf (Rolle Angestellte ohne Mitarbeitenden-Verwaltung), bekommt es
    # eigenständig, damit er überhaupt hinkommt.
    team = []
    if "mitarbeitende.verwalten" in darf:
        angestellte = _eintrag("Angestellte", "konten:angestellte", genau=True)
        if "personal.sehen" in darf:
            angestellte["kinder"] = [_eintrag("Verträge & Zeiten", "personal:liste")]
        ehrenamtliche = _eintrag("Ehrenamtliche", "konten:ehrenamtliche", genau=True)
        # Die Sammel-Liste und die Detail-/Bearbeiten-Seiten liegen unter /konten/mitarbeitende/
        # (ohne eigenen Menüeintrag). Sie öffnen deshalb den Bereich über „Ehrenamtliche“.
        ehrenamtliche["auch"] = [reverse("konten:mitarbeitende")]
        ehrenamtliche["kinder"] = [
            _eintrag("Ehemalige Ehrenamtliche", "konten:ehemalige", genau=True)
        ]
        team = [(None, ehrenamtliche), (None, angestellte)]
    elif "personal.sehen" in darf:
        team = [(None, _eintrag("Verträge & Zeiten", "personal:liste"))]
    if "mitarbeitende.geburtstage" in darf:
        team.append((None, _eintrag("Geburtstage", "konten:geburtstage", genau=True)))
    dazu("Verein/Team", team)
    # Feste Reihenfolge der Abschnitte unter „Verein“ – auch für die, die ein Modul mitbringt
    # (z. B. „Finanzen“); Unbekanntes steht dahinter.
    for bereich, fest in (("Verein", VEREIN_FOLGE), ("Finanzen", FINANZEN_FOLGE)):
        teile = inhalt[bereich]
        folge = [a for a in fest if a in teile] + [a for a in teile if a not in fest]
        inhalt[bereich] = {a: teile[a] for a in folge}
    dazu(STATISTIK, [
        ("statistik.sehen", _eintrag("Statistik", "statistik:uebersicht", genau=True)),
        ("statistik.sehen", _eintrag("Verbandsstatistik", "statistik:verband")),
    ], vorn=True)  # fmt: skip

    # Einstellungen stehen bei ihrem Bereich (ADR 0218): Jede Gruppe hier, die einen Hauptbereich
    # im Menü hat, wird dessen zugeklappter Abschnitt „Einstellungen“ – „Ausgabestelle →
    # Einstellungen → Ausgabestellen“. Unter dem Hauptbereich „Einstellungen“ bleibt nur, was kein
    # Gegenstück hat (Monitore, Protokolle, Systemsteuerung mit den Grundeinstellungen der Tafel).
    # Module hängen ihre Einträge über "Einstellungen/<Gruppe>" an; heißt die Gruppe wie ein
    # Hauptbereich, landen sie dort.
    export = "daten.exportieren" if "daten.exportieren" in darf else "daten.importieren"
    gruppen_einstellungen = {
        "Tafel": [
            ("einstellungen.tafel", _eintrag("Tafel und Module", "core:einstellungen", genau=True)),
            ("einstellungen.tafel", _eintrag("Rechtstexte", "core:rechtstexte")),
            ("einstellungen.tafel", _eintrag("bintafeln-Verzeichnis", "core:verzeichnis")),
            *([("einstellungen.tafel", _eintrag("Gemeldete Tafeln", "core:verzeichnis_liste"))]
              if settings.VERZEICHNIS_EMPFANG else []),
        ],
        # Alles zu Mails steht bei der Post: „Post und Formulare → Einstellungen → E-Mail“
        POST: [
            ("einstellungen.mail", _eintrag("E-Mail", "core:mail_einstellungen", genau=True)),
            ("einstellungen.mail", _eintrag("Mail-Empfänger", "core:mail_empfaenger")),
            ("system.mails", _eintrag("Gesendete Mails", "core:mails")),
        ],
        "Kunden": [
            ("einstellungen.kundenstamm",
             _eintrag("Kundenstamm und Zusatzfelder", "kunden:einstellungen")),
            ("einstellungen.listen", _eintrag("Kundengruppen", *_liste("kundengruppen"))),
            ("einstellungen.listen", _eintrag("Einkommensarten", *_liste("einkommensarten"))),
            ("kunden.bearbeiten",
             _eintrag("Einkommensart sammelweise ändern", "kunden:einkommensart_umstellen")),
            ("einstellungen.listen", _eintrag("Notiz-Vorlagen", *_liste("notizvorlagen"))),
            ("einstellungen.listen", _eintrag("Dokumentarten", *_liste("dokumentarten"))),
            ("einstellungen.ausweis", _eintrag("Kundenausweis", "kunden:ausweis_gestalten")),
            ("kunden.zugriffsprotokoll", _eintrag("Zugriffsprotokoll", "kunden:zugriffe")),
        ],
        "Ausgabe": [
            # Ausgabestellen pflegen (Anschrift, Zeiten, Ansprechpartner) und ihre Tablet-Konten
            ("kunden.alle_ausgabestellen", _eintrag("Ausgabestellen", "kunden:ausgabestellen")),
            ("mitarbeitende.verwalten", _eintrag("Ausgabestellen-Konten", "konten:stellen")),
            ("einstellungen.ausgabe",
             _eintrag("Ausgabe, Ampel und Beiträge", "ausgabe:einstellungen")),
            ("einstellungen.listen",
             _eintrag("Beitragsfreie Zeiträume", *_liste("beitragsfrei"))),
            ("einstellungen.listen", _eintrag("Zusätzliche Ausgaben", *_liste("sonderausgaben"))),
        ],
        # Alles rund um Bildschirme an einem Ort: Aufruf-Monitor, Nummern-Anzeige, Kiosk,
        # Aushang-Monitore. Die Einträge (samt den Links zu den Anzeigen) bringen die Module mit.
        "Monitore": [],
        "Verein": [
            ("einstellungen.listen", _eintrag("Adresskategorien", *_liste("adresskategorien"))),
            ("einstellungen.mitglieder", _eintrag("Mitglieder", "mitglieder:einstellungen")),
        ],
        "Finanzen": [
            ("einstellungen.spenden",
             _eintrag("Spenden und Zuwendungsbestätigungen", "spenden:einstellungen")),
        ],
        "Dienstpläne": [],
        "Team": [
            ("einstellungen.rollen", _eintrag("Rollen und Rechte", "konten:rollen")),
            ("einstellungen.rollen", _eintrag("Wer darf was?", "konten:wer_darf")),
            ("einstellungen.personal",
             _eintrag("Fristen und Dokumente", "konten:personal_einstellungen")),
            ("einstellungen.arbeitszeit",
             _eintrag("Arbeitszeiterfassung", "personal:arbeitszeit_einstellungen")),
        ],
        "Auswertungen": [
            ("einstellungen.statistik", _eintrag("Statistik", "statistik:einstellungen")),
        ],
        "Protokolle": [
            ("protokoll.sehen", _eintrag("Änderungsprotokoll", "core:protokoll")),
            ("protokoll.sehen", _eintrag("Anmeldeprotokoll", "konten:anmeldeprotokoll")),
        ],
        "Systemsteuerung": [
            ("system.sicherung", _eintrag("Sicherungen", "core:sicherungen")),
            (export, _eintrag("Export und Zurücklesen", "core:datensicherung")),
            ("system.update", _eintrag("Update", "core:update")),
            *([("system.update", _eintrag("Notfall-Kopie", "core:spiegel"))]
              if spiegel.bereit() else []),
            ("system.anleitung",
             _eintrag("Betriebsanleitung und Übergabe", "core:anleitung")),
            *([(None, _eintrag("Daten importieren (CSV, Excel)", "datenimport:start"))]
              if darf & {z.recht for z in ZIELE.values()}
              else []),
            ("einstellungen.tafel", _eintrag("Speicher und Fotos", "core:speicher")),
            *([(None, _eintrag("Übersetzungen", "core:uebersetzungen"))]
              if darf & set(uebersetzungen.RECHTE) else []),
            ("einstellungen.rollen",
             _eintrag("Anmeldung und Zwei-Faktor", "konten:anmelde_einstellungen")),
        ],
    }  # fmt: skip
    for gruppe, eintraege in modul_einstellungen:
        gruppen_einstellungen.setdefault(gruppe, []).extend(eintraege)
    # Die Grundeinstellungen der Tafel stehen vorn in der Systemsteuerung – ein Punkt weniger
    gruppen_einstellungen["Systemsteuerung"][:0] = gruppen_einstellungen.pop("Tafel")
    # Laufende Arbeit der Ausgabe ist keine Einstellung: direkt unter „Ausgabestelle“
    dazu("Ausgabestelle", [
        ("sonderaktionen.verwalten", _eintrag("Sonderaktionen", "ausgabe:sonderaktionen")),
        ("korrekturen.entscheiden", _eintrag("Korrekturwünsche", "ausgabe:korrekturen")),
        ("einstellungen.schliesszeiten", _schliesszeiten(an)),
    ])  # fmt: skip
    gruppen_einstellungen.setdefault(BEREICH_DER_GRUPPE["Anträge"], []).insert(
        0, ("einstellungen.antraege", _eintrag("Anträge", "antraege:einstellungen"))
    )
    # Rollen, Rechte und Fristen des Teams stehen in den Einstellungen des Vereins
    # („Verein → Einstellungen → Rollen und Rechte“)
    gruppen_einstellungen.setdefault("Verein", []).extend(gruppen_einstellungen.pop("Team"))
    for gruppe in list(gruppen_einstellungen):
        bereich = BEREICH_DER_GRUPPE.get(gruppe, gruppe)
        if bereich in inhalt and bereich != EINSTELLUNGEN:
            dazu(f"{bereich}/{EINSTELLUNGEN}", gruppen_einstellungen.pop(gruppe))
    for abschnitte in inhalt.values():  # „Einstellungen“ ist immer der letzte Abschnitt
        if EINSTELLUNGEN in abschnitte:
            abschnitte[EINSTELLUNGEN] = abschnitte.pop(EINSTELLUNGEN)

    bereiche = [
        {"titel": "Start", "eintraege": [_eintrag("Start", "core:start", genau=True)]},
    ]
    nach_einstellungen = []
    folge = [t for t in HAUPT_FOLGE if t in inhalt]
    folge += [t for t in inhalt if t not in HAUPT_FOLGE and t != POST] + [POST]
    for titel in folge:
        abschnitte = inhalt[titel]
        adressen = set()
        teile = [{"titel": a, "eintraege": sichtbar_machen(e, adressen)}
                 for a, e in abschnitte.items()]  # fmt: skip
        teile = [t for t in teile if t["eintraege"]]
        if not teile:
            continue
        alle = [e for t in teile for e in t["eintraege"]]
        b_ = {"titel": titel, "eintraege": alle, **zahl_von(alle)}
        if titel == "Anträge und Warteliste":
            # Nur die Zahl der aktuellen Anträge, nicht die Summe mit den Abgleich-/Ausweisfällen.
            b_["zahl"] = antraege_zahl
            b_["zahl_titel"] = "offene Anträge"
        if titel in aufklappbar:
            b_["gruppen"] = teile
        elif len(teile) > 1 or teile[0]["titel"]:
            b_["abschnitte"] = teile
        (nach_einstellungen if titel in unten else bereiche).append(b_)

    # Was bleibt, hat kein Gegenstück im Menü: die Systemsteuerung (mit „Tafel und Module“) zuerst,
    # dann wie eingetragen
    bisher = list(gruppen_einstellungen)

    def rang(titel):
        return (0, 0) if titel == "Systemsteuerung" else (1, bisher.index(titel))

    untergruppen = []
    for titel, eintraege in sorted(gruppen_einstellungen.items(), key=lambda g: rang(g[0])):
        sichtbar = [e for recht, e in eintraege if recht is None or recht in darf]
        if sichtbar:
            untergruppen.append({"titel": titel, "eintraege": sichtbar})
    if untergruppen:
        bereiche.append(
            {
                "titel": EINSTELLUNGEN,
                "gruppen": untergruppen,
                "zahl": None,
                "eintraege": [e for g in untergruppen for e in g["eintraege"]],
            }
        )
    bereiche.extend(nach_einstellungen)
    from apps.core import papierkorb

    # Nur, wer etwas darin sehen darf (gleiches Recht wie beim Löschen, ADR 0073). Ohne Zahl:
    # Der Papierkorb ist kein Posteingang, den man abarbeiten müsste.
    if papierkorb.sichtbar(b).exists():
        korb = _eintrag("Papierkorb", "core:papierkorb")
        bereiche.append({"titel": "Papierkorb", "eintraege": [korb], "zahl": None})
    bereiche.append({"titel": "Hilfe", "eintraege": [_eintrag("Hilfe", "core:hilfe")]})
    # „Mein Konto“ öffnet der eigene Name oben rechts

    # Aktiv ist der Eintrag mit dem längsten passenden Adressanfang im ganzen Menü. Sonst leuchtet
    # auf tieferen Seiten zusätzlich ein kürzerer Eintrag mit: „Einstellungen → Anträge“
    # (/antraege/einstellungen/) und „Kunden → Anträge“ (/antraege/) treffen beide, der längere
    # gewinnt. „genau“: nur die Adresse selbst; „auch“: weitere Adressanfänge, die dazugehören.
    # Aus einem Ablauf in einem anderen Bereich geöffnet (?von=…): Dessen Eintrag bleibt aktiv.
    pfad = herkunft.pfad(request) or request.path

    def flach(eintraege):
        """Einträge samt ihren Unterpunkten (vierte Ebene, z. B. Verträge & Zeiten)."""
        for e in eintraege:
            yield e
            yield from flach(e.get("kinder", []))

    def treffer(e, streng=True):
        passt = pfad == e["url"] if e["genau"] and streng else pfad.startswith(e["url"])
        lang = len(e["url"]) if passt else -1
        for a in e["auch"]:
            if pfad.startswith(a):
                lang = max(lang, len(a))
        return lang

    bester = max((treffer(e) for b in bereiche for e in flach(b["eintraege"])), default=-1)
    # Unterseiten ohne eigenen Eintrag (Seite einer Person, Stundenkonto …): dann zählt auch bei
    # „genau“ der Adressanfang, damit der Bereich offen bleibt, in dem man gerade arbeitet.
    streng = bester >= 0
    if not streng:
        bester = max((treffer(e, False) for b in bereiche for e in flach(b["eintraege"])),
                     default=-1)  # fmt: skip
    for bereich in bereiche:
        for e in flach(bereich["eintraege"]):
            # ohne passenden Eintrag zählt „Start“ (/) nicht, der Anfang jeder Adresse
            e["aktiv"] = bester >= (0 if streng else 2) and treffer(e, streng) == bester
        bereich["offen"] = any(e["aktiv"] for e in flach(bereich["eintraege"]))
        bereich["einzeln"] = len(bereich["eintraege"]) == 1
        # Unterpunkte (dritte Ebene) klappen erst auf, wenn man sie wählt
        for gruppe in [*bereich.get("gruppen", []), *bereich.get("abschnitte", [])]:
            gruppe["offen"] = any(e["aktiv"] for e in flach(gruppe["eintraege"]))
    # Stabile IDs für die Zähler-Abzeichen, damit sie per htmx live aktualisiert werden können, ohne
    # das Menü neu aufzubauen. Die Reihenfolge ist deterministisch (gleiche Rechte → gleiches Menü),
    # also vergeben Seitenaufbau und Nachlade-Fragment dieselben IDs.
    n = 0
    for bereich in bereiche:
        bereich["zahl_id"] = f"b{n}"
        n += 1
        for e in flach(bereich["eintraege"]):
            e["zahl_id"] = f"e{n}"
            n += 1
    return bereiche


def zahlen_flach(bereiche: list[dict]) -> list[dict]:
    """Alle Zähler-Abzeichen flach (für das Live-Nachladen per htmx): je Bereich (außer „einzeln“,
    dessen Abzeichen am einzigen Eintrag hängt) und je Eintrag mit stabiler ``zahl_id``."""

    def flach(eintraege):
        for e in eintraege:
            yield e
            yield from flach(e.get("kinder", []))

    aus = []
    for bereich in bereiche:
        if not bereich.get("einzeln"):
            aus.append({"zahl_id": bereich["zahl_id"], "zahl": bereich.get("zahl"),
                        "zahl_titel": bereich.get("zahl_titel", "")})  # fmt: skip
        for e in flach(bereich["eintraege"]):
            aus.append({"zahl_id": e["zahl_id"], "zahl": e.get("zahl"),
                        "zahl_titel": e.get("zahl_titel", "")})  # fmt: skip
    return aus


def aktiver_titel(request) -> str:
    """Der Titel des Menüeintrags, der gerade aktiv ist – für „Zurück zu …“ (``herkunft``)."""

    def flach(eintraege):
        for e in eintraege:
            yield e
            yield from flach(e.get("kinder", []))

    for bereich in menue(request):
        for e in flach(bereich["eintraege"]):
            if e.get("aktiv"):
                return e["titel"]
    return ""
