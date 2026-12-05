# ADR 0247: Einen Kontoumsatz auf mehrere Kategorien aufteilen

## Problem

Ein Kontoumsatz hatte genau eine Kategorie. Eine Rechnung über Lebensmittel und Reinigungsmittel
oder ein Einkauf für zwei Zwecke stand deshalb ganz in einer Kategorie; die Summen je Kategorie
und der DATEV-Export waren für solche Umsätze falsch.

## Entscheidung

- Neues Modell `Kategorieteil` (Umsatz, Kategorie, Betrag mit dem Vorzeichen des Umsatzes). Alle
  Regeln stehen in `apps/bank/aufteilen.py`.
- Gespeichert wird nur mit mindestens zwei verschiedenen Kategorien und wenn die Beträge auf den
  Cent den Umsatz ergeben. Die Maske nutzt den Aufteilen-Rechner (`static/js/aufteilen_rechner.js`).
- `Umsatz.kategorie` bleibt die Kategorie des größten Teils.
- Wer wieder eine einzige Kategorie wählt, den Umsatz als Umbuchung kennzeichnet oder den Betrag
  einer Barkassen-Buchung ändert, hebt die Aufteilung auf.
- Der Filter „Kategorie“ findet den Umsatz bei jeder seiner Kategorien. Die Summen je Kategorie
  zählen jeden Teil bei seiner Kategorie, die CSV nennt alle Teile.
- Der DATEV-Export schreibt eine Buchung je Teil (Belegfeld `U<pk>-<n>`).
- Spenden, Sammellastschriften, Umbuchungen und PayPal-Gebühren lassen sich nicht aufteilen.

## Begründung

Weil `Umsatz.kategorie` gefüllt bleibt, arbeitet alles, was nur eine Kategorie kennt, unverändert
weiter: das Lernen der Kategorien, die Personalkosten und die Spalte in der Liste. Nur Summen,
Filter und Exporte müssen die Teile kennen. Spenden und Umbuchungen haben eigene Regeln für die
Buchhaltung; dort wäre eine zweite Aufteilung widersprüchlich.
