# ADR 0257: Öffnungen der Schranke per Anruf in „Letzte Öffnungen“

## Problem

„Letzte Öffnungen“ auf der Seite Schranke (ADR 0244) zeigte nur, was über bintafeln geöffnet wurde.
Öffnet Home Assistant die Schranke selbst – meist die Türfreigabe bei einem Anruf (ADR 0214) –,
erfuhr bintafeln davon nichts.

## Entscheidung

- Eine Taste (`button`) meldet in Home Assistant als Zustand die Zeit, zu der sie zuletzt gedrückt
  wurde. Ändert sich diese Zeit bei einer Taste auf der Seite Schranke, ohne dass bintafeln in den
  drei Minuten davor selbst einen Auftrag dafür abgegeben hat, hält `ablauf.melden()` das als
  Öffnung fest (`_anruf_festhalten()`): ein `Auftrag` mit `anruf=True`, Zeit = Zeit des Drückens,
  schon „abgeholt“, damit Home Assistant ihn nie ausführt. Zeiten älter als zehn Minuten (z. B.
  nach einem Neustart) und der Wechsel von „nicht erreichbar“ zählen nicht.
- Wer: neue, freiwillige Aufgabe der Türfreigabe `GebaeudeEinstellungen.tuer_anrufer` (Sensor mit
  der zuletzt anrufenden Rufnummer). bintafeln sucht die Nummer in der gemeldeten Liste der
  Türfreigabe und schreibt den Namen („Max Probe (Anruf)“), sonst die letzten vier Ziffern. Ohne
  Sensor steht „per Anruf oder in Home Assistant“.
- Frist wie alle Aufträge: 90 Tage.

## Begründung

bintafeln ruft Home Assistant nie auf (ADR 0212); die Zeit der Taste kommt ohnehin mit jedem Melden
und braucht keine Änderung in Home Assistant. Auch Drücken in der App von Home Assistant ist eine
Öffnung, die man in der Liste sehen will – deshalb die vorsichtige Beschriftung ohne Sensor.

## Datenschutz

Gespeichert werden nur der Name aus der vorhandenen Liste der Türfreigabe oder die letzten vier
Ziffern, nie die ganze Rufnummer – wie bei den Aufträgen der Türfreigabe.
