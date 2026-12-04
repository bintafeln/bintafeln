# ADR 0224: Reihenfolge auch in Listen ohne Formular ziehen

## Problem

ADR 0223 ersetzt das Zahlenfeld „Reihenfolge“ in Zeilentabellen, die als Ganzes gespeichert werden.
Viele Listen (Fahrzeuge, Ticket-Kategorien, Adresskategorien, Notiz-Vorlagen …) werden aber Eintrag
für Eintrag auf eigenen Seiten bearbeitet; dort stand die Reihenfolge als Zahl im Formular. Um einen
Eintrag nach vorn zu holen, musste man mehrere Einträge öffnen und Zahlen ausrechnen.

## Entscheidung

- `apps/core/reihenfolge.py`: Eine Liste meldet sich mit `registrieren(kennung, modell, recht)` an
  (in `AppConfig.ready` ihrer App, so bleibt modulspezifischer Code aus dem Kern). Die Ansicht
  `core:reihenfolge` (POST, Recht der Liste – unbekannte Listen sind „kein Zugriff“) nimmt die
  Kennungen in der neuen Reihenfolge und vergibt 10, 20, 30 … über `save()`, damit das
  Änderungsprotokoll es sieht.
- In der Liste: `<tbody data-reihenfolge data-reihenfolge-adresse="…">`, Zeilen mit `data-pk` und
  einer Zelle `.reihenfolge-platz`. `static/js/reihenfolge.js` setzt dort Griff ⠿ und ↑/↓ ein und
  speichert nach jedem Verschieben sofort.
- Die Reihenfolge steht in diesen Formularen nicht mehr. Ein neuer Eintrag ohne eigene Zahl kommt
  ans Ende (`ans_ende`, `pre_save`; nicht beim Zurücklesen einer Sicherung, `raw`).
- Zuerst angeschlossen: Fahrzeuge (Touren → Einrichten), Ticket-Kategorien, Notiz-Vorlagen,
  Adresskategorien; dazu die Stände der Fahrzeugmeldungen (Zeilentabelle nach ADR 0223).
- Danach: Links und Linkgruppen (die Links je Gruppe als eigene Liste), Infos auf dem
  Aufruf-Monitor, Aufgaben des Dienstplans (je Ausgabestelle und Wochentag; eine neue Aufgabe kommt
  weiter ans Ende ihres Tages), Touren des Fahrdienstes, Zusatzfelder des Kundenstamms und
  Kategorien der Kontoumsätze (eine Liste, Unterkategorien stehen dazwischen, wo man sie hinzieht).
- Danach: Rollen (Verein → Einstellungen → Rollen und Rechte), Übergabe-Notizen der
  Betriebsanleitung und – als Zeilentabelle nach ADR 0223 – die Reihenfolge der Ausgabestellen in
  der Wochenübersicht. Damit gibt es nirgends mehr ein Zahlenfeld „Reihenfolge“.
- Bewusst nicht: die Geräte im Gebäude (eigene Seite „… anordnen“, ADR 0220).

## Begründung

Eine Stelle für alle Listen statt eigener Ansichten je Liste; das Recht bleibt das der Liste. Das
Datenmodell ändert sich nicht, keine Migration.
