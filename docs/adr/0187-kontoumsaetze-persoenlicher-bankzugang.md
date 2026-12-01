# ADR 0187: Modul „Kontoumsätze“ – der Bankzugang ist persönlich

## Problem

Der Dienst `bank` (ADR 0186) kann Kontoumsätze abholen. Offen war, wem der Zugang zur Bank in
bintafeln gehört. Ein Online-Banking-Zugang ist an eine Person gebunden, und über denselben
Zugang laufen oft auch Konten, die mit der Tafel nichts zu tun haben. Die Person, die ihren
Zugang einträgt, muss sicher sein: Nur sie sieht ihre Konten, nur sie entscheidet, welche
abgerufen werden, und niemand sonst kann mit ihrem Zugang etwas auslösen.

## Entscheidung

Zuschaltbares Modul `bank` („Kontoumsätze“, `apps/bank/`).

- **`Bankzugang` gehört einem Konto.** Eingetragen, geändert und gelöscht wird er nur auf „Mein
  Konto“. Alle Ansichten laden ihn über `ablauf.eigener(benutzer, pk)`; für jedes andere Konto –
  auch den Admin – gibt es ihn nicht (404). Eine Person kann mehrere Zugänge haben (mehrere
  Banken).
- **Nur gewählte Konten werden gespeichert** (`Bankkonto`). Die vollständige Kontenliste liegt
  beim Einrichten nur im Dienst und wird der Person gezeigt; mit der Auswahl verwirft der Dienst
  sie. Zum Ändern der Auswahl wird die Liste neu geholt.
- **Die PIN** speichert bintafeln nur, wenn die Person das ausdrücklich anhakt (verschlüsselt
  über `apps.core.geheimnis`). Ohne Haken wird sie bei jedem Abruf eingegeben. Der automatische
  Abruf braucht die gespeicherte PIN.
- **Abrufe** startet nur die Person selbst oder – wenn sie es eingeschaltet hat – bintafeln
  einmal am Tag ab der eingestellten Stunde (`bank_abrufen`, alle fünf Minuten geprüft).
  Verlangt die Bank dabei eine Freigabe in der App, ruht der automatische Abruf für diesen
  Zugang (`freigabe_noetig`), die Person bekommt die Benachrichtigung `bank_freigabe`, und erst
  ein selbst gestarteter, freigegebener Abruf hebt das wieder auf.
- **Umsätze** (`Umsatz`) der gewählten Konten sehen alle mit dem Recht `bank.umsaetze`. Sie
  bleiben, wenn der Zugang gelöscht wird (Name des Kontos als Text). Doppeltes Einlesen
  verhindert eine Prüfsumme aus Konto, Tag, Betrag, Auftraggeber, Zweck und laufender Nummer
  gleicher Buchungen des Tages; Abrufe überlappen um drei Tage.
- **Nur Eingänge** werden in der Vorgabe gespeichert (`BankEinstellungen.nur_eingaenge`):
  Abbuchungen der Tafel (Miete, Löhne) kommen gar nicht erst nach bintafeln. Nicht übernommene
  Umsätze werden nach einer einstellbaren Zeit gelöscht.
- Zwei Rechte: `bank.zugang` (eigenen Zugang einrichten und abrufen) und `bank.umsaetze`
  (Umsätze sehen und bearbeiten). Keine Rolle bekommt sie von selbst.

Das Modul ist unabhängig vom Modul „Spendenbelege aus WISO MeinVerein“: Eine Tafel kann eines
von beiden nutzen oder beide nebeneinander.

## Begründung

- Die Regel „persönliche Angaben nur auf Mein Konto, nie die eines anderen Kontos anzeigen oder
  benutzen“ gilt schon für die Zugangsdaten zu WISO MeinVerein (ADR 0129) und die eingescannte
  Unterschrift (ADR 0130). Bei einem Bankzugang wiegt sie schwerer, deshalb ist auch die
  Kontenliste nie in der Datenbank.
- Wer seine PIN nicht einem Server anvertrauen möchte, kann trotzdem abrufen – dann eben von
  Hand. Diese Entscheidung trifft die Person, nicht die Tafel.
- Ohne Freigabe weiterzuprobieren, würde die Bank bei jedem nächtlichen Lauf erneut fragen und
  könnte den Zugang sperren.

## Folgen

- Sperrt die Tafel das Konto der Person, läuft für deren Zugänge kein automatischer Abruf mehr.
- Die Auskunft für Mitarbeitende nennt den Zugang (ohne PIN) und die Abrufe.
- Das Übernehmen eines Umsatzes als Spende folgt in einem eigenen Schritt.

## Nachtrag: Ausgänge werden gespeichert

Die Vorgabe „Nur Eingänge speichern“ ist aufgehoben (Migration `bank/0008` setzt sie auch bei
bestehenden Installationen aus): bintafeln soll die gesamte Finanzverwaltung der Tafel tragen –
Kategorien (ADR 0195), Kontostand und Verlauf (ADR 0193), künftig Lastschriften. Dafür braucht es
alle Buchungen. Wer nur Spenden abgleichen will, kann den Haken weiter setzen.
