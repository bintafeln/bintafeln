# 0293 – Newsletter schreiben und senden

## Problem

Die Empfängerliste des Newsletters (ADR 0292) braucht einen Weg, den Newsletter zu schreiben und
zu verschicken: an mehrere tausend Adressen, ohne die Grenzen des Mail-Anbieters zu reißen, mit
einem Link zum Abbestellen je Person und für Kunden in zwei Sprachen.

## Entscheidung

- `Rundbrief` ist ein Newsletter: Betreff, Text (bereinigtes HTML aus dem Editor der
  Serienbriefe), Gruppen, Stand (Entwurf → wird gesendet → angehalten/gesendet).
- Erst Entwurf mit Vorschau und Testmail an die eigene Adresse, dann `versand.starten()`: Es legt
  je angemeldeter Adresse eine `Zustellung` an und schickt die erste Portion. Die weiteren gehen
  alle fünf Minuten über `Modul.regelmaessig` hinaus (`faellige_senden()`), höchstens
  `je_stunde` Mails je Stunde. Nach drei Fehlern hintereinander hält der Versand an.
- Jede Mail geht einzeln hinaus. Der Link „Newsletter abbestellen“ ist je Person eigen
  (`liste.marke()`); die Adresse von bintafeln dafür wird beim Start festgehalten, weil die
  späteren Portionen ohne Aufruf einer Seite laufen.
- Wer zwischen zwei Portionen abbestellt, bekommt die Mail nicht mehr (`Zustellung.Stand.ENTFAELLT`).
- Zweite Sprache: Empfänger mit `sprache` bekommen Deutsch und darunter die Übersetzung von
  Betreff, Text und dem Satz zum Abbestellen. Sie entsteht auf Knopfdruck mit KI (ADR 0082) und
  wird am Newsletter gemerkt, zusammen mit einem Prüfwert des deutschen Textes: Ein geänderter
  Text verliert seine Übersetzungen. Ohne passende Übersetzung geht die Mail nur auf Deutsch.
- Eigenes Recht `newsletter.senden` (zunächst nur der Admin). Es zeigt die Adressen nicht; die
  Liste braucht weiter `newsletter.verwalten`.
- Der Newsletter steht als eine Zeile in „Versände“ (nur die Anzahl) und mit jeder Mail im
  Mail-Archiv (Art „Newsletter“). Die Zustellungen werden 30 Tage nach dem Versand gelöscht, die
  Zahlen bleiben am Newsletter; in der Datensicherung stehen sie nicht.

## Begründung

- Das Muster ist dasselbe wie bei „Kunden einladen“ (ADR 0280) und dort erprobt: Vorschau vor dem
  Senden, Portionen, Anhalten bei Fehlern.
- Einzelmails statt einer Mail an viele: Niemand sieht fremde Adressen, und nur so kann jede
  Person ihren eigenen Link bekommen.
- Die Übersetzung hängt am einzelnen Newsletter statt an festen Sprachdateien, weil jeder
  Newsletter einen anderen Text hat. Der Satz zum Abbestellen wird mit übersetzt, damit keine
  weiteren Sprachdateien nötig sind.
- Senden und Pflegen der Liste sind getrennte Rechte: Wer schreibt, muss die Adressen der Kunden
  nicht sehen.

## Nachtrag: einzelne Empfänger

Ein Newsletter kann statt an Gruppen an einzelne Personen der Liste gehen (`Rundbrief.einzelne`).
Sind welche gewählt, zählen die Gruppen nicht. Das wird eigens gemerkt (`an_einzelne`): Fällt die
letzte gewählte Person weg, geht der Newsletter an niemanden – nie stattdessen an alle. Die Auswahl
zeigt Namen und Adressen und steht deshalb nur zur Verfügung, wer auch die Empfängerliste sehen darf.
