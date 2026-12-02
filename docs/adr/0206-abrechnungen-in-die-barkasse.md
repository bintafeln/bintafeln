# ADR 0206: Abrechnungen der Ausgabestellen als Vorschlag für die Barkasse

## Problem

Die Ausgabestellen rechnen ihre Bareinnahmen und Ausgaben im Modul „Abrechnung“ ab (ADR 0060).
Kommt das Geld in die Barkasse, musste es dort noch einmal von Hand eingetragen werden.

## Entscheidung

- `apps/bank/einnahmen.py`: `vorschlaege()` nennt bestätigte Abrechnungen mit Geld, die weder
  gebucht noch beiseitegelegt sind. `buchen(konto, pk, wer)` trägt Einnahmen und Ausgaben als zwei
  Buchungen in ein Konto ohne Bank ein (am Tag der Bestätigung, Stand „übergangen“ – es sind
  Beiträge, keine Spende). `beiseite(pk)` nimmt eine Abrechnung aus den Vorschlägen
  (`BankEinstellungen.abrechnungen_ohne`), z. B. wenn das Geld direkt zur Bank ging.
- Es wird nur vorgeschlagen, nie von selbst gebucht. Gegen doppeltes Buchen trägt die Buchung
  den festen Schlüssel `abrechnung-<pk>-ein|aus`.
- Nur mit eingeschaltetem Modul „Abrechnung“ und dem Recht `bank.kasse`; das Modul `bank` liest
  die Abrechnung, ändert sie aber nie.
- Wird eine gebuchte Abrechnung später zurückgegeben und geändert, bleiben die Buchungen stehen;
  sie werden von Hand angepasst.

## Begründung

Die bestätigte Abrechnung ist der geprüfte Stand; erst sie vorzuschlagen vermeidet Korrekturen.
Zwei Buchungen statt des Saldos, damit Einnahmen und Ausgaben in den Summen je Kategorie getrennt
bleiben. Kein Automatismus, weil nicht jede Tafel das Geld der Ausgabestellen über die Barkasse
führt.
