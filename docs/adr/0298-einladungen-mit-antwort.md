# 0298 – Einladungen mit Zu- und Absage

## Problem

Die Tafel lädt zu Festen, Treffen und Versammlungen ein und muss wissen, wer kommt. Der Serienbrief
verschickt zwar die Mail, die Antworten kommen aber einzeln zurück und werden von Hand gezählt.
„Kunden einladen“ (ADR 0280) gilt nur für Kunden und eine zusätzliche Ausgabe.

## Entscheidung

- Eigenes, zuschaltbares Modul `einladungen` mit `Einladung` (Anlass, Tag, Ort, Text, Frist) und `Gast`
  (Name, E-Mail, Antwort, Begleitpersonen, Nachricht). Recht `einladungen.verwalten`, zunächst nur der
  Admin. Gäste kommen aus den Gruppen des Serienbriefs (`empfaenger.zusammen()`; Kunden nur mit
  `serienbriefe.kunden`), einzeln aus dem Adressbuch oder von Hand, auch ohne E-Mail-Adresse.
- Jeder Gast bekommt einen eigenen, unterschriebenen Link (`gaeste.marke()`), für den nichts gespeichert
  wird. Die Seite dahinter ist öffentlich; der Link wählt die Antwort nur vor, eingetragen wird mit dem
  Knopf (POST). Bis zum letzten Tag lässt sich die Antwort ändern. Antworten schreibt nur
  `gaeste.setzen()`, mit dem Vermerk, wer sie eingetragen hat.
- Versand in Portionen wie beim Newsletter (`versand.portion_senden()`), jede Mail wird vor dem Senden
  beansprucht, damit zwei Läufe zugleich nichts doppelt schicken. Erinnert wird nur, wer eingeladen ist
  und nicht geantwortet hat.
- Auf Wunsch je Einladung (`am_monitor`) auf den Aushang-Monitoren (ADR 0080) als Seite „Einladungen“:
  nur Namen und Antwort, Kunden nur als Zahl, bis zum Tag der Veranstaltung. Zu- und absagen dort nur mit
  persönlicher PIN, für sich selbst oder mit dem Recht für andere. Der Dialog des Aushangs kennt dafür neben
  Ausfall und Ersatz die Antwort (`platz()` mit `antwort`).
- Die Gästeliste wird nach einer Frist je Einladung gelöscht (Vorgabe 90 Tage), die Zahlen bleiben.

- „Sie“ oder „Du“ gilt je Einladung (`Einladung.ansprache`): Briefanrede, feste Sätze der Mail und
  Antwortseite. Gemischte Gästelisten brauchen zwei Einladungen.
- Der Name des Gastes steht groß in der Mail und auf jeder Antwortseite, auch nach der Antwort. Eine
  weitergeleitete Mail trägt weiter den Link des ursprünglichen Gastes, und das muss man sehen.

## Begründung

- Mailprogramme und Virenscanner öffnen Links von selbst. Ein Link, der allein schon zusagt, würde
  falsche Zusagen erzeugen.
- Name und E-Mail stehen als Abschrift am Gast: Der Kundenstamm wird beim Import ersetzt, und Gäste von
  außen gibt es in keiner Liste.
- Der Monitor steht ohne Anmeldung im Raum. Wer dort antwortet, muss deshalb wie beim Dienstplan zeigen,
  wer er ist; dass jemand Kunde der Tafel ist, darf dort niemand lesen.

## Offen

Mail und Antwortseite sind nur auf Deutsch.
