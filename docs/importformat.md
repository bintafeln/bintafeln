# Importformat für den Kundenstamm

Version 1.7

| Version | Änderung |
|---|---|
| 1.7 | Neue Kundennummern in `haushalte.csv` dürfen nur Buchstaben, Ziffern, `-` und `/` enthalten. Nummern, die es in bintafeln schon gibt, bleiben wie bisher möglich. |
| 1.6 | neuer erlaubter Wert `verstorben` in der Spalte `status` von `haushalte.csv`. Dateien der Version 1.5 bleiben gültig. |
| 1.5 | neue optionale Spalte `kontostand` in `abholungen.csv` (Kontostand nach dem Besuch). Daraus rechnet „ergänzen“ den wirklich gezahlten Betrag. `beitrag` ist der fällige Beitrag, keine Zahlung. Dateien der Version 1.4 bleiben gültig. |
| 1.4 | neue optionale Datei `buchungen.csv` (Kontobuchungen). Beim Ergänzen darf `haushalte.csv` fehlen: Dann werden die übrigen Dateien vorhandenen Haushalten hinzugefügt (Nachreichen in Teilen). Dateien der Version 1.3 bleiben gültig. |
| 1.3 | Das Format bleibt gleich. Neu: Der Import kann den Kundenstamm auch ergänzen statt ersetzen (siehe Grundsätze), und der Import-Assistent nimmt beliebige CSV- und Excel-Dateien und schreibt sie in dieses Format um (ADR 0078). |
| 1.2 | leeres `wochentage` in `kundengruppen.csv` überschreibt keine in bintafeln eingetragenen Wochentage mehr. Dateien bleiben gültig. |
| 1.1 | neue optionale Dateien `abholungen.csv` und `ausnahmen.csv`. Dateien der Version 1 bleiben gültig. |
| 1 | erste Fassung |

Dies ist das **einzige** Format, das bintafeln für den Kundenstamm einliest. Es ist offen
dokumentiert und unabhängig von jedem Altsystem. Werkzeuge, die Daten aus einem bestimmten
Altsystem in dieses Format bringen, gehören nicht in das bintafeln-Repository (ADR 0006).

Beispieldateien mit erfundenen Daten: [beispiele/import/](beispiele/import/)

## Grundsätze

- **Art des Imports:** Nach der Prüfung wird gewählt (ADR 0078):
  - **Vollaustausch:** Der Import ersetzt den gesamten Kundenstamm. Wer in der neuen Datei fehlt,
    ist danach nicht mehr im Kundenstamm (je Haushalt abwählbar). Daten, die bintafeln selbst führt
    (Dokumente, Historie, Zugriffsprotokoll), bleiben über die Kundennummer erhalten (siehe
    Fachkonzept). Die Regeln „Fehlt eine optionale Datei, wird dieser Teil geleert“ gelten nur hier.
  - **Hinzufügen und aktualisieren:** Neue Haushalte werden angelegt, bei vorhandenen werden die
    Unterschiede je Feld zur Wahl gestellt. Verglichen wird nur, was die Dateien liefern; leere
    Zellen und fehlende Spalten oder Dateien ändern nichts. Angehörige, Abholberechtigte und Sperren
    eines Haushalts werden als Ganzes übernommen, wenn man sie wählt. Abholungen, Ausnahmen und
    Anmerkungen und Kontobuchungen kommen dazu, wenn es sie (gleiches Datum bzw. gleicher Text)
    noch nicht gibt.
  - **Nur neue hinzufügen:** Nur neue Haushalte; Unterschiede werden angezeigt, aber nur übernommen,
    wenn man sie einzeln wählt. Abholungen, Ausnahmen, Anmerkungen und Buchungen, die es noch nicht
    gibt, kommen auch hier dazu (es sind neue Einträge, nichts wird geändert).
- **Alles oder nichts:** Entweder wird alles Gewählte übernommen oder gar nichts. Ein
  fehlerhafter Import hinterlässt den alten Stand.
- **Erst prüfen, dann übernehmen:** Nach dem Hochladen zeigt bintafeln einen Prüfbericht. Erst nach
  Bestätigung wird importiert. **Fehler** verhindern den Import, **Warnungen** nicht.
- **Sicherung:** Der Import startet nur, wenn die letzte erfolgreiche Sicherung höchstens
  24 Stunden alt ist.
- **Nur aktuelle Kunden:** Übernommen werden sollten nur Haushalte, die aktuell zur Tafel kommen.
  Ehemalige Kunden gehören nicht in den Import (Datensparsamkeit).
- Die hochgeladenen Dateien werden **nicht** aufbewahrt. Protokolliert werden Zeitpunkt, wer,
  Anzahl der Datensätze und eine Prüfsumme.

## Dateien

| Datei | Pflicht | Inhalt |
|---|---|---|
| `haushalte.csv` | **ja** | ein Haushalt je Zeile, mit Hauptperson |
| `personen.csv` | nein | Angehörige (ohne Hauptperson) |
| `abholer.csv` | nein | Abholberechtigte |
| `sperren.csv` | nein | Sperren |
| `bemerkungen.csv` | nein | interne Anmerkungen |
| `kundengruppen.csv` | nein | Kundengruppen mit Ausgabestelle und Termin |
| `abholungen.csv` | nein | einzelne Abholungen innerhalb der Aufbewahrungsfrist |
| `ausnahmen.csv` | nein | erteilte Ausnahmen innerhalb der Aufbewahrungsfrist |
| `buchungen.csv` | nein | Kontobuchungen (Kundenkonto) innerhalb der Aufbewahrungsfrist |

**Minimalfall:** Nur `haushalte.csv` mit Kundennummer, Vor- und Nachname. Alles andere ist
optional und kann später ergänzt werden, sobald vollständigere Daten vorliegen.

Fehlt eine optionale Datei, wird dieser Teil beim Import **geleert** (Vollaustausch). Der
Prüfbericht weist darauf hin, wenn vorher Daten vorhanden waren.

## Allgemeine Regeln

| Regel | Festlegung |
|---|---|
| Zeichenkodierung | UTF-8 (mit oder ohne BOM). In Excel: „Speichern unter“ → „CSV UTF-8 (durch Trennzeichen getrennt)“ |
| Trennzeichen | Semikolon `;`. Felder mit Semikolon oder Zeilenumbruch in doppelte Anführungszeichen setzen |
| Erste Zeile | Spaltenüberschriften genau wie unten (Groß-/Kleinschreibung egal). Reihenfolge beliebig. Unbekannte Spalten → Warnung, werden ignoriert |
| Datum | `TT.MM.JJJJ` oder `JJJJ-MM-TT` |
| Uhrzeit | `HH:MM` |
| Ja/Nein | `ja`/`nein`, `1`/`0`, `wahr`/`falsch` |
| Betrag | Euro mit Komma oder Punkt als Dezimaltrenner, z. B. `1,50`, `-3,00 €`, `1.234,50` |
| Leere Zelle | Angabe nicht vorhanden |
| Kundennummer | Text, höchstens 20 Zeichen. Führende Nullen bleiben erhalten (`00123` ≠ `123`) |
| Leerzeichen | am Anfang und Ende einer Zelle werden entfernt |

## haushalte.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | eindeutig; nur Buchstaben, Ziffern, `-` und `/` (keine Leerzeichen). Nummern, die es in bintafeln schon gibt, bleiben auch mit anderen Zeichen möglich |
| `nachname` | **ja** | Hauptperson |
| `vorname` | **ja** | Hauptperson |
| `anrede` | | Hauptperson, z. B. Frau, Herr, leer |
| `geburtsdatum` | | Hauptperson |
| `staatsangehoerigkeit` | | Hauptperson |
| `familienstand` | | Hauptperson, z. B. ledig, verheiratet. Je Tafel abschaltbar |
| `status` | | `aktiv`, `pausiert`, `gesperrt`, `beendet`, `verstorben`. Leer = `aktiv` |
| `kundengruppe` | | Kürzel **oder** Name einer Kundengruppe |
| `ausgabestelle` | | Ausgabestelle der Kundengruppe. Wird genutzt, wenn die Kundengruppe noch nicht bekannt ist |
| `kunde_seit` | | Datum |
| `ausweis_gueltig_bis` | | Datum |
| `letzter_besuch` | | Datum der letzten Abholung |
| `einkommensart` | | Bezeichnung, z. B. „Bürgergeld“. Unbekannte Arten werden angelegt (Warnung) |
| `strasse` | | Straße und Hausnummer |
| `plz` | | |
| `ort` | | |
| `telefon` | | als Text, damit die führende 0 erhalten bleibt |
| `email` | | |
| `kontostand` | | Stand des Kundenkontos in Euro, z. B. `1,50` oder `-3,00` (€-Zeichen erlaubt) |
| `anzahl_erwachsene` | | nur wenn **keine** `personen.csv` geliefert wird; mit Hauptperson |
| `anzahl_kinder` | | nur wenn **keine** `personen.csv` geliefert wird |
| `zusatz_<schluessel>` | | Zusatzfeld, siehe unten. Bei Feldern „gilt für Person“ ist es der Wert der Hauptperson |

## personen.csv (Angehörige)

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | Haushalt, zu dem die Person gehört |
| `nachname` | **ja** | |
| `vorname` | **ja** | |
| `anrede` | | |
| `geburtsdatum` | | ohne Geburtsdatum kann bintafeln nicht zwischen Kind und Erwachsenem unterscheiden (Warnung) |
| `staatsangehoerigkeit` | | |
| `zusatz_<schluessel>` | | Zusatzfelder „gilt für Person“ |

Die Hauptperson steht immer in `haushalte.csv`, nicht hier.

## abholer.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | Haushalt, für den abgeholt werden darf |
| `nachname` | **ja** | |
| `vorname` | **ja** | |
| `geburtsdatum` | | |
| `eigene_kundennummer` | | falls die abholende Person selbst Kunde ist |

## sperren.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | |
| `von` | **ja** | Datum |
| `bis` | | Datum. Leer = unbefristet |
| `begruendung` | | |
| `eingetragen_von` | | Name als Text |

## bemerkungen.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | |
| `datum` | **ja** | Datum |
| `text` | **ja** | mehrzeilig möglich (in Anführungszeichen) |
| `verfasst_von` | | Name als Text |

Ob Anmerkungen überhaupt übernommen werden, ist eine Einstellung je Tafel. Ist sie aus, wird
`bemerkungen.csv` ignoriert (Warnung).

## kundengruppen.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kuerzel` | **ja** | eindeutig, wird in `haushalte.csv` verwendet |
| `name` | **ja** | |
| `ausgabestelle` | **ja** | Name der Ausgabestelle. Unbekannte werden angelegt |
| `wochentage` | | z. B. `Mo`, `Di,Do`. Erlaubt: Mo, Di, Mi, Do, Fr, Sa, So. Leer = in bintafeln eingetragene Wochentage bleiben. Ohne Wochentage zeigt die Ampel Gelb, weil sie nicht prüfen kann, ob heute dran ist |
| `uhrzeit` | | Beginn, z. B. `14:30` |
| `maximum` | | höchstens so viele Haushalte |
| `aktiv` | | Ja/Nein, leer = ja |

Fehlt `kundengruppen.csv`, werden Kundengruppen, die in `haushalte.csv` vorkommen, mit dem dort
angegebenen Kürzel oder Namen und gegebenenfalls der Ausgabestelle angelegt (Warnung). Bestehende
Kundengruppen bleiben erhalten.

## abholungen.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | |
| `datum` | **ja** | Datum der Abholung |
| `uhrzeit` | | `HH:MM` |
| `beitrag` | | fälliger Beitrag in Euro (was die Abholung kostet), keine Zahlung |
| `kontostand` | | Kontostand des Kunden **nach** dem Besuch, z. B. `-1,50`. Nur beim Ergänzen: bintafeln bucht dann, was wirklich gezahlt wurde – gezahlt = Beiträge + Kontostand danach − Kontostand vorher (der Stand in bintafeln vor dem Einlesen). Wer im Voraus bezahlt hat, zahlt so 0 € (aus Guthaben), Mehrzahlungen werden Einzahlungen, Fehlbeträge angeschrieben; am Ende steht das Konto auf diesem Wert. Tage mit schon vorhandener Abholungs-Buchung (Einlass, `buchungen.csv`) werden nicht doppelt gebucht. Ohne diese Spalte entsteht keine Kassenbuchung. |
| `ausgabestelle` | | Name der Ausgabestelle. Leer = die Ausgabestelle der Kundengruppe des Haushalts. Unbekannte werden angelegt (Warnung) |
| `eingetragen_von` | | Name als Text |

## ausnahmen.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | |
| `datum` | **ja** | Tag, für den die Ausnahme gilt |
| `begruendung` | | |
| `eingetragen_von` | | Name als Text |

Für Abholungen und Ausnahmen gilt eine **Aufbewahrungsfrist** (Einstellung je Tafel, Vorgabe
3 Jahre). Zeilen mit einem älteren Datum werden nicht übernommen (Warnung). In bintafeln werden
ältere Einträge automatisch gelöscht (ADR 0011).

## buchungen.csv

| Spalte | Pflicht | Hinweis |
|---|---|---|
| `kundennummer` | **ja** | |
| `datum` | **ja** | Datum der Buchung |
| `betrag` | **ja** | positiv = Gutschrift (z. B. Einzahlung), negativ = Belastung (z. B. Abholung auf Rechnung) |
| `uhrzeit` | | `HH:MM` |
| `art` | | `abholung`, `einzahlung` oder `korrektur`. Leer: aus dem Vorzeichen (positiv = Einzahlung, negativ = Abholung) |
| `bar` | | dabei bar eingenommener Betrag; leer = 0 |
| `ausgabestelle` | | Name der Ausgabestelle. Unbekannte werden angelegt |
| `bemerkung` | | höchstens 200 Zeichen |
| `eingetragen_von` | | Name als Text |

Der **Kontostand** kommt weiter aus `haushalte.csv`. Ist er dort leer, berechnet bintafeln ihn aus
den Buchungen (Warnung). Buchungen älter als die Aufbewahrungsfrist für Buchungen (Einstellung
„Ausgabe“, Vorgabe 10 Jahre) werden nicht übernommen. Ein Vollaustausch mit `buchungen.csv`
ersetzt nur früher importierte Buchungen; in bintafeln gebuchte bleiben für die Kasse erhalten.
Beim Ergänzen kommen nur Buchungen dazu, die es noch nicht gibt (gleiches Datum, Betrag und Art).

## In Teilen importieren

Große Bestände (z. B. über 10.000 Haushalte mit allen Abholungen) lassen sich in Teilen einspielen,
jeweils mit „Hinzufügen und aktualisieren“:

1. zuerst `haushalte.csv` (auch aufgeteilt, z. B. je Ausgabestelle; nicht gelieferte Haushalte
   bleiben stehen),
2. danach die übrigen Dateien, auch ohne `haushalte.csv` und auch aufgeteilt (z. B. Abholungen je
   Jahr). Sie werden vorhandenen Haushalten hinzugefügt; was es schon gibt, kommt nicht doppelt.

Ohne `haushalte.csv` ist kein Vollaustausch möglich. Eine Kundennummer, die weder in der Datei noch
in bintafeln vorkommt, bleibt ein Fehler.

## Zusatzfelder

Zusatzfelder legt die Tafel **vorher** in bintafeln an (Schlüssel, Bezeichnung, gilt für Haushalt
oder Person, Typ, gegebenenfalls Auswahloptionen, besondere Kategorie). Im Import heißt die Spalte
`zusatz_` plus Schlüssel, z. B. `zusatz_schwerbehindert`.

| Typ | erlaubte Werte |
|---|---|
| Ja/Nein | wie oben |
| Auswahl | eine der eingestellten Optionen (Groß-/Kleinschreibung egal) |
| Text | beliebig |
| Datum | wie oben |

Ein Wert, der nicht passt, wird nicht übernommen (Warnung). Eine Spalte `zusatz_…` ohne angelegtes
Zusatzfeld wird ignoriert (Warnung).

Mitgeliefert und ohne Einrichtung nutzbar sind die Merkmale (Ja/Nein, gilt für Person; ADR 0071)
`zusatz_schwerbehindert`, `zusatz_vegetarier`, `zusatz_hilfe_einkauf`, `zusatz_taub`,
`zusatz_stumm` und `zusatz_blind`. Leer bedeutet „nein“. Das Format selbst ändert sich dadurch
nicht.

## Prüfbericht

**Fehler** (Import nicht möglich):

- `haushalte.csv` fehlt, oder eine Pflichtspalte fehlt
- Datei nicht in UTF-8 lesbar oder kein Semikolon als Trennzeichen erkennbar
- leere Pflichtangabe in einer Zeile
- doppelte Kundennummer in `haushalte.csv`
- Kundennummer in einer anderen Datei, die es weder in `haushalte.csv` noch in bintafeln gibt
- unlesbares Datum in einem Pflichtfeld
- doppeltes Kürzel in `kundengruppen.csv`
- unbekannter Status

**Warnungen** (Import möglich):

- unlesbares Datum oder unlesbarer Betrag in einem optionalen Feld (Angabe wird leer gelassen)
- Geburtsdatum in der Zukunft oder mehr als 120 Jahre zurück (Angabe wird leer gelassen)
- Ausweis abgelaufen
- Angehörige ohne Geburtsdatum
- Telefonnummer, die nicht mit 0 oder + beginnt (vermutlich ging beim Speichern als Zahl die
  führende 0 verloren)
- Kundengruppe, Ausgabestelle oder Einkommensart unbekannt (wird angelegt)
- unbekannte Spalte, unpassender Zusatzfeld-Wert
- optionale Datei fehlt, obwohl vorher Daten dieser Art vorhanden waren
- Angabe zu einem Feld, das die Tafel abgeschaltet hat (wird nicht gespeichert)
- Abholung oder Ausnahme älter als die Aufbewahrungsfrist (wird nicht übernommen)

Der Bericht nennt zu jeder Meldung Datei und Zeilennummer, aber **keine Inhalte** der Zeile. So
lässt er sich auch weitergeben, ohne Personendaten offenzulegen.

## Hinweise für die Umwandlung aus Tabellen-Exporten

Viele Programme exportieren Listen als Excel-Tabelle. Damit daraus eine `haushalte.csv` wird:

1. Titel- oder Leerzeilen **über** den Spaltenüberschriften löschen. Die erste Zeile müssen die
   Überschriften sein.
2. Liegen mehrere Dateien vor (z. B. eine je Kundengruppe), sie untereinander zu einer
   zusammenfügen, die Überschrift nur einmal.
3. Spaltenüberschriften in die Namen dieses Formats umbenennen. Nicht benötigte Spalten löschen,
   vor allem solche mit Angaben, die bintafeln bewusst nicht speichert (z. B. Einkommenshöhe).
4. Spalten mit Kundennummer, PLZ und Telefon als **Text** formatieren, damit führende Nullen
   erhalten bleiben.
5. Als „CSV UTF-8 (durch Trennzeichen getrennt)“ speichern.

## Nicht Teil des Formats

Bewusst nicht vorgesehen sind: Dokumente und Ausweiskopien und die Höhe des Einkommens.
