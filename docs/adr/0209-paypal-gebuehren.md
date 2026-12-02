# ADR 0209: PayPal-Gebühren an der Zahlung, Unterkategorien

## Problem

Seit dem Abruf über die REST-API (ADR 0207) steht unter jeder PayPal-Zahlung eine zweite Buchung
„Gebühr zu PayPal …“. Bei vielen Spenden verdoppelt das die Liste, und jede Gebühr musste von Hand
eingeordnet werden. Weglassen geht nicht: PayPal behält die Gebühr ein, ohne sie stünde der
Kontostand zu hoch. Die Spende selbst zählt mit dem vollen Betrag – über ihn wird bestätigt.

## Entscheidung

- Die Gebühr bleibt eine eigene Buchung, hängt aber an ihrer Zahlung (`Umsatz.gebuehr_zu`).
  `apps/bank/gebuehren.py` (`zuordnen()`) verbindet beide nach jedem Abruf über die
  Transaktionsnummer im Verwendungszweck und ordnet die Gebühr von selbst ein.
- Die Liste der Kontoumsätze zeigt die Gebühr klein unter dem Betrag der Zahlung statt als eigene
  Zeile. Wer gezielt sucht (Ausgänge, Kategorie, Suchwort), sieht sie als Zeile. Kontostand,
  Summen, Summen je Kategorie und CSV-Export rechnen sie immer mit.
- Kategorien bekommen eine Ebene Unterkategorien (`Kategorie.ober`, Anzeige `Kategorie.voll`:
  „Bankgebühren › PayPal-Gebühren“). Der Filter nach einer Kategorie zeigt auch ihre
  Unterkategorien.
- Die Kategorie der PayPal-Gebühren trägt eine feste Kennung (`Kategorie.kennung`), damit die
  Tafel sie umbenennen oder umhängen kann. Die Migration legt sie unter „Bankgebühren“ an und
  holt schon abgerufene Gebühren nach. Eine von Hand gesetzte Kategorie bleibt.

## Begründung

Zusammenfassen zu einer Buchung mit dem Nettobetrag wäre falsch (die Spende wären dann nicht mehr
500 €), Weglassen ebenfalls (Kontostand). Anhängen hält die Zahlen richtig und die Liste kurz.
Unterkategorien sind klein gehalten (eine Ebene), weil es hier nur um die Zuordnung der Gebühren
geht.

## Nachtrag: Betrag in der Liste

Hat eine Zahlung eine Gebühr, zeigt die Liste in der Spalte „Betrag“ zuerst, was auf dem Konto
angekommen ist (Zahlung abzüglich Gebühr), darunter die Gebühr und den gezahlten Betrag
(„Spendenbetrag“, bei Zahlungen, die keine Spende sind, „Gezahlt“). So stimmt die Zeile mit dem
überein, was PayPal selbst anzeigt – dort gibt es die Gebühr nicht als eigene Buchung. Gespeichert
bleibt alles wie bisher: die Zahlung mit dem vollen Betrag, über den die Spende bestätigt wird, und
die Gebühr als eigene Buchung für Kontostand, Summen und Export. Steht die Gebühr wegen eines
Filters als eigene Zeile da, zeigt die Zahlung ihren vollen Betrag.

