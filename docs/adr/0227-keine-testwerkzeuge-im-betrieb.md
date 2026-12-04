# ADR 0227: Keine Werkzeuge aus der Testphase im Betrieb

Ersetzt ADR 0095 (Produktivstart).

## Problem

Für die Anfangsphase gab es zwei Werkzeuge, die mit wenigen Klicks große Mengen echter Daten
löschen oder ersetzen:

- **„Produktivstart (Testdaten löschen)“** unter „Einstellungen → Systemsteuerung“ hat ganze
  Bereiche gelöscht, zum Beispiel den Kundenstamm, Anträge oder Spenden.
- **Der Befehl `musterdaten`** auf dem Server hat Kundenstamm, Anträge, Adressen, Spenden und
  Mitglieder durch erfundene Daten ersetzt.

Die Tafeln arbeiten inzwischen mit echten Daten. Beide Werkzeuge werden nicht mehr gebraucht. Ein
Versehen damit wäre nur über die Wiederherstellung einer Sicherung zu beheben, und alles seit der
Sicherung wäre verloren.

## Entscheidung

- Beide Werkzeuge sind entfernt: Seite, Menüeintrag, Recht `system.produktivstart`, Handbuch-Kapitel,
  Befehl und Doku.
- Eine Datenmigration nimmt das Recht aus allen Rollen.
- Gelöscht wird in der Oberfläche weiterhin nur einzeln oder gezielt und immer über den Papierkorb
  (ADR 0073).

## Begründung

Was es nicht gibt, kann nicht aus Versehen ausgelöst werden. Zum Ausprobieren dient eine eigene
Installation, zum Beispiel der Demo-Betrieb (ADR 0022), der seine erfundenen Daten selbst mitbringt
und nur mit `BINTAFELN_DEMO` läuft.
