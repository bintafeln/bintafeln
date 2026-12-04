# 0234 – Touren streichen, auch bei einer Schließzeit der Ausgabestelle

## Problem

Hat eine Ausgabestelle geschlossen, fällt die Tour dorthin aus – oder zumindest der Halt. Bisher
stand das nur in den Schließzeiten (ADR 0144); der Fahrerplan zeigte die Mannschaft wie immer, und
wer nicht fahren sollte, hätte als „krank“ überklebt werden müssen. Die Fahrer sollen rechtzeitig
Bescheid bekommen, und im Plan soll „Tour gestrichen“ stehen – sie sind ja nicht ausgefallen.

## Entscheidung

- **Fahrdienst:** neues Modell `Streichung` (Tour aus dem Fahrerplan + Tag, Grund, optional die
  Schließzeit, aus der sie kommt). Regeln in `apps/fahrdienst/streichung.py`. `plan.tage()` gibt
  jedem Platz die Streichung mit (Status `gestrichen`); wer auf einer gestrichenen Tour sitzt, gilt
  als frei (`plan.eingesetzt()`), nicht als ausgefallen. Von Hand streichen über den Platz im
  Fahrerplan (`fahrdienst:streichen`, Recht `fahrdienst.planen`, Grund aus
  `auswahl.TOUR_STREICHGRUENDE`); aufheben über den Papierkorb. Alte Streichungen löscht die Frist
  des Fahrdienstes.
- **Touren:** `SchliessTour` je Schließzeit und Tour, die dort hält: „Tour fällt aus“, „nur der Halt
  entfällt“ oder „fährt normal“ (ohne Eintrag: noch nicht entschieden, die Tour fährt). Regeln in
  `apps/touren/schliessung.py`. Eine ausfallende Tour aus dem Fahrerplan wird dort je Tag
  gestrichen (`abgleichen()`, auch nach jeder Änderung der Schließzeit); eine von Hand gestrichene
  bleibt. `ablauf.halte()` lässt entfallende Halte weg; `schliessung.gestrichen()` zeigt
  „Tour heute gestrichen“ bei „Touren heute“ und in der Tour, ohne „Seid ihr …?“ und Fahrt.
- **Ohne Modul-Code im Kern:** zwei neue Hooks in `apps.core.module.Modul` –
  `eintrag_seite(request, art, eintrag)` setzt einen Abschnitt unter einen Listeneintrag
  (hier: unter die Schließzeit), `regelmaessig()` läuft alle fünf Minuten in
  `benachrichtigungen_senden`.
- **Nachrichten:** nur Push aufs Handy (`apps.core.push`), keine Mail. Angekündigt, sobald der Tag
  höchstens 14 Tage entfernt ist (je Person gesammelt), dazu am Vortag eine Erinnerung; nur
  tagsüber (8–20 Uhr). Aufgehoben nach der Ankündigung: „Tour fährt doch“. Gestrichene Touren aus
  dem Fahrerplan meldet der Fahrdienst, entfallende Halte und eigene Touren das Modul Touren.

## Begründung

Eine Streichung ist kein Ausfall von Personen: Niemand soll Ersatz suchen, und die Mannschaft kann
an dem Tag anderswo einspringen. Die Schließzeit ist der Ort, an dem die Tafel die Schließung ohnehin
einträgt; dort gleich über die Touren zu entscheiden spart einen zweiten Weg. Je Tour zu wählen
bleibt nötig, weil manche Touren nur einen von vielen Halten an der Ausgabestelle haben.
