# 0292 – Newsletter mit eigener Empfängerliste

## Problem

Serienbriefe per E-Mail gehen an Gruppen aus dem Adressbuch oder an Kunden. Für einen Newsletter
fehlt eine Liste, aus der man sich austragen kann, ohne zugleich Bescheinigungen, Einladungen oder
andere Serienbriefe abzubestellen. Die E-Mail-Adressen liegen außerdem an vier Stellen (Kunden,
Spender, Mitglieder, Ehrenamtliche).

## Entscheidung

- Eigenes, zuschaltbares Modul `newsletter` mit dem Modell `Empfaenger`: eine Zeile je
  E-Mail-Adresse (klein geschrieben, eindeutig), mit Name, Gruppen als Ja/Nein-Felder (Kunde,
  Spender, Mitglied, Ehrenamtliche, selbst angemeldet), zweiter Sprache und Stand
  (angemeldet / abbestellt).
- Von selbst kommt niemand in die Liste. „Adressen einlesen“ (`liste.vorschau()`,
  `liste.einlesen()`) zeigt je Gruppe erst die Zahlen und trägt nur die angehakten Gruppen ein.
  Vorhandene Adressen bekommen die Gruppe dazu; entfernt wird nichts.
- Abbestellte Adressen bleiben stehen. Das Einlesen meldet sie nie wieder an; nur eine eigene
  Anmeldung oder „Wieder anmelden“ von Hand tut das.
- Der Link „Newsletter abbestellen“ ist unterschrieben (`liste.marke()`), gespeichert wird dafür
  nichts, und er gilt ohne Frist. Die Seite dahinter ist öffentlich, zeigt keinen Namen und
  bestellt erst mit dem Knopf ab (POST) – Mailprogramme, die Links von selbst öffnen, lösen nichts
  aus.
- Recht `newsletter.verwalten`, zunächst nur der Admin: Die Liste enthält auch die Adressen der
  Kunden.
- Die Auskunft nach Art. 15 nennt den Eintrag über die E-Mail-Adresse (Haushalt, Adresse, Konto).

Schreiben und Senden des Newsletters und die öffentliche Anmeldeseite folgen in eigenen Schritten.

## Begründung

- Eine eigene Liste trennt „kein Newsletter“ sauber von allen anderen Mails. Ein Feld am Kunden
  oder an der Adresse hätte vier Stellen gebraucht und doppelte Adressen nicht zusammengeführt.
- Kunden hängen an der Kundennummer und werden beim Import ersetzt; die E-Mail-Adresse als
  Schlüssel übersteht das.
- Wer einmal abbestellt hat, darf durch ein späteres Einlesen nicht wieder hineingeraten – deshalb
  bleibt die Zeile stehen statt gelöscht zu werden.
- Ob eine Gruppe ohne ausdrückliche Einwilligung angeschrieben werden darf, entscheidet die Tafel;
  deshalb wird je Gruppe angehakt und nichts von selbst übernommen.
