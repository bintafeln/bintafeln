# ADR 0238: Eigenes Recht für Schließzeiten

## Problem

Schließzeiten der Ausgabestellen (ADR 0144) hingen am Recht `einstellungen.listen`. Wer
Schließzeiten eintragen soll – etwa die Leitung einer Ausgabestelle –, durfte damit zugleich
Kundengruppen, Ausgabestellen, Einkommensarten und weitere Listen ändern.

## Entscheidung

- Neues Recht `einstellungen.schliesszeiten` („Schließzeiten der Ausgabestellen“), unter
  „Verein → Einstellungen → Rollen und Rechte“ je Rolle anzukreuzen.
- Die allgemeinen Listenseiten (`kunden:liste`, `kunden:listeneintrag`,
  `kunden:listeneintrag_loeschen`) prüfen das Recht je Liste über
  `views_bearbeiten.recht_der_liste()`; für „schliesszeiten“ gilt nur das neue Recht, für alle
  anderen weiter `einstellungen.listen`. Auch der Papierkorb nimmt dieses Recht zum Zurückholen.
- Menüeintrag und Link aus dem Fahrdienst richten sich nach dem neuen Recht.
- Eine Datenmigration gibt das Recht allen Rollen, die `einstellungen.listen` haben – niemand
  verliert beim Update etwas.

## Begründung

Fein einstellbare Rechte je Rolle (ADR 0033): Schließzeiten sind eine Aufgabe der Ausgabestellen,
die übrigen Listen eine der Verwaltung.
