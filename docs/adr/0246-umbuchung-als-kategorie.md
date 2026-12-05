# ADR 0246: Umbuchung als Kategorie, Gegenbuchung im anderen Konto

## Problem

Geld zwischen eigenen Konten (Bargeld zur Bank, Sparkasse → PayPal) stand in der Liste der
Kontoumsätze nur als Marke „Umbuchung“ im Verwendungszweck; die Spalte „Kategorie“ bot weiter die
Auswahl an. Kennzeichnen ließ sich eine Umbuchung nur bei von Hand gebuchten Umsätzen, und die
zweite Hälfte im anderen Konto musste man selbst suchen. PayPal-Gegenbuchungen, die schon von Hand
auf „keine Spende“ gesetzt waren, erkannte bintafeln nicht mehr (ADR 0215: nie nach einer
Entscheidung von Hand).

## Entscheidung

- „Umbuchung zwischen eigenen Konten“ steht in jeder Kategorie-Auswahl (Liste und Ändern-Seite)
  und in der Spalte „Kategorie“ als feste Angabe. Gespeichert bleibt es als `Umsatz.umbuchung`,
  keine eigene `Kategorie` – Summen, DATEV (Geldtransit) und Spenden-Regeln bleiben unverändert.
- Regeln nur in `apps/bank/umbuchungen.py`: `setzen()` kennzeichnet auch die Gegenbuchung
  (`gegenstueck()`: anderes Konto, Gegenbetrag, höchstens fünf Tage, ohne Kategorie, keine Spende),
  `aufheben()` nimmt beides zurück, `erkennen()` kennzeichnet nach jedem Abruf Umsätze von einer
  eigenen IBAN oder mit dem Namen der Tafel – nie nach einer Entscheidung von Hand.
- `ausgleich.zuordnen()` erkennt PayPal-Gegenbuchungen auch, wenn sie von Hand auf „keine Spende“
  gesetzt sind und keine Kategorie haben: Die Entscheidung passt dazu. „Das ist keine
  Gegenbuchung“ bleibt stehen.

## Begründung

Eine Umbuchung ist für die Tafel eine Art Kategorie; wer sie so wählt, erwartet sie im anderen
Konto ebenso. Als Merkmal am Umsatz statt als Kategorie bleibt alles, was Umbuchungen schon
ausnimmt (Summen, Spenden, DATEV), ohne Umbau gültig.
