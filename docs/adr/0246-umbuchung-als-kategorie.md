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

## Nachtrag: Gegenbuchung verknüpft

Problem: Jede Hälfte trug nur für sich die Marke „Umbuchung“. Ist nur eine Hälfte gekennzeichnet,
zählt die andere im Finanzbericht als Einnahme oder Ausgabe; ist keine gekennzeichnet (Bargeld zur
Bank ohne IBAN), zählen beide – Einnahmen und Ausgaben sind dann zu hoch.

Entscheidung:

- `Umsatz.gegenbuchung` verknüpft beide Hälften (gegenseitig, `SET_NULL`), `gegenbuchung_extern`
  hält fest, dass die andere Hälfte in keinem Konto von bintafeln liegt. Bestehende Umbuchungen
  verknüpft die Migration `bank/0032` einmal nach denselben Regeln; nach jedem Abruf `paaren()`.
- Regeln weiter nur in `apps/bank/umbuchungen.py`: `setzen()`/`anbinden()` verknüpfen (auch beim
  Buchen in der Barkasse), `aufheben()` löst beide, `kandidaten()`/`verknuepfen()` für die Wahl von
  Hand (anderes Konto, Gegenbetrag, bis 31 Tage, auch mit Kategorie, keine Spende), `extern()`.
- Filter „Umbuchungen ohne Gegenbuchung“ (`ohne_gegenbuchung_q()`), in der Liste „↔ Konto, Datum“.
- Der Finanzbericht warnt beim Vorbereiten vor Umbuchungen ohne Gegenbuchung und vor möglichen,
  nicht gekennzeichneten Umbuchungen (`moegliche()`); gekennzeichnet wird nie von selbst.
- Nachtrag: Eine Umbuchung kann im anderen Konto in mehreren Buchungen stehen (eine Abhebung,
  mehrere Einzahlungen). Kein neues Modell: Die Teile verweisen mit `gegenbuchung` auf die große
  Buchung, diese auf den ersten Teil (`umbuchungen.teile()`, `gruppe()`). Verknüpft wird nur von
  Hand über `verknuepfen_mehrere()` und nur, wenn die Summe auf den Cent stimmt; zur Wahl stehen
  `teil_kandidaten()` (anderes Konto, umgekehrtes Vorzeichen, kleinerer Betrag, bis 31 Tage, keine
  Spende, nicht verknüpft), vorangehakt wird nur eine eindeutige Auswahl (`teil_vorschlag()`). Löst
  man einen Teil oder nimmt die Umbuchung zurück, fällt die Verknüpfung für alle weg.
- Nachtrag: Ein Paar aus der Warnung „mögliche Umbuchung“ lässt sich als „Keine Umbuchung“
  merken (`umbuchungen.keine()`, Knopf im Finanzbericht): beide Buchungen bekommen `ausgleich =
  False` – dasselbe „Nein“, das schon eine zurückgenommene Kennzeichnung hinterlässt. `moegliche()`
  und `erkennen()` lassen sie dann aus. Wer später von Hand „Umbuchung“ wählt, hebt das „Nein“ auf.
