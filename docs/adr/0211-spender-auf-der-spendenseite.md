# ADR 0211: Spender und Kontoumsatz auf der Seite der Spende

## Problem

Bei einem Kontoumsatz, der einer Spende zugeordnet ist, führt der Name des Spenders zur Seite der
Spende. Dort standen nur die Angaben der Spende. Wer die Anschrift für die Zuwendungsbestätigung
nachtragen wollte – oft steht sie im Verwendungszweck –, musste erst ins Adressbuch wechseln und
den Verwendungszweck im Kopf behalten.

## Entscheidung

- Die Seite einer Spende zeigt den Abschnitt „Spender“ mit den Angaben, die auf der
  Zuwendungsbestätigung stehen: Anrede, Name, Straße, PLZ, Ort, E-Mail
  (`spenden.forms.SpenderAdresseForm`, Ansicht `spender_adresse`). Ändern nur mit
  `adressen.bearbeiten`, sehen mit `adressen.sehen`; gespeichert wird sofort. Die E-Mail einer
  Adresse mit Anmelde-Konto bleibt dem Adressbuch vorbehalten.
- Module können einen Abschnitt auf dieser Seite beisteuern (Hook `Modul.spende_seite`). Das Modul
  `bank` zeigt den Kontoumsatz, aus dem die Spende stammt, mit Verwendungszweck, und bietet eine
  dort gefundene, vom Adressbuch abweichende Anschrift zum Prüfen und Eintragen an
  (`anschrift_im_zweck()`, `anschrift_setzen()` – dieselbe Regel wie beim Übernehmen).
- Nichts wird von selbst eingetragen: Die gelesene Anschrift ist ein Vorschlag, den ein Mensch
  bestätigt.

## Begründung

Die Arbeit entsteht an der Spende, also gehören die dafür nötigen Angaben des Spenders dorthin. Ein
Hook statt eines festen Verweises hält das Modul `bank` aus dem Kern heraus.
