# ADR 0193: Konten einzeln, Kontostand und Verlauf

## Problem

Die Liste der Kontoumsätze zeigte alle Konten gemischt, ohne Filter nach Bank oder Konto und ohne
Kontostand. Wer mehrere Konten bei mehreren Banken führt, konnte weder ein Konto für sich ansehen
noch erkennen, wie viel Geld auf welchem Konto liegt.

## Entscheidung

- **Der Bank-Dienst fragt den Kontostand mit ab** (`request --balance`, `listbal` von AqBanking)
  und liefert ihn je Konto im Ergebnis. Liefert eine Bank keinen – oder nur gegen eine Freigabe,
  die gerade niemand geben kann –, bleibt der Abruf der Umsätze davon unberührt.
- **Bezugspunkt je Konto:** der Stand laut Bank (`Bankkonto.saldo`, `saldo_am`) oder ein von Hand
  eingetragener Stand (`stand_von_hand`, `stand_von_hand_am`); es gilt der jüngere. Jeder andere
  Tag wird von dort aus mit den gespeicherten Buchungen gerechnet (`konten.stand_am()`). Es gibt
  keine gespeicherte Historie von Ständen.
- **Seite:** eine Karte je Konto mit Kontostand, dazu „Alle Konten“ mit der Summe; die Karte wählt
  das Konto. Filter nach Bank und Konto, Verlauf des Kontostands als Linie (gewähltes Konto oder
  alle zusammen), 25/50/100/500/alle Buchungen je Seite.
- **Kein eigenes Recht:** Wer die Kontoumsätze sieht (`bank.umsaetze`), sieht auch die Stände.

## Begründung

Ein errechneter Verlauf braucht keine zweite Datenquelle, die auseinanderlaufen könnte; er ist aber
nur so vollständig wie die gespeicherten Buchungen. Deshalb weist die Seite darauf hin, wenn nur
Eingänge gespeichert werden. Der von Hand eingetragene Stand hält die Übersicht nutzbar, wenn eine
Bank über FinTS keinen Kontostand hergibt.
