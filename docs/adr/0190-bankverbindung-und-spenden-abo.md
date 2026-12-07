# ADR 0190: Bankverbindung, Lastschriftmandat und Spenden-Abo an der Adresse

## Problem

Spender stehen im Adressbuch, aber ohne Bankverbindung. Um Kontoumsätze (ADR 0187, 0188) und
Sammellastschriften den Spendern zuzuordnen und die jährlichen Zuwendungsbestätigungen richtig
auszustellen, braucht bintafeln die IBAN, das Lastschriftmandat und das Spenden-Abo (wie oft,
welcher Betrag). Bisher standen diese Angaben nur in einem anderen Programm. Außerdem fehlten
Titel, zweite Adresszeile, der Vermerk „nicht zustellbar“ und eine Anrede für Ehepaare.

## Entscheidung

- **Eigenes Modell `Bankverbindung`** (1:1 zur Adresse): IBAN, Zahlungsart, Art des Mandats,
  erteilt am, gültig bis, Spenden-Abo (monatlich, je Quartal, je Halbjahr, jährlich) und Betrag.
- **Eigenes Recht `adressen.bankdaten`** zum Sehen und Ändern; zunächst hat es nur der Admin. Wer
  es nicht hat, sieht den Abschnitt nicht. Die Angaben stehen in der Auskunft nach Art. 15 und im
  Änderungsprotokoll.
- **Die IBAN steht lesbar in der Datenbank**, ohne Leerzeichen und in Großbuchstaben, damit sie mit
  den Kontoumsätzen verglichen werden kann. Beim Speichern wird die Prüfziffer geprüft.
- **Ehepaare und Familien bleiben eine Adresse** mit der Anrede „Eheleute“ bzw. „Familie“ – ein
  Spender, eine gemeinsame Zuwendungsbestätigung.
- Neue Felder an der Adresse: Titel, zweite Adresszeile, „Post nicht zustellbar seit“.
- Eine Nummer aus dem anderen Programm wird nicht gespeichert.

## Begründung

Die Bankdaten sind schutzwürdiger als Name und Anschrift und betreffen nur einen kleinen Teil der
Adressen; ein eigenes Modell mit eigenem Recht hält sie aus Listen, Exporten und Sammeländerungen
heraus. Verschlüsselt ließe sich die IBAN nicht mit Umsätzen abgleichen, die sie ohnehin im
Klartext enthalten.

## Nachtrag: neuer Betrag ab Stichtag

Ändert ein Spender den Betrag seines Abos, wird der neue Betrag mit Stichtag eingetragen
(`abo_betrag_neu`, `abo_betrag_ab`), statt den bisherigen zu überschreiben. Welcher Betrag an
einem Tag gilt, sagt nur `Bankverbindung.abo_betrag_am()`: Lastschriften nach dem Fälligkeitstag,
die Sammellastschrift nach dem Monat des Eingangs. So bleiben ältere Sammellastschriften richtig
aufteilbar, auch wenn sie erst nach dem Stichtag zugeordnet werden. Ist der Tag erreicht, wird der
neue Betrag beim nächsten Öffnen der Maske zum Betrag (`betrag_umstellen()`).
