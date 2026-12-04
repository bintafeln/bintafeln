# 0222 – Stand einer Meldung zum Fahrzeug

## Problem

Meldungen zum Fahrzeug (ADR 0155) kannten nur „offen“ und „erledigt“. Die Fahrdienstleitung
möchte festhalten, wie es weitergeht – „In Arbeit“, „Termin in der Werkstatt“, „Bei der nächsten
Wartung“ – und beim Abschluss sagen, warum: „Behoben“ oder „Kein Mangel“.

## Entscheidung

- Neues Modell `touren.Meldestand` (Name, Reihenfolge, „Schließt ab“, aktiv), gepflegt unter
  „Touren → Einrichten“; eine Datenmigration legt fünf Vorgaben an.
- Die Meldung trägt den Stand als Text (`Fahrzeugmeldung.stand`, dazu `stand_am`, `stand_von`) –
  wie Tour- und Fahrzeugnamen in der Fahrt, damit ein später umbenannter oder entfernter Stand
  die alten Meldungen nicht verändert.
- Regeln nur in `apps/touren/meldungen.py`: `stand_setzen()` (ein abschließender Stand erledigt die
  Meldung, ein anderer öffnet sie wieder), `staende()`/`mit_wahl()` für die Auswahl (ein
  gespeicherter, nicht mehr aktiver Stand bleibt wählbar). „Wieder öffnen“ löscht den Stand.
- Die Liste der Meldungen lässt sich nach Stand filtern („neu“ = offen ohne Stand).

## Begründung

Eine pflegbare Liste statt fester Werte, weil jede Tafel ihre Werkstattwege anders benennt; als
Text gespeichert, damit die Geschichte einer Meldung stabil bleibt.
