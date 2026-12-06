# ADR 0248: Kontoumsätze werden nicht mehr automatisch gelöscht

## Problem

Als die Kontoumsätze nur dazu da waren, Spenden zu finden, löschte bintafeln nicht übernommene
Umsätze nach einer einstellbaren Frist (`BankEinstellungen.aufbewahren_monate`, Vorgabe 24 Monate).
Inzwischen ist daraus ein Finanzmodul geworden: Kategorien, Aufteilungen, Personalkosten,
Kontostände, Lastschriften und der DATEV-Export bauen auf allen Umsätzen auf. Die Frist löschte
diese Buchungen still und ohne Papierkorb, und abgerufene Umsätze lassen sich von der Bank meist
nicht mehr so weit zurück holen.

## Entscheidung

- Die Löschfrist für Kontoumsätze entfällt ganz, ebenso die Einstellung „Übergangene Umsätze
  löschen nach (Monaten)“ (Migration `bank/0026`). Das Modul `bank` hat keine `fristen` mehr.
- Einzelne Umsätze löscht man weiterhin nur von Hand über den Papierkorb
  (`ablauf.loeschen_umsatz()`).
- Rückwärts auf eine ältere Version setzt die Migration die alte Einstellung auf 0 (= nie löschen).

## Begründung

Buchungen und ihre Belege müssen für die Buchhaltung über Jahre aufbewahrt werden; der Bestand der
Konten wird aus ihnen gerechnet. Die Namen und Verwendungszwecke darin sind deshalb nicht mehr nach
24 Monaten entbehrlich. Löschen bleibt eine bewusste Entscheidung im Einzelfall.
