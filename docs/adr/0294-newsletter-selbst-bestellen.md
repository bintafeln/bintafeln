# 0294 – Newsletter selbst bestellen

## Problem

Wer den Newsletter der Tafel bekommen möchte und in keiner Liste der Tafel steht, soll sich über
einen Link von der Homepage selbst eintragen können. Eine offene Seite mit einem Feld für die
E-Mail-Adresse lässt sich aber missbrauchen: Jemand trägt fremde Adressen ein.

## Entscheidung

- Öffentliche Seite `/newsletter/` (nur bei eingeschaltetem Modul): E-Mail-Adresse, Name freiwillig.
- Die Seite speichert nichts. Sie schickt eine Mail mit einem unterschriebenen Link (Adresse und
  Name stehen im Link, er gilt sieben Tage). Hinter dem Link steht eine Seite mit dem Knopf
  „Ja, Newsletter bestellen“; erst er trägt die Adresse ein (Gruppe „Selbst angemeldet“).
- Steht die Adresse schon in der Liste, kommt nur die Gruppe dazu; eine frühere Abbestellung hebt
  die eigene Bestellung auf.
- Die Antwort der Seite ist immer dieselbe – sie verrät nicht, ob eine Adresse bekannt ist.
- Drosseln über den gemeinsamen Cache: je Adresse eine Mail am Tag, je Besucher fünf Anfragen und
  insgesamt 60 Mails je Stunde; dazu ein verstecktes Feld als Falle für Programme.
- Als Notfall-Kopie und in der Demo verschickt die Seite nichts.

## Begründung

- Die Bestätigung per Link (Double-Opt-in) ist der übliche Nachweis, dass die Adresse der Person
  gehört und sie den Newsletter will.
- Weil vor der Bestätigung nichts gespeichert wird, entstehen keine halben Einträge, die jemand
  aufräumen müsste, und unbestätigte Adressen liegen nie in der Datenbank.
- Der Knopf hinter dem Link statt des Links allein: Mailprogramme und Virenscanner öffnen Links
  von selbst.
