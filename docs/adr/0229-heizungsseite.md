# 0229 – Seite „Heizung“ mit Temperatureingabe, Vorgaben und Komfortschalter

## Problem

Die Heizung ließ sich nur auf der Übersicht in halben Graden wärmer oder kälter drehen. Gewünscht
ist eine eigene, übersichtliche Seite: jeden Heizkörper direkt auf eine Temperatur stellen, feste
Werte der Tafel (z. B. „Nacht“, „Normal“) mit einem Tipp, und Schalter, die zur Heizung gehören –
etwa eine Komfortschaltung –, als gut sichtbarer Schalter mit Rückmeldung, ob Home Assistant
wirklich geschaltet hat.

## Entscheidung

- Seite „Gebäude → Heizung“ (`views.heizung`, Recht `gebaeude.sehen`; stellen mit
  `gebaeude.schalten` und „schaltbar“), anordenbar wie die anderen Seiten (`Abschnitt.Seite.HEIZUNG`).
- Neue Aktion „setzen“ in `ablauf.schalten()` mit `grad`; geprüft über `grad_lesen()` (5 bis
  30 °C, halbe Grade). Derselbe Dienst `climate.set_temperature` wie bisher – die Konfiguration in
  Home Assistant ändert sich dafür nicht.
- Vorgaben als Text in `GebaeudeEinstellungen.heizung_vorgaben` („Nacht 16; Normal 20; Warm 22“),
  gelesen über `vorgaben_lesen()`; höchstens acht.
- Schalter kommen mit `Geraet.schalterseite` („Auch auf Seite“, nur Art „Licht oder Schalter“) auf
  die Seite – auswählbar, damit spätere Seiten dieselbe Spalte nutzen; keine
  festen Namen oder Kennungen im Code. Helfer-Schalter (`input_boolean`) werden als Schalter
  erkannt und dürfen an/aus geschaltet werden; dafür steht `input_boolean` in `ablauf.DIENSTE`
  (die Tafeln laden die Konfiguration einmal neu herunter).
- Rückmeldung je Gerät über `ablauf.rueckmeldung()`: „wartet“ (nicht abgeholt), „unterwegs“
  (abgeholt, noch kein neuer Stand – die Meldung beim Abholen zeigt noch den alten), dann
  „bestätigt“.

## Begründung

Die Seite nutzt die vorhandenen Aufträge und Prüfungen; neu ist nur eine Aktion, deren Wert eng
begrenzt ist. Die Rückmeldung leitet sich aus vorhandenen Zeitpunkten ab, ohne neue Felder.
Eine Auswahl je Gerät statt einer neuen Art hält die Komfortschaltung ein gewöhnlicher Schalter, den
man auch auf der Übersicht findet.

## Nachtrag: eingestellter Wert sofort sichtbar

Wer eine Temperatur stellt, sah bis zur Bestätigung durch Home Assistant weiter den alten Wert im
Feld und bei „gewünscht“ – als hätte das Stellen nicht gewirkt. Jetzt zeigt `ablauf.sollwert()` den
Wert des jüngsten Temperatur-Auftrags, solange er wartet oder unterwegs ist, in Rot; ist er
bestätigt, gilt wieder der gemeldete Wert, in Grün. Ohne frischen Auftrag bleibt die Anzeige wie
bisher. Dafür braucht es keine neuen Felder – die Rückmeldung leitet sich wie zuvor aus den
Zeitpunkten ab.

## Nachtrag: grün, sobald bestätigt; keine Zeile oben

Auch ohne frischen Auftrag steht die gemeldete Wunschtemperatur jetzt grün: Grün heißt „von Home
Assistant bestätigt“, Rot „noch nicht angekommen“. Nach dem Stellen erscheint auf der Heizungsseite
keine Erfolgsmeldung mehr oben – sie schob die ganze Seite nach unten, und die Karte zeigt die
Rückmeldung ohnehin. Fehler (z. B. ein Wert außerhalb 5–30 °C) werden weiter oben gemeldet.
