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

## Nachtrag: Spenden erkennen

- **Vorschläge, das Sicherste zuerst:** die Adresse, deren IBAN im Adressbuch steht (ADR 0190),
  dann frühere Zuordnungen von diesem Konto, dann gleicher Name (mit der PLZ aus dem
  Verwendungszweck vorn). Jeder Vorschlag nennt seinen Grund und die Zahl der bisherigen Spenden.
- **„Vermutlich Spende“** ist ein Hinweis an offenen Eingängen: „Spende“ steht im
  Verwendungszweck, oder von diesem Konto wurde schon gespendet. Die IBAN allein genügt nicht –
  eine Gutschrift von jemandem, an den die Tafel schon überwiesen hat, ist keine Spende. Übernommen
  wird weiterhin nie von selbst.
- **Anschrift im Verwendungszweck:** Steht dort eine Anschrift, die vom Adressbuch abweicht, fragt
  die Seite nach: übernehmen (vorbelegt und änderbar) oder die Anschrift lassen. Das Auslesen ist
  nur ein Vorschlag; entschieden wird von einem Menschen.


## Nachtrag: Übernommene Umsätze bleiben in der Liste

Die Liste „Verein → Finanzen → Kontoumsätze“ zeigte in der Vorgabe nur offene Umsätze; ein als
Spende übernommener Umsatz verschwand daraus. Ein Kontoumsatz bleibt aber ein Kontoumsatz.
Deshalb zeigt die Liste jetzt in der Vorgabe **alle** Umsätze, immer in derselben Reihenfolge wie
auf dem Kontoauszug (Datum, neueste oben); vermutliche Spenden werden nicht mehr nach oben
sortiert. Der Filter „Stand“ grenzt auf offene, Spenden oder übergangene ein.
