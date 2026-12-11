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

## Nachtrag: Ein Teil kann eine Spende sein

Eine Überweisung über 150 € kann 100 € Spende und 50 € Mitgliedsbeitrag sein. Bisher war ein
Umsatz entweder ganz Spende oder nach Kategorien aufgeteilt.

- `Kategorieteil` bekommt `ist_spende`, `spende` und `spende_angelegt`. Ein Spendenteil hat keine
  Kategorie; die Spende lautet über genau den Betrag des Teils und trägt das Datum des Umsatzes.
- In der Maske steht „Spende“ neben den Kategorien, nur bei Eingängen und nur mit dem Recht
  `spenden.erfassen`. Jede Zeile „Spende“ ist ein eigener Teil (mehrere Spender in einer
  Überweisung). Mindestens ein Teil braucht eine Kategorie, damit `Umsatz.kategorie` gefüllt bleibt.
- Den Spender wählt man danach auf der vorhandenen Seite „Als Spende“ (`?teil=<pk>`):
  `spenden.teil_uebernehmen()` legt die Spende an, `teil_zuordnen()` ordnet eine vorhandene gleiche
  zu. Nichts entsteht von selbst.
- Der Umsatz selbst wird nicht „als Spende übernommen“ (`Umsatz.spende` bleibt leer); wer nach
  Spenden ohne Kontoumsatz sucht, schließt auch `umsatzteile` aus.
- Solange ein Teil Spende ist, hebt nichts die Aufteilung nebenbei auf: einzelne Kategorie,
  Umbuchung, geänderter Betrag und Löschen des Umsatzes werden abgewiesen.
- Beim Ändern behält ein Spendenteil mit gleichem Betrag seine Spende. Fällt er weg, geht eine
  beim Aufteilen angelegte Spende in den Papierkorb, eine nur zugeordnete bleibt. Eine bestätigte
  Spende sperrt beides, bis die Bestätigung storniert ist.
- Die Summen je Kategorie führen Spendenteile wie ganz übernommene Spenden ohne Kategorie, der
  Finanzbericht zählt sie bei den Spenden, der DATEV-Export bucht sie auf das Gegenkonto für
  Geldspenden (Mitgliedsbeiträge auf deren Gegenkonto).

Die Seite „Als Spende“ wird wiederverwendet, weil dort Vorschläge, Suche, neue Adresse, Anschrift
aus dem Verwendungszweck und die Prüfung auf doppelte Spenden schon stehen.
