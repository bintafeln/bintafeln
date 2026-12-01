# ADR 0195: Kategorien der Kontoumsätze

## Problem

Kontoumsätze (ADR 0188) werden bisher nur danach unterschieden, ob sie eine Spende sind. Alle
anderen Zahlungen – Einkäufe, Gehälter, Versicherungen, Miete, Benzin – stehen ungeordnet als
„offen“ oder „übergangen“ in der Liste. Die Tafeln wollen sehen, wofür das Geld ausgegeben wird
und woher es außer Spenden kommt.

## Entscheidung

- Neues Modell `bank.Kategorie` (Name, Reihenfolge, aktiv). Mitgelieferte Kategorien legt eine
  Datenmigration an; jede Tafel pflegt sie unter „Einstellungen → Verein → Kategorien der
  Kontoumsätze“ (Löschen über den Papierkorb, nicht mehr gewünschte auf „nicht aktiv“).
- `Umsatz.kategorie` (optional). Gesetzt wird nur über `apps/bank/kategorien.py`: `setzen()`
  macht einen offenen Umsatz zu „übergangen“, `gleiche_setzen()` ordnet auf Nachfrage alle
  weiteren Umsätze desselben Kontos (gleiche IBAN, sonst gleicher Name; gleiche Richtung, noch
  ohne Kategorie) ein.
- **Lernen:** Nach jedem Abruf bekommt ein neuer Umsatz die Kategorie des zuletzt eingeordneten
  Umsatzes desselben Kontos und derselben Richtung (`kategorie_gelernt`). Ausgänge gelten damit
  als erledigt; Eingänge bleiben offen, weil sie auch eine Spende sein können.
- Die Liste filtert nach Kategorie (auch „ohne“), zeigt Summen je Kategorie für die gefilterten
  Umsätze und gibt die Kategorie in der CSV aus. Kein eigenes Recht: Wer Kontoumsätze sehen und
  bearbeiten darf (`bank.umsaetze`), darf einordnen und die Kategorien pflegen.

## Begründung

Eine einfache, frei pflegbare Liste deckt die Bedürfnisse ohne Buchhaltungsregeln (Kontenrahmen,
Steuersphären), die bintafeln nicht abbilden soll. Das Lernen über das Konto des Zahlungspartners
folgt dem bewährten Muster der Spenden (ADR 0194); Eingänge werden nie von selbst erledigt, damit
keine Spende übersehen wird.

## Nachtrag: sofort für alle vom selben Konto, auch Eingänge

- Eine von Hand gesetzte Kategorie gilt sofort für alle weiteren Umsätze mit demselben
  Empfänger bzw. Auftraggeber (Name laut Bank) in dieselbe Richtung ohne Kategorie (vorher erst
  nach einer Rückfrage); Eingänge mit „Spende“ im Verwendungszweck nie.
- Gelernt und übertragen wird über den **Namen**, nicht mehr über die IBAN: Dieselbe Krankenkasse,
  derselbe Laden ist fast immer dieselbe Kategorie; über ein Konto laufen dagegen auch Umbuchungen
  und Parallelbuchungen. Umbuchungen zwischen eigenen Konten (`spenden.umbuchung()`) nie.
- Beim Abruf gelernte Kategorien machen auch Eingänge erledigt (z. B. Erstattungen,
  Gehaltsrückzahlungen) – außer mit „Spende“ im Verwendungszweck.
- Ein Umsatz mit Kategorie zeigt kein „Als Spende“; „– keine –“ macht ihn wieder offen.
- „Wieder offen“ heißt jetzt „Zurück zu „offen““, mit Erklärung am Knopf und im Handbuch.
