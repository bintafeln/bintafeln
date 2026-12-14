# ADR 0276: Arbeitszeit nur gestempelt – keine automatische Erfassung

## Problem

ADR 0231 und 0239 haben „Kommen“ aus dem ersten Seitenaufruf am Arbeitsort und „Gehen“ aus dem
Ausbleiben von Eingaben abgeleitet. Im Betrieb war das unschön: Anmelde- und Onlinezeiten sind
keine Arbeitszeit, und die Zeiten mussten oft nachgebessert werden. Außerdem sahen Mitarbeitende,
für die gar keine Arbeitszeit erfasst wird, im Handbuch das Kapitel „Meine Arbeitszeit“ und
wunderten sich.

## Entscheidung

- Die automatische Erfassung ist ganz ausgebaut: keine Arbeitsorte, keine Ruhezeit, kein „Gerät
  als Arbeitsplatz“, keine Meldung von Eingaben, keine Wahl „Gehen von Hand“ je Person. Die Rechte
  `arbeitszeit.geraet` und `einstellungen.arbeitsorte` entfallen.
- Gestempelt wird wie zuvor: von Hand unter „Meine Arbeitszeit“ oder am Aushang-Monitor (ADR 0123).
- Schon erfasste Zeiten bleiben, auch ihr Kennzeichen „automatisch“ (`Zeitbuchung.automatisch`,
  `ende_automatisch`) – es sagt weiter, wie die Zeit entstanden ist.
- Wer nicht stempelt (`arbeitszeit.darf_stempeln()`), sieht weder den Menüpunkt noch das
  Handbuch-Kapitel „Meine Arbeitszeit“. Das Kapitel bleibt für alle, die die Arbeitszeit anderer
  betreuen (`einstellungen.arbeitszeit`, `personal.sehen`).

## Begründung

Eine Zeit, die jemand bewusst stempelt, ist verlässlicher als eine abgeleitete. Die Migration
entfernt nur Einstellungen (Adressen, Ruhezeit, Wahl je Person), keine Arbeitszeiten; sie ist
umkehrbar, die Felder kämen dann leer zurück.
