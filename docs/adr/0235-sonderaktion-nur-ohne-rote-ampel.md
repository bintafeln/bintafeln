# ADR 0235: Sonderaktionen nur mit gültigem Ausweis und ohne rote Ampel

## Problem

Am Einlass erschien bei jedem Haushalt der Knopf einer laufenden Sonderaktion (ADR 0032) – auch
bei abgelaufenem Ausweis, gesperrten Kunden oder wenn die Ampel aus einem anderen Grund rot war.
So konnten Kunden einen Gutschein oder Ranzen bekommen, die an diesem Tag gar nichts bekommen
dürfen.

## Entscheidung

- An einer Sonderaktion nimmt nur teil, wer einen gültigen Ausweis hat (Ablaufdatum hinterlegt,
  heute oder später) und dessen Ampel nicht rot ist (grün oder gelb).
- Die Regel steht nur in `sonderaktionen.ausgeschlossen()`. `fuer_haushalt()` zeigt den Grund statt
  des Knopfs, `eintragen()` prüft selbst und lehnt ab – auch wenn jemand den Knopf umgeht.
- Die Ampel zählt so, wie sie beim Kommen des Kunden stand: `ampel.bewerten(…, vor_abholung=True)`
  lässt die heutigen Abholungen weg. Sonst würde „Heute bereits abgeholt“ die Ampel nach der
  Abholung rot machen, und die Sonderaktion ließe sich nicht mehr eintragen. Abholungen früherer
  Tage (Höchstzahl erreicht) zählen weiter.
- Eine Ausnahme für heute macht wie am Einlass eine rote Terminregel grün; Ausweis und Sperre hebt
  sie nicht auf.
- Bereits eingetragene Teilnahmen bleiben, wie sie sind.

## Begründung

Sonderaktionen sind zusätzliche Leistungen für berechtigte Kunden. Wer an diesem Tag nicht
abholen darf, soll auch dort nichts bekommen. Die Prüfung im Server verhindert, dass es trotzdem
eingetragen wird.
