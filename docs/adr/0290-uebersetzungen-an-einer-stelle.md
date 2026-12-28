# ADR 0290: Übersetzungen an einer Stelle

## Problem

Eigene Texte der Tafel mit Übersetzungen gibt es inzwischen an mehreren Stellen: Antragsformular
(ADR 0082), Einladungen der Warteliste (ADR 0051), Einladung zu einer zusätzlichen Ausgabe
(ADR 0280). Ändert jemand einen deutschen Text und übersetzt nicht neu, gehen Mails nur auf Deutsch
hinaus – das fiel erst auf, als Kunden nachfragten. Der API-Schlüssel für die KI-Übersetzung stand
in den Einstellungen der Anträge, obwohl er für alle Stellen gilt; ob einer gespeichert ist, war
nicht zu sehen, und weil die Seite sofort speichert, hat ein getippter Buchstabe ihn überschrieben.

## Entscheidung

- Neue Seite **„Einstellungen → Systemsteuerung → Übersetzungen“** (`core:uebersetzungen`,
  `apps/core/uebersetzungen.py`). Sie zeigt den Stand des Schlüssels (vorhanden, fehlt, nicht
  lesbar) und je Bereich, in wie vielen Sprachen eigenen Texten eine Übersetzung fehlt, mit Link
  zur Seite, auf der übersetzt wird.
- **Übersetzt wird weiter dort, wo die Texte stehen.** Die zentrale Seite rechnet nur zusammen;
  jede Stelle sagt selbst, was fehlt (`antraege.uebersetzen.luecken()`,
  `warteliste.ablauf.sprachen_mit_luecke()`). Module melden sich über den Haken
  `Modul.uebersetzungen` – der Kern nennt kein Modul beim Namen.
- **Der Schlüssel wird nur noch dort eingetragen** (`KiSchluesselForm`); gespeichert bleibt er
  verschlüsselt in `AntragEinstellungen` (keine Migration). Ist einer gespeichert, stehen Sternchen
  da, das Eingabefeld erscheint erst mit dem Häkchen „ersetzen oder löschen“, und auch der Server
  ändert ihn nur mit diesem Häkchen. Ein neuer Schlüssel braucht mindestens 20 Zeichen.
- Fehlt irgendwo eine Übersetzung, steht das **auf der Startseite** bei allen, die die Seite sehen
  dürfen.
- Sehen darf die Seite, wer `einstellungen.tafel` oder `einstellungen.antraege` hat; eine Zeile
  bekommt nur, wer die Texte des Bereichs pflegen darf.

## Begründung

Eine eigene Übersetzungsverwaltung an zentraler Stelle hätte jede Seite doppelt gebraucht (Editor,
Vorschau, Platzhalter). Was gefehlt hat, war der Überblick und der sichere Ort für den Schlüssel.
„Veraltet“ erkennt bintafeln nur dort, wo es feststellbar ist: Bei der Warteliste gilt eine
mitgelieferte Übersetzung nicht mehr, sobald der deutsche Text von der Vorgabe abweicht. Hat ein
Bereich schon eine eigene Übersetzung und der deutsche Text ändert sich danach, merkt das Programm
das nicht – deshalb der Hinweis, nach jeder Änderung neu zu übersetzen.
