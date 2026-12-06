# ADR 0249: Abmeldung der Ausgabestellen-Konten zählt nur echte Eingaben

## Problem

Konten der Ausgabestellen werden nach 30 Minuten ohne Eingabe abgemeldet (ADR 0059). Bisher zählte
jede Anfrage an den Server als Eingabe. Jede Seite fragt aber von selbst regelmäßig nach: die Zahlen
im Menü alle 30 Sekunden, die Post der Verwaltung, der Fortschritt der Ausgabe. Ein offenes Tablet
hielt die Anmeldung damit ewig am Leben, auch über Nacht, und Kundendaten blieben sichtbar.

## Entscheidung

- Als Eingabe zählen nur Anfragen, die ein Mensch auslöst (`StellenKontoMiddleware.ist_eingabe()`):
  - ein Seitenaufruf (der Browser fordert ein ganzes Dokument an, `Sec-Fetch-Dest: document`);
  - ein abgeschicktes Formular;
  - eine htmx-Anfrage mit dem Kennzeichen `X-Eingabe`.
- Das Kennzeichen setzt `static/js/stellen_konto.js`, wenn ein echtes Ereignis des Browsers die
  Anfrage auslöst (Tippen, Klick) oder in den drei Sekunden davor eine Taste, ein Tippen oder eine
  Eingabe war. Abfragen nach Zeitplan (`every …`) und `fetch()` im Hintergrund bekommen es nie.
- Nach Ablauf lädt das Skript die Seite mit `?_still=1` neu. Dieses Neuladen ist selbst keine
  Eingabe, sonst hielte ein zweiter offener Tab die Anmeldung am Leben.
- Ist die Zeit abgelaufen, meldet jede Anfrage ab, auch eine im Hintergrund. htmx führt dann die
  ganze Seite zur Anmeldung (`HtmxAnmeldeMiddleware`).

## Begründung

Bildschirmschoner, Hintergrundabfragen oder ein vergessener Tab sind keine Arbeit am Tablet. Die
Unterscheidung passiert im Browser, wo man weiß, ob ein Mensch etwas getan hat. Der Server bleibt
trotzdem streng: Ohne das Kennzeichen zählt im Hintergrund nichts.
