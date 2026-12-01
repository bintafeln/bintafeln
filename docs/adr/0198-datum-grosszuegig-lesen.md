# ADR 0198: Getippte Daten großzügig lesen

## Problem

Datumsfelder nahmen nur „TT.MM.JJJJ“ an. „30062026“ (ohne Punkte) oder „30.06.26“ (kurzes Jahr)
galten als Fehler, obwohl eindeutig dasselbe gemeint ist. Das betrifft fast alle Formulare.

## Entscheidung

- Eine Regel an zwei Stellen: `apps/core/datumstext.py` (Server) und `ausDeutsch()` in
  `static/js/datum.js` (Browser). Angenommen werden Tag, Monat, Jahr mit Punkt, Schrägstrich,
  Bindestrich oder Leerzeichen getrennt, Tag und Monat ein- oder zweistellig, das Jahr zwei- oder
  vierstellig, dazu 6 oder 8 Ziffern ohne Trenner (TTMMJJ, TTMMJJJJ) und JJJJ-MM-TT.
- Zweistellige Jahre: bis zum laufenden Jahr + 20 als 20xx, sonst 19xx (Geburtstage „15.03.80“).
- Der Browser schreibt das Datum beim Verlassen des Feldes (und vor Enter) als TT.MM.JJJJ ins
  Feld; `DatumEingabe.value_from_datadict` tut dasselbe auf dem Server, damit es auch ohne
  JavaScript gilt. Was kein gültiges Datum ist (31.06., Monat 13, „10/31/2026“), bleibt ein Fehler.
- Nicht angenommen: Tag und Monat ohne Jahr („30.06“) – das wäre bei Geburtstagen gefährlich.

## Begründung

Tippen soll schnell gehen; die Schreibweisen sind eindeutig. Die übliche Schreibweise im Feld
zeigt sofort, was verstanden wurde.
