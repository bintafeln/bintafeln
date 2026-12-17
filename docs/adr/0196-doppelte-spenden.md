# ADR 0196: Doppelte Spenden aus Kontoumsatz und WISO MeinVerein

## Problem

Spenden kommen auf zwei Wegen in die Spendenliste: aus einem Kontoumsatz (ADR 0188) und aus dem
Finanzexport von WISO MeinVerein (ADR 0128). Beim Übernehmen aus dem Kontoumsatz prüft bintafeln
auf eine gleiche vorhandene Spende – beim Einlesen aus WISO MeinVerein bisher nur die
Belegnummer. Wurde der Kontoumsatz zuerst übernommen, entstand beim späteren Einlesen eine zweite
Spende; Buchungstag und Spendendatum weichen dabei oft um ein paar Tage ab. Jede Spende, die per
Überweisung kam, ist aber genau ein Kontoumsatz.

## Entscheidung

- **Bereinigen:** `apps/bank/doppelte.py` findet Paare: eine Spende an einem Kontoumsatz (oder
  einem Teil einer Sammellastschrift) und eine Geldspende ohne Umsatz, gleicher Spender, gleicher
  Betrag, höchstens 7 Tage (`spenden.TAGE`) auseinander; jede Spende höchstens einmal, das
  nächstliegende Datum zuerst. Die Seite „Doppelte Spenden bereinigen“ (Hinweis oben unter
  „Verein → Finanzen → Kontoumsätze“) zeigt alle Paare zum An- und Abhaken.
- **Was bleibt:** die eingelesene Spende (Beleg, Belegnummer, Versandvermerk – sonst würde
  bintafeln eine zweite Bestätigung ausstellen). Der Kontoumsatz wird ihr zugeordnet und bleibt
  stehen; die aus dem Umsatz angelegte Spende geht in den Papierkorb. Hat diese schon eine
  Zuwendungsbestätigung aus bintafeln, wird nichts automatisch geändert.
- **Vorbeugen:** Der Finanzexport hängt einen Beleg an die eine gleiche Spende ohne Beleg (gleicher
  Spender und Betrag, höchstens 7 Tage), statt eine zweite anzulegen; Datum und Belegnummer kommen
  vom Beleg. Bei mehreren entscheidet niemand automatisch.

## Begründung

Fest 7 Tage, wie beim Übernehmen aus dem Kontoumsatz: Monatsspender mit gleichem Betrag würden bei
einem größeren Abstand mit dem Vormonat verwechselt. Gelöscht wird nur über den Papierkorb und nur
nach Ansicht; Bargeld- und Sachspenden ohne Kontoumsatz bleiben unberührt.

## Nachtrag: Spenden ohne Kontoumsatz

Problem: Viele Geldspenden hingen an keinem Kontoumsatz, und niemand sah, warum.

Entscheidung: Die Seite „Spenden ohne Kontoumsatz“ (`apps/bank/ohne_umsatz.py`) zeigt je Jahr diese
Spenden mit dem nächstliegenden Kontoumsatz und dem Grund (Datum, Betrag, anderer Name, zweiter
Eintrag im Adressbuch, kein Umsatz). Zugeordnet wird über `spenden.zuordnen()` und nur, was
angehakt ist; vorbelegt ist der Haken nur, wenn Betrag, Name und Tag stimmen.

Begründung: Dieselben strengen Regeln wie beim Übernehmen bleiben; die Seite macht nur sichtbar,
was knapp daneben liegt, und überlässt die Entscheidung den Menschen. Bei abweichendem Betrag wird
nichts zugeordnet – der Betrag einer Spende wird nie stillschweigend geändert.

## Nachtrag: PayPal mit und ohne Gebühr

Problem: PayPal-Spenden standen doppelt, ohne dass die Seite sie fand – aus dem Kontoumsatz über
den vollen Betrag, anderswo über den Betrag nach Abzug der Gebühr.

Entscheidung: Ein Paar ist auch, was sich genau um die PayPal-Gebühr des Umsatzes
(`Umsatz.gebuehren`) unterscheidet (`Paar.gebuehr`). Beim Bereinigen bekommt die bleibende Spende
den vollen Betrag; ist ihre Bescheinigung schon verschickt oder ausgestellt, bleibt der
bescheinigte Betrag.

Begründung: Gespendet wurde der volle Betrag, die Gebühr ist eine Ausgabe der Tafel (ADR 0209).
Eine schon erteilte Bescheinigung darf bintafeln nicht nachträglich unrichtig machen. Nur die
genaue Gebühr zählt, kein „ungefähr gleicher“ Betrag, und bereinigt wird weiter nur nach Ansicht.
