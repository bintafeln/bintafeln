# ADR 0191: Kontaktliste aus WISO MeinVerein ins Adressbuch

## Problem

Die Spender und übrigen Kontakte einer Tafel stehen in WISO MeinVerein, mit Bankverbindung,
Lastschriftmandat und Spenden-Abo. Sie sollen ins Adressbuch (ADR 0190), ohne dass Adressen doppelt
entstehen, und das Einlesen soll sich wiederholen lassen.

## Entscheidung

- **Nur umschreiben, nicht selbst importieren.** `apps/vereinsportal/kontakte.py` liest die
  Excel-Datei „Kontakte“ und schreibt sie in die Spalten des Adressbuch-Ziels um (Platzhalter „-“
  und unsichtbare Zeichen entfernt, „Firma = Ja“ wird Organisation, Betrag nur mit Abo). Das
  Ergebnis geht als Importsitzung an den vorhandenen Abgleich (ADR 0078): Prüfbericht, neu /
  geändert / mögliche Dublette, Wahl je Feld. Es gibt keinen zweiten Importweg mit eigenen Regeln.
- **Das Adressbuch-Ziel kennt die neuen Felder** (Titel, zweite Adresszeile, nicht zustellbar,
  IBAN, Zahlungsart, Mandat, Spenden-Abo). Bankangaben sieht und schreibt der Abgleich nur für
  Konten mit dem Recht `adressen.bankdaten`.
- **Wiedererkennen** über E-Mail, IBAN oder Name mit PLZ. Gleiche IBAN bei anderem Namen und
  gleicher Name bei anderer Anschrift sind unsichere Treffer: Der Abgleich fragt nach, statt
  zusammenzulegen.
- **Die Nummer aus dem anderen Programm wird nicht gespeichert.**
- Gelöscht wird in der Vorgabe nichts; fehlende Adressen bleiben.

## Begründung

Der Abgleich aus ADR 0078 löst genau die Fragen, die hier anfallen, und ist den Tafeln bekannt.
Ein eigener Import hätte dieselben Regeln ein zweites Mal gebraucht. Ohne fremde Nummer bleibt das
Adressbuch unabhängig vom anderen Programm; der Preis ist, dass eine Person nach einer Namens- und
Adressänderung zugleich nicht sicher wiedererkannt wird – dann fragt der Abgleich.
