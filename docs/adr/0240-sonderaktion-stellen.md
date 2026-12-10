# ADR 0240: Seite einer Sonderaktion – mehrere Ausgabestellen, Zahlen folgen der Auswahl

## Problem

Auf der Seite einer Sonderaktion ließ sich nur eine Ausgabestelle wählen, und nur die Liste der
Teilnahmen folgte der Wahl. Oben standen weiter die Zahlen aller Ausgabestellen („Gutscheine an 206“,
obwohl bei der gewählten Stelle 173 ausgegeben wurden). Filter und CSV-Export standen unten, der
breite Bildschirm blieb rechts leer.

## Entscheidung

- Ausgabestellen werden über die bekannte Mehrfachauswahl (`{% mehrfach %}`) angehakt; ohne Häkchen
  gelten alle, „ohne Ausgabestelle“ ist wählbar, wenn es solche Teilnahmen gibt.
- Alle Zahlen der Seite – Teilnahmen oben („x von y Haushalten“), Haushalte und Stück je Auswahl,
  Liste und CSV – folgen der Auswahl. Die Wahl bleibt über `listen.filter_merken()` gemerkt.
- Filter, CSV-Export und „Bearbeiten“ stehen in der Kopfzeile; Angaben und Zahlen je Auswahl
  nebeneinander, am Handy untereinander.

## Begründung

Eine Zahl, die der Auswahl nicht folgt, wird falsch gelesen. Die Mehrfachauswahl ist im Programm
schon bekannt und braucht kein neues JavaScript.

## Nachtrag: Kundengruppen

Neben den Ausgabestellen lässt sich die Seite der Aktion nach Kundengruppen filtern (mehrere
zugleich, beide Filter gelten zusammen). An der Teilnahme ist keine Kundengruppe gespeichert; es
zählt deshalb die Kundengruppe, in der der Haushalt heute ist, und „ohne Kundengruppe“ für
Haushalte ohne Gruppe. Die Tabelle „Nach Ausgabestellen“ zeigt weiter alle Ausgabestellen.

## Nachtrag: Ausgabetage

Dazu kommt ein Filter nach Ausgabetagen (mehrere zugleich). Zur Wahl stehen die Tage, an denen
Teilnahmen eingetragen wurden; es zählt der Tag des Eintrags in Ortszeit. Alle drei Filter gelten
zusammen.
