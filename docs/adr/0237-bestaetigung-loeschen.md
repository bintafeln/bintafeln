# ADR 0237: Fehlerhafte Zuwendungsbestätigung löschen

## Problem

Eine falsch ausgestellte Zuwendungsbestätigung ließ sich nur stornieren: Sie blieb mit dem Vermerk
„STORNIERT“ in der Liste stehen. Ist der Fehler sofort aufgefallen und die Bestätigung noch nicht
beim Spender, will man sie einfach wieder los sein.

## Entscheidung

- „Löschen“ (Recht `spenden.bestaetigen`) in der Liste der ausgestellten Bestätigungen und auf der
  Seite einer bestätigten Spende („Fehlerhafte Bestätigung löschen“), immer mit Rückfrage.
- Nur über `bestaetigung.loeschen()` → `papierkorb.loeschen()`: die Bestätigung samt Ausfertigungen
  (verschlüsselte PDFs) kommt in den Papierkorb, die Spenden verlieren den Verweis und sind wieder
  offen. Zurückholen hängt sie wieder an – nur Spenden, die inzwischen nicht neu bestätigt sind.
- Die Nummer wird nicht neu vergeben (`naechste_nummer()` zählt über `SpendenEinstellungen`
  weiter), damit es nie zwei Bestätigungen mit derselben Nummer gibt.
- Stornieren bleibt für Bestätigungen, die der Spender schon hat.

## Begründung

Ein Tippfehler soll sich ohne Spuren in der Liste beheben lassen; der Papierkorb hält das Löschen
umkehrbar, und die fortlaufende Nummer bleibt eindeutig.
