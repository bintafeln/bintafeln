# ADR 0245: Länge der Strecke in der Tourenplanung

## Problem

Die Routenvorschau (ADR 0154) zeigt den Weg einer Tour, aber nicht, wie viele Kilometer zu
fahren sind. Die eingebettete Karte von Google gibt diese Zahl nicht an die Seite heraus.

## Entscheidung

- bintafeln fragt die Länge und die Fahrzeit (ohne Halte) im Server über die Routes API von Google
  ab (`apps/touren/strecke.py`), für die Folge Zentrale → Stationen → Zentrale; lange Touren in
  Abschnitten von höchstens 25 Zwischenzielen.
- Das Ergebnis wird als `Strecke` unter dem Prüfwert (SHA-256) der Adressfolge gemerkt. Neu
  gerechnet wird nur, wenn sich die Folge ändert: Station dazu oder weg, andere Reihenfolge, andere
  Anschrift oder Zentrale. Touren mit gleicher Folge teilen sich das Ergebnis.
- Die Seite zeigt eine gemerkte Strecke sofort; sonst lädt sie die Berechnung per htmx nach
  (`touren:strecke`, Recht wie die Planung). Fehler werden nicht gemerkt und verständlich
  angezeigt, mit „Erneut versuchen“.
- Schlüssel: ein eigener, verschlüsselter `strecken_schluessel` in den Touren-Einstellungen; leer =
  der Schlüssel für die Karte. Ein eigener ist nötig, wenn der Kartenschlüssel auf die Adresse der
  Webseite beschränkt ist – solche Schlüssel nimmt Google für Abfragen vom Server nicht an.
- `Strecke` ist vorübergehend: nicht in der Datensicherung; was 180 Tage niemand gebraucht hat,
  löschen die Fristen.

## Begründung

Einmal rechnen und merken hält die Zahl der Anfragen bei Google klein – weit im kostenlosen
Kontingent – und die Seite schnell. Gemerkt wird nur Länge und Dauer zu einem Prüfwert, keine
Anschrift.
