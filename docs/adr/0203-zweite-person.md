# ADR 0203: Zweite Person an einer Adresse

## Problem

Ehepaare spenden von einem Gemeinschaftskonto, mal steht der eine, mal der andere Name im
Kontoumsatz. Es soll eine Adresse und eine Zuwendungsbestätigung bleiben, mit beiden Namen und
frei wählbarer Reihenfolge (z. B. die Frau zuerst).

## Entscheidung

- Eine Adresse der Art „Person“ bekommt Felder für eine zweite Person: `anrede2`, `vorname2`,
  `nachname2` (leer = derselbe Nachname) und `zweite_zuerst`.
- Der gemeinsame Name entsteht nur an einer Stelle: `Adresse.personen` (Reihenfolge),
  `personenname`/`name` („Max und Erika Mustermann“, bei verschiedenen Nachnamen beide ganz) und
  `anschrift_zeilen` (mit Anreden). Alles, was den Namen einer Adresse zeigt – Listen,
  Zuwendungsbestätigung, Dankesbrief –, folgt daraus.
- Briefanrede für zwei: `serienbriefe.empfaenger.briefanrede_zwei()`/`anrede_du_zwei()`.
- Kontoumsätze: Beim Namensvergleich zählen Vor- und Nachname der zweiten Person mit
  (`bank.spenden._mit_namen()`); die Suche im Adressbuch ebenso.
- Kein eigenes Personen-Modell und keine zweite Adresse: Die Bestätigung gehört der Adresse.

## Begründung

Zwei Felder an der Adresse sind der kleinste Schritt, der das Ehepaar als einen Spender erhält.
Mehr als zwei Personen bleiben bei „Familie“ bzw. dem freien Namen.
