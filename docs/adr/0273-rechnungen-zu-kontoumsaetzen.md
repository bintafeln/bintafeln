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

Das automatische Zuordnen (Text der Rechnung lesen, Rechnungsnummer, Betrag und IBAN mit den
Buchungen vergleichen, Vorschau zum Bestätigen) folgt als eigener Schritt.

## Begründung

Ein Modell für beides hält Ansehen, Papierkorb und Datensicherung an einer Stelle. Erst hochladen,
dann zuordnen erlaubt den Stapel-Upload; nichts wird ohne einen Menschen zugeordnet. Nur Scans zu
verkleinern spart dort Platz, wo er verloren geht, ohne gute PDFs zu verschlechtern.
