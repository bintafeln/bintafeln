# ADR 0268: Eigene Formulare hochladen

## Problem

Neben den Vordrucken, die bintafeln selbst erzeugt (ADR 0267), hat jede Tafel eigene: einen
Aufnahmeantrag für neue Mitglieder, einen Lieferschein, ein Fahrtenbuch, das in den Autos noch auf
Papier geführt wird. Sie sollen an derselben Stelle liegen und nur bei denen erscheinen, die sie
brauchen.

## Entscheidung

- Modell `core.FormularDatei`: Titel, Beschreibung, Überschrift (`gruppe`, frei mit Vorschlägen),
  Rollen, die es herunterladen dürfen, und die Datei – verschlüsselt über `apps.core.privatdateien`
  (`PRIVATDATEI`), höchstens 20 MB, nur PDF, Word, Excel, OpenOffice, JPG und PNG (geprüft an der
  Endung, der Medientyp kommt aus der Liste `formulare.ENDUNGEN`, nicht vom Browser).
- Auf „Post und Formulare → Formulare“ stehen die hochgeladenen Formulare unter ihren Überschriften
  (alphabetisch, „Weitere Formulare“ zuletzt), die mitgelieferten unter „Von bintafeln erstellt“.
  Ein PDF öffnet sich zum Drucken, andere Dateien werden heruntergeladen.
- Herunterladen: Recht „Formulare ausdrucken“ und – wenn Rollen angehakt sind – eine davon (wie bei
  den Link-Kacheln, ADR 0185); Admin und wer Formulare pflegt sehen alle. Regel nur in
  `formulare.darf_datei()`.
- Neues Recht `formulare.verwalten` („Formulare hochladen und pflegen“), Vorgabe Büro
  (Datenmigration `konten/0059`). Die Seite eines Formulars speichert sofort (ADR 0145); eine neue
  Fassung ersetzt die Datei, Löschen legt das Formular in den Papierkorb.

## Begründung

Eine Stelle für alle Vordrucke, eigene wie mitgelieferte, ist leichter zu finden als Ordner auf
einzelnen Rechnern. Die Rollen am Formular halten etwa das Fahrtenbuch aus der Liste der
Ausgabestellen heraus, ohne für jedes Formular ein eigenes Recht anzulegen. Formulare sind
Vordrucke ohne Personendaten; verschlüsselt liegen sie trotzdem, wie alle hochgeladenen Dateien.
