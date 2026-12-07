# ADR 0256: Farben im Kalender selbst wählen

## Problem

Im Kalender hatten nur die eingerichteten Kalender eigene Farben, und die nur aus acht festen
Tönen, die der Admin festlegt. „Meine Einsätze“ (Fahrdienst, Dienstplan), die Schließzeiten und
die Termine der Module (z. B. Warteliste) waren alle grau und darum nicht zu unterscheiden.

## Entscheidung

- Vor jeder Quelle in der Filterzeile steht ein Farbfeld (`<input type="color">`) statt des
  Farbpunkts; es öffnet die Farbauswahl des Geräts mit dem ganzen Farbspektrum.
  `static/js/kalender_farbe.js` zeigt die Farbe schon beim Wählen und schickt sie beim Schließen an
  `kalender:farbe`.
- Die Farbe gilt je Person: `termine.farbe_setzen()` merkt „#rrggbb“ je Kennung der Quelle
  (`k<pk>`, `e:<modul>`, `schliesszeiten`, `m:<modul>`) in `Benutzer.listen_spalten_aus` unter
  `kalender:farben`. Nur Quellen, die die Person sieht, nur gültige Farbwerte.
  `termine.quellen()` und `termine.eintraege()` setzen die eigene Farbe ein; ohne eigene Wahl gilt
  wie bisher die Farbe des Kalenders bzw. grau. „Eigene Farben zurücksetzen“ und die
  Werkseinstellungen des Kontos vergessen sie.
- Im Template setzen die Filter `kal_klasse`/`kal_stil` (`kalender_farbe`) feste Farben als Klasse,
  eigene als CSS-Variable `--kal`; Text bleibt in Schriftfarbe.

## Begründung

Wer viele Quellen eingeblendet hat, braucht unterscheidbare Farben, und welche Farbe gut lesbar
ist, entscheidet jede Person für sich. Die Farbe des Kalenders, die der Admin festlegt, bleibt die
Vorgabe für alle, die nichts wählen. Keine Migration nötig: die Wahl liegt bei den anderen
gemerkten Ansichten des Kontos.
