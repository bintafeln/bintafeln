# ADR 0199: SEPA-Lastschriften

## Problem

Die Tafel zieht Spenden-Abos per Lastschrift ein (bisher außerhalb von bintafeln). Künftig soll
das über das Finanzmodul gehen – „einfach ganz normal Lastschriften“, sonst nichts.

## Entscheidung

- **Banking bleibt im Bank-Dienst** (ADR 0186): Eingereicht wird über AqBanking
  (`aqbanking-cli sepadebitnotes`, Profil `sepadebitnotes`, eine Sammellastschrift), über den
  persönlichen Bankzugang der einreichenden Person mit PIN und Freigabe in der Banking-App.
- **Grundlagen (Schritt 1):**
  - `BankEinstellungen.glaeubiger_id` – Gläubiger-ID der Tafel, beim Speichern auf die Prüfziffer
    geprüft (`lastschriften.glaeubiger_id_gueltig()`).
  - `Bankverbindung.mandatsreferenz` – Aktenzeichen des Mandats, eindeutig, nur SEPA-Zeichen.
    Bestehende Mandate behalten ihre Referenz (Übernahme aus WISO MeinVerein bzw. jeder Tabelle
    mit einer Spalte „Mandatsreferenz“); neue bekommen `lastschriften.mandatsreferenz_vorschlag()`
    („BT-<Adressnummer>“).
- **Einzug (Schritt 2):** Seite „Verein → Finanzen → Lastschriften“ (Recht
  `bank.lastschriften`): Zahler mit gültigem Mandat wählen (`lastschriften.kandidaten()`,
  im Monat fällige Spenden-Abos stehen oben mit ihrem Betrag, angehakt ist nichts – jeder Zahler
  wird einzeln angehakt), Betrag und Verwendungszweck je Zahler,
  Fälligkeit (Vorschlag: nächster Monatserster mit zwei Tagen Vorlauf). Daraus wird ein
  `Lastschriftlauf` mit `Lastschriftposten` (Entwurf, `entwurf_anlegen()`; Name, IBAN, Mandat und
  Zweck stehen als Text im Posten, Zweck in SEPA-Zeichen). Eingereicht wird über den eigenen
  Bankzugang (`einreichen()`, Auftrag `lastschriften` im Dienst, der alle Angaben noch einmal
  prüft); `fortschreiben()` übernimmt das Ergebnis.
- **Eingang zuordnen (Schritt 3):** siehe Nachtrag „Sammelbuchung zuordnen“.
- **Nicht dabei:** Rücklastschriften bearbeiten, Vorabinformation per Mail (die Tafel nutzt den
  Satz „Einzug monatlich zum 1.“ im Mandat), Mitgliedsbeiträge, Rechnungen.

## Begründung

Gläubiger-ID und Mandatsreferenz prüft die Bank des Zahlers; eine geänderte Referenz gilt als
Mandatsänderung. Deshalb werden vorhandene Referenzen übernommen statt neu vergeben.

## Nachtrag: Antwort der Bank auswerten

AqBanking endet auch dann ohne Fehler, wenn die Bank den Auftrag selbst ablehnt oder das Programm
ihn gar nicht erst schickt. Der Dienst `bank` liest deshalb nach dem Einreichen den Stand des
Auftrags aus der Ergebnisdatei (`listtrans -tt debitnote`, `$(status)`) und die Meldungen der Bank
(„HBCI: 9210 - …“). Abgelehnt oder vom Programm nicht geschickt („ERROR: …“) → der Lauf steht auf
„Fehler“ mit der Begründung. Angenommen → „eingereicht“. Ist nichts zu erkennen, bleibt er
„eingereicht“, aber mit einem Hinweis, im Online-Banking nachzusehen – nie als Fehler, damit
niemand einen angekommenen Auftrag ein zweites Mal einreicht.

## Nachtrag: eingereichte Läufe löschen

Auch ein eingereichter Lauf lässt sich in den Papierkorb legen (nicht während er eingereicht
wird). Das löscht ihn nur in bintafeln; ein Auftrag, der bei der Bank angekommen ist, bleibt dort
bestehen – deshalb fragt der Knopf ausdrücklich nach. Die Lastschriften einer Adresse stehen im
Adressbuch auf deren Seite (Recht „Lastschriften erstellen und einreichen“) mit Link zum Lauf.

## Nachtrag: Vor dem Senden verworfen

AqBanking prüft die Vorlaufzeit der Bank selbst. Ist der Fälligkeitstag zu nah, verwirft es den
Auftrag stillschweigend vor dem Senden: keine Verbindung, keine Freigabe in der App, eine leere
Ergebnisdatei und trotzdem ein Ende ohne Fehler. Bisher stand der Lauf danach als „eingereicht,
nicht bestätigt“ da. Jetzt gilt: Lässt sich die Ergebnisdatei lesen, enthält sie keinen Auftrag und
hat die Bank nichts gemeldet, dann ist nichts an die Bank gegangen. Der Lauf ist dann
fehlgeschlagen und nennt den Grund. Das bleibt sicher, weil jeder an die Bank geschickte Auftrag in
der Ergebnisdatei steht. bintafeln nimmt außerdem keinen Lauf mehr an, der heute oder früher fällig
ist.

## Nachtrag: Sammelbuchung zuordnen (Schritt 3)

Problem: Ein eingereichter Lauf kommt auf dem Konto als ein Eingang an, ohne die einzelnen Zahler.
Das Aufteilen nach ADR 0192 rät sie aus den Spenden-Abos und braucht „ANZAHL n“ im
Verwendungszweck. Bei eigenen Läufen steht aber fest, wer mit welchem Betrag eingezogen wurde.

Entscheidung (`apps/bank/lastschrift_eingang.py`):

- **Erkennen:** `passende()` findet die eingereichten Läufe, deren offene Lastschriften zusammen
  genau den Betrag ergeben, auf demselben Konto (auch über die IBAN), gebucht höchstens drei Tage
  vor und vierzehn Tage nach der Fälligkeit; nennt die Bank eine Anzahl, muss auch sie stimmen.
- **Ein Mensch bestätigt**, nie von selbst. Vorgewählt ist der eine passende Lauf; bei mehreren
  wird gewählt. Solange ein Lauf passt, wird der Eingang weder als eindeutige Spende übernommen
  (ADR 0194) noch von selbst in eine Kategorie eingeordnet (ADR 0195).
- **Zuordnen:** `zuordnen()` legt je Lastschrift eine Geldspende mit dem Datum des Eingangs an, auf
  demselben Weg wie das Aufteilen nach Abos (`sammel.verbuchen()`, vorhandene gleiche Spende wird
  zugeordnet). `Sammelteil.posten` verbindet sie mit der Lastschrift, höchstens einmal. Ob ein Lauf
  angekommen ist, ergibt sich daraus und wird nicht eigens gespeichert.
- **Nur auf den Cent.** Hat die Bank einzelne Lastschriften nicht ausgeführt oder in mehreren
  Beträgen gebucht, werden nur die enthaltenen angehakt; die übrigen bleiben offen.
- **Zurücknehmen** wie in ADR 0192. Ein zugeordneter Lauf lässt sich erst danach löschen.
- Rechte: `bank.umsaetze`, `bank.lastschriften` und `spenden.erfassen`.

Annahmen: Jede Lastschrift ist eine Spende (Mitgliedsbeiträge und Rechnungen gehören weiter nicht
dazu). Die Bank schreibt den vollen Betrag gut und bucht Gebühren getrennt. Rücklastschriften
bleiben außen vor: Sie erscheinen als eigene Abbuchung, die Spende dazu ändert ein Mensch.
