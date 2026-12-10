# ADR 0263: Finanzbericht als Präsentation

## Problem

Auf der Jahreshauptversammlung stellt der Vorstand die Finanzen des Vorjahres vor. Die Zahlen
stecken in den Kontoumsätzen, wurden aber von Hand in Folien übertragen. Die Mitglieder sollen
sehen, wofür das Geld ausgegeben wurde – aber nicht, was einzelne Mitarbeitende verdienen.

## Entscheidung

- Eine Seite „Finanzen → Konten → Finanzbericht“ (Modul `bank`, eigenes Recht
  `bank.finanzbericht`, zunächst nur Admin) zeigt den Bericht eines Jahres als Präsentation im
  Browser: Titel, Überblick, Kontostände am 31.12. des Vorjahres und am Ende des Jahres, Einnahmen,
  Ausgaben, je eine Folie für Kategorien mit Unterkategorien, Vergleich mit dem Vorjahr, Dank.
- Gerechnet wird nur in `apps/bank/finanzbericht.py`: Summen je Kategorie, Unterkategorien bei der
  übergeordneten (`Kategorie.ober`), aufgeteilte Umsätze je Teil, Umbuchungen nicht. Als Spende
  übernommene Eingänge ohne Kategorie heißen „Spenden“, alles andere ohne Kategorie „Nicht
  zugeordnete Einnahmen/Ausgaben“. Mehr als acht Balken werden zu „Sonstiges“ zusammengefasst.
- Nie einzelne Buchungen, Namen oder eine Aufteilung nach Personen – auch nicht bei Kategorien mit
  Personalkosten.
- `static/js/praesentation.js` zeigt eine Folie und baut sie Schritt für Schritt auf
  (`data-schritt`): Pfeiltasten, Leertaste, Klick; F für Vollbild. Ohne JavaScript stehen alle
  Folien untereinander.
- Vorbereitet wird auf derselben Seite (`views_finanzbericht.vorbereiten`, sofort gespeichert):
  `FinanzberichtEinstellungen` (für alle Jahre) wählt Folien, Untertitel, Anmerkung und Dank,
  abgewählte Kategorien (`ausgeblendet`, auch einzelne Unterkategorien – sie
  fehlen ganz und zählen in keiner Summe, auch nicht im Vorjahr), Kategorien nur unter „Sonstiges“ (`finanzbericht.zusammenfassen()`), Kategorien ohne Folie für
  Unterkategorien (z. B. Personalkosten mit wenigen Angestellten) und Konten ohne Kontostand. Die
  Präsentation liegt unter `bank:finanzbericht_zeigen`, das PDF (`finanzbericht.pdf()`, eine Seite
  je Folie, Querformat) unter `bank:finanzbericht_pdf`; beide werden nicht gespeichert.
- Die Seite „Jahreshauptversammlung“ (ADR 0262) verlinkt den Bericht des Vorjahres über den Haken
  `Modul.versammlung`.

## Begründung

Die Kategorien sind schon gepflegt (ADR 0195, 0247); daraus entsteht der Bericht ohne Abschreiben.
Eine Seite im Browser braucht kein Präsentationsprogramm und keine Datei mit Finanzdaten auf einem
fremden Rechner. Summen je Kategorie reichen für die Versammlung und schützen die Personaldaten.

## Nachtrag: Ausblick mit Budget fürs nächste Jahr

Für die Versammlung braucht es einen Plan fürs nächste Jahr. Die Folie „Ausblick: Budget fürs
nächste Jahr“ (`budget` in `FinanzberichtEinstellungen.FOLIEN`) rechnet ihn aus den Posten der
Folien „Einnahmen“ und „Ausgaben“: Betrag des Jahres plus `budget_aufschlag` Prozent, aufgerundet auf
ein Vielfaches von `budget_runden` (`finanzbericht.aufrunden()`, `budget()`); mit
`budget_nur_ausgaben` bleiben die Einnahmen ohne Aufschlag. Einzelne Planbeträge trägt die Tafel von
Hand ein (`budget_von_hand`, Schlüssel „ein:Name“/„aus:Name“, leer = berechnet; Formular
`BudgetForm` auf der Seite „Vorbereiten“). Gespeichert wird nur diese Einstellung, nie ein
errechneter Plan. Die Folie zeigt wie alle anderen nur Summen je Kategorie.
