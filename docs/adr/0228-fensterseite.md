# 0228 – Fenster und Türen als Bilder

## Problem

Offene Fenster und Türen standen bisher nur als Zeile „offen“/„zu“ auf der Seite „Heizung, Fenster,
Licht“. Wer abends als Letzter geht, soll auf einen Blick sehen, was noch offen ist – angeordnet so,
wie das Gebäude aufgebaut ist (Stockwerke, Räume), nicht nach den Räumen aus Home Assistant.

## Entscheidung

- Eigene Seite „Gebäude → Fenster und Türen“ (`views.fenster`): je Kontakt ein Bild – Fenster mit
  zwei Flügeln, Tür mit Türblatt; zu grün, offen rot mit aufstehendem Flügel, ohne Wert grau mit „?“.
  Oben ein Satz „… offen: …“ oder „Alle Fenster und Türen sind zu“. Erneuert sich alle 30 Sekunden.
- Ob Tür oder Fenster, sagt die Geräteklasse aus Home Assistant (`door`, `garage_door`), die
  `ablauf.melden()` für Fenster und Türen in `Geraet.werte["klasse"]` ablegt; Stand und Bild über
  `ablauf.fenster_stand()`.
- Anordnen wie bei den Batterien (ADR 0220): neue Seite `Abschnitt.Seite.FENSTER`, Überschriften und
  Gruppen in drei Breiten.
- Sehen darf, wer `gebaeude.fenster` oder `gebaeude.sehen` hat; die Meldung „offen“ auf der
  Startseite führt hierher. Die Übersicht „Heizung, Fenster, Licht“ ist inzwischen entfallen (ADR 0212, Nachtrag).

## Begründung

Ein Bild mit Farbe ist abends schneller erfasst als eine Liste; Form (Flügel offen) und Text
(„offen“) tragen die Aussage zusätzlich, damit sie nicht an der Farbe allein hängt. Die Anordnung
nutzt den vorhandenen Baustein, statt eine zweite Logik zu bauen.
