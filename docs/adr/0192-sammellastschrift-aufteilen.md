# ADR 0192: Sammellastschrift auf die Spenden-Abos aufteilen

## Problem

Die Tafel zieht Spenden-Abos als Sammellastschrift ein. Auf dem Konto steht dann ein einziger
Eingang, im Verwendungszweck etwa „DATUM 27.11.2026, 11.27 UHR ANZAHL 69“ – ohne die einzelnen
Spender. Für die jährlichen Zuwendungsbestätigungen muss aber jede Abbuchung bei der richtigen
Person als Spende stehen.

## Entscheidung

- **Erkennen** an „ANZAHL n“ im Verwendungszweck eines Eingangs.
- **Vorschlag aus dem Adressbuch:** die Spenden-Abos (ADR 0190), deren Summe genau den Betrag
  ergibt und deren Zahl zur genannten Anzahl passt – zuerst alle monatlichen, sonst zusätzlich die
  vierteljährlichen, halbjährlichen und jährlichen in jeder Zusammenstellung. Passt nichts genau,
  bleiben die monatlichen angehakt und ein Mensch wählt.
- **Aufgeteilt wird nur von einem Menschen und nur, wenn die Summe auf den Cent stimmt.** Je Abo
  entsteht eine Geldspende mit dem Datum des Eingangs (`Sammelteil` verbindet sie mit dem
  Umsatz). Gibt es bei dem Spender schon eine Spende über denselben Betrag um denselben Tag ohne
  Umsatz, wird sie zugeordnet statt doppelt angelegt.
- **Zurücknehmen** legt die dabei angelegten Spenden in den Papierkorb; nur zugeordnete bleiben.
  Ist eine der Spenden schon bestätigt, geht es erst nach dem Stornieren.
- Die Seite zeigt Namen und Beträge der Abos und braucht deshalb neben `spenden.erfassen` das
  Recht `adressen.bankdaten`.

## Begründung

Die Bank liefert die Einzelposten einer Sammellastschrift nicht mit. Die Abos im Adressbuch sind
die einzige Quelle; dass ihre Summe genau stimmen muss, verhindert falsche Spenden, wenn ein Abo
fehlt, geändert wurde oder jemand in dem Monat nicht abgebucht wurde. Rücklastschriften erscheinen
als eigene Abbuchung und werden hier nicht verrechnet.
