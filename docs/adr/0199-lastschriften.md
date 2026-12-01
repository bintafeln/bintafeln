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
  prüft); `fortschreiben()` übernimmt das Ergebnis. Später (Schritt 3) wird die Sammelbuchung in
  den Kontoumsätzen den Posten zugeordnet.
- **Nicht dabei:** Rücklastschriften bearbeiten, Vorabinformation per Mail (die Tafel nutzt den
  Satz „Einzug monatlich zum 1.“ im Mandat), Mitgliedsbeiträge, Rechnungen.

## Begründung

Gläubiger-ID und Mandatsreferenz prüft die Bank des Zahlers; eine geänderte Referenz gilt als
Mandatsänderung. Deshalb werden vorhandene Referenzen übernommen statt neu vergeben.
