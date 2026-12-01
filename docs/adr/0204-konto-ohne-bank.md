# ADR 0204: Konten ohne Bank (Barkasse)

## Problem

Nicht alles Geld einer Tafel läuft über eine Bank: Die Barkasse wird von Hand geführt. Sie soll
neben den Bankkonten stehen – mit Kontostand, Kategorien, Spenden und Personalkosten –, ohne dass
dafür ein zweites Kassenbuch im Programm entsteht. Ein bisher anders geführtes Kassenbuch (alter
Stand und Buchungen) soll sich übernehmen lassen.

## Entscheidung

- Ein Konto ohne Bank ist ein `Bankkonto` ohne Zugang (`zugang` leer, `Bankkonto.ohne_bank`). Seine
  Buchungen sind gewöhnliche `Umsatz`-Zeilen mit `von_hand` und `eingetragen_von`. Alles, was mit
  Umsätzen arbeitet (Liste, Filter, Kategorien, „Als Spende“, Personalkosten, Papierkorb,
  Datensicherung), gilt damit unverändert auch für die Barkasse.
- Regeln nur in `apps/bank/kasse.py`: `buchen()`, `aendern()` (nur von Hand Eingetragenes; hängt
  eine Spende oder Zuordnung daran, bleiben Datum und Betrag), `lesen()`/`uebernehmen()` für eine
  Tabelle (CSV/Excel, erst Vorschau, dann speichern, nichts doppelt), `anfang_setzen()` für den
  alten Stand, `entfernen()` (nur ein leeres Konto, in den Papierkorb). Abgerufene Bankumsätze
  lassen sich nie von Hand ändern, in ein Bankkonto lässt sich nie von Hand buchen.
- Eigenes Recht `bank.kasse` (zunächst nur Admin; je Rolle vergebbar) für Anlegen, Buchen, Ändern,
  Löschen, Einlesen und Kassensturz. Sehen darf die Buchungen, wer Kontoumsätze sieht.
- Der Bestand ist wie bei Bankkonten ein Bezugspunkt (`stand_von_hand` am Ende eines Tages), von
  dem aus mit den Buchungen gerechnet wird. Kassensturz: `gezaehlt`/`gezaehlt_am` am Konto,
  `konten.differenz()` zeigt gezählt minus errechnet; es wird nichts von selbst ausgeglichen.
- `Umsatz.umbuchung` kennzeichnet Geld, das zwischen eigenen Konten wandert (Bargeld zur Bank):
  zählt im Bestand, aber nicht in den Summen je Kategorie, und ist nie eine Spende.

## Begründung

Dasselbe Modell für Bank und Kasse hält alle Auswertungen an einer Stelle und spart eine zweite
Liste. Der Bezugspunkt statt eines gespeicherten laufenden Saldos bleibt richtig, auch wenn
Buchungen nachgetragen, geändert oder gelöscht werden. Ein eigenes Recht, weil von Hand gebuchtes
Geld nicht von einer Bank bestätigt ist.

Die Migration lässt sich zurücknehmen, solange kein Konto ohne Bank angelegt ist; vorher sind
diese Konten zu löschen.
