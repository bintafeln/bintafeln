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
  Liste zeigt „📎 Beleg“ und hat den Filter „ohne Beleg / mit Beleg“.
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
  die Buchung zwischen 14 Tagen davor und 75 Tagen danach liegen; sonst ist sie kein Vorschlag.
- Der **Name** zählt mit: Wörter der Rechnung, die auch im Namen einer Buchung vorkommen (nur
  diese werden gemerkt, `erkannt["namen"]`), und die Wörter des Dateinamens – nie der Name der Tafel.
- Angehakt wird weiter nur bei Betrag und Nummer oder IBAN. Vorgewählt ohne Haken ist eine
  Buchung nur, wenn bei genau einer Betrag, Name und Zeitraum stimmen; sonst ist nichts vorgewählt.
- `erkannt["stand"]`: Rechnungen, die mit einer älteren Fassung gelesen wurden, liest bintafeln neu.
