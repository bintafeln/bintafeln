# 0220 – Seiten des Moduls Gebäude frei anordnen

## Problem

Die Seite „Batterien“ gliederte sich fest nach Räumen aus Home Assistant; nur die Reihenfolge
innerhalb eines Raums ließ sich ändern. Viele Tafeln pflegen in Home Assistant keine Räume – dann
steht alles unter „Ohne Raum“. Gewünscht ist eine Seite, auf der man Überschriften und größere und
kleinere Gruppen frei anlegt und die Kacheln dorthin schiebt. Dieselbe Anordnung sollen später auch
die Seiten für Fenster, Heizung und Monitore bekommen.

## Entscheidung

- Neues Modell `gebaeude.Abschnitt` (Seite, Art Überschrift/Gruppe, Titel, Breite schmal/halb/voll,
  Reihenfolge); `Geraet.abschnitt` sagt, in welcher Gruppe ein Gerät steht.
- Solange eine Seite keine Abschnitte hat, ist jeder Raum eine Gruppe (wie bisher). Beim ersten
  Öffnen von „Anordnen“ werden die Räume zu Gruppen (`ablauf.anordnen_beginnen()`), damit nichts
  verloren geht. Geräte ohne Gruppe (neu gemeldet) stehen unter „Weitere“.
- Regeln nur in `apps/gebaeude/ablauf.py`: `aufbau()`, `anordnung_speichern()` (nimmt die ganze
  Anordnung als JSON, übergeht Fremdes), `abschnitt_neu()`; Entfernen über den Papierkorb.
- Eigene Seite „… anordnen“ (`views.anordnen`, `static/js/gebaeude_anordnen.js`, Recht
  `gebaeude.einrichten`), Ziehen über Pointer-Events (auch iPad und Handy), dazu Pfeile und
  „In Gruppe …“ für Tastatur und genaues Setzen. Jede Änderung wird sofort gespeichert.
- Dritte Art „Freier Platz“ (Ergänzung): ein leerer Abschnitt ohne Titel und ohne Kacheln, nur mit
  Breite, um Gruppen gezielt nebeneinander oder in eine neue Reihe zu setzen; am Handy ausgeblendet.
- Batterien zusätzlich „Schwächste zuerst“: eine Liste, ohne Wert ganz oben; gemerkt am Konto über
  `listen.filter_merken()`.

## Begründung

Eine Anordnung für alle Seiten des Moduls statt je Seite eigener Regeln; die Räume bleiben als
Vorgabe, damit eine Tafel ohne Einrichtung sofort eine brauchbare Seite hat. Speichern des ganzen
Bildes ist einfacher und robuster als viele kleine Einzelaufträge.
