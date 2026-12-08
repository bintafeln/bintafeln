# ADR 0264: Umsätze aus einer Datei in ein gewähltes Konto einlesen

## Problem

Eine Tafel hat die Umsätze ihres Kontos seit der Eröffnung in einem anderen Programm geführt und
kann sie als Tabelle ausgeben (Wertstellung, Empfänger/Auftraggeber, Verwendungszweck, Kategorie,
Betrag, Stand). Die Bank liefert über den Abruf aber nur die letzten Monate. Bisher ließ sich eine
Tabelle nur in ein Konto ohne Bank einlesen (ADR 0204), und doppelte Buchungen wurden nur beim
zweiten Einlesen derselben Datei erkannt – nicht gegenüber den Umsätzen, die die Bank schon
geliefert hat. Wer falsch einliest, braucht einen Weg zurück.

## Entscheidung

- Eine Seite „Finanzen → Konten → Umsätze aus Datei einlesen“ (Rechte `bank.umsaetze` und
  `bank.kasse`) liest eine Tabelle in ein **gewähltes Konto** ein – mit oder ohne Bank. Gelesen
  wird wie bisher über `kasse.lesen()`; erkannt werden zusätzlich „Wertstellung“,
  „Empfänger/Auftraggeber“, die Kategorie „Keine“, ein „Eröffnungssaldo“ (aus Betrag oder Stand)
  und die Spalte „Stand“ (nur zum Vergleich, nie gebucht).
- Abgleich nur in `apps/bank/datei.py` (`abgleichen()`): Eine Zeile ist **schon vorhanden**, wenn
  ein Umsatz im Konto denselben Betrag hat, höchstens `TAGE` (3) Tage daneben liegt und
  Verwendungszweck und Auftraggeber/Empfänger gleich sind – ohne Unterschiede in Leerzeichen,
  Groß- und Kleinschreibung, ä/ae und der Reihenfolge der Namenswörter. Stimmen nur Betrag und
  Datum, ist sie **fast gleich** und wird nur angelegt, wenn sie angehakt ist. Jeder vorhandene
  Umsatz zählt nur einmal. Vor dem Speichern steht immer die Vorschau; `uebernehmen()` gleicht
  noch einmal ab.
- Jedes Einlesen ist eine `Einlesung` (Datei, wer, wann, Anzahl, Bestand davor) an den
  eingelesenen Umsätzen (`Umsatz.einlesung`). `datei.zuruecknehmen()` legt alle als einen Eintrag
  in den Papierkorb und stellt einen dabei eingetragenen Bestand wieder her – nicht, solange an
  einem eine Spende, Aufteilung oder Zuordnung hängt.
- In ein Bankkonto Eingelesenes ist kein „von Hand“ Gebuchtes: Es lässt sich wie ein abgerufener
  Umsatz einordnen, aber nicht ändern. Liefert die Bank denselben Umsatz später selbst
  (`datei.von_der_bank()` im Abruf, gleiche Regel), wird der eingelesene zum abgerufenen: Angaben
  der Bank, Kategorie und Entscheidungen bleiben, `einlesung` wird leer. Einen Anfangsbestand
  bekommt nur ein Konto ohne Bank; ein Bankkonto rechnet vom Kontostand der Bank zurück.
- Eine Datei hat bis zu `kasse.HOECHSTENS` (50.000) Zeilen; was darüber liegt, wird mit einem
  Hinweis weggelassen, nie stillschweigend. Die Vorschau liegt dafür im gemeinsamen Zwischenspeicher
  (zwei Stunden je Person und Konto), nicht in der Sitzung, und zählt je Jahr neu, schon vorhanden
  und fast gleich – so fällt auf, wenn ein Zeitraum, den die Bank schon geliefert hat, nicht erkannt wird.
- Der Betrag gilt auch als gleich, wenn er zu dem passt, was nach Abzug einer zugeordneten Gebühr
  ankam (PayPal, ADR 0209). Im Verwendungszweck zählen eine angehängte Gebühr („Gebühr: 1,85 EUR“),
  die Nummer der PayPal-Zahlung und die Trennpunkte nicht (`datei.ZUSAETZE`). Liefert PayPal eine
  eingelesene Zahlung später selbst, nimmt der eingelesene Umsatz den vollen Betrag an.
- Steht „Gebühr: … EUR“ im Verwendungszweck eines Eingangs (`gebuehr_im_zweck()`), ist der Betrag
  der Datei der nach Abzug: Die Zahlung bekommt den vollen Betrag – über ihn geht die
  Zuwendungsbestätigung –, die Gebühr eine eigene Buchung an ihr (`gebuehr_zu`, Kategorie der
  PayPal-Gebühren, ADR 0209). Liefert PayPal die Zahlung später, wird auch die eingelesene Gebühr zur
  abgerufenen.
- Jede Einlesung lässt sich prüfen (Seite `bank:einlesung_pruefen`): erst Anzahl und Liste, geändert
  wird nur Angehaktes. `doppelte_entfernen()` legt eingelesene Umsätze, die nach derselben Regel
  schon anders im Konto stehen, in den Papierkorb (nie solche mit Spende oder Zuordnung);
  `gebuehren_nachtragen()` trennt bei früher Eingelesenen die Gebühr ab und setzt eine noch nicht
  bestätigte Spende auf den vollen Betrag – bestätigte bleiben und werden genannt.
- Nach dem Übernehmen vergleicht `stand_vergleich()` den letzten Stand der Datei mit dem
  errechneten.

## Begründung

Verwendungszweck und Auftraggeber kommen aus derselben Bank und sind praktisch gleich; nur
Schreibweise und Datum (Wertstellung gegenüber Buchungstag) weichen ab. Zusammen mit dem Betrag
ist das sicher genug, um von selbst zu überspringen – was nur fast passt, entscheidet ein Mensch.
Ein Einlesen als Ganzes zurückzunehmen ist einfacher und sicherer als eine Datensicherung
zurückzuspielen, die auch alles andere zurücksetzen würde.
