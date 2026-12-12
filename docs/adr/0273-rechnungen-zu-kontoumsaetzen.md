# ADR 0273: Rechnungen und Belege zu Kontoumsätzen

## Problem

Belege gab es nur an von Hand eingetragenen Buchungen der Barkasse (ADR 0205). Zu abgerufenen
Bankumsätzen lagen die Rechnungen weiter auf Papier oder verstreut in Postfächern; wer prüft, muss
Buchung und Rechnung von Hand zusammensuchen. Viele Rechnungen einzeln an Buchungen zu hängen ist
zu mühsam, und unverkleinerte Scans füllen den Server und jede Sicherung.

## Entscheidung

- `bank.Beleg` gilt für jede Buchung – Eingang oder Ausgang, Bankkonto oder Konto ohne Bank.
  `Beleg.umsatz` darf leer sein: Das ist eine hochgeladene Rechnung, die noch keiner Buchung
  zugeordnet ist. Dazu `dateiname`, `groesse` und `groesse_vorher`.
- Regeln nur in `apps/bank/rechnungen.py`: `hochladen()` (mehrere Dateien oder eine ZIP-Datei; was
  nicht geht, wird je Datei gemeldet, der Rest abgelegt), `verkleinern()`, `zuordnen()`, `loesen()`,
  `entfernen()` (Papierkorb). Der Typ richtet sich nach der Endung und wird am Anfang der Datei
  geprüft. Seiten in `views_rechnungen.py`, Recht `bank.umsaetze`.
- Verkleinern: Fotos wie überall nach den Foto-Einstellungen (ADR 0064). Eingescannte PDFs – keine
  Seite hat Text, höchstens 60 Seiten – werden in `BankEinstellungen.beleg_dpi` neu gespeichert,
  wenn das Ergebnis kleiner ist. PDFs mit Text, geschützte und nicht lesbare bleiben unverändert.
  Das Original wird nicht aufbewahrt.
- Zuordnen von Hand: Suche über alle Kontoumsätze (dieselbe wie in der Liste). Auf der Seite
  „ändern“ eines Umsatzes lässt sich eine Rechnung direkt hochladen, lösen oder entfernen. Die
  Liste zeigt „📎 Beleg: “ mit dem Dateinamen und hat den Filter „ohne Beleg / mit Beleg“.
- Keine Löschfrist: Rechnungen sind Buchungsbelege (wie die Kontoumsätze, ADR 0248).
- Rückwärts-Migration: Eine ältere Version kennt keine Belege ohne Buchung; deren Einträge
  entfallen dabei (die Dateien bleiben verschlüsselt liegen). `./betrieb update` sichert vorher.

Das Vorschlagen der Buchung (Text der Rechnung lesen, Rechnungsnummer, Betrag und IBAN mit den
Buchungen vergleichen, Vorschau zum Bestätigen) steht im Nachtrag.

## Begründung

Ein Modell für beides hält Ansehen, Papierkorb und Datensicherung an einer Stelle. Erst hochladen,
dann zuordnen erlaubt den Stapel-Upload; nichts wird ohne einen Menschen zugeordnet. Nur Scans zu
verkleinern spart dort Platz, wo er verloren geht, ohne gute PDFs zu verschlechtern.

## Nachtrag: Rechnungen lesen und Buchungen vorschlagen

Der Name der Datei sagt nur manchmal, zu welcher Buchung eine Rechnung gehört; im
Verwendungszweck steht meist die Rechnungs-, Bestell- oder Kundennummer.

- **Lesen** (`apps/bank/rechnung_lesen.py`): Text aus dem PDF selbst, sonst über Tesseract auf dem
  Server (schon für die Ausweisprüfung installiert) – nichts verlässt den Server. Gelesen werden
  die ersten drei Seiten, einige Rechnungen je Aufruf (`naechste_lesen()`), weil die Texterkennung
  Sekunden je Seite braucht.
- **Gemerkt** wird am `Beleg` nur, woran sich die Buchung erkennen lässt (`erkannt`: Nummern,
  Beträge, IBAN, Datum; `gelesen_am`), nie der Text der Rechnung.
- **Vorschlag** (`vorschlagen()`): Buchungen mit gleichem Betrag oder einer der Nummern im
  Verwendungszweck (ohne Striche und Leerzeichen verglichen). Eindeutig – und nur dann angehakt –
  ist genau eine Buchung ohne Beleg, bei der der Betrag und dazu eine Nummer oder die IBAN
  stimmen. Nur der Betrag zählt als Vorschlag allein, wenn die Buchung zeitlich zur Rechnung
  passt. Zwei Rechnungen bekommen nie dieselbe Buchung angehakt.
- **Nichts von selbst:** Die Seite zeigt die Vorschläge; zugeordnet wird nur, was angehakt und
  bestätigt ist (`views_rechnungen.vorschlaege`).

Nicht umgesetzt: eine Zahlung für mehrere Rechnungen und Teilzahlungen einer Rechnung.

## Nachtrag: strengere Vorschläge

Im ersten Einsatz passten die Vorschläge oft nur im Betrag: Ein einzelner Posten der Rechnung
traf zufällig eine Buchung, oder die Buchung lag Monate von der Rechnung entfernt.

- Es zählt nur der **Rechnungsbetrag** (`rechnungsbetraege()`: hinter „Gesamt“, „Summe“ …, sonst
  der höchste Betrag), nie ein Posten oder der Nettobetrag.
- Das **Datum** ist das hinter „Rechnungsdatum“, sonst das früheste. Stimmt nur der Betrag, muss
  die Buchung zwischen 14 Tagen davor und 45 Tagen danach liegen; sonst ist sie kein Vorschlag.
- Der **Name** zählt mit: Wörter der Rechnung, die auch im Namen einer Buchung vorkommen (nur
  diese werden gemerkt, `erkannt["namen"]`), und die Wörter des Dateinamens – nie der Name der Tafel.
- Angehakt wird weiter nur bei Betrag und Nummer oder IBAN. Vorgewählt ohne Haken ist eine
  Buchung nur, wenn bei genau einer Betrag, Name und Zeitraum stimmen; sonst ist nichts vorgewählt.
- `erkannt["stand"]`: Rechnungen, die mit einer älteren Fassung gelesen wurden, liest bintafeln neu.
- Eine Buchung, die schon einen Beleg hat, wird nicht noch einmal angeboten. Dieselbe Datei
  (gleicher Name, beim Hochladen auf das Byte gleich groß, `rechnungen.gleiche_datei()`) wird
  beim Hochladen abgewiesen; früher doppelt Hochgeladenes bekommt statt eines Vorschlags den
  Hinweis und „Doppelte entfernen“ (Papierkorb).
- Die Seite liest von selbst weiter (`static/js/rechnungen_lesen.js`), der Knopf bleibt als Ersatz.

## Nachtrag: Betrag und Datum als Grundlage

Ein krummer Rechnungsbetrag kommt selten zweimal vor. Deshalb gilt jetzt:

- **Vorgewählt** (ohne Haken) ist die einzige Buchung mit dem Rechnungsbetrag nah am
  Rechnungsdatum.
- **Sicher** – und angehakt, wenn es genau eine ist – ist eine Buchung, bei der der Betrag stimmt
  und dazu die Nummer oder die IBAN, oder nah am Rechnungsdatum der Name oder ein Stück der
  Nummer (`TEIL` = sechs Zeichen). Das ersetzt „angehakt nur bei Betrag und Nummer oder IBAN“.
- Mehrere sichere: Ist eine klar die beste (mehr Gründe), wird sie angehakt; sind sie gleich gut
  (dieselbe Zahlung doppelt gebucht), ist die dem Rechnungsdatum nächste vorgewählt, ohne Haken.
  Mehrere nur mögliche: nichts ist vorgewählt.
- Hinter einer Nummer zählt kein angehängtes Wort („RG262336 Rechnungsdatum“, `_nur_nummer()`).
- Ohne den Rechnungsbetrag gibt es keinen Vorschlag: Eine Nummer allein (die Kundennummer steht
  in jeder Zahlung an denselben Empfänger) brachte Buchungen über ganz andere Beträge.

## Nachtrag: Beträge in Tabellen

Ein Leerzeichen zwischen Zahlen trennt in Rechnungen meist Spalten („19   419,33“ = Steuersatz und
Preis). Als Tausendertrenner gilt deshalb nur der Punkt. Gezeigt wird der Betrag hinter „Gesamt“,
nur ohne ihn der höchste der Rechnung.

## Nachtrag: Kundennummer ist keine Rechnungsnummer

Kunden-, Vertrags- und Mandatsnummer (`DAUERNUMMER`, gemerkt in `erkannt["dauer"]`) stehen in jeder
Zahlung an denselben Empfänger. Bei monatlich gleichen Rechnungen machten sie alle Buchungen „gleich
gut“. Sie zählen deshalb wie der Name: sicher erst zusammen mit dem Rechnungsdatum. Ein Datum hinter
„Rechnungsdatum:“ ist keine Nummer.

## Nachtrag: mehrere Rechnungen, eine Buchung

Versandhändler und Bezahldienste buchen mehrere Bestellungen zusammen ab, zu jeder gibt es eine
Rechnung. `rechnung_lesen._zusammen()` sucht deshalb unter den Rechnungen ohne eindeutige Buchung
Zusammenstellungen aus zwei bis sechs Rechnungen, die höchstens fünf Tage auseinanderliegen und
zusammen genau den Betrag einer Buchung ohne Beleg ergeben. Vorgeschlagen wird nur, wenn es zu der
Buchung genau eine Zusammenstellung gibt und jede Rechnung nur in einer vorkommt – Summen passen
sonst zu oft zufällig. Angehakt nur, wenn bei jeder Rechnung auch Name oder Nummer passt. Zugeordnet
werden die Rechnungen einzeln derselben Buchung; aufgeteilt wird der Umsatz dabei nicht.

Ohne ausdrückliches „Rechnungsdatum“ zählen nur Daten aus dem Jahr vor dem jüngsten der Rechnung.

## Nachtrag: Zusammenstellungen nur mit Bezug zur Buchung

Die Summe allein hat Rechnungen eines Lieferanten einer fremden Buchung vorgeschlagen, nur weil die
Beträge zufällig aufgingen. Eine Zusammenstellung gilt deshalb nur noch, wenn jede Rechnung auch nach
Name oder Nummer zur Buchung gehört (`_gehoert_zusammen()`): Name oder Nummer kehren in der Buchung
wieder, oder die Rechnung stammt vom selben Absender wie eine, deren Nummer im Verwendungszweck steht.
Solche Zusammenstellungen sind angehakt; ohne diesen Bezug gibt es keinen Vorschlag.

Angezeigt wird neben der Rechnung der Betrag, der zur vorgewählten Buchung passt, sonst der
Gesamtbetrag. „Gesamtbetrag inkl. MwSt.“ zählt als Gesamtbetrag (bisher galt die Zeile wegen „MwSt.“
als Teilbetrag, angezeigt wurde dann der Nettobetrag). Hängt an einer Nummer hinter Strich, Punkt oder
Schrägstrich ein Wort („135378-Musterstr.“), gehört es nicht zur Nummer.

## Nachtrag: dieselbe Rechnung als andere Datei

`gleiche_datei()` erkennt nur dieselbe Datei. Wird eine Rechnung ein zweites Mal als andere Datei
hochgeladen (Scan, anderer Name), fand sich bisher „keine passende Buchung“, weil Buchungen mit Beleg
nicht angeboten werden. Passt eine solche Buchung sicher (Betrag und Nummer/IBAN, oder nah am Datum
Name bzw. Teil der Nummer) und keine freie, zeigt die Seite „Vermutlich doppelt“ mit dem vorhandenen
Beleg (`Vorschlag.belegt`). Vorgewählt wird dann nichts; entfernt wird nur von Hand.

## Nachtrag: Leseregeln an echten Belegen geprüft, einheitlicher Dateiname

Die Leseregeln wurden gegen einige hundert echte Belege einer Tafel und ihre Kontoumsätze geprüft –
außerhalb des Repositorys; hinein kommen nur allgemeine Regeln und Tests mit erfundenen Texten. Das
Rechnungsdatum wird jetzt bei gut neun von zehn Belegen gefunden (vorher bei drei von vier):
ausgeschriebene Monate, ISO-Daten, Marken wie „Belegdatum“; Leistungszeitraum, Fälligkeit und
Abbuchung zählen nicht. Umsatzsteuer-, Steuer-, Handelsregister- und ähnliche Nummern sind keine
Rechnungsnummer. Steht kein „Gesamt“ da, gilt der Betrag, zu dem sich ein Netto mit 19 % oder 7 %
nachrechnen lässt (`brutto()`). Der Händler steht vor der Rechtsform (`haendler()`).

Eine gelesene Rechnung heißt danach „Händler JJJJ-MM-TT Betrag EUR Nr Nummer“ (`neuer_name()`); der
hochgeladene Name bleibt in `erkannt["name_vorher"]` – ohne neues Feld, an ihm erkennt
`gleiche_datei()` die Datei wieder. PDFs mit eigenem Text werden schon beim Hochladen gelesen
(`gleich_lesen()`), alle anderen – auch schon zugeordnete – über „Rechnungen lesen und umbenennen“.

Zuordnung: Gebühren des Zahlungsdienstes, Umbuchungen, Gegenbuchungen und Spenden werden nie
angeboten (`_buchungen()`), ein Eingang nur mit Name oder Nummer. Dieselbe Rechnung als andere Datei
gilt bei gleicher Rechnungsnummer und gleichem Betrag als doppelt (`_gleicher_inhalt()`). Gleich
gute Buchungen an verschiedenen Tagen: die dem Rechnungsdatum nächste ist angehakt. Mehrere
Rechnungen bleiben an derselben Buchung angehakt, wenn bei jeder die eigene Nummer im
Verwendungszweck steht.
