# ADR 0205: Belege zu Buchungen der Barkasse

## Problem

Zu einer Barausgabe gehört eine Quittung. Sie liegt bisher nur auf Papier; wer die Kasse prüft,
muss Buchung und Zettel von Hand zusammensuchen.

## Entscheidung

- `bank.Beleg`: Foto oder PDF an einer von Hand eingetragenen Buchung (`Umsatz.von_hand`), bis zu
  zehn je Buchung, verschlüsselt über `apps.core.privatdateien` (`PRIVATDATEI`), Fotos werden wie
  überall verkleinert. Regeln in `apps/bank/kasse.py` (`beleg_ablegen()`, `beleg_entfernen()`).
- Hochladen beim Eintragen oder Ändern der Buchung (Recht `bank.kasse`); am Handy lässt sich der
  Beleg dabei fotografieren. Ansehen darf, wer die Kontoumsätze sieht. Entfernen geht in den
  Papierkorb; wird die Buchung gelöscht, gehen ihre Belege mit.
- Ein abgelehnter Beleg (falscher Dateityp, zu groß) nimmt die Buchung nicht zurück.
- Die Löschfrist der Kontoumsätze (`aufbewahren_monate`) gilt nicht für von Hand Gebuchtes: Es
  lässt sich nicht wieder abrufen, der Bestand wird daraus gerechnet, und die Belege hängen daran.
  (Seit ADR 0248 gibt es keine Löschfrist für Kontoumsätze mehr.)

## Begründung

Belege gehören zur Buchung und nicht in eine eigene Ablage. Abgerufene Bankumsätze bekommen keine
Belege – der Auftrag war die Barkasse, und für sie ist der Kontoauszug der Nachweis.

Nachtrag: Seit ADR 0273 gibt es Rechnungen und Belege zu jeder Buchung, auch zu abgerufenen
Bankumsätzen.
