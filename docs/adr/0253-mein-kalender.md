# ADR 0253: Mein Kalender – eigene Einsätze, private Termine, Freigaben, Erinnerungen

## Problem

Die Kalender aus ADR 0250 galten je Rolle und nur für Personen mit „Kalender sehen“. Die
Mitarbeitenden wollen aber einen persönlichen Kalender: die eigenen Fahrten und Dienste, eigene
private Termine und die Termine des Vereins, die sie betreffen (Mitgliederversammlung,
Vorstandssitzung). Der Vorstand will Termine für alle, nur für den Vorstand, nur für die Admins oder
für ausgewählte Personen eintragen – auch für Beisitzer, die keine Rechte des Vorstands haben – und
an wichtige Termine erinnern, ohne die Mitarbeitenden mit Nachrichten zu überhäufen.

## Entscheidung

- Neues Recht `kalender.mein` („Mein Kalender“). Eine Datenmigration gibt es allen bestehenden
  Rollen außer „Ausgabestelle“ und „Kiosk“ (das sind Geräte, keine Personen). Wer nur dieses Recht
  hat, sieht unter Kalender → Mein Kalender die eigenen Einsätze, den privaten Kalender und die für
  ihn freigegebenen Kalender – keine Schließzeiten und keine Termine aus Modulen.
- **Privater Kalender:** `Kalender.besitzer`; entsteht beim ersten Eintragen („Privat (nur für
  mich)“). Nur die Person sieht ihn und trägt ein – der Admin nicht, auch nicht unter „Kalender
  einrichten“, in der Betriebsanleitung oder im Papierkorb. Deshalb werden private Termine ohne
  Papierkorb gelöscht (Ausnahme von ADR 0073); Termine stehen ohnehin nicht im Änderungsprotokoll.
- **Eigene Einsätze:** neuer Modul-Haken `Modul.meine_termine(benutzer, von, bis)`; Fahrdienst
  (ganztägig, Tour und Platz) und Dienstplan (mit Uhrzeit der Aufgabe) liefern die eigenen Plätze;
  gestrichene Touren und eigene Ausfälle fehlen. Nur lesen, ohne Erinnerung.
- **Freigabe** eines gemeinsamen Kalenders: Rollen (wie bisher), einzelne Personen
  (`Kalender.personen`), „Für alle Mitarbeitenden“ (`fuer_alle`) und „Für alle Mitglieder“
  (`fuer_mitglieder`: aktive Mitglieder, deren Mitgliedschaft mit dem Konto verbunden ist). Ein
  Kalender ganz ohne Freigabe gilt wie bisher für alle mit „Kalender sehen“. Wer Kalender
  einrichtet, sieht weiter alle gemeinsamen. Regeln nur in `termine.freigegeben()`/`sichtbare()`.
- **Rolle „Beisitzer“:** neue mitgelieferte Rolle nur mit `kalender.mein`; der Vorstand gibt ihr
  z. B. den Kalender „Vorstandssitzungen“ frei.
- **Erinnerungen:** beim Termin wählbar (1 Stunde, 2 Stunden, 1 Tag, 1 Woche vorher; nur in
  Kalendern von bintafeln – CalDAV-Termine sind ein Abbild des Servers). Fällig gewordene legt
  `erinnerungen.senden()` alle fünf Minuten als `Erinnerung` je Person und Vorkommen an (nichts
  doppelt, nach einer Woche gelöscht, nicht in der Datensicherung). Sie erscheinen als Eule in der
  Kopfzeile und als Push-Nachricht; beides schaltet jede Person auf „Mein Konto“ ab
  (`KalenderWunsch`). Erinnert wird, wer den Kalender über eine Freigabe sieht – nicht jeder, der
  Kalender einrichtet. Mails nur bei gemeinsamen Kalendern mit „Erinnerungen auch per Mail“ über
  die Benachrichtigung `kalender_erinnerung` (Häufigkeit und „nie“ wählt jede Person selbst).

## Begründung

Ein Kalender je Freigabe hält die Regeln einfach und passt zu CalDAV, wo es auch keine Freigabe je
Termin gibt. Private Termine gehören allein der Person – auch Administratoren brauchen sie nicht.
Fahrten und Dienste kennt jeder selbst; eine Erinnerung daran wäre Gängelung, deshalb erinnern nur
Termine, bei denen jemand es ausdrücklich wählt, und jede Person kann es abschalten.
