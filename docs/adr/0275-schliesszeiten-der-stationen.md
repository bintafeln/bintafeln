# 0275 – Schließzeiten belieferter Einrichtungen und anderer Stationen

## Problem

Schließt eine Ausgabestelle, legt die Tafel bei der Schließzeit fest, ob die Tour dorthin ausfällt
oder nur der Halt entfällt (ADR 0234). Touren beliefern aber auch Einrichtungen, die keine
Ausgabestelle der Tafel sind – Kindergärten, Schulen –, und die haben eigene Schließzeiten. Dafür
gab es keinen Ort: Die Tour fuhr im Plan weiter dorthin, und ob eine Tour ausfallen kann, ließ sich
nur an der Ausgabestelle entscheiden, nicht an allem, was sie beliefert.

## Entscheidung

- **Eigenes Modell im Modul Touren:** `StationsSchliesszeit` (Station, von, bis, Bezeichnung) für
  jede Station, die keine Ausgabestelle ist. Die Schließzeiten der Ausgabestellen bleiben im Kern
  (`ausgabe.Schliesszeit`, ADR 0144) – sie wirken auch auf Einlass und Beitrag.
- **Eine Regel für beide:** `SchliessTour` verweist auf genau eine der beiden Schließzeiten
  (`schliesszeit` oder `stationszeit`, `SchliessTour.zeit`). `apps/touren/schliessung.py` behandelt
  beide gleich: dieselben drei Möglichkeiten je Tour, dieselben Nachrichten an die Mannschaft.
- **Vorschlag:** „Tour fällt aus“ nur, wenn die Tour allein diese eine Stelle beliefert
  (`vorschlag()`, Arten Ausgabestelle und Einrichtung); sonst „nur dieser Halt entfällt“ – die
  anderen Stellen bekommen ihre Ware. Das gilt auch für die Schließzeit einer Ausgabestelle.
- **Alle belieferten Stellen zu:** Beliefert eine Tour mindestens zwei Stellen und sind an einem
  Tag alle geschlossen (je „nur dieser Halt entfällt“), fällt sie an dem Tag aus (`_soll()`). Eine
  Wahl je Schließzeit kann das nicht ausdrücken, weil sich die Zeiträume nur teilweise überdecken.
  Eine Tour mit nur einer belieferten Stelle und „nur dieser Halt“ fährt weiter – das war bewusst
  so gewählt (sie holt z. B. noch ab).
- **Fahrerplan:** `Streichung.quelle` kennzeichnet Streichungen, die von hier kommen und keinen
  Verweis auf eine Schließzeit der Ausgabestelle haben. `_plan_abgleichen()` zieht je Tour nach:
  an den Tagen der Schließzeit und überall, wo die Tour wegen einer Schließzeit gestrichen ist.
  Abgeglichen wird nach dem Übernehmen, nach dem Ändern und nach dem Löschen einer Schließzeit
  (Signale in `apps.py`). Von Hand gestrichene Tage bleiben unberührt.
- **Seiten und Recht:** „Touren → Schließzeiten der Stationen“ (`views_schliessung.py`): Liste mit
  zwei getrennten Abschnitten – Einrichtungen und andere Stationen, darunter die Ausgabestellen zum
  Nachsehen –, je nach Namen geordnet und mit den Touren. Eigenes Recht `touren.schliesszeiten`
  (per Datenmigration für Rollen mit `touren.planen` oder `einstellungen.schliesszeiten`).
- **Ohne Modul-Code im Kern:** neuer Haken `Modul.liste_seite(request, art)` – ein Abschnitt unter
  einer Pflege-Liste. Damit stehen die Stationen auch unter den Schließzeiten der Ausgabestellen.

## Begründung

Eine gemeinsame Tabelle für alle Schließzeiten hätte den Kern von den Touren abhängig gemacht oder
Ausgabestellen an zwei Stellen pflegbar. So bleibt jede Schließzeit an ihrem Ort, und nur die
Wirkung auf die Touren ist gemeinsam.

## Noch nicht enthalten

Schließzeiten der Selbstabholer und das Melden einer Schließzeit durch die Mannschaft unterwegs
folgen in eigenen Schritten.
