# ADR 0225: Kacheln und Abschnitte der Statistik je Person anordnen

## Problem

Die Statistikseiten (Statistik, Spendenentwicklung, Statistik der Touren) zeigen viele Kennzahlen
und Abschnitte in fester Reihenfolge. Wer regelmäßig nur einige davon braucht, muss jedes Mal
scrollen oder springen; was der eine oben haben will, interessiert die andere kaum.

## Entscheidung

- Jede Person kann Kacheln und Abschnitte am Griff ⠿ an eine andere Stelle ziehen (oder mit den
  Pfeiltasten am Griff verschieben). Gespeichert wird sofort, nur für das eigene Konto, im
  vorhandenen Feld `Benutzer.listen_spalten_aus` unter `anordnung:<seite>` – keine Migration, und
  „Werkseinstellungen“ vergisst es wie die Spaltenfolge der Listen. „Anordnung zurücksetzen“
  stellt die übliche Reihenfolge wieder her.
- `apps/core/anordnung.py` (`seite()`, `ordnen()`, `speichern()`), Ansicht `core:anordnung`
  (nur angemeldet; nur angemeldete Seiten), Skript `static/js/anordnen.js`
  (`data-anordnen` am Behälter, `data-anordnen-id` und `.anordnen-griff` je Eintrag). Die Seiten
  melden sich in `AppConfig.ready` ihrer App an; kein modulspezifischer Code im Kern.
- Die Ansicht ordnet schon beim Ausliefern (auch „Springen zu“ folgt); Abschnitte, die die Person
  noch nicht einsortiert hat, folgen dem Abschnitt, hinter dem sie üblicherweise stehen.
- Der Jahresbericht (PDF) behält die feste Reihenfolge.

## Begründung

Die Anordnung ist eine persönliche Ansicht wie die Spaltenfolge der Listen und braucht deshalb
kein Recht und keine eigene Tabelle. Serverseitig geordnet flackert nichts beim Laden.
