# 0232 – Seite „Energie“ für den Stromzähler

## Problem

Viele Tafeln haben einen Stromzähler, der seine Werte an Home Assistant meldet: Energie
(Zählerstand) und Leistung, gesamt und je Phase L1, L2, L3. Gewünscht ist, den Verbrauch der Tafel
und die aktuelle Leistung in bintafeln anschaulich zu sehen – als Zahlen und als Grafik. Home
Assistant liefert nur den jeweils aktuellen Wert; einen Verlauf hat bintafeln bisher nicht.

## Entscheidung

- Keine festen Kennungen: Die Tafel ordnet ihre Sensoren unter Gebäude → Einstellungen → Home
  Assistant und Geräte den Aufgaben zu (`GebaeudeEinstellungen.energie_gesamt`, `leistung_gesamt`,
  `energie_l1…3`, `leistung_l1…3`, Formular `EnergieForm`; zur Wahl stehen nur Sensoren mit
  passender Einheit). Seite und Menüeintrag Gebäude → Energie gibt es erst mit einer Zuordnung
  (`energie.eingerichtet()`); Recht `gebaeude.sehen`.
- Regeln nur in `apps/gebaeude/energie.py`. Einheiten (Wh/kWh/MWh, W/kW/MW) rechnen `kwh()` und
  `watt()` um. `erfassen()` läuft nach jeder Meldung von Home Assistant:
  - `Energietag` je Tag: Verbrauch als Summe der Zuwächse des Zählerstands, gesamt und je Phase.
    Ein Rücksprung (Zählertausch) oder ein Sprung über `SPRUNG_KWH` zählt nicht als Verbrauch,
    der neue Stand gilt ab dann. Der erste Stand eines Tages schließt an den letzten der Vortage
    an. Diese Zeilen bleiben (Grundlage für Monate und Jahre).
  - `Leistungswert` höchstens alle 30 Sekunden; ohne Gesamtleistung die Summe der Phasen. Nach
    acht Tagen gelöscht (`fristen_anwenden()`), nicht in der Datensicherung.
- Die Seite zeigt oben Kacheln (Leistung jetzt, heute, Monat, Jahr mit Vergleich zum Vorjahr,
  Zählerstand) und die drei Phasen mit Anteil; diese erneuern sich alle 30 Sekunden (htmx).
  Darunter die Leistung über einen der letzten acht Tage (Linien, Gesamt als Fläche), der
  Verbrauch der letzten 30 Tage (gestapelt nach Phasen) und je Monat (mit dem Vorjahr). Zu jedem
  Diagramm eine Tabelle. Gezeichnet mit `apps/statistik/diagramme.py` (`verlauf()`,
  `saeulen_gestapelt()`), Phasen in festen Farben (L1 `reihe-0`, L2 `reihe-1`, L3 `reihe-2`).
- Vergleich mit dem Vorjahr nur, wenn das Vorjahr ab dem 1. Januar erfasst ist – sonst wäre der
  Vergleich irreführend.

## Begründung

Aus den Zählerständen lässt sich der Verbrauch zuverlässig rechnen, auch wenn einmal Meldungen
ausfallen: Der nächste Stand holt die Lücke nach. Ein Verlauf der Leistung über acht Tage reicht
für die Frage „was läuft gerade, was lief gestern?“ und hält die Datenbank klein. Personen kommen
in diesen Daten nicht vor.
