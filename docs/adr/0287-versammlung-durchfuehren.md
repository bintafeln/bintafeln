# ADR 0287: Jahreshauptversammlung anhand der Tagesordnung durchführen

## Problem

Die Tagesordnung steht im Programm (ADR 0286). In der Versammlung selbst soll sie groß zu sehen
sein, und man klickt sich Punkt für Punkt hindurch: Was noch kommt, steht schwarz da, der laufende
Punkt ist orange hervorgehoben, erledigte Punkte sind grün, abgehakt und dezent durchgestrichen –
aber noch lesbar. Gesteuert wird von einem Laptop, zu sehen ist es auf dem Kundenmonitor oder einem
anderen Bildschirm.

## Entscheidung

- Seite „Versammlung durchführen“ (`mitglieder:versammlung_zeigen`), erreichbar von der Seite der
  Jahreshauptversammlung: die ganze Tagesordnung im Vollbild-Stil der Präsentation.
- Der Stand je Jahr steht in `mitglieder.Versammlungslauf` (laufender Punkt, „alles erledigt“);
  alles vor dem laufenden Punkt gilt als erledigt. Regeln nur in `apps/mitglieder/versammlung.py`
  (`stand()`, `schritt()` – weiter, zurück, von vorn, zu einem Punkt springen).
- Steuern darf, wer `mitglieder.bearbeiten` hat (Knöpfe, Pfeiltasten, Leertaste, Klick auf einen
  Punkt); mit `mitglieder.sehen` schaut man zu. Die Seite lädt den Stand alle drei Sekunden nach.
- Die Tagesordnung ist ein Monitorinhalt (ADR 0269, 0271): „Auf Monitor zeigen“ und „Auf anderem
  Bildschirm zeigen“ wie beim Finanzbericht. Weil die Mitglieder zum Kern gehören, meldet der Kern
  Monitorinhalte jetzt auch selbst an (`module.monitorinhalt_anmelden()`). Der Bildschirm zeigt nur
  die Punkte, nie Namen.

## Begründung

Der Stand liegt am Server, nicht im Browser: So folgen alle Geräte demselben Stand, und ein
versehentlich geschlossenes Fenster verliert nichts. Ein einziger Zeiger (laufender Punkt) statt
eines Hakens je Punkt hält die Bedienung bei „Weiter“ und „Zurück“.
