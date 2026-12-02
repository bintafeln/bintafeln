# ADR 0208: Eigener Hauptbereich „Finanzen“

## Problem

Spenden, Kontoumsätze, Personalkosten und Lastschriften standen als Abschnitte unter „Verein“,
zwischen Mitgliedern, Adressen und Team. Mit Konten ohne Bank, PayPal und Belegen ist das Thema
Geld so gewachsen, dass es einen eigenen Platz braucht.

## Entscheidung

- Neuer Hauptbereich „Finanzen“ im Menü, direkt nach „Verein“, mit zwei Abschnitten:
  „Konten“ (Kontoumsätze, Personalkosten, Lastschriften – vom Modul `bank`) und „Spenden“
  (Spendenliste, Spendenentwicklung, Erfassen, Importieren, Zuwendungsbestätigungen, Dankesbriefe,
  Belege, Einlesen aus WISO MeinVerein).
- Die Einstellungen dazu stehen unter „Einstellungen → Finanzen“ (Spenden und
  Zuwendungsbestätigungen, WISO MeinVerein, Kontoumsätze, Kategorien, Konten ohne Bank).
- „Verein“ behält Mitglieder, Adressen, Serienbriefe und Team. Kasse und Abrechnung der
  Ausgabestellen bleiben bei der Ausgabe, weil die Ausgabestellen sie selbst führen.
- Nur die Ordnung ändert sich: Adressen der Seiten und Rechte bleiben, wie sie sind. In der
  Rechte-Übersicht stehen die Spenden-Rechte jetzt unter „Finanzen“, im Handbuch die Kapitel zu
  Spenden, Zuwendungsbestätigungen, Kontoumsätzen und WISO MeinVerein in einem Teil „Finanzen“
  (`Modul.hilfe_teil`).

## Begründung

Wer mit Geld arbeitet (Kasse, Vorstand), findet alles an einem Ort; wer Adressen und Mitglieder
pflegt, wird nicht durch Finanzpunkte abgelenkt. Weil sich keine Adresse und kein Recht ändert,
ist der Umbau ohne Risiko für Lesezeichen, gemerkte Filter und Rollen.
