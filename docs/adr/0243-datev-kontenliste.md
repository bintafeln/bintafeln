# ADR 0243: Kontenliste für den DATEV-Export und automatische Zuordnung

## Problem

Für den DATEV-Export (ADR 0242) braucht jedes Konto der Tafel, jede Kategorie und jede Art der
Ausgaben eine Kontonummer. Welche Nummer wofür gilt, legt das Steuerbüro im Kontenplan des Vereins
fest – oft mit fünfstelligen Konten. Die Nummern abzutippen ist fehleranfällig, und ohne Rückmeldung
vom Steuerbüro landet vieles auf dem Sammelkonto.

## Entscheidung

- Neues Modell `DatevKonto` (Nummer, Bezeichnung). Die Tafel liest die Liste als CSV/Excel ein
  (Spalten „Konto“ und „Beschriftung“, auch die DATEV-Datei „Kontenbeschriftungen“) oder trägt
  Konten von Hand ein; Entfernen über den Papierkorb. Einlesen löscht nie und erhöht die
  Sachkontenlänge, wenn die Nummern länger sind. Regeln in `apps/bank/datev_konten.py`, Seite
  „Finanzen → Einstellungen → DATEV-Konten“, Recht `bank.datev`.
- Steht die Liste in bintafeln, sind alle Kontofelder Auswahlmenüs („40401 Geldspenden“);
  gespeicherte Nummern, die nicht in der Liste stehen, bleiben wählbar.
- Zuordnung vorschlagen: Über die Namen der Konten schlägt bintafeln für leere feste Gegenkonten,
  Geldkonten, Kategorien und Arten der Ausgaben ein Konto vor. Übernommen wird nur, was jemand
  abhakt.
- Neues festes Gegenkonto für Dauerspenden (Sammellastschriften der Spenden-Abos); leer = wie
  Geldspenden.
- Lernen ohne eigene Liste von Zahlungspartnern: Wählt jemand an einer Buchung das Konto, kommt es
  an die Kategorie (bei einer Kategorie ohne Konto an diese, sonst die Kategorie mit diesem Konto,
  die bei Bedarf entsteht). Gleiche Umsätze ziehen sofort mit, künftige über das bestehende Lernen
  der Kategorien (`kategorien.lernen()`). Spenden und Umbuchungen sind ausgenommen.
- Freiwillig: Den gebuchten Buchungsstapel des Steuerbüros einlesen; bintafeln findet seine
  Buchungen über das Belegfeld („U<Nummer>“, „A<Nummer>“) und schlägt vor, wo das Steuerbüro
  mehrheitlich ein anderes Konto genommen hat. Auch das nur zum Abhaken.

## Begründung

Die Tafel wählt Konten nach Namen statt nach Ziffern, und die meisten Zuordnungen ergeben sich aus
den Namen. Das Lernen über Kategorien nutzt, was bintafeln ohnehin kennt, speichert keine
zusätzlichen Daten über Spender oder Zahlungsempfänger und bleibt in der Oberfläche nachvollziehbar.
Weil das Steuerbüro nicht immer zurückmeldet, darf das Lernen nicht davon abhängen.
