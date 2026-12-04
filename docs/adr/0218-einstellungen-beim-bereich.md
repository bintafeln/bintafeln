# 0218 – Einstellungen stehen bei ihrem Bereich

## Problem

Alle Einstellungen lagen gesammelt unter dem Hauptbereich „Einstellungen“, sortiert in Gruppen, die
fast so hießen wie die Bereiche darüber (Ausgabe, Kunden, Verein, Finanzen …). Wer bei der Arbeit
in einem Bereich etwas einrichten wollte, musste den Bereich verlassen, „Einstellungen“ aufklappen
und dort die passende Gruppe suchen. Mit jedem Modul wurde die Liste länger.

## Entscheidung

- Jeder Hauptbereich bekommt ganz unten einen eigenen, zugeklappten Abschnitt **„Einstellungen“**
  mit dem, was zu ihm gehört: Ausgabestelle, Kunden, Anträge und Warteliste, Dienstpläne, Verein,
  Finanzen, Auswertungen und die Bereiche der Module (Touren, Gebäude).
- Was das Team betrifft (Rollen und Rechte, „Wer darf was?“, Fristen und Dokumente,
  Arbeitszeiterfassung), steht unter **„Verein → Team“**.
  *Später geändert:* Diese vier stehen jetzt wie die übrigen Einstellungen des Vereins unter
  **„Verein → Einstellungen“**; unter „Team“ bleiben nur die Listen der Personen.
- Sonderaktionen und Korrekturwünsche sind laufende Arbeit und stehen direkt unter
  „Ausgabestelle“.
- Unter dem Hauptbereich „Einstellungen“ bleibt, was kein Gegenstück im Menü hat: Tafel, Monitore,
  Protokolle, Systemsteuerung.
- Technik: `apps/core/menue.py` verteilt die Gruppen aus `gruppen_einstellungen` – heißt eine
  Gruppe wie ein Hauptbereich (oder steht sie in `BEREICH_DER_GRUPPE`), wird sie dessen Abschnitt
  „Einstellungen“. Module tragen weiter "Einstellungen/<Gruppe>" ein. Rechte und Adressen der
  Seiten ändern sich nicht.

## Begründung

Man findet das Einrichten dort, wo man arbeitet, und der Bereich „Einstellungen“ wird kurz. Der
Abschnitt ist zugeklappt und steht zuletzt, damit die tägliche Arbeit oben bleibt. Weil die
Zuordnung über den Namen der Gruppe läuft, ordnen sich auch künftige Module von selbst ein. Die
Klick-Folgen in Handbuch, Meldungen und Betriebsanleitung sind umgeschrieben; der Test in
`tests/test_menue.py` prüft sie weiter gegen das Menü.
