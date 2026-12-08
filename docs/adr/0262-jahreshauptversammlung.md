# ADR 0262: Jahreshauptversammlung vorbereiten

## Problem

Vor der Jahreshauptversammlung müssen alle Mitglieder eingeladen, eine Teilnehmerliste zum
Unterschreiben gedruckt und der Finanzbericht vorgestellt werden. Die Bausteine (Serienbrief,
Mitgliederliste, Kontoumsätze) gab es, aber verstreut.

## Entscheidung

- Eine Seite „Verein → Mitglieder → Jahreshauptversammlung“ (Recht `mitglieder.sehen`,
  `apps/mitglieder/versammlung.py`) führt durch die Schritte; Mitglied ist, wer am Tag der
  Versammlung Mitglied ist.
- Die Einladung ist ein gewöhnlicher Serienbrief: Die Seite öffnet ihn mit der gewählten Vorlage und
  den Mitgliedern als Empfänger (`?vorlage=…&quelle=mitglieder`). Kein eigener Versand.
- Die Teilnehmerliste ist ein PDF im Querformat: Nummer, Name, Anschrift, E-Mail, freie Felder für
  Änderungen und Unterschrift. Sie wird nicht gespeichert.
- Module bringen eigene Abschnitte über den Haken `Modul.versammlung(request, tag)` mit (z. B. den
  Finanzbericht des Moduls `bank`); der Kern kennt keine Module.

## Begründung

Ein Ablauf an einer Stelle statt drei Wegen; der Serienbrief bleibt die eine Stelle für Briefe und
Mails. Die Liste zum Abheften braucht die Angaben zum Prüfen und Platz zum Schreiben – mehr nicht.
