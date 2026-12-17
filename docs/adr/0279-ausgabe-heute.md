# ADR 0279: Kachel „Ausgabe heute“ auf der Startseite

## Problem

Wer mehrere Ausgabestellen betreut, sieht bisher nur den Stand der einen Ausgabestelle, die gerade
oben im Menü gewählt ist. Ob an einem Tag überall begonnen wurde, wie weit jede Stelle ist und ob
irgendwo seit Längerem niemand mehr eingetragen wurde, ließ sich nur nacheinander nachsehen.

## Entscheidung

- Auf der Startseite steht an Tagen mit Ausgabe die Kachel „Ausgabe heute“: je Ausgabestelle, die
  heute Ausgabe hat (auch zusätzliche Ausgaben, ADR 0072), eine Karte mit „abgeholt von erwartet“
  in Haushalten, den damit versorgten Personen (Erwachsene, Kinder), der Uhrzeit der letzten
  Abholung, dem Stand (noch nicht begonnen, läuft, fertig) und dem Stand je Kundengruppe.
- Die Zahlen kommen aus `stelle.fortschritt()` – dieselbe Rechnung wie in der Kopfzeile und auf
  dem Aushang-Monitor. `apps/ausgabe/heute.py` ergänzt nur, was die Übersicht dazu braucht.
- „Letzte Abholung“ ist die letzte eingetragene Abholung; Zahlungen ohne Abholung, Notizen und
  nachgetragene Besuche zählen nicht. Fehlen noch Haushalte und liegt sie länger als
  `STILL_MINUTEN` (30) zurück, wird die Karte dezent markiert.
- Nachtrag: Liegt sie länger als `BEENDET_MINUTEN` (60) zurück, gilt die Ausgabe als „beendet“
  statt „läuft“ – nicht jede Ausgabestelle erreicht alle erwarteten Haushalte. Eine neue Abholung
  macht daraus wieder „läuft“.
- Eigenes Recht `ausgabe.uebersicht`, das zunächst keine mitgelieferte Rolle hat – also nur der
  Admin. Die Tafel kann es weiteren Rollen geben.
- Die Kachel lädt sich alle 30 Sekunden selbst neu (htmx, `ausgabe:heute`).
- Nur Summen je Ausgabestelle, nie einzelne Kunden.

## Begründung

Eine Rechnung für alle Anzeigen des Fortschritts verhindert, dass Kopfzeile, Monitor und Kachel
verschiedene Zahlen zeigen. Gezählt wird in Haushalten wie überall im Programm; die Personen stehen
daneben. Ein eigenes Recht statt „nur Admin“ im Code folgt ADR 0033.
