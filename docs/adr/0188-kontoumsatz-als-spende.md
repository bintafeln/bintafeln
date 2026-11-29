# ADR 0188: Kontoumsatz als Spende übernehmen

## Problem

Die abgeholten Kontoumsätze (ADR 0187) sollen zu Spenden werden. Ein Umsatz nennt aber nur einen
Namen und einen Verwendungszweck – wer das im Adressbuch ist, weiß das Programm nicht sicher.
Und dieselbe Spende kann schon in der Spendenliste stehen: von Hand erfasst oder aus einem
anderen Programm eingelesen (Modul „Spendenbelege aus WISO MeinVerein“, ADR 0128). Beide Wege
sollen nebeneinander nutzbar sein, ohne dass Spenden doppelt gezählt oder doppelt bestätigt
werden.

## Entscheidung

- **Nichts entsteht von selbst.** Bei jedem Eingang gibt es den Knopf „Als Spende“ (Rechte
  `bank.umsaetze` und `spenden.erfassen`). Ein Mensch wählt den Spender und bestätigt.
- **Vorschläge** (`apps/bank/spenden.py`, `vorschlaege()`): zuerst die Adresse, der frühere
  Umsätze von derselben IBAN zugeordnet wurden, dann Adressen, in deren Namen alle Wörter aus dem
  Umsatz vorkommen. Dazu eine Suche im Adressbuch und – mit `adressen.bearbeiten` – „Neuen
  Spender anlegen“ mit vorbelegtem Namen. Die IBAN wird nicht an der Adresse gespeichert; die
  Zuordnung ergibt sich aus den Umsätzen.
- **Vorhandene Spende zuordnen statt neu anlegen:** Vor dem Anlegen sucht `aehnliche()` beim
  gewählten Spender eine Geldspende mit demselben Betrag im Abstand von höchstens sieben Tagen,
  der noch kein Umsatz zugeordnet ist. Gibt es eine, fragt die Seite nach: „Dieser Spende
  zuordnen“ (`zuordnen()`) oder ausdrücklich „weitere Spende – neu anlegen“.
- **Die Spende** entsteht als Geldspende mit Datum und Betrag des Umsatzes, Zahlungsweg
  „Überweisung“ und dem Verwendungszweck. `Umsatz.spende` verweist auf sie; einer Spende ist
  höchstens ein Umsatz zugeordnet.
- Wird die Spende später gelöscht, bleibt der Umsatz stehen („Spende inzwischen gelöscht“) und
  lässt sich wieder öffnen oder neu übernehmen.

## Begründung

- Namen in Kontoumsätzen sind unzuverlässig (Großschreibung, Reihenfolge, Gemeinschaftskonten).
  Eine automatische Zuordnung würde falsche Spender erzeugen – und damit falsche
  Zuwendungsbestätigungen.
- Die Nachfrage bei ähnlichen Spenden macht den Parallelbetrieb mit einem anderen Programm
  möglich: Die dort bescheinigte Spende bleibt die eine Spende, der Umsatz ist trotzdem erledigt.
- Ohne gespeicherte IBAN an der Adresse kommen keine neuen Bankdaten ins Adressbuch.
