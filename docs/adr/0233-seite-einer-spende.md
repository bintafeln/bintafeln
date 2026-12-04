# ADR 0233: Aufbau der Seite einer Spende

## Problem

Die Seite einer Spende war über die Zeit lang geworden: alle Felder für Geld- und Sachspenden
untereinander, lange Erklärtexte unter jedem Feld, der Abschnitt „Spender“ und der Kontoumsatz
unter dem Formular, der Stand der Bescheinigung samt Knopf ganz unten. Was eine Spende ist und ob
der Spender seine Bescheinigung hat, sah man erst nach dem Scrollen.

## Entscheidung

- Oben eine Kopfzeile: Betrag, Art, Datum, Spender (Link ins Adressbuch) und der Stand der
  Bescheinigung mit dem passenden Knopf. Text, Farbe und Knöpfe kommen nur aus
  `spenden.views._bescheinigung()`; die Knöpfe gehen wie bisher an `spenden:versand_vermerk`.
- Links das Formular in zwei Spalten; es zeigt nur die Felder der gewählten Art
  (`data-zeigen-bei="art=geld"` bzw. `art=sach`, `static/js/zeigen_bei.js`). Erklärungen zu
  Feldern stehen als „?“ mit Tooltip hinter dem Namen; für Screenreader bleibt der Text am Feld
  (`<id>_helptext`, unsichtbar).
- Rechts schmale Karten: der Kontoumsatz (Hook `Modul.spende_seite`) und die Anschrift des
  Spenders. Auf schmalen Bildschirmen stehen sie unter der Spende.
- „Spende löschen“ klein ganz unten.

## Begründung

Das Wichtigste steht ohne Scrollen oben, und man sieht nur, was zur Spende passt. Die Regeln für
den Stand der Bescheinigung bleiben an einer Stelle; die Seite ändert nur die Darstellung, keine
Daten und keine Adressen.
