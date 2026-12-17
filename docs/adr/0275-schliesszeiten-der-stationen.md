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

## Nachtrag: unterwegs gemeldet

Die Mannschaft erfährt eine Schließzeit oft zuerst an der Station. In der Tour steht deshalb bei
jeder Station, die keine Ausgabestelle ist, der kleine Link „Geschlossen? Melden“ (nur heute, nur
für die Mannschaft der Tour: `schliessung.darf_melden()`).

- `schliessung.melden()` legt die Schließzeit an (`StationsSchliesszeit.gemeldet_am` = Tag der
  Meldung) und übernimmt je Tour den Vorschlag. Es gilt sofort – niemand muss erst freigeben; die
  Meldung käme sonst zu spät oder ginge unter.
- **Der Tag der Meldung bleibt, wie er war** (`_gilt()`): Wer gerade unterwegs ist, fährt zu Ende;
  eine laufende Tour ändert sich nicht unter den Rädern.
- Die Fahrdienstleitung bekommt die Benachrichtigung `touren_schliesszeit` (Empfänger wählbar,
  Vorgabe: alle mit `touren.schliesszeiten`) und kann die Schließzeit ändern oder löschen.
- Ausgabestellen sind ausgenommen: Ihre Schließzeiten wirken auch auf Einlass und Beitrag und
  bleiben bei der Verwaltung.

## Nachtrag: aus der Tour heraus, nachträglich, Vorgabe „Nur dieser Halt entfällt“

- Wer `touren.schliesszeiten` hat, kommt in der Tour bei jeder Station (nie Ausgabestellen) über
  „Geschlossen? Schließzeit eintragen“ in die ganze Maske. Die Adresse trägt Tour, Tag und Halt
  mit (`views_schliessung._aus_tour()`); „zurück“ führt deshalb auch nach Speichern, Übernehmen und
  Löschen wieder an die Station in der Tour. Fahrer wüssten sonst nicht, wie sie zurückkommen.
- Die Mannschaft meldet nicht nur am Tag der Fahrt, sondern bis zu sieben Tage danach
  (`schliessung.NACHTRAG_TAGE`, `meldetag()`), auch wenn die Tour beendet ist – nie für einen
  kommenden Tag.
- Schließt eine Station, ist „Nur dieser Halt entfällt“ vorgewählt (`vorschlag()`), auch wenn die
  Tour nur sie beliefert: Eine Tour fällt nur aus, wenn jemand das ausdrücklich wählt. Bei
  Ausgabestellen bleibt die bisherige Vorgabe.

## Noch nicht enthalten

Schließzeiten der Selbstabholer folgen in einem eigenen Schritt.
