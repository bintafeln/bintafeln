# 0221 – „Mein Fahrzeug“ für die Fahrer, Fahrtenbuch nach Fahrzeug

## Problem

Fahrer meldeten Mängel am Fahrzeug oft doppelt, weil sie nicht sahen, was schon gemeldet war. Das
Fahrtenbuch zeigte allen mit Zugang jede Fahrt jedes Fahrzeugs durcheinander nach Datum; Fahrer
sollen nur das Fahrzeug sehen, das sie gerade nutzen, die Fahrdienstleitung alle – geordnet nach
Fahrzeug.

## Entscheidung

- Neue Seite „Touren → Mein Fahrzeug“ (Recht `touren.fahren`, nur lesen): Fahrzeug, Kennzeichen,
  TÜV, offene Meldungen und die letzten 30 Fahrten dieses einen Fahrzeugs.
- Welches Fahrzeug „meins“ ist, sagt nur `apps/touren/mein_fahrzeug.py` (`fahrt_von()`,
  `fahrzeug_von()`): die heutige Fahrt einer Tour, die die Person begonnen hat oder auf der sie
  eingetragen ist; sonst die letzte Fahrt, die sie begonnen oder beendet hat. Eine Auswahl anderer
  Fahrzeuge gibt es dort nicht.
- Beim Melden in der Tour (beim Beenden und zwischendurch) stehen die offenen Meldungen des
  Fahrzeugs über dem Feld.
- Das Fahrtenbuch (Recht `touren.fahrten`, unverändert) ist nach Fahrzeug geordnet, je Fahrzeug die
  neuesten Fahrten zuerst, mit einer Überschrift je Fahrzeug (Zahl der Fahrten und Kilometer über
  den ganzen Filter, auch über mehrere Seiten).

## Begründung

Was der Fahrer zum Arbeiten braucht, ist sein Fahrzeug – nicht das Fahrtenbuch der Tafel mit allen
Besetzungen. Die Zuordnung aus den Fahrten selbst braucht keine neue Pflege; wer ein Fahrzeug nur
am Tag nutzt, sieht es genau dann.
