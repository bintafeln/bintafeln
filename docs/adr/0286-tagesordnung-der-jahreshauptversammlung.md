# ADR 0286: Tagesordnung der Jahreshauptversammlung

## Problem

Die Jahreshauptversammlung ließ sich vorbereiten (Einladung als Serienbrief, Teilnehmerliste,
Finanzbericht, ADR 0262 und 0263), die Tagesordnung aber stand nur als freier Text in der Vorlage
der Einladung. Die Tafel will die ganze Versammlung aus dem Programm führen: die Tagesordnung
festlegen, mit der Einladung verschicken und sich später Punkt für Punkt hindurchklicken.

## Entscheidung

- Die Tagesordnung gehört zum Jahr der Versammlung: `mitglieder.Tagesordnungspunkt` (Jahr, Titel,
  Unterpunkte als Text mit einem Unterpunkt je Zeile, Reihenfolge). Die Seite „Verein → Mitglieder →
  Jahreshauptversammlung“ zeigt die Punkte des Jahres, in das der gewählte Tag fällt.
- Anlegen und Ändern auf eigener Seite, Reihenfolge durch Ziehen (ADR 0224), Löschen über den
  Papierkorb. Ändern mit dem Recht `mitglieder.bearbeiten`, sehen mit `mitglieder.sehen`.
- Neuer Platzhalter `{tagesordnung}` im Serienbrief: die nummerierte Liste des gewählten Jahres,
  Unterpunkte als a), b) … darunter (`versammlung.tagesordnung_text()`). Mehrzeilige Werte behalten
  im Brief ihre Zeilen. Der Serienbrief bietet auch das kommende Jahr an, weil die Einladung oft im
  Vorjahr hinausgeht; die Seite der Versammlung gibt das Jahr mit.
- Nachtrag: Die Punkte heißen überall „TOP n“ (Liste, Einladung, Versammlung). Für die Einladung gibt
  es die Verwendung `EINLADUNG_JHV` mit einer mitgelieferten Vorlage, die `{tagesordnung}` enthält
  und auf der Seite vorgewählt ist; Vorlagen ohne den Platzhalter sind dort gekennzeichnet.
- Nachtrag: Die Tagesordnung des letzten Jahres lässt sich übernehmen – in ein leeres Jahr direkt, sonst nach
  Rückfrage als Ersatz; die bisherigen Punkte gehen dabei in den Papierkorb.
- Das Durchklicken in der Versammlung und Dateien je Punkt folgen in eigenen Schritten.

## Begründung

Unterpunkte als Text sind schnell getippt und brauchen keine zweite Liste zum Ordnen. Das Jahr als
Schlüssel kommt ohne ein eigenes Modell „Versammlung“ aus und passt zum Finanzbericht, der ebenfalls
je Jahr geführt wird.
