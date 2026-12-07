# ADR 0258: Meine Einsätze in einem vorhandenen Kalender

## Problem

„Meine Einsätze“ aus Fahrdienst und Dienstplan standen im Kalender immer als eigene Zeilen. Wer schon
einen eigenen Kalender hat (z. B. den mit dem eigenen Vornamen), wollte die Einsätze dort sehen –
in einem Kalender statt in drei.

## Entscheidung

- Je Person und Einsatz-Quelle wählbar auf „Mein Konto → Kalender“: eigene Zeile (Vorgabe) oder ein
  Kalender, den die Person sieht. Gespeichert in `Benutzer.listen_spalten_aus` unter
  `kalender:einsaetze_in` über `termine.einsaetze_zuordnen()`.
- `termine.quellen()` lässt zugeordnete Einsätze weg; `termine.eintraege()` zeigt sie mit Name,
  Farbe und Kennung des Kalenders, also auch mit ihm ein- und ausgeblendet.
- Sieht die Person den Kalender nicht mehr (gelöscht, Freigabe entzogen), gilt wieder die eigene
  Zeile.
- Die Einsätze werden nicht in den Kalender beim Anbieter (CalDAV) geschrieben; sie bleiben in
  bintafeln, nur zum Lesen, wie bisher.

## Begründung

Die Einsätze ändern sich mit dem Plan laufend; sie als Termine in einen fremden Kalender zu
schreiben, hieße sie dort ständig nachzuführen und nach Ende wieder zu löschen. Die Anzeige im
gewählten Kalender erfüllt den Wunsch ohne diese Folgen; aufs Handy kommen sie wie bisher über das
Abo.
