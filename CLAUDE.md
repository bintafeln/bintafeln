# bintafeln – Projektkontext für Claude Code

Diese Datei beschreibt Ziel, Entscheidungen und Arbeitsregeln des Projekts. Sie wird zu Beginn
jeder Sitzung gelesen und bei grundlegenden Entscheidungen fortgeschrieben (immer per Pull Request).

## Ziel

bintafeln ist eine freie Verwaltungssoftware für Tafeln (Lebensmittelausgaben). Jede Tafel
betreibt ihre eigene Installation auf eigener Infrastruktur: einem kleinen VPS bei einem Hoster
oder einer VM im eigenen Netz. Das Projekt soll über viele Jahre wartbar bleiben und später in die
gemeinsame Verantwortung der nutzenden Tafeln übergehen.

## Getroffene Entscheidungen

- **Lizenz:** AGPL-3.0.
- **Träger:** zunächst der Maintainer privat; GitHub-Organisation `bintafeln`, damit weitere
  Besitzer hinzukommen können.
- **Repository:** öffentlich. Alles im Repository muss veröffentlichungsfähig sein.
- **Technik:** Python, Django (aktuelle LTS), PostgreSQL, Auslieferung per Docker Compose
  (`app`, `db`, `proxy` mit Caddy, `backup` für die verschlüsselte Sicherung, siehe ADR 0008,
  `updater` für das Update aus der Oberfläche, ADR 0043, auf Wunsch `abruf`, ADR 0127, und
  `bank`, ADR 0186).
- **Oberfläche:** serverseitig gerendert mit Django-Templates und HTMX, kein separates
  JavaScript-Framework.
- **Sprache der Oberfläche:** Deutsch, mobilfreundlich.
- **Betrieb:** eine Installation je Tafel, keine Mandantenlogik im Code.
- **Entwicklungsumgebung:** Debian-13-VM mit Docker als „Dummy-Tafel“, Zugriff per `http://IP`
  im Entwicklungsmodus ohne TLS.

## Grundregeln für jeden Beitrag

- Keine festen Werte im Code: keine IP-Adressen, Hostnamen, Pfade, Tafel-Namen oder Logos.
  Konfiguration kommt aus `.env` (Vorlage `.env.example`) oder aus den Einstellungen in der
  Datenbank.
- Niemals echte Personendaten, Passwörter, Schlüssel oder Tokens ins Repository, auch nicht
  vorübergehend. Tests und Beispiele verwenden ausschließlich erfundene Daten.
- Installation mit einem Befehl (`docker compose up -d`), Update mit einem Befehl; Migrationen
  laufen beim Start automatisch und müssen von jeder älteren Version aus funktionieren.
- Keine Migration löscht Daten ohne vorherige Sicherung.
- Wenige, etablierte Abhängigkeiten mit festen Versionen.
- Jede Änderung in einem eigenen Branch und als Pull Request; nie direkt auf `main`.
- Tests (pytest) und Linter (ruff) müssen grün sein.
- Kleine Pull Requests mit einer klaren Aufgabe.
- Vor größeren Änderungen erst einen kurzen Plan vorschlagen und auf Bestätigung warten.
- Änderungen, die Verhalten oder Installation betreffen, aktualisieren die Dokumentation im
  selben Pull Request.
- **Eingabefelder: Auswahl statt Freitext.** Wo es feste Werte gibt (z. B. Anrede,
  Führerscheinklassen, Bundesland) oder registrierte Mitarbeitende gemeint sind (z. B. „gesehen
  von“, „eingetragen von“), immer ein Auswahlmenü anbieten; Mehrfachauswahl, wo mehrere Werte
  möglich sind. Sinnvoll vorbelegen (z. B. mit der angemeldeten Person). Listen zentral in
  `apps/core/auswahl.py`; gespeicherte Werte, die nicht mehr in der Liste stehen, bleiben
  wählbar.
- **Begriffe in der Oberfläche und Doku:** „Einlass“ (nicht „Empfang“), „Anmerkung“ (nicht
  „Bemerkung“), „Notiz“ für Notizen (nicht „Hinweis“), „Zusätzliche Ausgabe“ (nicht „Sonderausgabe“ – zu ähnlich
  zu „Sonderaktion“; im Code bleibt `Sonderausgabe`). Namen im Code und im Importformat
  (`empfang`, `bemerkung`, `bemerkungen.csv`) bleiben, damit URLs, Migrationen und Importdateien
  stabil bleiben.
- Grundlegende Entscheidungen werden als kurze ADR in `docs/adr/` festgehalten
  (Problem, Entscheidung, Begründung).

## Datenschutz als Fundament

Kundendaten von Tafeln sind besonders schützenswert. Deshalb von Anfang an:

- Rollen frei anlegbar, fein einstellbare Rechte je Rolle (ADR 0033)
- Zwei-Faktor-Anmeldung
- Änderungsprotokoll (wer hat wann was geändert)
- Löschfristen je Datenart mit automatischer Löschung oder Anonymisierung
- Datensparsamkeit (optionale Felder je Tafel abschaltbar)
- Auskunftsexport aller Daten zu einer Person
- verschlüsselte Sicherungen
- TLS im Produktivbetrieb erzwungen

## Module (geplant, in dieser Reihenfolge)

1. **Grundgerüst:** Anmeldung, Rollen, Einstellungen je Tafel, Änderungsprotokoll, Sicherung, CI,
   Installationsanleitung. *Stand: erste Version läuft.*
2. **Kundenstamm:** Personen, Haushalte, Kundennummern, Status, Nachweise mit Ablaufdatum,
   Historie. Import über ein offen dokumentiertes, neutrales CSV-Format mit Prüfbericht.
3. **Neuanmeldung und Warteliste.**
4. **Ausgabe:** Ausgabestellen, Kundennummernvergabe, Kiosk-Ansicht (Scanner arbeitet als
   Tastatur im Browserfeld).
5. **Spenden, Mitglieder, Adressen, Serienbriefe.**
6. **Statistik und Exporte.**

Drucken erfolgt ausschließlich über erzeugte PDFs.

## Wichtige Festlegung zum Kundenstamm

In der ersten Ausbaustufe ist der Kundenstamm ein Snapshot aus einem Altsystem: Jeder Import
ersetzt den Bestand vollständig, im neuen System wird er nur gelesen, nicht bearbeitet. Der Import
wird deshalb als wiederholbarer Vollaustausch gebaut, nicht als Synchronisation einzelner
Datensätze. Erst beim späteren Umstieg zu einem Stichtag übernimmt bintafeln die Führung der Daten.
Ausnahmen: Der Einlass trägt Abholungen und Ausnahmen ein (ADR 0013), der Admin kann den
Kundenstamm bearbeiten (ADR 0025), und Anträge werden mit dem Aufnahme-Assistenten in den
Kundenstamm aufgenommen (ADR 0028). Der Import zeigt vorher einen Abgleich; in bintafeln
geänderte oder aufgenommene Haushalte lassen sich dabei je Haushalt behalten. Statt des
Vollaustauschs kann ein Import auch nur ergänzen oder aktualisieren, mit Wahl je Feld (ADR 0078).
Einen festen Stichtag gibt es nicht: Irgendwann wird einmal alles übernommen, ab dann gilt dieser Stand.

bintafeln kennt nur das eigene, neutrale Importformat. Werkzeuge, die Daten aus bestimmten
Altsystemen in dieses Format bringen, gehören nicht in dieses Repository.

Fachliche Anforderungen an die Module 2 bis 4 stehen in `docs/fachkonzept.md`, das Importformat
in `docs/importformat.md` (verbindlich für den Import; Änderungen nur per PR mit Versionshinweis).

## Zusammenarbeit

Der Maintainer prüft und mergt jeden Pull Request selbst und spielt ihn auf der Dummy-Tafel ein.
Erklärungen in Pull Requests auf Deutsch und so, dass man die Änderung ohne tiefe
Django-Kenntnisse nachvollziehen kann: was wurde geändert, warum, wie testet man es.

## Technische Kurzreferenz

```bash
.venv/bin/pip install -r requirements-dev.txt   # Entwicklungsumgebung
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest                                # braucht PostgreSQL, siehe README
```

- Projektpaket `bintafeln/` (Einstellungen lesen alles aus Umgebungsvariablen,
  Hilfsfunktionen in `bintafeln/umgebung.py`; Tests nutzen `bintafeln/settings_test.py`).
- Apps unter `apps/`: `core` (Tafel-Einstellungen, Einrichtung, Protokoll),
  `konten` (Benutzermodell `konten.Benutzer`, Rollen in `apps/konten/rollen.py`, Anmeldung),
  `kunden` (Kundenstamm; Werte-Parser für den Import in `apps/kunden/werte.py`, Zusatzfeld-Werte
  als JSON in `Haushalt.zusatz` bzw. `Person.zusatz`, Schlüssel = `Zusatzfeld.schluessel`).
  Import in `apps/kunden/importieren.py`: `pruefen()` (Bericht ohne Inhalte) und `uebernehmen()`
  (Vollaustausch in einer Transaktion, Auditlog nur für den `ImportLauf`). Löschfristen
  (Abholungen, Ausnahmen, Zugriffsprotokoll) wendet `fristen_anwenden()` in
  `apps/kunden/models.py` an (ADR 0011, 0012). Jeder Aufruf der Detailseite eines Haushalts
  schreibt einen `Zugriff`. Neue Spalten im Importformat brauchen Doku,
  Beispieldatei und Test in `tests/test_kunden_import.py`. Bearbeiten durch den Admin in
  `views_bearbeiten.py`/`forms_bearbeiten.py`; jede Änderung setzt `Haushalt.geaendert_am`.
  Notizen (`Notiz`, ADR 0026) hängen an der Kundennummer und überstehen den Import; die Rolle
  Ausgabestelle sieht nur die Angaben aus ADR 0026.
  Dokumente zum Haushalt (`HaushaltDokument`, ADR 0030) ebenfalls an der Kundennummer,
  verschlüsselt über `apps.core.privatdateien`, Frist je `Dokumentart`, Ansichten in
  `views_dokumente.py`; am Einlass legt `views_dokumente.foto` Fotos von Nachweisen ab (Recht
  `kunden.dokument_foto`, nur ablegen, ADR 0122).
  Historie (`HaushaltEreignis`, ADR 0031) über `apps/kunden/historie.py`: Schnappschuss vor und
  nach jeder Änderung am Kundenstamm (`festhalten()`, beim Import `import_festhalten()`).
  Ohne gültigen Ausweis keine Kundengruppe (ADR 0061): `apps/kunden/gruppen.py` (`pruefen()` nach
  jeder Änderung, `regel_anwenden()` täglich und beim Import), Zeiten in `Gruppenzeit`.
  `ausgabe` (Einlass; Beitrag über `AusgabeEinstellungen.beitrag_fuer()` – zahlende Personen
  ab Alter × Betrag, Zusatzbeiträge optional, `BeitragsfreierZeitraum` (für alle oder einzelne
  Ausgabestellen; welche zählt: `models.stelle_von()`);
  Ampel-Regeln als reine Funktion in `apps/ausgabe/ampel.py`,
  Einstellungen in `AusgabeEinstellungen`; Kundenkonto nur über `apps/ausgabe/konto.py`
  buchen, nie `Haushalt.kontostand` direkt ändern, ADR 0014; einzelne Buchungen ändern/löschen nur über
  `konto.aendern()`/`korrekturen.zuruecknehmen()` (Recht `konto.buchung_aendern`); Zahlung ohne Abholung mit Minus = Auszahlung; importierte Tageslisten (auch „Besuche & Konto nachtragen“) bucht
  `konto.zahlungen_aus_kontostand()` (gezahlt = Kosten nach Beitragsregel + Kontostand danach − vorher,
  alte Abgleich-Korrekturen über `konto.abgleiche_nachrechnen()`; alte Abholungen ganz ohne Kassendaten nur als gekennzeichnete
  Schätzung über `konto.alte_abholungen_schaetzen()`, rücknehmbar mit `schaetzung_entfernen()`), `beitrag` ist nie Bargeld; Kasse-Auswertung in
  `apps/ausgabe/kasse.py`; Kamera-Scanner `static/js/kamera_scanner.js` für Felder mit
  `data-kamera`, Bibliothek fest unter `static/vendor/barcode-detector`, kein CDN, ADR 0029;
  Schließzeiten je Ausgabestelle (`Schliesszeit`, ADR 0144; Touren dazu über
  `apps/touren/schliessung.py` – Tour fällt aus, nur der Halt entfällt oder fährt normal, ADR 0234): zählen im Vorauszahlungs-Vorschlag nicht mit
  (`konto.vorschlaege()`), Hinweis am Einlass über `stelle.kontext`; eigenes Recht `einstellungen.schliesszeiten` über
  `views_bearbeiten.RECHTE`, ADR 0238; Menü „Ausgabestelle → Schließzeiten“, Adresse nur über
  `views_bearbeiten.adresse_der_liste()` – mit dem Modul Touren die eine gemeinsame Seite (`Modul.liste_ersatz`, ADR 0289); kommende als PDF zum Ausdrucken
  mit Link auf der Startseite: `apps/ausgabe/schliesszeiten.py` (`kommende()`, `pdf()`);
  Sonderaktionen: Regeln in `apps/ausgabe/sonderaktionen.py`, `Teilnahme` an der Kundennummer,
  ADR 0032; nur mit gültigem Ausweis und ohne rote Ampel (`sonderaktionen.ausgeschlossen()`, in
  `fuer_haushalt()` und `eintragen()`; Ampel über `ampel.bewerten(…, vor_abholung=True)`, ADR 0235); Seite der Aktion: Zahlen folgen den angehakten Ausgabestellen, Kundengruppen (heutige Gruppe des Haushalts, `views_sonderaktionen._gruppen_filtern()`) und Ausgabetagen (Tag der Teilnahme, `_tage_filtern()`), ADR 0240; nachtragen für viele Haushalte über `apps/ausgabe/sonderaktion_nachtragen.py`, Gründe aus `sonderaktionen.hinderungsgrund()`, ADR 0241; Karte „Sonderaktionen“ auf der Kundenseite über `sonderaktion_nachtragen.am_kunden()` – alle Teilnahmen und was sich einzeln nachtragen lässt, `views_sonderaktion_nachtragen.einzeln`); aktuelle Ausgabestelle nur über `apps/ausgabe/stelle.py` (`aktuelle()`, Auswahl oben
  im Menü, `Benutzer.gewaehlte_stelle`, Fortschritt in der Kopfzeile, ADR 0067; alle Ausgabestellen des Tages als
  Kachel „Ausgabe heute“ auf der Startseite: `apps/ausgabe/heute.py`, Zahlen nur aus `stelle.fortschritt()`, Recht
  `ausgabe.uebersicht`, ADR 0279); wer an einem
  Tag dran ist (auch Sonderausgaben) nur über `apps/ausgabe/ausgabetag.py` (ADR 0072).
  Kunden per E-Mail zu einer zusätzlichen Ausgabe einladen (ADR 0280): Regeln nur in
  `apps/ausgabe/einladung.py` (`kandidaten()` – nie Gesperrte, Verstorbene, Abgemeldete
  (`EinladungAbmeldung`), jede Adresse einmal; erst Entwurf mit Vorschau, dann `starten()`; Versand
  in Portionen über `faellige_senden()`, hält nach drei Fehlern an), Deutsch + Sprache des Kunden aus
  `apps/ausgabe/einladung_texte/<code>.json` – neue Texte in allen Dateien; Recht `ausgabe.einladen`.
  Eigener Text im Entwurf (`Einladung.eigener_text`, nur über `text_setzen()`/`text_pruefen()` – feste
  Platzhalter `PLATZHALTER`), gespeicherte `EinladungFassung`; zweite Sprache nur aus
  `Einladung.uebersetzungen` (`einladung.uebersetzen()` auf Knopfdruck, ADR 0082), sonst die festen
  Sätze dieser Sprache – ein geänderter Text verliert seine Übersetzungen.
  Merkmale (Ja/Nein-Zusatzfelder am Einlass und auf dem Ausweis) in `apps/kunden/merkmale.py`,
  mitgelieferte in `FESTE_MERKMALE` (ADR 0071).
  Sammel-Verlängerung der Ausweise: Regeln in `apps/kunden/verlaengerung.py`, Bedingungen in
  `KundenEinstellungen.verlaengern_*`, Anliegen der `Nachricht` in `apps/core/auswahl.py` (ADR 0068).
  Krankmeldung eines Kunden: `Notiz` mit `krank_von/bis/grund`, Logik in `apps/kunden/krankmeldung.py`,
  zuschaltbar, auch rückwirkend; bleibt nach dem Ende stehen und wird erst gelöscht, wenn der Kunde
  wieder abgeholt hat – nie wegen des Endes (ADR 0075).
  `Abholung.save()` setzt eine fehlende Ausgabestelle aus der Kundengruppe des Haushalts
  (`stelle_der_gruppe()`); `bulk_create` umgeht das, dort selbst setzen (wie `importieren._abholung`).
  Für einen früheren Tag zählt die Gruppe von damals (`gruppen.stelle_am()` aus `Gruppenzeit`,
  im Import `stelle_aus()`), nie die Stelle, zu der der Kunde erst später gewechselt ist.
  Liste aller Notizen (Filter, Export, Löschen in den Papierkorb; Recht `kunden.notizen_loeschen`) in
  `apps/kunden/views_notizen.py`, aller Anmerkungen in `views_anmerkungen.py` (ADR 0143; dort auch „Angehakte in Notizen
  umwandeln“, `umwandeln()` – verschiebt, deshalb ohne Papierkorb); „Angehakte
  löschen“ über `static/js/liste_loeschen.js`.
  Geplantes neues Maximum einer Kundengruppe (ADR 0174): `maximum_neu`/`maximum_ab`, am Tag
  übernimmt `verlegung.maxima_anwenden()`; sonst überall `maximum`, nur wer vorausschaut (Vorschau
  der Wochenübersicht) nimmt `maximum_am(datum)`.
  Wechselwunsch eines Kunden („Will wechseln“ bei den Notizen, ADR 0173): `Wechselwunsch` an der
  Kundennummer, Regeln nur in `apps/kunden/wechsel.py` (`moeglichkeiten()`, `eintragen()` – prüft
  die Erreichbarkeit, `genehmigen()`/`ablehnen()` mit Mail an den Kunden), Ansichten in
  `views_wechsel.py`; entscheiden nur mit dem Recht `kunden.wechsel_entscheiden`.
  Platz per E-Mail anbieten (ADR 0175): `wechsel.anbieten()` – Link mit Zufallsschlüssel (nur die
  Prüfsumme wird gespeichert), öffentliche Seite `kunden:wechsel_angebot` zeigt nur das Angebot,
  bestätigt wird erst per Knopf; „Ja“ = `angebot_beantworten()` → `genehmigen()`; laufende
  Angebote reservieren den Platz (`gruppen.reservierte_zugaenge()`). Immer Deutsch, darunter die
  Sprache des Kunden: Texte in `apps/kunden/wechsel_texte/<code>.json` – neue Texte in allen Dateien.
  Vor dem Senden immer die Vorschau (`angebot_vorschau()`); nur freie Plätze (`angebot_pruefen()`).
  Hat die Ausgabestelle der gewählten Gruppe gerade geschlossen, ist „Wechsel ab“ mit dem letzten Tag der
  Schließzeit vorbelegt (`wechsel.geschlossen_bis()`, in der Seite `static/js/wechsel_schliesszeit.js` mit Hinweis; änderbar).
  Die Mail nennt die Anschrift der Ausgabestelle und verlinkt den Weg von der Wohnung des Kunden
  dorthin (`wechsel.ort_der_gruppe()`, nur Links über `apps.core.karten`).
  Von der Tafel aus (Kundenseite, Art `tafel`): `von_uns_anbieten()`, volle Gruppe nur `vormerken()`.
  Ablehnen nach unbeantwortet abgelaufenem Angebot (`wechsel.keine_antwort()`): Notiz „Kein Wechsel, da Kunde auf
  Mail nicht reagiert hat.“; frühere Notizen des Vorgangs gehen 14 Tage nach der Entscheidung auch ohne Besuch.
  Auf der Kundenseite unter „Angaben“: `wechsel.angebot_am_kunden()` (läuft / bis 14 Tage nach
  Antwort oder Ablauf); Zusage auf anderem Weg trägt die Verwaltung über
  `angebot_zusage_eintragen()` ein (Recht `kunden.wechsel_entscheiden`).
  „Genehmigen“ fragt den Kunden (ADR 0182): `genehmigen_und_fragen()` – derselbe Link wie beim
  Angebot (`Wechselwunsch.angebot_genehmigt`), umgezogen wird erst mit seinem „Ja“; ohne
  E-Mail-Adresse oder mit „Ohne Bestätigung genehmigen“ gleich (`genehmigen()`). Die schon
  angebotene Gruppe steht dafür immer zur Wahl und ist vorgewählt (`ziele()`, `vorwahl()`) – die
  eigene Reservierung macht sie sonst voll. Gilt der Wechsel,
  meldet `an_stelle.ausweis_melden()` den neuen Ausweis (bei späterem Datum am Stichtag über
  `GeplanterWechsel.ausweis_melden`).
  Status nach Sperre und Ausweis (ADR 0176): `apps/kunden/status.py` – laufende `Sperre` → „gesperrt“
  (geht vor), Ausweis abgelaufen → „pausiert“, sonst „aktiv“; nur für Aktive und vom Programm
  Umgestellte (`Haushalt.status_automatisch`), Schalter
  `KundenEinstellungen.status_nach_ausweis` (Vorgabe aus); `Haushalt.save()` führt `status_seit`.
  Status „verstorben“: zählt wie „beendet“ nicht mit (`Haushalt.NICHT_MEHR` statt nur BEENDET
  ausschließen), nach `verstorben_loeschen_monate` in den Papierkorb.
  Kunden herausnehmen (ADR 0177): `apps/kunden/herausnehmen.py` – Knopf auf der Kundenseite nur mit
  `kunden.herausnehmen` und wenn `faellig()` (wie die Liste „Lange nicht gekommen“,
  `KundenEinstellungen.herausnehmen_nach_tagen`); Ausweis bis gestern + `Sperre(herausnahme=True,
  ausweis_vorher=…)`, `zuruecknehmen()` stellt das Datum wieder her.
  Einkommensart vieler Haushalte auf einmal ändern (nach Alter der Hauptperson, erst ansehen, dann
  ändern, in Portionen) in `apps/kunden/views_einkommensart.py` (ADR 0146).
  Notizen an die Ausgabestelle (`Notiz.an_stelle`, Startseite, Antwort beim Ausweisdruck) in
  `apps/kunden/an_stelle.py`; die Antwort „Neuer Ausweis ist gedruckt“ bekommt `Notiz.loeschen_am`
  (`KundenEinstellungen.ausweis_notiz_tage`, Vorgabe 14) und geht dann still in den Papierkorb; feste Notiz-Vorlagen zu `FESTE_ANLIEGEN` (ADR 0070).
  Jeder Druck gemeldeter Ausweise lässt sich als Ganzes zurücknehmen (`Ausweisdruck`,
  `an_stelle.letzte_drucke()`/`druck_zuruecknehmen()`, Abschnitt „Zuletzt gedruckte Ausweise“ auf der
  Nachrichtenseite – ohne Nachfrage; ADR 0167, 0180). Schwerbehinderte (Ausweis mit Rollstuhl-Symbol,
  `merkmale.mit_rollstuhl_ausweis()`) getrennt: `?gemeldet=1&sb=ohne|nur`, der Rest bleibt offen.
  Nachricht einer Ausgabestelle an die Verwaltung ohne Kunden (`StellenNachricht`, Startseite,
  Mail über die Benachrichtigung `nachricht_verwaltung`, Antwort auf der Startseite der Stelle) in
  `apps/kunden/an_verwaltung.py` (ADR 0140).
  Post der Verwaltung an Ausgabestellen (`Rundschreiben`/`PostEmpfang`, Eule in der Kopfzeile über
  `templates/kunden/_eulenpost.html` und `static/js/eulenpost.js`) in `apps/kunden/eulenpost.py` (ADR 0142).
  Alles zur Post steht im Hauptbereich „Post und Formulare“ (ADR 0216, ADR 0267; dort auch Serienbriefe und Formulare): Ausgabestellen antworten an der Post
  (`eulenpost.antworten()` → `StellenNachricht.rundschreiben`), die Verwaltung liest alles unter
  „Post an uns“ (`views_post.eingang`, `an_verwaltung.eingang()`); „Kunden → Nachrichten der
  Ausgabestellen“ zeigt nur Nachrichten zu Kunden. Die Post an die Ausgabestellen hat eine Seite
  (`views_post.postfach`, ADR 0226): mit `kunden.nachrichten` „Post von uns“ (schreiben, alles
  Gesendete), sonst „Post der Verwaltung“ der eigenen Stelle; Filter und Sortierung nur über
  `eulenpost.Filter` (`gesendet()`, `postfach()`).
  Formulare zum Ausdrucken (ADR 0267): `apps/core/formulare.py` (`FORMULARE`, je `Formular` ein PDF
  aus `erzeugen()`, nie Personendaten), Seite `views_formulare.liste` unter „Post und Formulare →
  Formulare“; Recht `formulare.drucken`, einzelne Formulare zusätzlich `Formular.recht`. Eigene
  hochgeladene Formulare (ADR 0268): `FormularDatei` (verschlüsselt über `privatdateien`), wer sie
  bekommt nur über `formulare.darf_datei()` (angehakte Rollen), pflegen mit `formulare.verwalten`.
- Statische Dateien laufen im Betrieb über `ManifestStaticFilesStorage` (Dateinamen mit
  Prüfsumme), weil Caddy sie einen Tag zwischenspeichern lässt. Tests nutzen die einfache
  Ablage.
- Zugriffsschutz nur über Rechte, nie Rollennamen (ADR 0033): Ansichten mit
  `@rollen.recht_erforderlich("kunden.liste")`, im Code `rollen.hat_recht(...)`, in Templates
  `{% if "kunden.kontakt" in rechte %}`. Katalog und Vorgaben der mitgelieferten Rollen in
  `apps/konten/rechte.py`; neue Rechte dort ergänzen und per Datenmigration bestehenden Rollen
  geben. Rolle Admin hat immer alle Rechte. In Tests: Fixture `recht_geben`.
  Mitgelieferte Rollen „Ausgabestelle“ (Konten der Ausgabestellen und wer am Einlass arbeitet:
  Einlass, Kasse, Kunden) und „Verteilung“ (wer Lebensmittel verteilt: nur Dienstplan) sind
  getrennt (ADR 0217, `rollen.AUSGABESTELLE`/`rollen.VERTEILUNG`); hießen zusammen „Ausgabe“.
  Umgekehrte Sicht „Wer darf was?“ (je Recht die Rollen und Personen): `views_rollen.wer_darf_was()`.
  `tests/test_zugriffsschutz.py` prüft alle Adressen (ADR 0065): öffentliche Seiten und Seiten
  für alle Angemeldeten dort eintragen; Rechte immer vor der Suche nach dem Datensatz prüfen.
- Anschrift in Google Maps (Kundenseite und Antragsseite: ein Knopf „Karte“ = Route von der
  Tafel, ohne deren Anschrift nur die Anschrift selbst; Baustein `includes/karte_knopf.html`): nur Links über
  `apps/core/karten.py` (`zeigen()`, `route()` ab der Anschrift aus den Tafel-Einstellungen), kein
  API-Schlüssel, nichts eingebettet; nur mit `kunden.kontakt`.
- Einzelne Haushalte nur über `apps.kunden.zugang.haushalt(request.user, kundennummer)` laden
  (prüft die Zuordnung zu Ausgabestellen, ADR 0034); Listen mit `zugang.filtern()`.
- Rücknahmen (Abholung, Zahlung, Teilnahme) nur über `apps/ausgabe/korrekturen.py`
  (`zuruecknehmen()`, Korrekturwünsche, ADR 0035).
- App `statistik` (ADR 0036): Abfragen in `auswertung.py`, Verbandsstatistik in `verband.py`
  (ADR 0081, Stichmonat mit Vorjahresvergleich), SVG-Diagramme in `diagramme.py`
  (feste Farbreihenfolge `reihe-0…7` in bintafeln.css, Texte immer `escape()`), jeder Abschnitt
  auch als Tabelle und CSV.
- Löschen in der Oberfläche nur über `apps.core.papierkorb.loeschen(...)` (Papierkorb, ADR 0073;
  `recht=` wer wiederherstellen darf, `kundennummer=` bei Kundendaten), nie direkt `delete()`;
  verschlüsselte Datei im Modell als `PRIVATDATEI = (ordner, feld)`. Löschfristen löschen direkt;
  Ausnahme Notizen: auch automatisch über `kunden.models.notizen_in_papierkorb()`, `still=True`
  (zählt nicht als neu im Menü).
- Datensicherung in der Oberfläche: `apps/core/datensicherung.py` (Export mit Passwort,
  `lesen()`, `vorschau()`, `zuruecklesen(ersetzen=False)` löscht nie; ADR 0037). Neue Modelle
  landen automatisch im passenden Bereich (`modelle()`); vorübergehende Daten in `AUSGENOMMEN`.
  Signale auf `post_save` müssen `raw` beachten.
- Betriebsanleitung für die Betreuung und Übergabe einer Installation (ADR 0213):
  `docs/betriebsanleitung.md` (Teil A, einfache Auszeichnung: „# Kapitel“, Absätze, „- “, „1. “,
  vier Leerzeichen = Befehl) – **bei Änderungen an Installation, Betrieb, Sicherung, Update, Bank,
  Home Assistant oder den Menüwegen im selben PR mitpflegen**. PDF über `apps/core/anleitung.py`
  (`pdf()`), Teil B (diese Installation) aus `installation()` und dem Hook `Modul.anleitung` – nie
  Passwörter, PINs, Schlüssel, Anmeldenamen; Teil C `UebergabeNotiz` (Text verschlüsselt). Rechte
  `system.anleitung` (lesen) und `system.uebergabe` (pflegen).
- Handbuch im Programm (ADR 0038): Kapitel in `apps/core/hilfe.py` (mit Rechten) und
  `templates/hilfe/<kennung>.html`. **Neue oder geänderte Funktionen aktualisieren das passende
  Kapitel im selben PR** (wie README); `tests/test_hilfe.py` prüft Vollständigkeit.
  Bilder im Handbuch: `{% load handbuch %}{% hilfe_bild "name" "① … ② …" %}`, erzeugt nur
  mit erfundenen Daten in `tests/e2e/test_hilfe_bilder*.py` (Werkzeug `hilfe_bilder.py`,
  Pfeile/Rahmen über `Marke`, Fixture `muster`; neue Seiten mit Oberfläche bekommen ein Bild);
  ändert sich eine abgebildete Seite, Bilder mit `BINTAFELN_HILFE_BILDER=1` neu erzeugen.
- Listen sind von selbst sortier- und durchsuchbar (ADR 0285): `static/js/listen_selbst.js` macht die
  Spaltenköpfe jeder geeigneten `table.tabelle` zu Sortier-Knöpfen (`sortieren.js`) und setzt ab zehn
  Zeilen ein Suchfeld darüber (`tabellen_suche.js`, von Hand: `<input data-tabellen-suche="<id>">`).
  Ausgenommen von selbst: Server-Sortierung/Blättern, Eingabefelder in den Zeilen, `data-reihenfolge`,
  verbundene Zellen, Summenzeilen; sonst `data-ohne-sortieren` bzw. `data-ohne-suche` am Bereich.
  Die gewählte Sortierung und der Suchtext bleiben je Seite und Tabelle im Browser gemerkt
  (localStorage `bintafeln-sort-…`/`bintafeln-suche-…`). Geblätterte Listen bekommen `{% sortkopf %}` und Suche am Server. Sortierwert, der nicht im Text
  steht, als `data-wert` an die Zelle.
- Bereiche, die sich von selbst erneuern (`hx-trigger="every …"`), tauscht `static/js/ruhig.js` nur aus,
  wenn die Antwort des Servers anders ist als die vorige (sonst blitzt die Seite); die Antwort darf
  deshalb nichts enthalten, das sich ohne Anlass ändert (laufende Sekunden, Zufallswerte).
- Suchfelder in Listen suchen beim Tippen: Feld mit `{% live_suche %}` (ab 2 Zeichen, htmx),
  Treffer der Seite in `<div id="ergebnis">`; nur dieser Bereich wird ausgetauscht.
  Jedes Filterformular bekommt `{% filter_zuruecksetzen %}` (Knopf „Zurücksetzen“; Angaben, die
  bleiben sollen, als Argumente, z. B. `"sort"`).
  Filterzeilen (`form.filter-kompakt`) stehen am PC und Tablet in einer Zeile: Auswahlfelder nur so
  breit wie nötig, höchstens `clamp(5rem, 9vw, 11rem)` mit „…“, aufgeklappt ganz lesbar
  (`tests/e2e/test_filterzeile_einzeilig.py`); keine festen Breiten an einzelne Filterfelder hängen.
  Listen, aus denen man Einträge öffnet, merken Filter, Suche und Sortierung am Konto:
  `listen.filter_merken(request, liste, parameter)` am Anfang der Ansicht (Rückgabe ausliefern,
  wenn nicht `None`); Jahres- und Datumsfilter nicht merken (Ausnahme: das Jahr unter
  „Bescheinigungen verschicken“ bleibt, bis man ein anderes wählt).
- Listen am Handy: unter 40rem zeigt jede `table.tabelle` ihre Zeilen als Karten mit der
  Spaltenüberschrift vor jedem Wert (`data-titel`); fehlt sie, trägt `static/js/tabellen_titel.js` sie
  aus dem Tabellenkopf nach. Jede Liste braucht deshalb einen `<thead>`.
- Reihenfolge in Zeilentabellen ohne Zahlenfeld (ADR 0223): `<tbody data-reihenfolge>`, das Feld
  `…reihenfolge` je Zeile ersetzt `static/js/reihenfolge.js` durch Griff ⠿ und ↑/↓ und nummeriert
  nach jedem Verschieben neu (Spalte mit `class="reihenfolge-spalte"`; mit `data-autosave` sofort gespeichert,
  `reihenfolge.js` löst dafür „input“ und „change“ aus). Neue Listen so anschließen.
  Listen, deren Einträge auf eigenen Seiten bearbeitet werden (ADR 0224): Liste in `AppConfig.ready`
  mit `apps.core.reihenfolge.registrieren(kennung, modell, recht)` anmelden, `<tbody data-reihenfolge
  data-reihenfolge-adresse="{% url 'core:reihenfolge' kennung %}">`, Zeilen mit `data-pk` und Zelle
  `.reihenfolge-platz`; speichert sofort. Die Reihenfolge gehört dann nicht ins Formular – neue
  Einträge kommen von selbst ans Ende. Listen mit `annotate(Count…)` brauchen ein ausdrückliches
  `order_by`, die Sortierung des Modells gilt dort nicht.
- Abschnitte im `.statistik-raster` stehen ohne Löcher (`static/js/raster_dicht.js`: feine Rasterzeilen,
  jede Karte so viele, wie sie hoch ist); Karten dort nie mit fester Höhe oder eigenem `grid-row`.
- Kacheln und Abschnitte einer Seite je Person anordnen (Statistik, Spendenentwicklung, Statistik
  der Touren; ADR 0225): `apps/core/anordnung.py` (Seite in `AppConfig.ready` mit `seite()` anmelden,
  in der Ansicht `ordnen()`), Behälter `data-anordnen="{% url 'core:anordnung' seite %}"`, Einträge
  mit `data-anordnen-id` und Griff `.anordnen-griff` (`static/js/anordnen.js`), Hinweis mit
  „Anordnung zurücksetzen“ über `includes/anordnen_hinweis.html`; gespeichert in
  `Benutzer.listen_spalten_aus` unter `anordnung:<seite>`.
- Spaltenbreite in Listen per Ziehen: `static/js/spaltenbreite.js` (alle Tabellen in
  `.tabelle-rahmen`, Breiten je Liste im localStorage `bintafeln-breite-…`, Knopf zum Zurücksetzen).
- Lange Mehrfachauswahlen als aufklappbares Menü: Widget `Mehrfachauswahl` (`apps/core/forms.py`,
  `static/js/mehrfachauswahl.js`, Suchfeld ab 8 Einträgen); Felder nur bei passender Auswahl
  zeigen mit `data-zeigen-bei="feld=wert1 wert2"` (`static/js/zeigen_bei.js`).
- Datumsfelder immer TT.MM.JJJJ: im Formular `DatumEingabe` (`apps/konten/forms.py`); ein
  einfaches `<input type="date">` stellt `static/js/datum.js` selbst um (Textfeld TT.MM.JJJJ, das
  versteckte Feld mit dem Namen schickt weiter JJJJ-MM-TT). Öffentliche Seiten binden `datum.js` ein.
  Getipptes großzügig lesen (ADR 0198): `apps/core/datumstext.py` (`lesen()`, `deutsch()`, auch in
  `DatumEingabe.value_from_datadict`) und dieselbe Regel in `datum.js` (`ausDeutsch()`, beim Verlassen).
- Erklärung an Knöpfen (ADR 0283): Jeder Knopf mit gewichtiger Wirkung (senden, ausstellen, löschen,
  stornieren, vieles auf einmal ändern) bekommt `data-erklaerung="…"` – ein bis zwei Sätze, was beim
  Drücken geschieht, ob Rückfrage oder Vorschau kommt und ob es sich zurücknehmen lässt; nur
  schreiben, was der Code wirklich tut. `static/js/erklaerung.js` zeigt die Sprechblase (Maus,
  Tastatur; am Tablet ein „?“ daneben), per Skript erzeugte Knöpfe rufen `window.erklaerungen()`.
  Kein `title` dafür; gewöhnliche Knöpfe (Suchen, Speichern, Zurück) bleiben ohne.
- Am Tablet und Handy lädt Herunterziehen und Loslassen jede Seite neu (`static/js/ziehen.js`, für den
  Vollbildmodus ohne Neuladen-Knopf); nicht bei ungespeicherten Eingaben in einem POST-Formular ohne
  `data-autosave`, nicht in Dialogen, auf der Unterschrift oder in Bereichen mit `data-ohne-ziehen`.
- Nach dem Absenden eines Formulars an dieselbe Seite bleibt die Position (`static/js/position.js`);
  Knöpfe, deren Ergebnis weiter unten erscheint (Vorschau, Prüfen), bekommen `data-ziel="<id>"`.
  PDFs in einem neuen Fenster öffnen per Link oder GET-Formular mit `target="_blank"`
  (`static/js/neues_fenster.js` öffnet es per `window.open`); in der iPad-App vom Home-Bildschirm
  käme man aus einem per POST geöffneten PDF nicht zurück. POST-Formulare mit `formtarget="_blank"`
  bekommen deshalb `@im_fenster` aus `apps.core.pdf` (äußerster Decorator): in der App geht das
  Formular im Hintergrund ab, die Eingaben kommen für einen Aufruf in die Sitzung, ein Dialog
  bietet „PDF öffnen“ als Link an.
- Einstellungsseiten speichern sofort: Formular mit `data-autosave` (`static/js/autosave.js`,
  ADR 0076); die Ansicht leitet nach Erfolg weiter und zeigt Fehler wie gewohnt am Feld.
  Große Formulare (viele Zeilen) gehen ohne `keepalive` ab – der Browser lässt solche Anfragen nur
  bis 64 KB zu (`klein()`; `tests/e2e/test_autosave_gross.py`).
  Ebenso Seiten, die einen vorhandenen Datensatz bearbeiten (ADR 0145): `data-autosave` nur mit
  `pk`, beim Neuanlegen bleibt der Knopf und heißt „Anlegen“ (Ausnahme neue Adresse:
  `data-autosave-neu="Hinweistext"` – der Datensatz entsteht mit dem ersten gültigen Speichern, die
  Ansicht leitet bei `X-Requested-With` auf die Bearbeiten-Seite, die Seite bleibt stehen); Felder, die halb getippt Schaden
  anrichten (Kundennummer), bekommen `data-autosave-spaet`; ändert das Speichern die Adresse der
  Seite, `data-autosave-folgen`. Knöpfe mit eigener Aktion und Löschen bleiben Knöpfe;
  stehen sie im selben Formular (Vorschau), bekommt der Speichern-Knopf `data-autosave-knopf`.
  Zeilentabellen (Formsets) auf solchen Seiten: `<tbody id="…" data-autosave-zeilen>`, sonst legt
  das nächste Speichern neue Zeilen doppelt an.
- Menü links: Einträge je Rolle in `apps/core/menue.py` (neue Seiten dort eintragen statt
  Links in die Seiten zu setzen). Einstellungen stehen bei ihrem Bereich (ADR 0218): als
  Gruppe in `gruppen_einstellungen` bzw. vom Modul als "Einstellungen/<Hauptbereich>" eingetragen,
  werden sie dessen letzter, zugeklappter Abschnitt „Einstellungen“ (`menue.BEREICH_DER_GRUPPE` für
  abweichende Namen); die des Teams (Rollen und Rechte,
  Fristen, Arbeitszeit) unter „Verein → Einstellungen“; unter dem Hauptbereich
  „Einstellungen“ bleibt nur Tafel, Monitore, Protokolle, Systemsteuerung; alles zu Mails
  (E-Mail, Mail-Empfänger, Gesendete Mails) unter „Post und Formulare → Einstellungen“. Jede Adresse
  nur einmal (`tests/test_menue.py`). Klick-Folgen in Texten immer vollständig, wie man sie
  klickt: „Verein → Einstellungen → Adresskategorien“, nie „Einstellungen → Adresskategorien“
  (derselbe Test prüft Vorlagen, Handbuch und Meldungen gegen das Menü); das laufende Verwalten der Ausgabe (Sonderaktionen,
  Korrekturwünsche) steht direkt unter „Ausgabestelle“, nicht im Abschnitt „Einstellungen“; Dienstpläne und alles zu den Touren im
  gemeinsamen Hauptbereich „Dienstpläne und Touren“ (ADR 0282, `menue.DIENSTE`): oben ohne Überschrift
  „Meine Einsätze“, „Plan Verteilung“, „Plan Fahrdienst“, darunter der Abschnitt „Touren“.
  Reihenfolge der Hauptbereiche: `menue.HAUPT_FOLGE` (Ausgabestelle, Kunden, Finanzen, Verein,
  Kalender, Dienstpläne und Touren, Gebäude, Statistik und Listen, Anträge und Warteliste); weitere
  Bereiche der Module folgen dahinter, „Post und Formulare“ steht immer zuletzt vor „Einstellungen“.
  Eine Zwischenüberschrift darf in Klick-Folgen fehlen („Dienstpläne und Touren → Touren heute“).
  Ein Modul kann einen eigenen Hauptbereich mitbringen (mit
  `Modul.menue_unten` unter „Einstellungen“, so „Tickets“). Abschnitt „Touren“
  mit allem zur Tourenplanung, auch „Einrichten“ (Warengruppen, Fahrzeuge, Zentrale – Recht
  `touren.planen`, `views_lieferscheine.einrichten`); unter „Dienstpläne und Touren → Einstellungen“ steht nur, was
  der Admin entscheidet (Mailversand, Kartenschlüssel, ECO, Aufbewahrung).
  Abschnitte unter „Verein“ in fester Reihenfolge (`menue.VEREIN_FOLGE`). Alles mit Geld steht im
  eigenen Hauptbereich „Finanzen“ (ADR 0208, `menue.FINANZEN_FOLGE`): „Konten“ (Kontoumsätze,
  Personalkosten, Lastschriften – vom Modul `bank`) und „Spenden“; die Einstellungen dazu unter
  „Finanzen → Einstellungen“. Kasse und Abrechnung der Ausgabestellen bleiben bei der Ausgabe,
  Mitglieder unter „Verein“. Handbuch-Kapitel eines Moduls in einem festen Teil: `Modul.hilfe_teil`.
  Werkseinstellungen eines Kontos: `verwaltung.werkseinstellungen()`; `Benutzer.ansicht_stand`
  lässt den Browser gemerkte Ansichten (localStorage `bintafeln-*`) vergessen.
- Bankverbindung, Lastschriftmandat und Spenden-Abo einer Adresse (ADR 0190): eigenes Modell
  `adressen.Bankverbindung` (1:1, `Adresse.bank`), sehen und ändern nur mit dem Recht
  `adressen.bankdaten` (Seite `adressen:bankdaten`); IBAN immer über `iban_normal()` vergleichen.
  Wann ein Spenden-Abo das nächste Mal eingezogen wird, sagt nur `Bankverbindung.naechster_einzug()`
  (Feld `abo_naechster_einzug`, sonst Rhythmus `ABO_MONATE`); weiter rückt es `einzug_weiter()`.
  Anreden im Adressbuch aus `auswahl.ANREDEN_ADRESSE` (mit „Eheleute“, „Familie“ – eine Adresse,
  eine Bestätigung). Zweite Person an derselben Adresse (ADR 0203): `anrede2`/`vorname2`/
  `nachname2`/`zweite_zuerst`; den gemeinsamen Namen bilden nur `Adresse.personen`,
  `personenname` und `anschrift_zeilen` – nie Vor- und Nachname selbst zusammensetzen. Doppelte Adressen zusammenführen (ADR 0202): nur über
  `apps/adressen/zusammenfuehren.py` (`hindernisse()`, `unterschiede()`, `doppelte_spenden()`,
  `zusammenfuehren()` – hängt alles über `Adresse._meta.related_objects` um, die anderen in den
  Papierkorb); ein neues Modell mit 1:1-Verweis auf `Adresse` ist dort von selbst ein Hindernis.
- Dauerspender (ADR 0272): Was ein Spenden-Abo in einem Monat ist, sagt nur
  `Bankverbindung.abos_im_monat()` (je Rhythmus eines, `abo_im_monat()` = das häufigste) – zuerst die
  `AboAbschnitt` einer eingelesenen Liste (auch „kein Abo“), sonst das Abo zwischen
  `abo_erste_zahlung` und `abo_letzte_zahlung`; Listen mit `abos.im_monat()` (so auch
  `sammel.abos()`): je Abo eine Zeile, angehakt über `b.wahl`, nie über `pk`. Von Hand gepflegt wird
  nur das eine Abo an der Bankverbindung, weitere kommen nur aus den Listen (`abos.weitere()`). Excel-Listen einlesen nur über `apps/adressen/abos.py`
  (`lesen()`, `zuordnen()`, `uebernehmen()` – ersetzt nur den Zeitraum der Liste, die Angaben am Abo
  setzt nur die jüngste Liste, nie Adressen anlegen); Seiten in `views_abos.py`. Eingelesene
  Zeiträume in `AboZeitraum`: Wer dort keinen Abschnitt hat, hat kein Abo (so ist die Reihenfolge
  der Listen gleichgültig); Neuanfang über `abos.austragen()`.
- Adressnummern (ADR 0133): `Adresse.nummer` vergibt `Adresse.save()` über
  `adressen.models.naechste_adressnummer()` (Zähler `AdressEinstellungen`, Vorgabe 2000, überspringt
  gleich lautende Mitgliedsnummern); wer als Mitglied angelegt wird, setzt vorher
  `adresse.als_mitglied = True`. Angezeigt wird `Adresse.nummer_anzeige` (Mitgliedsnummer vor
  Adressnummer). Zwei Adresskategorien zu einer machen: `apps/adressen/kategorien.py`
  (`zusammenfuehren()` – die wegfallende in den Papierkorb; was bintafeln selbst setzt, `feste()`,
  kann nicht wegfallen). Doppelte Namen finden (Filter „Nur doppelte Namen“, `?doppelte=1`):
  `apps/adressen/doppelte.py` (`schluessel()` – Namenswörter sortiert, egal in welchem Feld;
  Organisationen nur bei gleicher Anschrift, `anschrift()` – Filialen sind keine Doppelten; nur
  finden, nie zusammenlegen).
- Mitarbeitende: Logik und Schutzregeln in `apps/konten/verwaltung.py` (nie löschen, nur
  sperren; ADR 0015). Liste in `apps/konten/views_mitarbeitende.py` (getrennte Namen, wählbare
  Spalten über `apps/core/listen.py`, Export über `apps/core/listenexport.py`, Suche). Das PDF
  einer Liste lässt ausgeblendete Spalten weg (`ausliefern(ohne_spalten=listen.pdf_ohne(…))`,
  ADR 0096), die CSV behält alle – neue Listen mit Spaltenauswahl ebenso anschließen.
  Leerspalten im PDF (eine oder zwei, zum Eintragen/Unterschreiben): zentral über
  `listenexport.leerspalten()`/`mit_leerspalten()`, Felder im Baustein `includes/leerspalten.html`.
  Listen, deren Zeilen an einer Adresse hängen (Mitglieder, Spenden), bieten deren Felder als
  Spalten an: `listen.ADRESS_SPALTEN`/`adress_spalten()` (nur mit `adressen.sehen`), Bausteine
  `includes/adress_spalten_kopf.html`/`…_zellen.html`; in der Vorgabe ausgeblendet über
  `listen.standard_aus()`.
  Reihenfolge der Spalten je Person (Team, Adressbuch, Mitglieder, Spenden): Pfeile unter
  „Spalten wählen“ (`static/js/spalten_folge.js`, Speichern über `listen.spalten_aus_post()`);
  Vorlagen kennzeichnen jede Zelle mit `{% spalte "schluessel" %}` und umschließen die Tabelle mit
  `{% spaltenfolge folge %}` (`listen.spalten_ordnen()`), `SPALTEN` steht in der Reihenfolge der
  Vorlage; das PDF folgt über `ausliefern(reihenfolge=listen.pdf_folge(…))`.
  Personalnummer (ADR 0116, ersetzt ADR 0101): `Stammdaten.personalnummer`, eigener Nummernkreis –
  unabhängig von den Mitgliedsnummern, dieselbe Zahl darf in beiden vorkommen. Automatisch aus
  `PersonalEinstellungen.naechste_personalnummer` über `verwaltung.naechste_personalnummer()` in
  `verwaltung.personalnummer_zuweisen()` (für jeden Mitarbeitenden, auch Mitglieder); von Hand
  gesetzte Nummern über `verwaltung.personalnummer_verbraucht()`. Anzeige in der
  Mitarbeitendenliste über `verwaltung.personennummer()` (immer die Personalnummer).
  `Benutzer.passwort_aendern` erzwingt über
  `PasswortAendernMiddleware` ein neues Passwort, bevor die Zwei-Faktor-Einrichtung kommt.
  Glückwunsch-Mail zum Geburtstag (ADR 0178): `apps/konten/geburtstagsmail.py` – Text aus der
  Serienbrief-Vorlage mit `Vorlage.verwendung` (Geburtstag / nachträglich), immer erst die Seite mit
  der fertigen, änderbaren Mail, nie ungesehen senden; `GeburtstagMail` merkt 30 Tage, wer schrieb. Vormerken (ADR 0179):
  `GeburtstagVormerkung` mit festem Text und Uhrzeit je Mail, `faellige_senden()` läuft im Befehl
  `benachrichtigungen_senden`, Meldung an die vormerkende Person über die Benachrichtigung
  `geburtstagsmail`.
  Geburtstagsbrief auf der Startseite (ADR 0170): `apps/konten/geburtstage.py` (`brief()`,
  `gesehen()`, `fristen_anwenden()`), eigener Glückwunsch für jede Person, zu allen mit dem Recht
  `mitarbeitende.geburtstagsbrief`; gemerkt je Konto in `GeburtstagGruss` (vorübergehend), Vorlage
  `konten/_geburtstagsbrief.html`, `static/js/geburtstagsbrief.js`, Schalter
  `TafelEinstellungen.geburtstagsbrief`.
  Stammdaten, Wiedervorlagen, Führerschein-Kopie und Löschfrist in `apps/konten/personal.py`
  (ADR 0017); Fotos verkleinert `privatdateien.speichern()` nach `FotoEinstellungen` (ADR 0064).
  App `personal` (Rolle Personal): Verträge, Abwesenheiten, Stunden; Rechenregeln
  in `apps/personal/berechnung.py` (ADR 0018). Wer Arbeitszeit erfasst, entscheidet nur
  `arbeitszeit.erfasst()` (`Benutzer.zeiterfassung` je Person vor `ArbeitszeitEinstellungen.aktiv`);
  ohne Erfassung kein Stundenkonto. Arbeitszeiterfassung (Stempeln, vergessenes
  Gehen, Überschneidungen) in `apps/personal/arbeitszeit.py`, Pausenabzug in
  `berechnung.arbeitstag()` (ADR 0020). Gestempelt wird nur von Hand oder am
  Aushang-Monitor – keine automatische Erfassung über Anmeldung oder Eingaben (ADR 0276, ersetzt
  ADR 0231 und 0239); wer nicht stempelt (`arbeitszeit.darf_stempeln()`), sieht weder Menüpunkt noch
  Handbuch-Kapitel (`hilfe._betrifft()`). Verschlüsselte Dateien nur über
  `apps.core.privatdateien`.
- App `antraege` (Modul 3, ADR 0024): öffentliches Formular `/antrag/<sprache>/` in
  `views_oeffentlich.py`, Bearbeitung in `views.py`, Fristen `models.fristen_anwenden()`.
  Antragsnummer `Antrag.laufnummer` (fortlaufend, Startwert in `AntragEinstellungen`).
  Aufnahme-Assistent: Logik in `aufnahme.py` (Dubletten, Gültigkeit, freie Gruppen,
  `uebernehmen()`), Schritte in `views_aufnahme.py` (ADR 0028). Import-Abgleich:
  `importieren.abgleich()`, `uebernehmen(..., behalten=…)`.
  Ähnliche Kunden sucht `aufnahme.kandidaten()`/`treffer()` über den Trigramm-Index
  `Person.such_name` (pg_trgm, ADR 0102), damit der Abgleich bei großem Kundenstamm nicht jeden mit
  jedem vergleicht; Namensnormalisierung in `apps/kunden/namen.py` (auch von `aufnahme.normal`
  genutzt). `such_name` wird abgeleitet (in `Person.save()` und im Import `_person()`), nie von Hand.
  Eigene Texte der Tafel (`AntragText`) dürfen HTML enthalten und laufen immer durch
  `apps.core.html.anzeigen()`/`bereinigen()` (nh3), nie ungefiltert mit `|safe`.
  Farbe der Tafel als CSS-Variablen über `templates/includes/farben.html`
  (`apps/core/farben.py`); in CSS nur `var(--akzent)` usw., keine festen Akzentfarben.
  Einzugsgebiet (PLZ/Orte, markieren oder sperren) in `apps/antraege/gebiet.py` (ADR 0083).
  Aufrufe aus dem Ausland (markieren oder sperren, ADR 0281) in `apps/antraege/herkunftsland.py`:
  Länderliste holt der Server selbst (`faellig_aktualisieren()`, in Tests `_laden` ersetzen), die
  Adresse der Besucher wird nie gespeichert, gezählt wird nur je Tag und Land; ohne Liste oder bei
  unbekanntem Land nie abweisen. Hinweistexte `ausland`/`ausland_inland` in allen Sprachdateien.
  KI-Übersetzung der eigenen Texte nur über `apps/antraege/uebersetzen.py` (ADR 0082; in Tests
  `uebersetzen._client` ersetzen). Der eine API-Schlüssel und der Stand aller Übersetzungen stehen
  unter „Einstellungen → Systemsteuerung → Übersetzungen“ (ADR 0290, `apps/core/uebersetzungen.py`):
  neue Stellen mit eigenen, übersetzbaren Texten dort in `bereiche()` aufnehmen bzw. als Modul über
  `Modul.uebersetzungen` melden; den Schlüssel ändert nur `KiSchluesselForm` (nie ohne das Häkchen).
  Texte je Sprache in `apps/antraege/uebersetzungen/<code>.json` (Grundlage `de.json`); neue
  Texte in **allen** Sprachdateien ergänzen, `tests/test_antraege.py` prüft Vollständigkeit
  und Platzhalter.
- Text aus anderen Programmen (Importe, ausgelesene PDFs) enthält Ligaturen und unsichtbare
  Zeichen, die im Druck als schwarzer Block erscheinen: `apps.core.zeichen.bereinigen()` beim
  Hereinkommen (`Adresse.save()`, PDF-Text) und als Netz beim Drucken (`pdf.text()`).
- PDFs nur über `apps.core.pdf` (`Pdf`-Rahmen, `pdf_antwort()` ohne Zwischenspeichern; ADR 0021).
  Druckansicht für Tablets im Kiosk-Modus (ADR 0141): `apps.core.druckansicht.DruckansichtMiddleware`
  zeigt PDFs als Seite mit Drucken/Mail/Zurück (Vorgabe für Ausgabestellen-Konten, sonst je Gerät
  per Cookie unter „Mein Konto“; `?_pdf=roh` liefert das PDF selbst). Mail an die angebotenen Adressen
  oder an eine frei eingetragene (`druckansicht.frei_erlaubt()` – jedes Konto, auch das einer Ausgabestelle). In der App vom Home-Bildschirm
  und auf diesen Geräten öffnet `static/js/pdf_fenster.js` PDFs nie in einem neuen Fenster, sondern
  über der Seite; „Drucken“ teilt das PDF über das Teilen-Menü des Geräts (Web Share).
  Auskunft Art. 15: `apps/kunden/auskunft.py` und `apps/konten/auskunft.py`, Kundenausweis
  `apps/kunden/ausweis.py` nach `AusweisVorlage` (ADR 0027; Kundennummer und Barcode Pflicht),
  Kassenbericht `kasse.bericht_pdf()`. Neue gespeicherte Daten zu Personen gehören auch in die
  Auskunft. In Tests liest die Fixture `pdf_text` den Text aus
  dem PDF.
- Mails nur über `apps.core.mail.senden()` (Mailserver aus der Datenbank, verständliche
  `MailFehler`; mit `art=` aus `mail.ARTEN`, bei Zugangsdaten `vertraulich=True` – jede Mail
  landet im Archiv `GesendeteMail`, Frist `MailEinstellungen.archiv_tage`, ADR 0124; auf Wunsch
  zusätzlich per IMAP im Ordner „Gesendet“ beim Anbieter, nie bei `vertraulich=True` (außer mit `ins_postfach=True`:
  Link eines Kunden wie das Angebot eines Platzes, kein Zugang zum Programm), Fehler nur
  als `GesendeteMail.ablage_fehler`, ADR 0277). Mails an Kunden im Rahmen der Tafel (Balken in ihrer Farbe mit Logo, Anschrift unten):
  `mail.gestaltet(inhalt, betreff)` → `(html, bilder)`, Vorlage `templates/mail/rahmen.html`, Logo eingebettet. Benachrichtigungen an Mitarbeitende nur über
  `apps.core.benachrichtigung.melden(art, an, …, schluessel)` (Häufigkeit je Person, Erledigtes
  entfällt über `Art.offen`; neue Arten in `KERN` bzw. `Modul.benachrichtigungen`; ADR 0086). Jede Mail
  steht auf der Seite „Mail-Empfänger“ (ADR 0125): neue `Art` mit `wann` und `an` oder – bei Mails
  an eine Gruppe – `wahl=Empfaengerwahl(...)` (Empfänger dann über `benachrichtigung.empfaenger()`, bei Vorgabe
  im Einzelfall `fest=False` und `benachrichtigung.an(kennung, vorgabe)`; ohne Häkchen bekommt niemand die Mail,
  nie eigene Auswahlfelder); andere Mails als `Mail` in `apps/core/mailuebersicht.py` bzw. `Modul.mails`. Geheimnisse in der Datenbank nur über `apps.core.geheimnis` verschlüsselt
  speichern (ADR 0016). In Tests landen Mails in `django.core.mail.outbox`.
- Push-Nachrichten aufs Handy nur über `apps/core/push.py` (Web Push mit `cryptography`, ein
  Schlüssel der Tafel in `PushEinstellungen`, ADR 0134, 0158): an Mitarbeitende mit
  `push.an_benutzer(konten, titel, text, link, kennung)`, nach dem Speichern über
  `push.nach_speichern(...)`; eingeschaltet wird je Gerät nur auf „Mein Konto“ (`PushAbo`,
  `static/js/push.js`, Service Worker `/push-sw.js`). In Tests `push._senden` und
  `push._im_hintergrund` ersetzen.
- Gemeinsamer Cache in der Datenbank (ADR 0093): `CACHES` = DatabaseCache, Tabelle `bintafeln_cache`
  (Migration `core/0022`); nötig, weil mehrere gunicorn-Prozesse laufen und ein prozesslokaler
  Cache Zähler nicht teilt und beim Update vergisst. Darauf bauen die Anmelde-Sperre
  (`apps/konten/anmeldesperre.py`, Fehlversuche je Benutzername und Dauer aus
  `AnmeldeEinstellungen`, Vorgabe 5 → 15 min; Admin hebt sie sofort auf, ADR 0120) und weitere Drosseln. In Tests
  LocMemCache (`settings_test.py`), der Datenbank-Cache ist mit einem eigenen Test abgedeckt.
- Freier Platz auf der Festplatte des Servers (ADR 0169): `apps/core/speicherplatz.py` (`stand()`,
  `melden()` – einmal je Stufe eine Mail über die Benachrichtigung `speicher_knapp`), Grenzen in
  `SpeicherWarnung`, Balken auf „Speicher und Fotos“, Hinweis auf der Startseite. In Tests
  `speicherplatz._platte` ersetzen.
- Passwort-Bedingungen unter dem Feld, beim Tippen grün: `apps/konten/passwort_regeln.py` (`anbringen()` im
  Formular; die Liste folgt `AUTH_PASSWORD_VALIDATORS`) und `static/js/passwort_regeln.js` – prüft nur im
  Browser, das Getippte geht nie an den Server. Neue Prüfung oder neues Passwortfeld dort anschließen.
- Zwei-Faktor: Logik in `apps/konten/zwei_faktor.py`, Durchsetzung in
  `apps.konten.middleware.ZweiFaktorMiddleware`. Selbst neu einrichten (neues Handy, ADR 0183):
  nur nach einem gültigen Code (`neu_freigeben()`), das alte Gerät gilt bis zur Bestätigung des neuen. In Tests Benutzer mit der Fixture `anmelden`
  anmelden (verifizierte Sitzung); ein bloßes `force_login` landet bei Pflicht-Rollen auf der
  Einrichtungsseite.
- Was bintafeln von selbst ändert (Löschfristen beim Aufruf der Startseite), läuft in
  `apps.core.automatik.automatisch()`: im Änderungsprotokoll ohne Person, „automatisch (Löschfrist)“;
  neue Fristen in `views.start` in diesen Block.
- Neue Modelle mit Personen- oder Stammdaten bei django-auditlog registrieren
  (`auditlog.register(...)`), Geheimnisse und Passwörter mit `exclude_fields` ausnehmen.
- Betriebsmodus: `BINTAFELN_DOMAIN` leer = Entwicklung (http), gesetzt = Produktion (TLS).
- Freiwillige Meldung im bintafeln-Verzeichnis (ADR 0089): `apps/core/verzeichnis.py` (Name,
  Kontakt, Version, Kennung – nie Personendaten), Empfang beim Herausgeber mit
  `BINTAFELN_VERZEICHNIS_EMPFANG`; in Tests `verzeichnis._senden` ersetzen.
- Betrieb auf dem Server über `./betrieb` (update, sichern, wiederherstellen, schluessel, status,
  bank – schaltet den Dienst `bank` ein: Schlüssel würfeln, `COMPOSE_PROFILES` ergänzen, starten).
  Erstinstallation mit einem Befehl: `installieren.sh` (holt das Repository, ruft `./betrieb
  installieren`: Server prüfen – Speicher, Ports, Domain –, Docker, `.env`, starten, warten).
  Installationsmedium für Laien (ADR 0296): `installationsmedium/` (USB-Stick-Abbild `bauen.sh`, VM-Abbilder
  `vm_bauen.sh`, `windows/` für `bintafeln-setup.exe`, erster Start `medium/erster-start.sh`) ruft nur `installieren.sh` auf; gebaut und unter dem
  festen Release `installationsmedium` abgelegt von `.github/workflows/installationsmedium.yml`, nicht je Version.
  Festplatte, Löschen und Passwort nie in `preseed.cfg` beantworten.
  Versionen `JJJJ.M.N` vergibt `.github/workflows/version.yml` nach jedem Merge, `update` bietet
  sie zur Auswahl an (auch ältere; dann Migrationen rückwärts, deshalb jede Migration
  umkehrbar halten), `bintafeln/version.py` liest die Datei VERSION (ADR 0023). Eine Migration,
  die ein Feld mit Verweis anlegt und in derselben Migration Zeilen ändert, beendet die
  Datenänderung mit `SET CONSTRAINTS ALL IMMEDIATE` (sonst „pending trigger events“, sobald Daten
  da sind) und bekommt einen Test mit vorhandenen Daten wie `tests/test_umbau_migration_bank.py`. Mehrere
  Installationen hinter `docker/gemeinsamer-proxy` über `docker/hinter-proxy.yml`, hinter einem
  fremden Proxy (z. B. Synology) über `docker/hinter-fremdem-proxy.yml` (ADR 0069); Demo-Betrieb
  mit `BINTAFELN_DEMO` und `apps/core/demo.py` (ADR 0022; erfundene Daten für alle Bereiche in
  `apps/core/demo_daten.py`, fester Startwert – neue Bereiche dort mit Beispielen füllen). Was Demo-Besucher nutzen
  könnten, um andere auszusperren, mit `nicht_in_demo` sperren.
  Die `.env` steckt verschlüsselt in jeder Sicherung (`einstellungen.env.age`, ADR 0295); beim Zurückspielen
  übernimmt `zurueckspielen` daraus nur `DJANGO_SECRET_KEY`, der Rest gehört zum Server.
  Sicherungsschlüssel im Browser (ADR 0297): `apps/core/sicherungsschluessel.py` – der private wird nie gespeichert, nur
  einmal angezeigt; eingetragen wird der öffentliche erst nach der Kontrollfrage über den Dienst `updater`
  (`update.dienst_schalten("schluessel", …, wert)` → `./betrieb schluessel age1…`), nie ein vorhandener ersetzt.
  Herunterladen: `sicherung.als_zip()` in Stücken, mit `bintafeln/arbeitsprozess.py` auch länger als `BINTAFELN_TIMEOUT`.
  Sicherungsskript im Dienst `backup`: `docker/backup/sicherung.sh`; es liest die
  Sicherungsaufträge (`SicherungsAuftrag`, ADR 0042) per psql aus der Datenbank und meldet den
  Stand zurück. Sicherungen vor einem Update (`befehl_sichern update`, Marke `.vor_update`) zählen
  für sich: nur die letzten zwei bleiben (`aufraeumen()`). Update aus der Oberfläche: `apps/core/update.py` tauscht nur Dateien mit dem
  Dienst `updater` (`docker/updater/updater.sh`) aus; bintafeln selbst bekommt nie Zugriff auf
  Docker (ADR 0043). Warnung bei wichtigen Updates (ADR 0084): `update.warnung()`, Stufe aus
  dem PR-Label (`sicherheit`, `wichtig`, `neue-funktion`) als `stufe=…` im Tag, später bekannte
  Lücken in `docs/sicherheitshinweise.txt`. **Beim Anlegen eines PR die passende Stufe als Label
  vorschlagen.**
- Notfall-Kopie auf einem zweiten Server (ADR 0270): `./betrieb spiegel ablage|einrichten|einlesen|aus|an`
  (`BINTAFELN_SPIEGEL`; `ablage` legt als root das SFTP-Konto an, das nur in seinen Ordner schreiben
  kann – nie ein vorhandenes Konto umstellen), nachts gestartet vom Dienst `updater` (sieht nur
  Projekt- und Heimatordner; Ankunftsordner und Schlüsseldatei hängt `spiegel_starten` eigens ein); statt der Ablage kann die Kopie
  die Sicherungen selbst von einer Fernablage holen – `spiegel einrichten --von-fernablage`, `spiegel_holen`,
  nur lesend, eigene Zugangsdatei `.spiegel-fernablage.conf`); im Programm nur
  `apps/core/spiegel.py` – `aktiv()` = diese Installation ist gerade Kopie und bleibt still. **Wer
  etwas Neues nach außen schickt oder abruft (Mail, Push, fremde Dienste, Hintergrundläufe), fragt
  dort `spiegel.aktiv()` ab.** Umstellen aus der Oberfläche nur über `spiegel.schalten()` (Seite
  `views_spiegel`, zweimal bestätigen), nie eine gewöhnliche Installation zur Kopie machen.
- Zuschaltbare Module (ADR 0049): eigene App mit `modul.py` (`apps.core.module.Modul`: Rechte,
  Vorgaben, Menü, Hilfe-Kapitel mit Vorlage in der App, Pfade, Bereich der Datensicherung),
  eingetragen in `settings.BINTAFELN_MODULE`; jede Tafel schaltet sie in den Tafel-Einstellungen
  ein. Kein modulspezifischer Code im Kern; ausgeschaltete Module sperrt die `ModulMiddleware`.
  Erstes Modul: `aufruf` (ADR 0050, Regeln in `apps/aufruf/ablauf.py`, Seiten aus dem
  bisherigen Aufrufsystem in `apps/aufruf/templates/aufruf/`, Geräte ohne Anmeldung nur über
  den Schlüssel im Link; Wartezeit aufs Handy unter `/warten/` in `apps/aufruf/handy.py`,
  Texte in `apps/aufruf/warten_texte/`, immer Deutsch plus zweite Sprache über `views_warten._zweite()`
  und die Vorlage `aufruf/_zwei.html`, ADR 0090; Push-Nachrichten an Kunden über
  `apps/aufruf/push.py` (wann wer was bekommt; Technik in `apps/core/push.py`), ausgelöst nach
  `ablauf.weiter()`/`starten()`, ADR 0134; wie oft Handy und Kiosk genutzt werden, zählt nur
  `apps/aufruf/nutzung.py` je Tag und Ausgabestelle (`Nutzungstag` – nie welcher Haushalt; Recht
  `aufruf.nutzung`, zunächst nur der Admin; Anteil nur gegen `nutzung.Abholende` – Ausgabestellen, die Handy bzw. Kiosk nutzen, ab dem ersten gezählten Tag), ADR 0274; aufgerufene Nummern für die Homepage der Tafel über
  `apps/aufruf/homepage.py` – eigener Schlüssel, liest nur, einbettbar nur von
  `AufrufEinstellungen.homepage_adresse`, ADR 0181; den Geräte-Schlüssel nie öffentlich verwenden; Kundenmonitor vorübergehend für eine andere Seite (`MonitorUebernahme`, Regeln nur in `apps/aufruf/uebernahme.py`, Inhalte über `Modul.monitorinhalte`, Knopf über `module.auf_monitor()`; nur mit `uebernahme.darf()` – Recht `aufruf.monitor_uebernehmen`, zunächst nur der Admin – und nach zwei Rückfragen, dass keine Ausgabe läuft; währenddessen sperrt `ablauf.starten()` den Aufruf), ADR 0269). `warteliste` (ADR 0051, Regeln in `apps/warteliste/ablauf.py`,
  `Wartestand` je Antrag – „Bescheid fehlt“ (orange, nie von selbst gestrichen oder eingeladen) → „Bescheid liegt vor“, Farbe nur über `Wartestand.zeilenfarbe` (als Filter „Farben ausblenden“ dieselbe Regel in `farbe_q()`); Mails deutsch + Sprache aus `sprachen.mail_sprachen()`, Texte je
  Sprache in `apps/warteliste/uebersetzungen/` bzw. `WartelisteText`). `wetter` (ADR 0053, Abruf bei Open-Meteo nur im Server in
  `apps/wetter/wetter.py`, in Tests `wetter._json` ersetzen). `wochenuebersicht` (ADR 0054,
  Rechnung in `apps/wochenuebersicht/auswertung.py`, PDF hoch/quer in `pdf.py`; holt ein
  Selbstabholer eine Zeit lang nicht ab: `SelbstabholerPause`, je Woche über
  `auswertung.pausen_der_woche()` – steht als „holt nicht ab“, zählt nicht mit; Vorschau auf
  kommende Wochen über `uebersicht(..., vorschau=Montag)`: geplante Umzüge, `schliesst_am` und
  Schließzeiten je Tag eingerechnet; eigene Listen `EigeneListe`: Querformat mit eigenem Namen und
  eigener Reihenfolge der Tage unter der kurzen Adresse `/liste/<kurz>/`, `auswertung.ordnen()` –
  Namen nie fest im Code). `abrechnung`
  (ADR 0060, Regeln in `apps/abrechnung/ablauf.py`, Einnahmen aus der Kasse, beim Einreichen
  festgehalten; Quittungen über `privatdateien`; eine Abrechnung umfasst 1–6 Monate,
  `Monatsabrechnung.bis`, passende Abrechnung zu einem Monat nur über `ablauf.holen()`/`im_monat()`;
  der Monat heißt in der Oberfläche MMJJ, z. B. 1126 – `ablauf.mmjj()`/`zeitraum_kurz()`, lesen mit
  `monat_aus_text()`, in Adressen bleibt 2026-11; Ausgaben ändern/löschen nur im Entwurf,
  `posten_aendern()`; was auf die Prüfung wartet: `ablauf.eingereichte()`). `listen` (ADR 0063, Katalog in
  `apps/listen/katalog.py`, Spalten mit Recht in `spalten.py`, Rechnen in `abfrage.py`). `links`
  (ADR 0057, Kacheln auf der Startseite; sichtbar für die an der Kachel angehakten Rollen,
  `Link.rollen`, leer = alle, Admin immer – ADR 0185, die Rollen wählt die Tafel, nie fest im Code). `fahrdienst` (ADR 0074,
  Regeln in `apps/fahrdienst/plan.py`, Plan aus fester Besetzung, Ausfall und Ersatz je Tag;
  gestrichene Touren als `Streichung` über `apps/fahrdienst/streichung.py` – kein Ausfall, die Mannschaft ist frei, ADR 0234;
  `Streichung.quelle` = kommt aus einer Schließzeit und wird von dort aufgehoben; Touren der nächsten 14 Tage mit weniger als zwei Personen: `plan.unterbesetzt()`, über `Modul.begruessung` auf der Startseite der Planenden).
  `dienstplan` (ADR 0077, wie Fahrdienst je Ausgabestelle und Ausgabetag, Regeln in
  `apps/dienstplan/plan.py`, `Helfer` mit oder ohne Konto). Telegram für beide: `apps/core/telegram.py`.
  `touren` (ADR 0147, Stationen der Abholtouren als eigene Liste `Station`, nicht das Adressbuch;
  Import nach `docs/importformat-touren.md` in `apps/touren/importieren.py` – Kennung entscheidet,
  nur mit dem eigenen Recht `touren.importieren` (zunächst nur der Admin, auch für Stationsfolgen);
  Marktliste/Lieferadressen im Exportformat der ECO-Plattform schreibt `listen_einlesen.py` vorher um,
  leere Zellen ändern nichts, nie löschen; Übertragen ins Adressbuch in
  `apps/touren/adressbuch.py` – Kategorie nach `TourenEinstellungen.kategorie_maerkte`/
  `kategorie_einrichtung`, danach Abgleich in beide Richtungen über Signale aus `apps.py`
  (`vor_speichern()`/`nach_speichern()`, nur die gerade geänderte Angabe, ADR 0184; bei
  Ausgabestellen dreiseitig: Ausgabestelle ↔ Station ↔ Adresse, `ausgabestellen.nach_speichern()` – der
  Name geht nie vom Adressbuch an die Ausgabestelle); Navigation nur als Link zu Google Maps über `Station.navigation`,
  kein API-Schlüssel, keine Karte. Ausgabestellen der Tafel sind automatisch Stationen (ADR 0171):
  `apps/touren/ausgabestellen.py` (`abgleichen()`, `Station.ausgabestelle`, Kennung `AS-…`); Name,
  Anschrift, Telefon, E-Mail kommen von dort und sind an der Station gesperrt, nie löschen.
  Schließzeiten anderer Stationen, z. B. belieferter Einrichtungen (ADR 0275): `StationsSchliesszeit`,
  Recht `touren.schliesszeiten`, Seiten in `views_schliessung.py` – `liste` ist die eine Seite aller Schließzeiten
  (ADR 0289: sehen mit einem der beiden Rechte, ändern nur den eigenen Abschnitt, zweimal im Menü mit je eigener Adresse, `schliesszeiten`/`schliesszeiten_stellen`, die Links tragen `?von=` weiter; „Schließzeit
  eintragen“ legt für eine Ausgabestelle die `Schliesszeit` des Kerns an); `schliessung.py` behandelt sie wie
  die der Ausgabestellen (`SchliessTour.zeit`). Ob eine Tour an einem Tag ausfällt, sagt nur
  `schliessung._soll()` – nur wenn an dem Tag alle belieferten Stellen zu sind; „Tour fällt aus“ allein streicht nicht, bis dahin entfällt nur der Halt (`ausfalltage()`, Anzeige `z["stand"]`), den Fahrerplan zieht nur
  `_plan_abgleichen()` nach. Abschnitt unter einer Pflege-Liste des Kerns: `Modul.liste_seite`; eine Pflege-Liste auf eigener Seite des Moduls: `Modul.liste_ersatz`.
  Unterwegs gemeldet („Geschlossen? Melden“ in der Tour): `schliessung.melden()`/`darf_melden()` –
  am Tag der Fahrt und bis `NACHTRAG_TAGE` danach; gilt mit dem Vorschlag je Tour (`vorschlag()`: bei
  Stationen immer „Nur dieser Halt entfällt“), aber nie am Tag der Meldung (`gemeldet_am`, `_gilt()`); nie für
  Ausgabestellen; mit `touren.schliesszeiten` stattdessen die ganze Maske, Rückweg zur Tour über
  `views_schliessung._aus_tour()`; Mail an die Fahrdienstleitung über die Benachrichtigung `touren_schliesszeit`.
  Abholtouren (ADR 0148): `touren.Tour` = Stationsfolge über
  `Halt`, `fahrdienst.Tour` bleibt der Personalplan; Regeln nur in `apps/touren/ablauf.py`
  (`faehrt_am()`, `halte()`, `besetzung()` – aus dem Fahrerplan, sonst `Tour.personen`; dieselbe
  Station darf mehrfach auf einer Tour stehen, `h.durchgang`/`h.besuche`, abgehakt wird je Besuch
  nur über `anfahrten.stand()`, ADR 0172; `routen()`
  höchstens zehn Stationen je Link; `senden()` über die Benachrichtigung `touren_tour`). Ansichten
  für unterwegs in `views_touren.py` zuerst fürs Handy bauen und in Handybreite prüfen.
  Stationen beim Planen suchen: `apps/touren/suche.py` (alle Angaben, ab drei Zeichen, Treffer als
  Baustein `touren/_stationen_treffer.html`); die kurzfristige Tour entsteht in einer Maske
  (`views_touren.tour_neu`, Auswahl über `static/js/stationswahl.js`, neue Adresse über `NeueStationForm`).
  Tourstart (ADR 0150): „Seid ihr …?“ vor einer Tour aus dem Fahrerplan am heutigen Tag (gefragt
  wird nur, wer selbst mitfährt – alle anderen öffnen die Tour zum Ansehen), Regeln nur
  in `apps/touren/start.py` (`bestaetigen()` prüft selbst: nur wer auf der Tour eingetragen ist oder
  das Recht `touren.besetzung` hat; Änderung als `Ersatz` im Fahrerplan); eigene `fahrtage` einer
  Tour aus dem Fahrerplan grenzen ein („Montag Nordtour“ ↔ „Nordtour“,
  `importieren_touren.wochentag_im_namen()`).
  Fahrzeuge (ADR 0160): `Fahrzeug.typ` frei mit Vorschlägen, `erstzulassung`, nächster TÜV
  `tuev_bis` (`tuev_stand`: bald fällig ab 60 Tagen vorher / abgelaufen, in Liste und Seite); Papiere als
  `FahrzeugDokument` (verschlüsselt über `privatdateien`, sehen mit `touren.planen` oder
  `touren.fahrten`, ändern nur mit `touren.planen`). Unter „Einrichten“ nur die Liste; anlegen
  und ändern je Fahrzeug auf eigener Seite (`views_fahrten.fahrzeug`/`fahrzeug_neu`, `FahrzeugForm`).
  Verkauft: `Fahrzeug.verkauft_am` = Archiv (`save()` schaltet aus), nie löschen.
  Fahrten (ADR 0151): `Fahrt` je Tour und Tag mit `Fahrzeug` und Kilometerstand bei Abfahrt und
  Ankunft, Regeln nur in `apps/touren/fahrten.py` (`beginnen()`, `beenden()`, `berichtigen()`; wer
  darf, entscheidet `start.darf()`; kein Ort wird geprüft); nach dem Beenden die Seite „Geschafft!“
  (`views_fahrten.bilanz`, Zahlen nur über `apps/touren/tourbilanz.py` – nur diese Tour an diesem Tag, nie je Person), Fahrtenbuch in `views_fahrten.py`
  (Recht `touren.fahrten`, nach Fahrzeug gruppiert); Namen von Tour und Fahrzeug stehen als Text in der Fahrt.
  „Mein Fahrzeug“ für Fahrer (ADR 0221): welches Fahrzeug, sagt nur `apps/touren/mein_fahrzeug.py`
  (`fahrzeug_von()` – heutige Fahrt auf der eigenen Tour, sonst die letzte selbst begonnene/beendete);
  dort nur dieses eine Fahrzeug, nur lesen; offene Meldungen stehen auch über dem Meldefeld der Tour.
  Ganzen Tourtag zurücksetzen (ADR 0162): nur über `apps/touren/tourtag.py` (`inhalt()`,
  `zuruecksetzen()` – Fahrt, Lieferscheine, Anfahrten, Zusatzstopps, Meldungen, Tourstart als ein
  Papierkorb-Eintrag; Rechte `touren.fahrten` und `touren.lieferscheine`); neue Daten je Tour und
  Tag dort in `_mengen()` aufnehmen.
  Höherer Stand bei der Abfahrt als bekannt (ADR 0161): `Fahrt.km_vorher`, im Fahrtenbuch als Zeile
  „unbekannt“ (`Fahrt.km_unbekannt`); Fahrzeug und Stand merkt sich `static/js/fahrt_km.js` bis
  zum Beginn im Gerät (localStorage `bintafeln-fahrt-…`).
  Zusatzstopps und Fortschritt (ADR 0156): `Zusatzstopp` je Tour und Tag über `apps/touren/zusatz.py`
  (freie Adresse wird Station; Mannschaft nur an der eigenen Tour, `zusatz.darf()`; entfernen nur, solange nicht
  `zusatz.angefahren()`); `ablauf.halte(tour,
  datum)` reiht sie als ungespeicherten `Halt` mit `h.zusatz` ein – nie `Halt` aus dieser Liste speichern.
  Fortschritt über `anfahrten.fortschritt()`. Lieferscheine sieht nur die Mannschaft der Tour
  (`lieferscheine.darf_sehen()`), das Büro alle.
  Neuer Stopp vom Büro (ADR 0159): `apps/touren/heuler.py` – `Zusatzstopp.vom_buero` (wer einfügt,
  fährt nicht mit), Push an die Mannschaft über `apps.core.push`, roter Brief über jeder Seite
  (`Modul.kopfzeile`, `touren/_heuler.html`, `static/js/heuler.js`), bis jemand aus der Mannschaft
  bestätigt (`heuler.gesehen()`); nichts bei Stopps der Mannschaft selbst. Brief und Push – auch
  für Nachrichten – erst, wenn die Fahrt begonnen hat (`heuler.unterwegs()`); `fahrten.beginnen()`
  holt den Push nach (`heuler.nachholen()`, `nachrichten.nachholen()`).
  Nachricht der Fahrdienstleitung an die Mannschaft (ADR 0168): `Tournachricht` je Tour und Tag über
  `apps/touren/nachrichten.py` (`senden()` für heute oder einen kommenden Tag, auch an alle Touren; derselbe rote Brief und
  Push; `gesehen()`; fertige Texte `Kurztext` unter „Einrichten“); Stand je Nachricht unter „Touren heute“.
  Statistik der Touren (ADR 0157): `apps/touren/statistik.py` (`Daten(jahr)`, Abschnitte für
  `statistik/_abschnitt.html`), Kisten → kg über `Gewichte` (`Warengruppe.kiste_kg`, sonst
  `TourenEinstellungen.kiste_kg`; Paletten und Kartons über `palette_kg`/`karton_kg`, leer = zählt nicht
  in den kg, `Daten.ohne_gewicht`); **nie eine Auswertung je Person**. Recht `touren.statistik`.
  Meldungen zum Fahrzeug (ADR 0155): `Fahrzeugmeldung` über `apps/touren/meldungen.py` (melden beim
  Beenden der Tour oder zwischendurch; die Fahrdienstleitung jederzeit ohne Tour über
  `meldungen.melden_ohne_fahrt()`, Recht `touren.fahrten`; offene über `Modul.startseite` bei allen mit `touren.fahrten`); Stand aus der Liste
  `Meldestand` der Tafel als Text an der Meldung, nur über `meldungen.stand_setzen()`/`mit_wahl()`,
  ADR 0222; Termin in der Werkstatt je Meldung nur über `meldungen.termin_setzen()`, im Kalender über
  `meldungen.kalender()` – nur offene Meldungen, nie ein eigener Kalendereintrag).
  „Ohne Lieferschein abhaken“ (ADR 0152, 0163): `Anfahrt` je Tour, Station und Tag über
  `apps/touren/anfahrten.py` (Station bleibt stehen, ein Lieferschein gilt auch als angefahren; mit
  Umstand aus der Liste `Umstand` der Tafel und Anmerkung, beides als Text in der Anfahrt); die Tour springt über
  `static/js/tour_aktuell.js` zur nächsten offenen Station.
  Drei Personen und Gast (ADR 0153): eigene/kurzfristige Touren mit `Tour.fahrer`, `beifahrer`,
  `beifahrer2`, `gast` (`personen` folgt daraus, `BesetzungMixin`); Tour aus dem Fahrerplan: Tages-
  besetzung nur über `start.aendern()` (auch Gast auf Beifahrerplätzen, aus der Planung über
  `views_touren.besetzung_aendern`). Am Tag selbst ändert die Mannschaft über den Knopf in der Tour
  (`views_touren.start`; kurzfristige Tour: `MannschaftForm`), nie sich selbst heraus und nur, bis die
  Fahrt begonnen hat. ECO-Plattform: `TourenEinstellungen.eco_link` (nur ein Link).
  Routenvorschau in der Planung (ADR 0154, ergänzt ADR 0147): `ablauf.vorschau()` – Zentrale
  (`TourenEinstellungen.start_ziel`) → Stationen → Zentrale; eingebettete Google-Karte nur mit
  Schlüssel (`karten_schluessel`, verschlüsselt) und erst nach Klick (`static/js/tour_karte.js`,
  Baustein `touren/_karte.html`), sonst nur Link; nie bei den Fahrern. Deren Route endet über
  `ablauf.routen(…, zentrale)` ebenfalls an der Zentrale.
  Länge der Strecke (ADR 0245): nur über `apps/touren/strecke.py` (`kette()`, `gemerkt()`, `berechnen()` –
  Routes API von Google im Server, `TourenEinstellungen.strecken_schluessel`, sonst der Kartenschlüssel);
  einmal berechnet und als `Strecke` unter dem Prüfwert der Adressfolge gemerkt (vorübergehend, nicht in der
  Sicherung), nachgeladen über `touren:strecke` (htmx). In Tests `strecke._anfrage` ersetzen.
  Lieferscheine (ADR 0149): Regeln nur in `apps/touren/lieferscheine.py`; an jeder Station
  möglich, `Lieferschein.art` Abholung/Abgabe (Abgabe: Spender und Empfänger vertauscht, eigene
  Zahlen in der Statistik, ADR 0165); das PDF ist der
  Lieferschein – einmal erzeugt, verschlüsselt in `Lieferschein.datei`, nie neu berechnet, die
  Unterschrift (`static/js/unterschrift_feld.js`) wird nicht aufbewahrt; kein Skript greift beim Tippen in das Rollen der Seite ein (weder zurückholen noch feststellen – beides hat auf dem iPad geblitzt, die Seite springen lassen und Felder unter der Tastatur versteckt), `static/js/stillhalten.js` sorgt nur dafür, dass die Eingabetaste Formulare mit `data-ohne-enter` nicht abschickt; Mengen und Kilometerstand tippt man bei Fingerbedienung nicht mit der Tastatur des Geräts, sondern mit dem eigenen Ziffernfeld (`static/js/ziffernfeld.js`, Felder mit `data-ziffernfeld="dezimal|ganz"`: gesperrt, nie im Fokus, das Skript rollt nicht – die Tastatur des iPads ließ die Seite ans Ende springen); unter dem Formular (und unter „Tour beenden“) steht dafür freier Platz (`.tastatur-platz`); Mengen, Einheit, Art und Anmerkung merkt sich `static/js/lieferschein_merken.js` bis zum Abschicken im Gerät (localStorage `bintafeln-lieferschein-…`, nie die Unterschrift; schreibt nur mit, fasst Fokus und Rollen nicht an); Mailtext über
  `lieferscheine.mail_inhalt()` (Platzhalter `{tafel}`, `{station}`, Text + HTML); Versand nur an die
  Station, Speichern geht vor Senden (`mail_fehler`), Versand je Tafel aus / zum Test nur an
  `test_email` / an (`TourenEinstellungen.versand`, Vorgabe aus); Aussehen wie der bekannte Vordruck, fest
  gezeichnet in `apps/touren/vordruck.py` (Logo der Tafel, keine Fußzeile).)
  `kalender` (ADR 0250): Kalender je Rolle (`termine.sichtbare()`/`darf_eintragen()`), CalDAV-Client
  nur mit der Standardbibliothek in `apps/kalender/caldav.py` (nur https und öffentliche Adressen über
  `pruefen()`, Server im eigenen Netz nur aus `BINTAFELN_KALENDER_SERVER`; Passwort nie zu einem anderen
  Anbieter, `gleicher_anbieter()`; in Tests `caldav._anfrage` ersetzen), Abgleich in `abgleich.py` (Server zuerst, ETag,
  Termine sind ein Abbild – nie lokal ändern, ohne `abgleich.speichern()`); Termine aus Modulen über
  `Modul.kalender`, Schließzeiten in `termine.py`; Abo-Link nur als Prüfwert (`ical.py`). Termine eines Moduls
  legt die Tafel auf Wunsch in einen gemeinsamen Kalender (`Kalender.mit_quellen`, nur über `termine.modul_zuordnen()`/
  `modul_ziele()` – jede Quelle in höchstens einem, dann ohne eigene Zeile und nur für die, die den Kalender sehen).
  Liegt der Kalender bei einem Anbieter, schreibt `apps/kalender/nach_aussen.py` (`abgleichen()`, ADR 0291) die Termine
  aus `Modul.kalender_alle` dorthin – Abbilder (`Termin.quelle`), das Modul führt, im Kalender von bintafeln unsichtbar; nie Namen.
  Zugänge (ADR 0251): `Zugang` je Konto (Anbieter aus `auswahl.KALENDER_ANBIETER`, Passwort nur dort);
  „Verbinden“ prüft erst und holt dann alle Kalender über `abgleich.kalender_finden()`; Kalender eines
  Zugangs nie löschen, nur `zeigen` aus (Termine vergessen, `views._zeigen()`), entfernt wird der Zugang.
  `newsletter` (ADR 0292, eigene Empfängerliste `Empfaenger` – eine Zeile je E-Mail-Adresse mit Gruppen
  und Stand; Regeln nur in `apps/newsletter/liste.py`: `vorschau()`/`einlesen()` – nie von selbst, nie
  Abbestellte wieder anmelden, nichts entfernen; `abbestellen()`/`anmelden()`; Link über `marke()`/`aus_marke()`,
  die öffentliche Seite bestellt erst per Knopf ab; gilt nur für den Newsletter, nie für andere Mails.
  Schreiben und senden (ADR 0293): `Rundbrief` + `Zustellung` (vorübergehend), Regeln nur in
  `apps/newsletter/versand.py` – erst Entwurf mit `vorschau()`/`testmail()`, dann `starten()`, weiter in Portionen
  über `faellige_senden()` (hält nach drei Fehlern an); jede Mail einzeln mit eigenem Link (`fuer_empfaenger()`);
  zweite Sprache nur aus `Rundbrief.uebersetzungen`, wenn sie zum Text passt (`uebersetzung()`, `pruefwert()`),
  sonst nur Deutsch; Recht `newsletter.senden`, zeigt keine Adressen (einzelne Empfänger, `Rundbrief.einzelne`
  mit `an_einzelne`, wählt nur, wer auch `newsletter.verwalten` hat – sie gehen vor den Gruppen). Selbst bestellen (ADR 0294): öffentliche
  Seite `newsletter:anmelden`, Regeln nur in `apps/newsletter/anmeldung.py` – `anfragen()` schickt nur die Mail
  mit unterschriebenem Link (gedrosselt, speichert nichts, verrät nie, ob die Adresse bekannt ist), eingetragen
  wird erst mit dem Knopf dahinter (`bestaetigen()`, hebt eine frühere Abbestellung auf).
  `einladungen` (ADR 0298, Veranstaltungen mit Zu- und Absage – nicht `ausgabe.Einladung` für Kunden): Gäste und
  Antworten nur über `apps/einladungen/gaeste.py` (`aus_auswahl()`, `von_hand()`, `antworten()` über den Link,
  `setzen()` mit Vermerk, wer es eintrug; der Link `marke()` wählt nur vor, eingetragen wird per Knopf),
  Sie oder Du je Einladung (`Einladung.du`; feste Sätze immer in beiden Fassungen), der Name des Gastes steht groß
  in der Mail und auf jeder Antwortseite (weitergeleitete Mails),
  Mails über `versand.py` (`einladen()`, `erinnern()`, in Portionen `faellige_senden()`); Aushang-Monitor über
  `aushang.py` – nur mit `Einladung.am_monitor`, Kunden nie mit Namen, antworten nur mit PIN (`platz()` mit `antwort`).
  `tickets` (ADR 0087, Regeln in `apps/tickets/ablauf.py`: wer sieht/bearbeitet, Zuständige je
  Kategorie aus Personen und Rollen, Benachrichtigung über ADR 0086, Frist für erledigte).
  Ausfälle beider: Dauer und „wieder gesund“ (`Ausfall.gesund_ab`: ab dann wieder auf den eigenen Plätzen, außer wo schon Ersatz steht) in
  `apps/core/ausfall.py` (ADR 0085).
  `aushang` (ADR 0080, Aushang-Monitore ohne Anmeldung über den Schlüssel im Link; Seiten bieten
  Module über `Modul.aushang` als `Aushangseite` an, z. B. `apps/dienstplan/aushang.py`; Inhalt in
  `apps/aushang/anzeige.py`, Wechsel, große Ansicht und Dialog in `static/js/aushang.js` – am Handy (`handy()`, Klasse `aushang-handy`) eine Seite zum Rollen ohne Einpassen, Pläne als Karten über `_tag.html`; neue Aushangseiten auch in Handybreite prüfen; nur Namen
  zeigen; Ändern am Monitor nur mit persönlicher PIN über `apps/aushang/pin.py`, die Rechte prüft
  `Aushangseite.aendern` des Moduls). Arbeitszeit am Monitor stempeln (ADR 0123): Regeln in
  `apps/aushang/stempeln.py` (wo: `an()`, QR-Marke `marke()`/`einloesen()`), mit PIN oder
  wechselndem QR-Code; „nur am Monitor“ über `arbeitszeit.hier_erlaubt()`/`freigeben()`.
  Seite „Fortschritt der Ausgabe“ (ADR 0135) in `apps/aushang/fortschritt.py` (`zahlen()`: Aufruf
  gestartet → aufgerufen/alle, sonst `stelle.fortschritt()`); Folien mit `data-schnell` lädt der
  Monitor alle 20 Sekunden neu.
  `uebernahme` (ADR 0006 ergänzt, ADR 0100, Übernahme aus einem anderen Tafelprogramm; kein
  Herstellername in Oberfläche, Doku oder Code – nur Blatt- und Spaltennamen der Exportdatei):
  reine Umwandlung in `apps/uebernahme/konvertieren.py` (`umwandeln(bytes)` → neutrale Importformat-Dateien),
  herstellerweite Code-Tabellen in `apps/uebernahme/codes.py`, je-Tafel-Zuordnungen (Ausgabestellen,
  Einkommensarten) in `UebernahmeEinstellungen`; die Seite schickt den Kundenstamm direkt in den
  Abgleich (`ImportVorbereitung` → `kunden:import_vorschau`), Anträge/Mitarbeitende als CSV.
  Keine festen Tafel-Werte, keine Personendaten; Tests mit erfundenem Workbook.
  `angebote` (ADR 0131, Angebote mit begrenzten Plätzen wie ein Kochkurs: Regeln in
  `apps/angebote/ablauf.py`, `Interesse` je Person an der Kundennummer, Eintragen nur am Einlass
  über `Modul.einlass`, Höchstzahl schließt die Liste, Plätze nach Reihenfolge).
  `vereinsportal` (ADR 0126, 0128; in Oberfläche und Doku „WISO MeinVerein“, im Code der neutrale
  Name `vereinsportal`): liest Finanzexport-ZIP (Blatt „Spenden -
  Übersicht“) und Liste „Spender mit E-Mail“ in den gemeinsamen Spendenpool ein
  (`apps/vereinsportal/einlesen.py`): je Beleg `Spende` + `Adresse` (Namen über `namen.py`) +
  `SpendenBeleg`. Keine eigenen Belege, Listen oder Dankesbriefe im Modul.
  Versendet in WISO MeinVerein nur über die Spalten `VERSANDSPALTEN` (im Export unter „Erweiterte
  Einstellungen → Spalten“ anzukreuzen; `abruf._versandspalten()` tut das, `einlesen.stand()`
  wertet sie aus: nur echte Daten zählen, nicht der Text „Invalid Date“; ein Beleg ohne Versand in
  der Übersicht nimmt einen früheren Vermerk zurück).
  Kontaktliste ins Adressbuch (ADR 0191): `apps/vereinsportal/kontakte.py` schreibt die Excel-Datei
  „Kontakte“ nur in die Spalten des Adressbuch-Ziels um (`umschreiben()`), Abgleich und Übernehmen
  macht `datenimport` (Bankangaben dort in `BANK_FELDER`, nur mit `adressen.bankdaten`); die Nummer
  aus dem anderen Programm wird nie gespeichert.
  Automatischer Abruf (ADR 0127): Browser nur im optionalen Dienst `abruf` (`docker/abruf/abruf.py`,
  Compose-Profil `abruf`, Schlüssel `BINTAFELN_ABRUF_SCHLUESSEL`); bintafeln spricht ihn über
  `apps/vereinsportal/abruf.py` an (in Tests `abruf._anfrage` ersetzen), der Ablauf ist gegen eine
  nachgebaute Seite in `tests/e2e/test_abruf_dienst.py` getestet. Der Dienst kennt zwei Seiten des
  Portals: die frühere Liste der Exporte und (seit Ende 2026) „Finanzen → Auswertungen“
  (`_auswertung()`: Spalten über den Dialog „Spalten anpassen“, Datei aus dem Downloadcenter). Zugangsdaten sind persönlich
  (ADR 0129): `Zugang` je Konto, nie fremde anzeigen oder benutzen; eigenes Recht
  `vereinsportal.abruf`; den 2FA-Code gibt nur ein, wer gestartet hat; jeder Abruf steht als
  `Abruf` in der Historie (`abruf.historie()`).
  `gebaeude` (ADR 0212, Geräte aus Home Assistant auf eigenen Seiten: Fenster, Heizung, Schalter, Batterien, Energie):
  Home Assistant meldet sich selbst (`gebaeude:melden`, nur mit dem Schlüssel, von dem bintafeln nur
  den Prüfwert kennt) und holt dabei die Schaltaufträge ab – bintafeln ruft Home Assistant nie auf,
  im Heimnetz wird nichts geöffnet. Regeln nur in `apps/gebaeude/ablauf.py` (`melden()`,
  `schalten()` – nur freigegebene Geräte und nur die Aktionen aus `AKTIONEN`, nie ein frei
  gewählter Dienst); gemeldete Zustände ändern sich laufend und stehen deshalb nicht im Protokoll.
  Seite „Batterien“ (Art `BATTERIE`, aus der Geräteklasse `battery`): `ablauf.batterien()` –
  angeordnet oder „schwächste zuerst“, Farbe nur über `ablauf.batterie_stand()` (unter 30 / bis 69 /
  ab 70 %, sonst „unbekannt“);
  Seite „Fenster und Türen“ (ADR 0228): Bilder über `ablauf.fenster()`/`fenster_stand()`, Tür oder
  Fenster aus `Geraet.werte["klasse"]` (von `melden()` abgelegt); Recht `gebaeude.fenster` oder `sehen`. Zeit der letzten Änderung (`Geraet.geaendert_am`, setzt nur `melden()`
  beim Wechsel des Zustands) nur mit `gebaeude.fenster_zeit`.
  Seite „Heizung“ (ADR 0229): `ablauf.heizung()` – alle Heizungen und Schalter mit `Geraet.schalterseite`;
  Temperatur nur über `schalten(…, "setzen", grad=…)`/`grad_lesen()` (5–30 °C, halbe Grade), Vorgaben
  `GebaeudeEinstellungen.heizung_vorgaben` über `vorgaben_lesen()`; Rückmeldung (wartet/unterwegs/
  bestätigt) über `ablauf.rueckmeldung()`; die angezeigte Wunschtemperatur nur über `ablauf.sollwert()` (unbestätigt rot, bestätigt grün). `input_boolean` ist schaltbar wie ein Schalter.
  Seite „Kundenmonitore“ (ADR 0230): `ablauf.schalter(benutzer)` – Schalter mit
  `schalterseite="schalter"`, Kippschalter-Baustein `gebaeude/_kippschalter.html`; der Monitor daneben
  über `Geraet.bildschirm` (Kennung eines `apps.core.module.Bildschirm` aus dem Haken
  `Modul.bildschirme`, nur mit dessen Recht als Bild). Der Aufruf bietet dafür `aufruf:vorschau` an
  (`views_vorschau.py`: angemeldet, Recht `aufruf.vorschau`, ohne Geräte-Schlüssel, stumm, nur
  gleiche Herkunft einbettbar); nie den Schlüssel-Link eines Geräts in eine Seite einbetten.
  Seite „Energie“ (ADR 0232): Stromzähler über die Zuordnung `GebaeudeEinstellungen.energie_*`/
  `leistung_*` (gesamt, l1–l3; `EnergieForm`), Seite und Menü nur mit `energie.eingerichtet()`;
  Regeln nur in `apps/gebaeude/energie.py` (`erfassen()` nach jeder Meldung: `Energietag` aus den
  Zuwächsen des Zählerstands – Rücksprung zählt nie, `Leistungswert` acht Tage; `stand()`,
  `tagesverlauf()`, `letzte_tage()`, `monate()`), Diagramme `diagramme.verlauf()`/`saeulen_gestapelt()`.
  Seite „Räume heizen“ (ADR 0252): zuerst je Raum ein Knopf (`views_vorheizen.jetzt`, Regeln nur in
  `apps/gebaeude/vorheizen.py`: `raeume()`, `jetzt_heizen()` – Heizkörper des Raums auf
  `GebaeudeEinstellungen.komfort_grad`, nie von selbst zurückstellen; `alle_absenken()` – alle Räume der Seite auf
  `absenk_grad`, Komfortschaltung aus; Räume aus `vorheizen_raeume`, nie Raumnamen im Code),
  das Planen nach Uhrzeit auf der zweiten Seite (`liste`, `pruefen()` nach jeder Meldung).
  Temperaturverlauf je Heizung (Klick auf den Namen, `views_temperatur.verlauf`): `Temperaturwert`
  (Ist/Soll) über `apps/gebaeude/temperatur.py` (`erfassen()` nach jeder Meldung, höchstens alle fünf
  Minuten je Heizung, `TAGE` = 8, vorübergehend); Achse ab knapp unter dem kleinsten Wert
  (`diagramme.verlauf(…, ab=…)`).
  Seiten anordnen (ADR 0220): `Abschnitt` (Überschrift/Gruppe/freier Platz, Breite) je Seite, `Geraet.abschnitt`;
  nur über `ablauf.aufbau()`/`anordnen_beginnen()`/`anordnung_speichern()`, ohne Abschnitte je Raum
  eine Gruppe; Seite „… anordnen“ mit `static/js/gebaeude_anordnen.js`. Neue Seiten des Moduls
  bekommen einen Eintrag in `Abschnitt.Seite` und `ablauf.seiten_geraete()`.
  Gerät entfernen: `views.geraet_entfernen` (Recht `gebaeude.einrichten`, Papierkorb samt Aufträgen
  und Batterie-Ruhe); meldet Home Assistant es weiter, entsteht es neu.
  Batteriewarnung (ADR 0219): Grenze und Ruhe in `GebaeudeEinstellungen.warnen_unter`/`erinnern_nach`;
  `ablauf.batterien_pruefen()` nach jeder Meldung (`Geraet.batterie_tief_seit`, wieder darüber →
  vergessen samt Ruhe), Warnungen „tief“/„stumm“ nur über `ablauf.batterie_warnungen()`, „Gelesen“
  über `ablauf.batterie_gelesen()` (`BatterieRuhe` je Person, Batterie und Art); Eule in der
  Kopfzeile über `Modul.kopfzeile` (`gebaeude/_batterie_eule.html`, Recht `gebaeude.batterie_warnung`),
  dazu Push über `ablauf.batterie_push()` (je Person und Warnung einmal, `BatteriePush`), keine Mail.
  Tasten (Art `TASTE`, Kennung `button.…`, ADR 0214): auf der Seite „Heizung“ über `schalterseite` (die frühere Übersicht
  „Heizung, Fenster, Licht“ ist entfallen, `/gebaeude/` führt zu den Fenstern); nur „Drücken“ mit Rückfrage; dafür genügt
  `gebaeude.sehen` (`views._recht_zum_schalten()`), „schaltbar“ bleibt nötig.
  Seite „Schranke“ (ADR 0244): Tasten mit `schalterseite="schranke"` (nur Tasten, `GeraetForm.clean`), Bild und
  Knopf „Schranke öffnen“ über `ablauf.schranke()` – Stand zu/öffnet/offen nur aus dem eigenen Auftrag
  (`SCHRANKE_OFFEN` nach dem Abholen), die Schranke selbst meldet nichts; Menü nur mit `ablauf.schranke_eingerichtet()`.
  Rufnummern der Türfreigabe (ADR 0214): keine festen Kennungen – die Tafel ordnet die Aufgaben zu
  (`GebaeudeEinstellungen.tuer_*`, `TuerfreigabeForm`); Seite und Menüeintrag nur, wenn
  `ablauf.tuer_eingerichtet()`; nur mit `gebaeude.einrichten`. Die Liste führt Home Assistant
  (`werte["optionen"]`), ändern nur über `ablauf.tuer_hinzufuegen()`/`tuer_entfernen()` – mehrere
  Aufträge in einer Transaktion, `Auftrag.tuer` (gehen nur an zugeordnete Geräte, auch ohne
  „schaltbar“); im Text des Auftrags nie die ganze Rufnummer.
  Home Assistant prüft jeden Auftrag selbst: nur Kennungen aus seiner Liste `geraete` und nur die
  Dienste aus `ablauf.DIENSTE` (daraus entsteht die Bedingung in `gebaeude/home_assistant.yaml`).
  Ein neuer Dienst in `schalten()` gehört dort hinein (`tests/test_gebaeude_vorlage.py`), und die
  Tafeln müssen die Konfiguration neu herunterladen – in den Commit-Stichpunkten ansagen.
  Hooks `Modul.fristen`, `Modul.auskunft_mitarbeiter`, `Modul.aushang`,
  `Modul.einlass`, `Modul.auskunft_antrag`, `Modul.kopfzeile`, `Modul.bildschirme` (Monitore als Vorschau, ADR 0230), `Modul.seitenleiste`, `Modul.suchen`,
  `Modul.startseite` (Meldungen stehen über den Link-Kacheln: `Modul.startseite_unten`; ganz oben unter der Begrüßung, vor dem Schnellzugriff: `Modul.startseite_oben`, z. B. „Ihre Tour heute“; als Zeile im Kasten der Begrüßung selbst: `Modul.begruessung`, z. B. offene Fenster), `Modul.regelmaessig` (alle fünf Minuten in `benachrichtigungen_senden`),
  `Modul.eintrag_seite` (Abschnitt unter einem Listeneintrag, z. B. der Schließzeit), `Modul.mein_konto` (persönliche Angaben eines Kontos – PIN, Zugangsdaten,
  Unterschrift – werden nur auf „Mein Konto“ eingetragen, geändert und gelöscht; andere Seiten
  zeigen nur den Stand und verweisen dorthin), `Modul.datenimport` (eigene Übernahmen auf der Seite
  „Daten importieren“ statt eigener Menüpunkte), `Modul.nach_aufnahme` (Weg zurück nach dem
  Aufnahme-Assistenten, z. B. zur Terminliste der Warteliste), `Modul.antrag_status` (der eine Status
  oben auf der Antragsseite, ADR 0139), `Modul.monitorinhalte`/`Modul.auf_monitor` (Seite vorübergehend auf einem Kundenmonitor, ADR 0269; dieselben Inhalte per Link auf einem anderen Bildschirm ohne Anmeldung: `apps/core/bildschirmlink.py`, `BildschirmLink` mit Code und Dauer, nur mit dem Recht des Inhalts, ADR 0271), `Modul.meine_einsaetze` (eigene Einsätze eines Dienstplans als
  Abschnitt der einen Seite „Dienstpläne und Touren → Meine Einsätze“ – kein eigener Menüpunkt je Modul). Programmname nur in
  `bintafeln/programm.py`; die Kopfzeile kürzt `static/js/kopfzeile.js` über `.kuerz-1…5`.
  Übersicht der übernommenen Altprogramme: `docs/altprogramme.md`.
- Kontoumsätze bei der Bank abholen (ADR 0186): Banking nur im optionalen Dienst `bank`
  (`docker/bank/bank.py`, Compose-Profil `bank`, Schlüssel `BINTAFELN_BANK_SCHLUESSEL`), der das
  freie Programm AqBanking über dessen Befehle bedient – nie Banking-Code in bintafeln. Je Zugang
  ein Ordner, die PIN nur für die Dauer eines Auftrags; Freigabe in der App über
  `warte_auf_freigabe`/`/freigegeben`, „allein“ bricht stattdessen ab. Tests gegen das nachgebaute
  AqBanking `tests/bank/nachbau.py`.
  Ein-/Ausschalten aus der Oberfläche (ADR 0189): `update.dienst_schalten("bank", an, von)` legt nur
  `dienst_auftrag.txt` ab; der Dienst `updater` nimmt nur Dienste aus `ZUSATZDIENSTE` mit „an“/„aus“
  an und führt `./betrieb bank [aus]` aus (Recht `system.update`). AqBanking kommt mit jedem Update
  frisch (`BINTAFELN_BAU_STAND` als Bau-Argument).
  Modul `bank` („Kontoumsätze“, ADR 0187): `Bankzugang` je Konto, nur auf „Mein Konto“ und nur über
  `ablauf.eigener(benutzer, pk)` laden – nie den Zugang eines anderen Kontos anzeigen oder
  benutzen, auch nicht als Admin; gespeichert werden nur die gewählten Konten (`Bankkonto`), die
  PIN nur auf Wunsch der Person. Regeln nur in `apps/bank/ablauf.py` (`verbinden()`,
  `verfahren_waehlen()`, `konten_waehlen()`, `abrufen()`, `fortschreiben()` liest fertige Abrufe
  ein, `nachts()` für den Befehl `bank_abrufen`); in Tests `dienst._anfrage` ersetzen.
  Umsatz als Spende (ADR 0188) nur über `apps/bank/spenden.py` (`vorschlaege()`, `aehnliche()` –
  vorhandene Spende `zuordnen()` statt doppelt anlegen, `uebernehmen()`); nie automatisch.
  Hinweis „vermutlich Spende“ nur über `spenden.mit_vermutung()` (Wort im Zweck oder schon von
  diesem Konto gespendet – nie die IBAN allein); Anschrift im Verwendungszweck über
  `anschrift_im_zweck()`/`anschrift_weicht_ab()`, immer mit Rückfrage.
  Auf der Seite einer Spende (ADR 0211, Aufbau ADR 0233): oben der Stand der Bescheinigung samt
  Knopf nur über `spenden.views._bescheinigung()`, Felder nur der gewählten Art (`spenden/_spende_felder.html`,
  Erklärungen als „?“ über `spenden/_feld.html`), rechts Karten: Anschrift (`spenden.forms.SpenderAdresseForm`,
  `views.spender_adresse`, nur mit `adressen.bearbeiten`) und über den Hook `Modul.spende_seite`
  der Kontoumsatz dazu mit der Anschrift aus dem Verwendungszweck (`views.anschrift_eintragen`).
  Konten und Kontostand (ADR 0193): `apps/bank/konten.py` (`uebersicht()`, `stand_am()`,
  `verlauf()`) – Bezugspunkt ist `Bankkonto.saldo` (vom Dienst mitgeliefert, `salden` im Ergebnis)
  oder `stand_von_hand`, von dort wird mit den Buchungen gerechnet; nie einen Stand speichern, der
  sich errechnen lässt.
  Konten ohne Bank, z. B. Barkasse (ADR 0204): `Bankkonto` ohne Zugang (`ohne_bank`; `konto.zugang`
  kann also leer sein), Buchungen als `Umsatz` mit `von_hand`; Regeln nur in `apps/bank/kasse.py`
  (`buchen()`, `aendern()`, `lesen()`/`uebernehmen()` aus CSV/Excel, `entfernen()`), Recht
  `bank.kasse`; Kassensturz über `konten.differenz()`; `Umsatz.umbuchung` zählt nicht in den
  Kategorie-Summen und ist nie Spende. Abgerufene Bankumsätze nie von Hand ändern.
  Belege dazu (ADR 0205): `Beleg` (verschlüsselt über `privatdateien`) nur über
  `kasse.beleg_ablegen()`/`beleg_entfernen()`. Rechnungen und Belege zu jeder Buchung (ADR 0273):
  `Beleg` ohne `umsatz` = hochgeladen, noch nicht zugeordnet; nur über `apps/bank/rechnungen.py`
  (`hochladen()` – auch ZIP, `verkleinern()` – Fotos nach den Foto-Einstellungen, eingescannte PDFs
  nach `BankEinstellungen.beleg_dpi`, `zuordnen()`, `loesen()`, `entfernen()`), Seiten in
  `views_rechnungen.py`; nie von selbst löschen. Buchung vorschlagen nur über
  `apps/bank/rechnung_lesen.py` (`lesen()` – PDF-Text, sonst Tesseract, gemerkt werden nur Merkmale in
  `Beleg.erkannt`, nie der Text; `vorschlagen()` – es zählt nur der Rechnungsbetrag, nur der Betrag
  allein nur nah am Rechnungsdatum; sicher = Betrag und Nummer/IBAN oder nah am Datum Name, Kundennummer
  (`DAUERNUMMER`) bzw. Teil der Nummer, angehakt bei genau einer sicheren, vorgewählt die einzige mit Betrag und Zeitraum; nie
  Buchungen mit Beleg; dieselbe Datei nie zweimal (`rechnungen.gleiche_datei()`); passt nur eine Buchung mit Beleg sicher, `Vorschlag.belegt` = vermutlich doppelt, nichts vorwählen; mehrere Rechnungen, die zusammen eine Buchung ergeben, über `_zusammen()` – nur bei genau einer Zusammenstellung und nur, wenn jede nach Name oder Nummer zur Buchung gehört (`_gehoert_zusammen()`), nie nach der Summe allein; neue Merkmale → `STAND` erhöhen; nach dem Lesen heißt der Beleg nach `neuer_name()` (Händler, Datum, Betrag, Nr), der hochgeladene Name bleibt in `erkannt["name_vorher"]`; PDFs mit Text liest schon das Hochladen (`gleich_lesen()`), alle übrigen – auch zugeordnete – „Rechnungen lesen und umbenennen“ (`naechste_lesen(alle=True)`); angeboten werden nur `_buchungen()` (keine Gebühren, Umbuchungen, Spenden), ein Eingang nur mit Name oder Nummer; gleiche Nummer und gleicher Betrag = dieselbe Rechnung (`_gleicher_inhalt()`); Leseregeln nur mit erfundenen Texten testen, nie echte Belege ins Repository; in Tests `rechnung_lesen._ocr` ersetzen), zugeordnet wird nur nach Bestätigung. Kontoumsätze werden nie von selbst gelöscht – keine
  Löschfrist (ADR 0248, Aufbewahrung für Buchhaltung und DATEV).
  Umsätze aus einer Datei in ein gewähltes Konto (auch ein Bankkonto, ADR 0264): Abgleich nur über
  `apps/bank/datei.py` (`abgleichen()` – gleicher Betrag oder Betrag nach Gebühr, ±`TAGE`, gleicher
  Zweck ohne `ZUSAETZE` und Name = schon vorhanden, sonst „fast gleich“ nur angehakt); jedes Einlesen
  ist eine `Einlesung` (`Umsatz.einlesung`), rücknehmbar über `zuruecknehmen()` (Papierkorb), doppelt
  Hineingekommenes über `doppelte_entfernen()`, Gebühr im Zweck über `gebuehr_im_zweck()` (eigene
  Buchung, Zahlung mit vollem Betrag; nachträglich `gebuehren_nachtragen()`), beides nur nach Ansicht
  auf `views.einlesung_pruefen`; liefert die Bank denselben
  Umsatz, macht ihn `von_der_bank()` im Abruf zum abgerufenen.
  Vorgabe-Kategorie neuer Buchungen je Konto: `Bankkonto.standard_kategorie` (ADR 0210, nie fest im
  Code); „Von / An“ schlägt über `views.kasse_namen` Namen aus dem Adressbuch vor (htmx,
  `spenden.nach_namen(…, anfang=True)` – kürzere Wörter als Namensanfang, bis 40 Vorschläge, nur mit
  `adressen.sehen`) – gespeichert wird der Name als Text; neue Buchungen sind zunächst eine Ausgabe.
  Bestätigte Abrechnungen der Ausgabestellen als Vorschlag (ADR 0206): `apps/bank/einnahmen.py`
  (`vorschlaege()`, `buchen()`, `beiseite()`), nur mit Modul `abrechnung`, nie von selbst buchen.
  Sammellastschrift der Spenden-Abos (ADR 0192): nur über `apps/bank/sammel.py` (es zählt der Monat des Einzugs,
  `einzugsmonat()`, nicht der Buchung; `vorschlagen()`,
  `aufteilen()` – nur bei genau stimmender Summe, je Abo eine Spende als `Sammelteil`,
  `zuruecknehmen()`); ein aufgeteilter Umsatz hat `teile`, kein `spende`.
  Eindeutige Spenden (ADR 0194): nur was `spenden.eindeutig()` als solche erkennt, darf ohne
  Einzelentscheidung zur Spende werden – gesammelt über `eindeutige_uebernehmen()` oder beim Abruf
  mit `BankEinstellungen.eindeutige_automatisch` (Vorgabe aus). `spenden.pruefen_eindeutig()` liefert
  Spender, eine vorhandene gleiche Spende (genau eine → zuordnen, nie doppelt) oder den Grund, der
  in der Liste steht.
  Doppelte Spenden (ADR 0196): `apps/bank/doppelte.py` (`paare()` – Spende am Umsatz + gleiche
  ohne Umsatz, höchstens `TAGE`; `zusammenfuehren()` – die eingelesene bleibt, der Umsatz wird ihr
  zugeordnet, die andere in den Papierkorb; nie bei bestätigter; PayPal: auch bei Unterschied um
  genau die Gebühr, `Paar.gebuehr` – die bleibende bekommt den vollen Betrag, außer sie ist schon bescheinigt). Der Finanzexport von WISO
  MeinVerein hängt Belege an eine gleiche Spende ohne Beleg (`einlesen._gleiche_ohne_beleg()`).
  Geldspenden ohne Kontoumsatz mit nächstem Umsatz und Grund: `apps/bank/ohne_umsatz.py` (`zeilen(jahr)`,
  `zuordnen()` – nur Angehaktes, nur bei gleichem Betrag).
  Umbuchungen von eigenen Konten (`spenden.umbuchung()`, `eigene()`: IBAN eines `Bankkonto` oder Name der Tafel)
  sind nie eine Spende – nie eindeutig, nie vermutlich, nie in der Auswahl. Beide Hälften einer Umbuchung sind über
  `Umsatz.gegenbuchung` verknüpft (oder `gegenbuchung_extern`), nur über `apps/bank/umbuchungen.py` (`setzen()`,
  `anbinden()`, `verknuepfen()`, `extern()`, `paaren()`; steht sie im anderen Konto in mehreren Buchungen:
  `verknuepfen_mehrere()` – Teile verweisen auf die große Buchung, alle über `gruppe()`, nur bei stimmender Summe); der Finanzbericht warnt über `ohne_gegenbuchung()` und
  `moegliche()` (ADR 0246, Nachtrag).
  Tagesordnung der Jahreshauptversammlung (ADR 0286): `mitglieder.Tagesordnungspunkt` je Jahr (Unterpunkte
  als Text, einer je Zeile), nur über `apps/mitglieder/versammlung.py` (`tagesordnung(jahr)`,
  `vorjahr()`/`uebernehmen()` – Tagesordnung des letzten Jahres kopieren, nur in ein leeres Jahr, ohne Dateien; „ersetzen“ legt die bisherigen Punkte vorher in den Papierkorb, `views.tagesordnung_uebernehmen`;
  `tagesordnung_text()` für den Serienbrief-Platzhalter `{tagesordnung}` – „TOP 1: …“; Einladung über die
  Vorlage mit `Vorlage.verwendung = EINLADUNG_JHV`, auf der Seite vorgewählt); ändern mit `mitglieder.bearbeiten`.
  Durchführen (ADR 0287): Stand je Jahr in `Versammlungslauf`, nur über `versammlung.stand()`/`schritt()`;
  Seite `mitglieder:versammlung_zeigen` (steuern mit `mitglieder.bearbeiten`), auf Monitor oder anderem
  Bildschirm als Monitorinhalt des Kerns (`module.monitorinhalt_anmelden()`), dort nur Punkte, nie Namen.
  Zum Zeigen je Punkt (ADR 0288): `PunktInhalt` (Datei, Link oder Seite des Programms = Monitorinhalt eines
  Moduls, nie ein Modul beim Namen); Dokumente/Bilder verschlüsselt, Videos unverschlüsselt (Spulen, `Range`
  über `versammlung.bereich()`), hochladen in Stücken nur über `versammlung.stueck_annehmen()`
  (`static/js/hochladen_stuecke.js`, Grenze `MitgliederEinstellungen.versammlung_max_mb`); gezeigt wird über
  `versammlung.zeigen()`/`gezeigt()`, ohne Anmeldung nur die gerade gezeigte Datei (`marke()`/`aus_marke()`).
  Finanzbericht für die Jahreshauptversammlung (ADR 0263): `apps/bank/finanzbericht.py` – nur Summen je
  Kategorie, nie Personen; Budget fürs nächste Jahr nur über `finanzbericht.budget()` (Aufschlag,
  aufrunden, `budget_von_hand` geht vor), nie einen errechneten Plan speichern.
  Namen und Straßen vergleicht `spenden.schreibweise()` (ß=ss, ä=ae=a, ö=oe=o, ü=ue=u – Banken
  schreiben „MUELLER“ oder „MULLER“; in Filtern `_mit_namen()`).
  Viele Spenden auf einmal (ADR 0197): `apps/bank/auswahl.py` (`zeilen()` – offene Eingänge mit
  „Spende“, Vorwahl und Haken je Zeile; `uebernehmen()` – neu anlegen nur mit `adressen.bearbeiten`,
  vorhandene gleiche Spende zuordnen; angehakte Umsätze der Liste über `views.angehakte_als_spenden` →
  `?angehakt=1`, `auswahl.angehakte()` – auch ohne „Spende“). „Nachname, Vorname“ der Bank liest `spenden.namensteile()`.
  Kategorien anderer Zahlungen (ADR 0195): `Kategorie` (pflegbar, Vorgaben per Datenmigration),
  setzen und lernen nur über `apps/bank/kategorien.py` (`setzen()`, `gleiche_setzen()`, `lernen()`
  nach jedem Abruf – erledigt, nur Eingänge mit „Spende“ bleiben offen; von Hand gesetzt gilt sie
  sofort für alle `gleiche()` – gleicher Name laut Bank, nicht IBAN, nie Umbuchungen; `summen()`).
  Einzelnen Umsatz von Hand in den Papierkorb (doppelt gelistete Buchung): `ablauf.loeschen_umsatz()`
  – nie mit Spende, Aufteilung oder Personalposten. Angeboten wird das nur auf der Seite des Umsatzes
  (`bank/_loeschen.html`, `ablauf.loeschbar()`), nie in der Liste; dort steht eine gesetzte Kategorie
  als Text, die Auswahl nur solange keine gesetzt ist. Ein Eingang mit „keine Spende“ hat in der Liste
  keine Knöpfe mehr; zurück zu „offen“ nur über die Ändern-Seite (`views.umsatz_aendern` – die hat
  jeder abgerufene Umsatz, auch Ausgaben, mit Wahl der Kategorie; Abbuchungen rot über `.betrag-minus`; Baustein
  `bank/_doch_offen.html`, bei von Hand Gebuchtem auf der Buchungsseite). Zuordnung zurücknehmen nur über `spenden.loesen()` (Spende in den Papierkorb oder behalten; nie
  bei bestätigter Spende). Liste: `views._gefiltert()` (Vorgabe: alle Umsätze, feste Reihenfolge nach
  Datum – erledigte bleiben stehen; Suche auch nach Betrag, Zeitraum, Richtung),
  derselbe Filter für den CSV-Export. Teure Prüfungen nicht für die ganze Liste in der Ansicht: die
  Hinweise kommen über `views.hinweise` nach (htmx, Knopf „Erneut prüfen“; das Ergebnis merkt `apps/bank/hinweise.py` und zeigt es sofort, neu geprüft nur bei neuen Umsätzen, nach `hinweise.veraltet()` oder nach einer Stunde – die Zahl der offenen Eingänge mit „Spende“ steht immer frisch da; viele Eingänge prüft `spenden.eindeutige()` mit einem `Vorrat`, Ergebnis wie einzeln), der Grund je Zeile nur bis `GRUND_HOECHSTENS`.
  Filter gemerkt über `listen.filter_merken(…, views.FILTER)` – hier ausnahmsweise mit Zeitraum (frei gewählt, kein Jahr).
  Seiten, die von einer Zeile wegführen („Als Spende“), bekommen `?zurueck=<Adresse der Liste>` mit und
  leiten danach genau dorthin (`views._zurueck_zur_liste()`); die Höhe stellt `listen_position.js` her.
  Der Knopf oben links (`<a class="zurueck-knopf">`, jede Seite hat einen mit der üblichen Liste als
  Ziel) führt über `static/js/zurueck.js` dorthin, woher man kam, und heißt dann „← Zurück“; soll er
  immer sein festes Ziel behalten, `data-zurueck-fest`.
  Lange Listen mit einer Auswahl je Zeile (Kategorie in den Kontoumsätzen): Einträge einmal als
  `<template id>` auf der Seite, das Feld bekommt `data-optionen="<id>"`, gefüllt beim Antippen über
  `static/js/auswahl_nachladen.js`; „alle“ zeigt dort höchstens `views.ALLE_HOECHSTENS` (1.000) Zeilen.
  Auswahl mit Suchfeld statt der Liste des Browsers (`static/js/suchwahl.js`, auf jeder Seite): von selbst für
  jede einfache Auswahl ab zehn Einträgen, sonst `<select data-suchwahl>`, nie mit `data-ohne-suchwahl` – sucht
  überall im Eintrag, füllt `data-optionen` selbst; auch am Tablet und Handy (dort oben am Bildschirm; auf Geräten mit Fingerbedienung bekommt das Feld nach der Wahl nie den Fokus – das Gerät klappte sonst seine eigene Liste auf); mit
  `data-suchwahl-neu="<Adresse>"` legt sie das Getippte als neuen Eintrag an – Kategorien über
  `views.kategorie_neu`/`kategorien.neu_anlegen()`, „Ober > Unter“ = Unterkategorie).
  Kategorie für viele angehakte Umsätze: `kategorien.viele_setzen()` (lässt aus, was `kategorien.hindernis()`
  nennt – Spende, Sammelteile, Personalposten), Leiste `#kategorie-sammeln` unter der Liste, `views.kategorien_sammeln`.
  Lädt auf irgendeiner Seite ein Bereich oberhalb des Sichtbaren nach (htmx), gleicht
  `static/js/stehenbleiben.js` die Höhe aus – wer weiter unten ist, dem rutscht die Liste nicht weg
  (gilt überall von selbst; `data-stehenbleiben` erzwingt es auch für halb sichtbare Bereiche).
  Personalkosten (ADR 0201): `Personalposten` je Umsatz und Person, nur in Kategorien mit
  `Kategorie.personen`; Regeln nur in `apps/bank/personalkosten.py` (`zuordnen()` – Summe auf den
  Cent, `vorschlag()` – nie automatisch, `uebersicht()`), sehen nur mit `personalkosten.darf()`
  (`bank.umsaetze` und `personal.sehen`); Abschnitt auf der Personalseite über `Modul.personal_seite`.
  Jede Maske, die einen Betrag auf mehrere Zeilen aufteilt, rechnet beim Tippen über
  `static/js/aufteilen_rechner.js` mit (`<form data-aufteilen data-gesamt>`, je Zeile `data-aufteilen-wer`
  und `data-aufteilen-betrag`): der offene Rest steht immer in der letzten Zeile mit Auswahl.
  Umsatz auf mehrere Kategorien aufteilen (ADR 0247): `Kategorieteil` je Teil, nur über
  `apps/bank/aufteilen.py` (`aufteilen()` – mindestens zwei Kategorien, Summe auf den Cent, `Umsatz.kategorie`
  = größter Teil; `aufheben()`); eine einzige Kategorie (`kategorien.setzen()`), Umbuchung oder ein
  geänderter Betrag hebt die Aufteilung auf. Filter, `kategorien.summen()`, CSV und DATEV (eine Buchung
  je Teil, Belegfeld `U<pk>-<n>`) zählen die Teile. Ein Teil kann eine Spende sein (Nachtrag):
  `Kategorieteil.ist_spende`/`spende`, Spender über `views.spende` mit `?teil=` (`spenden.teil_uebernehmen()`/
  `teil_zuordnen()`); solange `aufteilen.mit_spende()`, ändert nur `aufteilen.aufteilen()`/`aufheben()` den
  Umsatz; „Spende ohne Kontoumsatz“ heißt auch `umsatzteile__isnull=True`.
  PayPal (ADR 0207, ersetzt ADR 0200): `Bankzugang.art = paypal`, über die REST-API von PayPal im
  Dienst (`_paypal*` in `docker/bank/bank.py`, nur lesen) – die einzige Ausnahme von „Banking nur
  über AqBanking“, weil PayPal die alte Schnittstelle einstellt. Client-ID in `anmeldename`, Secret
  verschlüsselt in `pin_verschluesselt` (nie anzeigen), `sandbox`; beides geht mit jedem Auftrag an
  den Dienst und liegt dort nie auf der Platte (`ablauf.paypal_verbinden()` = „Verbindung testen“).
  Tests gegen ein nachgebautes PayPal in `tests/test_bank_dienst.py`.
  Die E-Mail-Adresse der zahlenden Person kommt als eigene Angabe (`Umsatz.email`, nie im Zweck –
  an ihm wird ein Umsatz wiedererkannt); Vorschlag für neue Spender über `spenden.email_vorschlag()`.
  Beim Übernehmen trägt `spenden.email_eintragen()` sie beim Spender ein, wenn dort keine steht –
  nie überschreiben, nie aus dem Verwendungszweck.
  PayPal-Eingänge erkennen (ADR 0215): ohne IBAN sagt die E-Mail-Adresse, wer es ist
  (`pruefen_eindeutig()`, Adressbuch oder frühere Zuordnung); fehlt auch sie, die früheren
  Zuordnungen unter genau diesem Namen (`frueher_unter_namen()`, nur ohne IBAN, nur bei genau einer
  Adresse – die ist auf der Seite „Als Spende“ auch vorgewählt, `vorwahl`); Spende ist es weiter nur mit „Spende“
  im Zweck oder früherer Spende. Gegenbuchungen zu eigenen Zahlungen nimmt `apps/bank/ausgleich.py`
  nach jedem Abruf aus den offenen (`Umsatz.ausgleich` + `umbuchung`, nie bei „Spende“ im Zweck,
  nie nach einer Entscheidung von Hand); sie stehen in der Liste bei ihrer Zahlung (`ausgleich_zu`, wie die
  Gebühr; einzeln über `ausgleich.FILTER`) und gelten nie als „ohne Gegenbuchung“; Buchungsart von PayPal in
  `Umsatz.buchungsart` (`ausgleich.art_text()`). Was PayPal sonst zur Buchung sagt (Rechnungsnummer, Bezug,
  bei eigenen Zahlungen Lieferanschrift und Artikel), steht in `Umsatz.angaben` – nie in Name oder Zweck
  (Schlüssel der Buchung); zusammen gehören Gegenbuchung und Zahlung auch über `ausgleich.gehoert_zu()` (nur Eingänge ohne Namen);
  kleinere Gegenbuchung, wenn das Guthaben nur zum Teil reichte: `ausgleich.teilweise()`. Die Abbuchung dafür auf dem Bankkonto kennzeichnet
  `ausgleich.bankseite()` ebenso (sonst zählt die Ausgabe doppelt); `ausgleich` = leer/Ja/Nein, „Nein“
  setzt `ablauf.bearbeiten()` und bleibt.
  PayPal-Gebühren (ADR 0209): eigene Buchung (für den Kontostand), aber an der Zahlung
  (`Umsatz.gebuehr_zu`) und von selbst in der Kategorie mit `Kategorie.kennung = paypal_gebuehr` –
  nur über `apps/bank/gebuehren.py` (`zuordnen()` nach jedem Abruf); die Liste zeigt sie bei der
  Zahlung, in Summen und Export zählt sie mit. In der Spalte „Betrag“ steht dann, was angekommen
  ist (`u.angekommen`), darunter Gebühr und gezahlter Betrag; `Umsatz.betrag` bleibt der volle Betrag. Unterkategorien: `Kategorie.ober` (eine Ebene),
  Anzeige über `Kategorie.voll`.
  Lastschriften (ADR 0199): Gläubiger-ID `BankEinstellungen.glaeubiger_id`, Mandatsreferenz
  `adressen.Bankverbindung.mandatsreferenz` (eindeutig; vorhandene übernehmen, neue über
  `bank.lastschriften.mandatsreferenz_vorschlag()`); Einreichen nur über den Dienst `bank`.
  Läufe (`Lastschriftlauf`/`Lastschriftposten`) nur über `apps/bank/lastschriften.py`
  (`kandidaten()`, `entwurf_anlegen()`, `einreichen()` über den eigenen Bankzugang,
  `fortschreiben()`); Recht `bank.lastschriften`; Auskunft über `Modul.auskunft_adresse`.
  Den Eingang dazu (eine Sammelbuchung) ordnet nur `apps/bank/lastschrift_eingang.py` zu (`passende()`, `zuordnen()` –
  nach Bestätigung, je Lastschrift ein `Sammelteil` mit `posten`; ob ein Lauf angekommen ist, ergibt sich daraus);
  zurück über `sammel.zuruecknehmen()`. Neue Automatik für Eingänge fragt vorher `passende()` ab.
  DATEV-Export (ADR 0242): nur über `apps/bank/datev.py` (`zusammenstellen()` – Gegenkonto:
  Umbuchung → Geldtransit, Spende → Spenden/Mitgliedsbeiträge, Kategorie (`datev_konto`/`sphaere`,
  leer = übergeordnete), sonst Sammelkonto; gebuchte Abrechnungen einzeln statt Summe; `datei()` nur
  ohne fehlende Konten), Angaben in `DatevEinstellungen`, Geldkonto `Bankkonto.datev_konto`;
  Berater-/Mandantennummer nie im Code; Recht `bank.datev`. Belege des Zeitraums als ZIP:
  `apps/bank/datev_belege.py` (Dateiname beginnt mit dem Belegfeld `U<pk>`, kein Beleglink). An jeder Buchung zeigt
  `bank/_datev_umsatz.html` über `datev.fuer_umsatz()` Konto, Gegenkonto, Sphäre und den Grund
  (`Zeile.grund`) – nur mit `bank.datev`.
  Kontenliste (ADR 0243): `DatevKonto` über `apps/bank/datev_konten.py` (`lesen()`, `uebernehmen()`
  – löscht nie, hebt die Sachkontenlänge; `auswahl()` für die Auswahlmenüs; `vorschlaege()` nach
  Namen, nur übernommen, was abgehakt ist, `anwenden(kennung)` mit `Zeile.quelle`-Kennungen
  `e:`/`b:`/`k:`/`a:`); Lernen in `apps/bank/datev_lernen.py`: `konto_setzen()` merkt das Konto über
  die Kategorie (nie eine eigene Liste von Empfängern), `auswerten()` vergleicht den Buchungsstapel
  des Steuerbüros über das Belegfeld. Seite `views_datev.konten`.
- Beispieldateien neben jeder Seite, die eine Tabelle in eigenem Format einliest: `apps/core/beispieldatei.py`
  (in `AppConfig.ready` mit `registrieren(kennung, dateiname, rechte, erzeugen)` anmelden – Kopfzeile aus den
  Spaltenlisten des Codes, genau **eine** erfundene Zeile; Ziele von „Daten importieren“ kommen von selbst als
  `import-<kennung>`), in der Vorlage `{% load liste %}{% beispieldatei "kennung" %}`; `tests/test_beispieldateien.py`
  liest jede mit dem Leser ihrer Seite. Neue Einlese-Seiten ebenso anschließen; nicht für Exporte fremder Programme.
- Datenimport aus CSV/Excel (ADR 0078): App `datenimport` – `lesen.py` (CSV/xlsx), `zuordnung.py`
  (Spaltenvorschlag, Vorlagen), `abgleich.py` (neu/Konflikt/Ergänzung/Dublette/fehlt, Wahl je
  Feld, für alle Ziele gleich), Ziele in `ziele.py` (Ausgabestellen, Kundengruppen, Mitarbeitende, Adressbuch,
  Mitglieder, Kundenstamm; Kontobuchungen über `buchungen.csv`, `Buchung.importiert`).
  Neue Ziele dort ergänzen. Kundenstamm: Assistent schreibt ins Importformat um, Ergänzen in
  `apps/kunden/import_ergaenzen.py`; Haushalt in den Papierkorb über `apps/kunden/entfernen.py`.
- Nachtmodus (ADR 0164): `Benutzer.darstellung` (hell/dunkel/wie das Gerät, nur auf „Mein Konto“),
  `data-nacht` am `<html>` (bei „Wie das Gerät“ über `static/js/darstellung.js`); dunkle Farben am
  Ende von bintafeln.css unter `:root[data-nacht]`. In CSS Flächen und Schrift über die Variablen
  (`--flaeche`, `--flaeche-2`, `--text`, `--rand`); eine neue Regel mit fester heller Fläche bekommt
  dort ein dunkles Gegenstück. PDFs, Unterschriftsfelder und Vorschauen bleiben hell.
- Überraschungen auf der Anmeldeseite an Festtagen: `apps/core/anlaesse.py` und
  `templates/includes/anlass.html` (SVG + CSS, kein JavaScript; ADR 0079); zusätzlich einmal je Tag
  und Gerät auf der ersten angemeldeten Seite (`anlaesse.nach_anmeldung()`, `{% anlass_einmal %}`; in
  Tests über `anlaesse.NACH_ANMELDUNG` aus).
- Seite aus einem Ablauf in einem anderen Menübereich geöffnet (Serienbrief aus Jahreshauptversammlung oder
  Adressbuch): Die öffnende Seite hängt `?von=<eigene Adresse>` an (`apps/core/herkunft.py`: `von()` – nur eigene
  Adressen, `anhaengen()`); `menue.menue()` hält dann den Eintrag der Herkunft aktiv, die Seite zeigt
  „← Zurück zu …“ (`menue.aktiver_titel()`, Knopf mit `data-zurueck-fest`). Neue solche Übergänge ebenso anschließen.
  „Text des Briefs ändern“ in der Vorschau des Serienbriefs: `schritt=text` merkt Auswahl und Häkchen in der Sitzung
  (`views.WEITER`), öffnet die Vorlage mit `?zurueck=` (nur die Seite „Serienbrief erstellen“,
  `_zurueck_zum_brief()`) und zeigt danach unter `?weiter=1` dieselbe Vorschau neu.
- Serienbriefe (ADR 0047, 0088): Was anderswo an viele hinausgeht (Bescheinigungen, Bitte um die Anschrift, Einladungen an Kunden und zur Warteliste), steht als Zeile in der Liste „Versände“ – nur über `apps/serienbriefe/versand.py` (`festhalten()`, `eintragen()` – wächst je `kennung`; Empfänger-Schlüssel nur, wo es in die Auskunft gehört; `mail_art` = Art im Archiv „Gesendete Mails“); neue Massen-Mails dort anschließen. Wo eine Vorlage in einem Auswahlmenü gewählt wird, merkt `apps/serienbriefe/merken.py` die letzte Wahl je Stelle und Konto (`gemerkt()`, `vorlage(benutzer, ort, sonst)`, `merken()`; schon beim Wählen über `static/js/vorlage_merken.js`: `<select data-vorlage-merken="{% url 'serienbriefe:vorlage_merken' %}" data-ort="…">`, Stelle in `merken.ORTE`) – neue Auswahlmenüs dort anschließen. Vorlagen-Text und Fußzeile als bereinigtes HTML aus
  `static/js/html_editor.js` (Platzhalter gespeichert als `{name}`, im Editor als Feld über
  `data-platzhalter`, Kärtchen mit `data-platzhalter-karte`; Namen in `empfaenger.NAMEN`).
  Einsetzen (Werte immer maskiert), alte Textvorlagen, HTML→ReportLab und Mail in
  `apps/serienbriefe/gestaltung.py` (`brief()`, `mail()`, `flowables()`); PDF in `brief.py`.
  Live-Vorschau neben dem Editor: `views.vorlage_bild` (erste Seite als PNG über pypdfium2,
  Seitenzahl im Kopf `X-Seiten`), geladen von `static/js/brief_vorschau.js`.
  Platzhalter `{hinweis_email}`: Text aus `SpendenEinstellungen.hinweis_ohne_email`, nur bei Empfängern
  ohne E-Mail-Adresse (`empfaenger.hinweis_email()`); leer nimmt er seinen Absatz mit (`OHNE_ABSATZ`).
  Grafiken (ADR 0138): `Grafik` + `apps/serienbriefe/grafiken.py` (`speichern()` verkleinert und
  speichert ohne Metadaten neu, `aus_src()` nur eigene Adressen, `fuer_mail()` → `cid:`); im Text
  `<img src="…/grafiken/<pk>/" width="25%|50%|100%">`; Mails mit Bildern über
  `mail.senden(..., bilder=…)`; nie Bilder aus dem Internet abrufen.
  Grafiken frei auf der Seite (ADR 0166, z. B. Unterschriften): `Vorlage.freie_grafiken` (mm ab
  links oben, erste/letzte Seite), Prüfen, Zeichnen und Mail nur über `apps/serienbriefe/frei.py`;
  verschieben in der Vorschau über `static/js/brief_frei.js` (die Live-Vorschau zeichnet sie nicht
  selbst). `grafiken.speichern(..., freistellen=True)` macht Weiß durchsichtig; PDF → erste Seite.
  Empfänger: ein Feld mit Häkchen (`empfaenger.wahl()` – feste Gruppen aus `GRUPPEN` und jede
  aktive Adresskategorie als `kat:<pk>`), mehrere Häkchen führt `empfaenger.zusammen()` ohne
  Dubletten zusammen; je Gruppe sucht `suchen()` (Ehrenamtliche, Angestellte und Ehemalige wie die
  Listen unter „Verein → Team“; Quelle `liste`: die im Adressbuch unter „Liste zusammenstellen“
  gewählten Personen, nur in der Sitzung unter `emp.LISTE_SITZUNG`, nie gespeichert); in der
  Vorschau jeder Empfänger zum An- und Abhaken (`an`, gilt nur zur selben Auswahl:
  `views._auswahl_kennung()`); „Nur mit Einwilligung“ ist zunächst aus. Brief ohne Empfänger
  (Quelle `empfaenger.OHNE`, `ohne_empfaenger(exemplare)`): keine Anschrift, neutrale Anrede, nur
  als PDF und für sich allein.
- Spenden: `Spende.fremdbeleg` (ADR 0128) kennzeichnet Spenden mit Beleg aus einem anderen
  Programm (von Hand an der Spende änderbar; `fremdbeleg_von_hand` schützt das vor dem Einlesen); ohne solchen Beleg
  vermerkt `Spende.verschickt_von_hand` dasselbe von Hand – „anderswo verschickt“ fragt deshalb immer
  `Spende.verschickt_q()` bzw. `anderswo_verschickt` ab, nie `fremdbeleg` allein; `Spende.anmerkung` ist intern
  (auf keiner Bestätigung) und über `views.anmerkung` auch bei bestätigten Spenden änderbar, die sonst nur
  lesbar öffnen (`views._bestaetigte_zeigen()`); „versendet“ bekommt nie eine Bestätigung aus bintafeln, „offene“ bestätigt bintafeln
  selbst (eine einzeln, mehrere im Jahr als Sammelbestätigung, dann ohne den fremden Beleg) – die
  Regel steht nur in `bestaetigung.offene_geldspenden()` und `dank._beizulegende()`; Übersicht aller
  Spender eines Jahres in `bestaetigung.spenderuebersicht()`. Zu welchem Jahr eine ausgestellte
  Bestätigung gehört, sagt nur `bestaetigung.im_jahr()`/`jahr_von()` (Jahr der Spenden, nicht des Ausstellens).
  „Keine Bescheinigung gewünscht“ je Spende (ADR 0266): `Spende.ohne_bescheinigung`, nur von Hand
  (`views.versand_vermerk`); `offene_geldspenden()` lässt sie weg, Dankesbrief bleibt möglich; der Zweck
  gibt nur einen Hinweis (`Spende.keine_bescheinigung_im_text`), nie automatisch markieren.
  Eingescannte Unterschrift (ADR 0130): `Unterschrift` je Konto (`apps/spenden/unterschrift.py`),
  nie die eines anderen Kontos anzeigen oder benutzen; `bestaetigung.unterschreiben()` nimmt nur
  die der Person, die ausstellt; das unterschriebene PDF liegt als `Ausfertigung` und wird nicht
  neu berechnet (`bestaetigung.pdf()` gibt es aus).
  Aussehen der Bestätigung wie der bekannte Vordruck (ADR 0136): gezeichnet in
  `apps/spenden/vordruck.py` mit festen Maßen (nicht über den `Pdf`-Rahmen), Betrag ziffernweise
  (`vordruck.ziffern()`), Satz zur maschinellen Erstellung nur mit
  `SpendenEinstellungen.maschinell_angezeigt`. Stempel der Tafel (ADR 0137) als
  `SpendenEinstellungen.stempel` (verschlüsselt, `unterschrift.stempel_speichern()`); Unterschrift
  und Stempel werden beim Hochladen freigestellt (`unterschrift.freistellen()`, weiß → durchsichtig).
  Spende ohne Geldfluss (Verzicht auf Erstattung oder auf eine Rechnung): Geldspende mit
  `verzicht_aufwand` oder Zahlungsweg `auswahl.ZAHLUNGSWEG_OHNE_GELD`; wer Spenden ohne Kontoumsatz
  sucht (zuordnen, doppelte), schließt sie mit `Spende.ohne_geld_q()` aus.
  Kategorie „Spender“ setzt `Spende.save()` über `adressen.models.als_spender_markieren()` (nur
  hinzufügen, nicht bei `mitgliedsbeitrag`, ADR 0132).
  Spendenentwicklung (Grafiken je Jahr) in `apps/spenden/entwicklung.py`, gezeichnet mit
  `apps/statistik/diagramme.py`, Abschnitte wie in der Statistik (`statistik/_abschnitt.html`).
  Jahresvergleich (Anzahl je Monat, Höhe, Spender): `entwicklung.vergleichsjahre()` (höchstens fünf, kommen von
  selbst dazu), im laufenden Jahr immer derselbe Zeitraum; gruppierte Balken `diagramme.balken_gruppen()`.
  Zuwendungsbestätigungen und Dankesbriefe nur mit vollständiger Anschrift (ADR 0265):
  `Adresse.anschrift_vollstaendig`/`vollstaendig_q()`, geprüft in `bestaetigung.anschrift_pruefen()` (beim
  Ausstellen), `jahresliste()`, `versand.planen()` und `dank.auswahl()` – nie nur in der Oberfläche.
  Spender ohne vollständige Anschrift per E-Mail um ihre Adresse bitten (ADR 0278): nur über
  `apps/spenden/anschrift.py` (`betroffene()`, `erreichbare()` – Liste und Zahl am Knopf nur mit E-Mail-Adresse beim
  Spender oder im Zweck, `senden()` – Vorlage mit `Vorlage.verwendung = ANSCHRIFT`,
  Vermerk `AnschriftAnfrage`; E-Mail aus dem Zweck nur als Vorschlag, `email_uebernehmen()`), Seiten in
  `views_anschrift.py`; Antworten liest bintafeln nicht.
  Zuwendungsbestätigung zu einer Spende verschicken (ADR 0236): ein Vorgang von der Seite der Spende
  (Zusammenstellen → Vorschau → Ergebnis), Regeln nur in `apps/spenden/versand.py` (`planen()`,
  `vorschau()` – stellt nur zum Schein aus und rollt zurück, `senden()`, `drucken()`), Ansichten in
  `views_versand.py`; Dankesbrief aus der Vorlage mit `Vorlage.verwendung = SPENDENDANK` (Sachspenden
  `SPENDENDANK_SACH`, `versand.standard_vorlage(spende)`), per Mail als gestaltetes HTML
  (`gestaltung.mail_html()`, in der Vorschau änderbar), nie als Dankes-PDF; Versand
  vermerkt an der Bestätigung (`versandt_*`).
  Bescheinigungen für viele Spender in einem geführten Ablauf (ADR 0284): „Finanzen → Spenden →
  Bescheinigungen verschicken“, Regeln nur in `apps/spenden/sammelversand.py` (`gruppen(jahr)` –
  per E-Mail / per Post / Anschrift fehlt, auch ausgestellte, noch nicht verschickte; `portion()`
  arbeitet den Lauf aus der Sitzung in Portionen ab, je Spender über `versand.senden()`/`drucken()`,
  nie etwas schon Verschicktes noch einmal), Seiten in `views_sammel.py`; Mails nehmen die Vorlage
  mit `Vorlage.verwendung = SPENDENDANK_MAIL`, sonst die des Briefs (`standard_vorlage(weg)`).
  Fehlerhafte Bestätigung löschen nur über `bestaetigung.loeschen()` (Papierkorb, Spenden wieder offen,
  Nummer nicht neu vergeben; ADR 0237) – verschickte besser `stornieren()`.
  Dankesbriefe für einen einzelnen Spender: `dank.auswahl(…, name=…)` (Feld „Nur ein bestimmter Spender“); hochgeladene
  Belege bietet der Dankesbrief nur an, wenn `belege_hochladen` an ist und `module.fremdbelege()` gilt (Module mit
  `Modul.fremdbelege`, z. B. `vereinsportal` – nie ein Modul beim Namen abfragen).
  Import in `apps/spenden/importieren.py` (ADR 0055, `belegnummer` gegen Dubletten),
  Dankesbriefe und hochgeladene Belege in `apps/spenden/dank.py` (ADR 0056; PDFs zusammenfügen
  mit `pypdf`, Mail-Anhänge über `mail.senden(..., anhaenge=…)`).
- Browser-Tests in `tests/e2e/` (Playwright, ADR 0066): nur mit `pytest -m e2e`, Abhängigkeiten in
  `requirements-e2e.txt`, eigener CI-Job `e2e`. JavaScript-Fehler lassen sie scheitern; neue
  JavaScript-Funktionen dort mit einem Ablauf abdecken.
- Commit-Beschreibungen: Stichpunkte mit „- “ erscheinen auf der Update-Seite unter „Was ist neu?“
  (`aenderungen()` in `docker/updater/updater.sh`), also verständlich für die Tafeln formulieren.
- Shell-Skripte müssen `shellcheck` bestehen. Änderungen an Sicherung oder Wiederherstellung
  deckt `tests/sicherung_e2e.sh` ab (läuft in CI im Job `docker`).
