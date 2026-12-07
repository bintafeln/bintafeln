# ADR 0255: Alle Termine ändern, verschieben und einzeln löschen

## Problem

Termine ließen sich nur eingeschränkt ändern: Der Kalender eines Termins war fest, Serien mit
ausgelassenen oder einzeln geänderten Terminen oder besonderen Regeln gingen nur im
Kalenderprogramm, und „Löschen“ bei einem Termin einer Serie löschte immer die ganze Serie – auch
bei einem einzeln geänderten Termin. Dazu scheiterte bei Servern, die nach dem Speichern keinen
neuen Stand (ETag) nennen (z. B. GMX), jedes weitere Speichern mit „inzwischen anderswo geändert“:
bintafeln schickte dann „nur neu anlegen“ (`If-None-Match: *`) für einen vorhandenen Eintrag.

## Entscheidung

- `caldav.speichern(…, neu=)`: neu anlegen mit `If-None-Match: *`, ersetzen mit `If-Match`, ohne
  bekannten Stand ohne Bedingung. Meldet der Server 412 (`caldav.Konflikt`), holt
  `abgleich._schreiben()` den aktuellen Stand und setzt die Änderung darauf – aber nur, wenn dort
  keines der Felder anders ist, die bintafeln kennt (`_wie_zuletzt()`); sonst bleibt die Meldung.
  Löschen löscht auch nach einer Änderung anderswo.
- Kalender wechseln: `abgleich.umziehen()` – erst im neuen Kalender anlegen, dann im alten löschen
  (sonst Warnung, nichts geht verloren); einzeln geänderte Termine einer Serie ziehen mit. Wählbar
  sind die Kalender, in die man eintragen darf.
- Serien sind immer änderbar: `ics()` ändert nur die bekannten Felder des Haupttermins, EXDATE und
  RECURRENCE-ID bleiben; eine besondere Regel bleibt mit „Wiederholen: wie bisher“. Ein einzeln
  geänderter Termin ändert nur seinen eigenen VEVENT.
- Einen Termin einer Serie löschen: der Link im Kalender trägt `?am=…`; `abgleich.einen_loeschen()`
  setzt eine Ausnahme (EXDATE im Format des Serienbeginns) und entfernt einen einzeln geänderten
  Termin an diesem Tag.

## Begründung

Termine pflegt der Verein in bintafeln; der Umweg über das Kalenderprogramm ist für die meisten
nicht zumutbar. Der Schutz vor dem Überschreiben fremder Änderungen bleibt dort, wo er zählt: bei
den Inhalten, nicht bei einem bloß neuen Stand des Servers.
