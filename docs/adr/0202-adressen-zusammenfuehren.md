# ADR 0202: Doppelte Adressen zusammenführen

## Problem

Im Adressbuch stehen Personen mehrfach (verschiedene Schreibweisen, mehrere Importe). Der Filter
„Nur doppelte Namen“ findet sie; zusammenlegen musste man von Hand – und Spenden standen danach
teils doppelt da.

## Entscheidung

- Im Adressbuch zwei bis sechs Adressen anhaken → „Angehakte zusammenführen“ → Vorschau → erst
  dann zusammenführen. Regeln nur in `apps/adressen/zusammenfuehren.py`.
- Die Person wählt, welche Adresse bleibt und welcher Wert je abweichendem Feld gilt; leere Felder
  füllen sich aus den anderen, Kategorien werden vereint, Notizen und E-Mail-Adressen bleiben.
- **Umgehängt wird generisch** über `Adresse._meta.related_objects` (Fremdschlüssel, 1:1, n:m),
  ohne Wissen über Module – ein neues Modell mit Verweis auf eine Adresse zieht von selbst mit.
- **Nicht geraten wird**, was je Adresse nur einmal geht: mehrere Mitgliedschaften, Benutzerkonten,
  andere 1:1-Verweise, verschiedene IBAN oder Mandatsreferenzen sind ein Hindernis; dann passiert
  nichts.
- **Doppelte Spenden:** Geldspenden mit gleichem Betrag, höchstens zwei Tage auseinander, an
  verschiedenen der Adressen werden vorgeschlagen; entfernt (Papierkorb) wird nur, was bestätigt
  ist, und nie eine Spende mit Zuwendungsbestätigung oder mit etwas, das an ihr hängt.
- Die anderen Adressen gehen in den Papierkorb. Rechte: `adressen.bearbeiten` und
  `adressen.loeschen`, für die Spenden zusätzlich `spenden.erfassen`.
- Kein „Zusammenführung zurücknehmen“: Der Papierkorb genügt (so entschieden).

## Begründung

Alles oder nichts in einer Transaktion, mit Vorschau statt Automatik: Zusammenführen ändert
Spenderdaten und lässt sich nicht einfach umkehren. Der generische Weg hält den Kern frei von
modulspezifischem Code.
