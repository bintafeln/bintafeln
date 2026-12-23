# ADR 0285: Listen lassen sich von selbst sortieren und durchsuchen

## Problem

Rund hundert Seiten zeigten Tabellen, die sich weder sortieren noch durchsuchen ließen. Jede einzeln
nachzurüsten hieße, in jeder Vorlage Knöpfe und Sortierwerte zu pflegen – und bei jeder neuen Liste
wieder daran denken zu müssen.

## Entscheidung

- `static/js/listen_selbst.js` (auf jeder Seite) macht aus den Spaltenüberschriften jeder geeigneten
  `table.tabelle` Knöpfe zum Sortieren; die Arbeit tut das vorhandene `sortieren.js`. Zahl, Betrag,
  Datum, Monat und Wochentag erkennt es am Inhalt der Spalte und legt den Sortierwert in `data-wert`.
- Ab zehn Zeilen setzt es ein Suchfeld über die Liste (`static/js/tabellen_suche.js`,
  `<input data-tabellen-suche="<id der Tabelle>">`): Die Suche blendet nur aus, nichts wird gespeichert.
- Nicht angefasst wird, wo Umordnen im Browser falsch wäre: Listen, die der Server sortiert oder in
  Seiten liefert, Formulartabellen (Eingabefelder in den Zeilen), Listen mit eigener Reihenfolge
  (`data-reihenfolge`), Tabellen mit verbundenen Zellen, Zwischenüberschriften oder Summenzeilen und
  alles in einem Bereich mit `data-ohne-sortieren` (so das Handbuch).
- Kein Suchfeld, wenn die Seite schon eines hat, wenn ein „alle anhaken“ ausgeblendete Zeilen
  miterwischen würde (Kästchen ohne `data-alle`) oder in einem Bereich mit `data-ohne-suche`
  (Zahlentabellen der Statistik).
- Listen in Seiten (Blättern) sortiert und durchsucht weiter der Server (`{% sortkopf %}`,
  `{% live_suche %}`); wo das noch fehlt, wird es je Liste nachgerüstet.

## Begründung

Eine Regel an einer Stelle statt hundert Vorlagen: Neue Listen sind ohne Zutun sortierbar. Die
Ausnahmen erkennt das Skript am Aufbau der Tabelle; wo das nicht reicht, genügt ein Attribut. Im
Browser zu sortieren ist nur richtig, wenn alle Zeilen auf der Seite stehen – deshalb bleiben
geblätterte Listen beim Server.
