# ADR 0223: Reihenfolge ziehen statt Zahlen eintippen

## Problem

In Listen, deren Reihenfolge die Tafel festlegt (z. B. Warengruppen der Lieferscheine), stand je
Zeile ein Zahlenfeld „Reihenfolge“. Wer eine Zeile nach oben holen wollte, musste Zahlen
ausrechnen und oft mehrere Felder ändern. Die Spalte nahm zudem viel Platz ein.

## Entscheidung

Ein gemeinsamer Baustein `static/js/reihenfolge.js` für Zeilentabellen: ein
`<tbody data-reihenfolge>` mit einem Feld je Zeile, dessen Name auf „reihenfolge“ endet. Mit
JavaScript verschwindet das Zahlenfeld; an seiner Stelle stehen ein Griff zum Ziehen (Maus oder
Finger, Pointer-Events) und die Pfeile ↑/↓. Nach jedem Verschieben bekommen die Zeilen neue Zahlen
in der Reihenfolge der Seite (10, 20, 30 …); gespeichert wird wie bisher mit dem Formular, auf
Seiten mit `data-autosave` sofort. Leere Zeilen für neue Einträge stehen am Ende und rücken mit dem
ersten Buchstaben ans Ende der Liste. Ohne JavaScript bleibt das Zahlenfeld. Die Spalte ist schmal
(`.reihenfolge-spalte`).

Zuerst angeschlossen: „Touren → Einrichten“ (Warengruppen, „Was war?“, fertige Texte). Weitere
Listen folgen in eigenen Pull Requests; Listen, die erst nach einem anderen Feld sortieren (z. B.
die Geräte im Gebäude nach Raum), brauchen dafür Gruppen und bleiben vorerst, wie sie sind.

## Begründung

Am Datenmodell und an den Ansichten ändert sich nichts; das Formular schickt weiter Zahlen. Ein
Baustein statt eigener Lösungen je Seite hält das Verhalten überall gleich.
