# ADR 0283: Erklärung an Knöpfen – was passiert beim Drücken?

## Problem

Bei Knöpfen, die etwas verschicken, ausstellen oder löschen, war nicht immer klar, was ein Druck
auslöst: Wird sofort gesendet, oder kommt erst eine Vorschau? Wird etwas endgültig gelöscht oder
in den Papierkorb gelegt? Der Hinweis des Browsers (`title`) erscheint spät, sieht überall anders
aus und fehlt auf Tablets und Handys ganz.

## Entscheidung

- Ein Knopf oder Link mit `data-erklaerung="…"` zeigt beim Überfahren mit der Maus und beim
  Ansteuern mit der Tastatur eine Sprechblase mit ein bis zwei Sätzen: was beim Drücken geschieht,
  ob vorher eine Rückfrage oder Vorschau kommt und ob es sich zurücknehmen lässt.
- Geräte ohne Maus bekommen neben dem Knopf ein kleines „?“ zum Antippen.
- Die Technik steht einmal in `static/js/erklaerung.js` (auf jeder Seite geladen) und in
  `bintafeln.css` (`.erklaerung-blase`, `.erklaerung-frage`). Per Skript erzeugte Knöpfe rufen
  `window.erklaerungen()` auf.
- Erklärt wird jeder Knopf mit einer **gewichtigen Wirkung**: senden, ausstellen, löschen,
  stornieren, viele Datensätze auf einmal ändern. Gewöhnliche Knöpfe (Suchen, Speichern einer
  Maske, Zurück) bekommen keine Blase – sonst liest sie niemand mehr.
- Begonnen wird im Bereich Spenden (Zuwendungsbestätigungen, Dankesbriefe, Versand, Anschrift
  erfragen, Spenden an der Adresse); die übrigen Bereiche folgen nach und nach.

## Begründung

Der Text steht am Knopf selbst und nicht in einer zentralen Liste: Wer die Seite ändert, sieht ihn
und passt ihn mit an. Ein eigenes Attribut statt `title`, damit das Aussehen einheitlich ist, die
Blase sofort kommt und es eine Lösung für Tablets gibt. Die Blase ersetzt keine Rückfrage und keine
Vorschau – sie sagt nur vorher, was kommt.
