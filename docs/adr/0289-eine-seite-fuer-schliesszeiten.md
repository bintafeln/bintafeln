# ADR 0289: Eine Seite für alle Schließzeiten

## Problem

Schließzeiten standen an zwei Stellen mit fast gleichem Namen: die der Ausgabestellen unter
„Ausgabestelle → Einstellungen → Schließzeiten“ (Kern, ADR 0144), die der belieferten Einrichtungen
und anderen Stationen unter „Dienstpläne und Touren → Schließzeiten der Stationen“ (Modul Touren,
ADR 0275). Jede Seite zeigte die andere Hälfte nur zum Nachsehen, eintragen ließ sich dort nichts
davon. Das hat verwirrt.

## Entscheidung

- Mit dem Modul Touren gibt es **eine Seite „Schließzeiten“** (`touren:schliesszeiten`): oben die
  Ausgabestellen, darunter die anderen Stationen, je nach Namen geordnet und mit den Touren.
  Darunter stehen die Abschnitte anderer Module (`Modul.liste_seite`, z. B. Selbstabholer, die
  nicht abholen).
- Sie steht **zweimal im Menü**: „Ausgabestelle → Schließzeiten“ (Recht
  `einstellungen.schliesszeiten`) und „Dienstpläne und Touren → Schließzeiten“ (Recht
  `touren.schliesszeiten`), seit dem Nachtrag unten unter zwei Adressen. Der Eintrag steht nicht mehr im Abschnitt „Einstellungen“ – Schließzeiten
  sind laufende Arbeit.
- **Die Rechte bleiben getrennt.** Sehen darf die Seite, wer eines der beiden hat; Links zum
  Ändern gibt es nur für den Abschnitt, für den das Recht da ist.
- **Ein Knopf, eine Maske:** „Schließzeit eintragen“ bietet unter „Wer hat geschlossen?“
  Ausgabestellen und Stationen an – je nach Recht. Für eine Ausgabestelle legt die Ansicht die
  `Schliesszeit` des Kerns an und führt auf deren Seite (dort der Abschnitt mit den Touren).
- Der Kern kennt das Modul nicht: Über den neuen Haken `Modul.liste_ersatz(art)` sagt ein Modul,
  dass es eine Pflege-Liste auf einer eigenen Seite führt. `views_bearbeiten.adresse_der_liste()`
  fragt ihn ab; die Liste des Kerns leitet dorthin, das Menü zeigt gleich dorthin. Ohne das Modul
  bleibt die Liste des Kerns, wie sie war.

## Begründung

Die Schließzeit einer Ausgabestelle und die einer Station sind für die Tafel dieselbe Frage – wer
hat wann zu und was heißt das für die Touren. Die Daten bleiben getrennt (Kern und Modul), damit
der Kern ohne das Modul auskommt; zusammengeführt wird nur die Oberfläche. Die Regeln, wann eine
Tour ausfällt (ADR 0234, 0275), die Meldung von unterwegs und das PDF der kommenden Schließzeiten
ändern sich nicht.

## Nachtrag: Das Menü bleibt, wo man herkam

Mit nur einer Adresse konnte das Menü die beiden Einträge nicht unterscheiden und sprang aus den
Touren zu „Ausgabestelle“. Dieselbe Ansicht hat deshalb zwei Adressen: `touren:schliesszeiten`
(Touren) und `touren:schliesszeiten_stellen` (Ausgabestelle). Ihre Links geben die Adresse als
`?von=` weiter (`apps/core/herkunft.py`); Maske, Seite der Schließzeit, Speichern, Löschen und
„zurück“ bleiben so im selben Bereich.
