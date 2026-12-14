# ADR 0239: „Gehen“, wenn keine Eingabe mehr kommt

> **Zurückgenommen** durch ADR 0276: Die automatische Erfassung ist wieder ausgebaut.

Ergänzt ADR 0231.

## Problem

Das automatische „Kommen“ am Arbeitsort funktionierte, „Gehen“ blieb aber offen: Es war je Person
erst einzuschalten (Vorgabe „von Hand“), die Ruhezeit betrug 60 Minuten, und als Tätigkeit zählten
nur Seitenaufrufe. Wer lange in einer Seite tippte, galt als untätig; wer nichts tat, blieb
eingestempelt. Abmelden hilft nicht, weil viele das Fenster einfach offen lassen.

## Entscheidung

- Als Tätigkeit zählt jede Eingabe auf einer offenen Seite am Arbeitsort: Taste, Maus (auch
  Bewegen und Scrollen), Tippen auf dem Bildschirm – und weiter jeder Seitenaufruf.
  `static/js/arbeitszeit_eingabe.js` meldet sie höchstens einmal je Minute an
  `personal:eingabe` (`automatisch.eingabe()`, wie ein Seitenaufruf: Zeit läuft weiter oder beginnt
  nach einer Ruhezeit neu). Das Skript wird nur eingebunden, wenn das Konto hier am Arbeitsort
  stempelt (`automatisch.am_ort()`); im Hintergrund liegende Fenster melden nichts.
- „Gehen“ kommt für alle von selbst: `Benutzer.zeit_gehen` hat die Vorgabe „ruhe“, „hand“ nimmt
  eine Person aus. Die Datenmigration stellt alle bisherigen „von Hand“ (leer) auf „ruhe“.
- Ruhezeit `ArbeitszeitEinstellungen.ruhe_minuten` Vorgabe 15 statt 60; wo noch 60 steht, setzt die
  Migration 15. `ruhe_beenden()` läuft wie bisher alle fünf Minuten und beendet die Zeit zur Zeit der
  letzten Eingabe.

## Begründung

Eine Eingabe ist das beste Zeichen, dass jemand am Rechner arbeitet; ein Seitenaufruf allein ist zu
grob. Einmal je Minute zu melden genügt für eine Ruhezeit in Minuten und belastet den Server kaum.
Die Adresse wird weiterhin nie gespeichert.
