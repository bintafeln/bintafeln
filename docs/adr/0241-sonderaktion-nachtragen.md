# ADR 0241: Teilnahmen an einer Sonderaktion nachtragen

## Problem

Am Einlass wird das Häkchen für eine laufende Sonderaktion (z. B. Gutscheine) leicht vergessen.
Bisher ließ sich eine Teilnahme nur einzeln beim Haushalt am Einlass eintragen – bei vielen
Vergessenen am Ende eines Ausgabetags mühsam.

## Entscheidung

- Auf der Seite einer Sonderaktion führt „Teilnahmen nachtragen“ zu einer Liste wie bei
  „Abholungen nachtragen“: Tag (Beginn der Aktion bis heute), „am Tag abgeholt“ oder „alle
  Haushalte“ einer Ausgabestelle bzw. Kundengruppe, anhaken (auch alle auf einmal), eine Auswahl für
  alle Angehakten, eintragen.
- Regeln in `apps/ausgabe/sonderaktion_nachtragen.py`; eingetragen wird nur über
  `sonderaktionen.eintragen()`. Dessen Prüfungen stehen jetzt in `sonderaktionen.hinderungsgrund()`
  (darin `ausgeschlossen()`), damit die Liste dieselben Gründe zeigt: Ausgeschlossene stehen mit
  Grund da, lassen sich aber nicht anhaken. Schon Eingetragene werden übersprungen.
- Die Teilnahme zählt an der Ausgabestelle der Abholung an dem Tag, sonst an der gewählten bzw.
  der Kundengruppe. Haushalte nur über `apps.kunden.zugang` (Liste `filtern()`, beim Eintragen
  `haushalt()`), Recht `sonderaktionen.verwalten` wie die Seite der Aktion.

## Begründung

Dieselben Regeln wie am Einlass an einer Stelle verhindern, dass nachträglich jemand bekommt, der
am Einlass abgewiesen worden wäre. Kein neues Recht: Wer die Aktion verwaltet, wertet sie auch aus
und sieht, wer fehlt.
