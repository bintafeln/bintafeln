# ADR 0272: Dauerspender-Listen einlesen, Spenden-Abos je Monat

## Problem

Die Tafel führt ihre Spenden-Abos in einer Excel-Liste: je Rhythmus ein Blatt (Monat, Quartal,
Halbjahr, Jahr), je Zeile ein Name, je Abbuchung ein Betrag. Daraus sieht man, wer wann begonnen
oder aufgehört hat und wann sich ein Betrag geändert hat. bintafeln kannte je Adresse nur den
heutigen Stand eines Abos (ADR 0190). Beim Aufteilen einer Sammellastschrift (ADR 0192) wurden
deshalb auch Personen angeboten, die in dem Monat gar nicht gespendet haben. Die Listen sollen
eingelesen werden – auch die früherer Jahre, nachträglich und in beliebiger Reihenfolge, ohne dass
eine Liste die Zahlen einer anderen verfälscht.

## Entscheidung

- **Stand je Zeitraum:** `adressen.AboAbschnitt` hält an der Bankverbindung fest, was eine Liste
  sagt: von Monat bis Monat dieser Betrag in diesem Rhythmus – oder, ohne Betrag, „in diesem
  Zeitraum kein Abo“. Abschnitte einer Bankverbindung überschneiden sich nie.
- **Eine Liste gilt nur für ihren Zeitraum:** vom Januar ihres Jahres bis zur letzten Abbuchung,
  die in ihr steht (eine Spalte zählt nur, wenn bei irgendwem ein Betrag steht). Beim Eintragen
  wird genau dieser Zeitraum ersetzt (`abos._einsetzen()`), alles davor und danach bleibt. Deshalb
  ist die Reihenfolge der Listen gleichgültig und dieselbe Liste lässt sich wiederholt einlesen.
- **Die Angaben am Abo** (Rhythmus, Betrag, letzte Zahlung) setzt nur die Liste, nach deren
  Zeitraum noch nichts eingelesen ist. Sie gelten für alle Monate, die keine Liste abdeckt.
- **Eine Frage, eine Antwort:** Was im Monat gilt, sagt nur `Bankverbindung.abo_im_monat()` –
  zuerst der Abschnitt, der den Monat abdeckt, sonst das Abo zwischen `abo_erste_zahlung` (neu) und
  `abo_letzte_zahlung`. `sammel.abos()` und die Seite „Dauerspender“ nehmen beide
  `abos.im_monat()`.
- **Namen statt IBAN:** Die Liste nennt nur Namen. Zugeordnet wird über den Namensschlüssel des
  Adressbuchs (`doppelte.schluessel()`); vorgewählt ist nur ein eindeutiger Treffer, alles andere
  wählt der Mensch. Das Einlesen legt nie Adressen an. Je Adresse gibt es ein Abo.
- **Streichen mit Ausnahme:** Abos, die bintafeln für den Zeitraum kennt und die in der Liste
  fehlen, stehen mit Haken zur Wahl. Mit Haken wird „kein Abo“ für den Zeitraum eingetragen; ist
  die Liste die jüngste, werden auch die Angaben am Abo geleert. IBAN und Mandat bleiben.
- **Erst ansehen:** Die Vorschau trägt die gelesene Liste signiert im Formular mit
  (`django.core.signing`, zwei Stunden); gespeichert wird vorher nichts.
- **Tag der Abbuchung:** `AdressEinstellungen.abo_einzugstag` (1–28), beim Einlesen gefragt und
  gemerkt – mit ihm stehen erste und letzte Zahlung am Abo.
- Recht: `adressen.bankdaten` für Übersicht und Einlesen.

## Begründung

- Ein Stand je Zeitraum statt eines einzigen Standes je Abo ist die einzige Form, in der sich
  mehrere Listen nicht gegenseitig überschreiben und in der Unterbrechungen und mehrere
  Betragswechsel Platz haben.
- „Kein Abo“ als eigener Abschnitt unterscheidet „die Liste sagt: hat nicht gespendet“ von „dazu
  ist nichts eingelesen“ – nur so bleibt ein von Hand gepflegtes Abo außerhalb der Listen gültig.
- Abschnitte sind ein Abbild der Listen. Beim erneuten Einlesen werden sie direkt ersetzt (wie
  beim Import des Kundenstamms), nicht über den Papierkorb; das Änderungsprotokoll hält es fest.

## Grenzen

- Beim Zusammenführen zweier Adressen werden die Abschnitte nicht zusammengelegt.
- Lastschriftläufe (ADR 0199) richten sich weiter nach den Angaben am Abo.
