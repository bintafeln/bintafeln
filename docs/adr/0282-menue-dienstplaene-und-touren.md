# ADR 0282: Hauptmenü – Dienstpläne und Touren in einem Bereich, neue Reihenfolge

## Problem

Das Hauptmenü war lang geworden. „Dienstpläne“ hatte die Abschnitte „Verteilung“ und „Fahrdienst“
mit je nur einem Eintrag; daneben stand „Touren“ als eigener Hauptbereich. Kalender, Dienstpläne,
Touren und Gebäude standen weit unten hinter „Anträge und Warteliste“, obwohl sie täglich gebraucht
werden. „Auswertungen“ sagte nicht, was darin steht.

## Entscheidung

- Ein Hauptbereich **„Dienstpläne und Touren“**: oben ohne Überschrift „Meine Einsätze“, „Meine
  Arbeitszeit“ (nur, wer stempelt), „Plan Verteilung“ und „Plan Fahrdienst“; darunter der Abschnitt
  „Touren“ mit allem, was bisher im Bereich „Touren“ stand; zuletzt „Einstellungen“ mit den
  Einstellungen beider.
- „Auswertungen“ heißt **„Statistik und Listen“**.
- Reihenfolge: Start, Ausgabestelle, Kunden, Finanzen, Verein, Kalender, Dienstpläne und Touren,
  Gebäude, Statistik und Listen, Anträge und Warteliste, Post und Formulare, Einstellungen, darunter
  wie bisher Tickets, Papierkorb, Hilfe. (Nachtrag: „Verein“ steht direkt unter „Finanzen“.)

## Begründung

Ein Bereich weniger und kein Abschnitt mehr, den man nur für einen einzigen Eintrag sieht. Die
Seiten selbst heißen weiter „Dienstplan der Verteilung“ und „Fahrerplan“; nur die Menüeinträge sind
kürzer. Die Reihenfolge steht in `menue.HAUPT_FOLGE`; „Post und Formulare“ bleibt immer der letzte
Bereich vor den Einstellungen. In Klick-Folgen darf eine bloße Zwischenüberschrift fehlen
(„Dienstpläne und Touren → Touren heute“).
