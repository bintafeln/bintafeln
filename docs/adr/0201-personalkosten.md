# ADR 0201: Personalkosten aus den Kontoumsätzen

## Problem

Gehälter, Sozialversicherung und Krankenkassenbeiträge gehen als Kontoumsätze ab, oft als
Sammelüberweisung für mehrere Personen. Die Tafel will sehen, was jede angestellte Person im
Monat und im Jahr kostet.

## Entscheidung

- `Kategorie.personen` („Wird Mitarbeitenden zugeordnet“), vorbelegt bei Gehälter,
  Sozialversicherung, Krankenversicherung. Nur Umsätze solcher Kategorien lassen sich zuordnen.
- `Personalposten` je Umsatz und Person mit Betrag (Vorzeichen des Umsatzes); alle Posten eines
  Umsatzes ergeben genau seinen Betrag. Regeln nur in `apps/bank/personalkosten.py`
  (`zuordnen()`, `vorschlag()`, `uebersicht()`); zur Wahl stehen Personen mit Arbeitsvertrag
  oder fest beschäftigt (wie „Verträge & Zeiten“).
- Vorschläge, nie automatisch: gleicher Empfänger mit gleichem Betrag → Aufteilung wie beim
  letzten Mal; Name laut Bank passt auf genau eine Person → diese.
- Sehen und zuordnen nur mit `bank.umsaetze` **und** `personal.sehen` (`personalkosten.darf()`);
  ohne das sieht man in den Kontoumsätzen keine Personennamen.
- Übersicht unter „Verein → Finanzen → Personalkosten“ (je Person und Monat, Summen je
  Kategorie); auf der Seite der Person unter „Verträge & Zeiten“ über den neuen Modul-Haken
  `Modul.personal_seite`, damit kein Bank-Code im Kern steht. Die Posten stehen in der Auskunft.

## Begründung

Die Zahlungen sind schon in bintafeln; eine eigene Lohnbuchhaltung ist nicht gewollt. Personen-
bezogene Beträge sind vertraulich, deshalb beide Rechte.
