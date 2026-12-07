# 0252 – Raum vorheizen nach Außentemperatur

## Problem

Wer weiß, wann er in der Tafel ist, möchte einen warmen Raum vorfinden, ohne dass die Heizung den
ganzen Tag läuft. Wie früh geheizt werden muss, hängt von der Außentemperatur ab. Manche Termine
wiederholen sich jede Woche.

## Entscheidung

- Neue Seite „Gebäude → Raum vorheizen“ (`views_vorheizen.py`, Recht `gebaeude.vorheizen`,
  zunächst nur Admin). Der Menüpunkt erscheint erst, wenn ein Heizkörper oder ein Schalter der
  Seite „Heizung“ zum Schalten freigegeben ist.
- Modell `Vorheizen`: Uhrzeit „Warm um“, entweder ein Datum oder Wochentage, Heizkörper mit einer
  Temperatur (Vorgaben der Heizungsseite oder halbe Grade) und/oder Komfortschalter. Ausgeschaltet
  wird nicht – das macht die Automatik in Home Assistant.
- Vorlauf in drei Stufen in `GebaeudeEinstellungen` (Vorgabe: unter 5 °C 60 min, ab 5 °C 45 min,
  ab 10 °C 30 min), Außentemperatur von einem zugeordneten Sensor aus Home Assistant. Ohne Fühler
  oder ohne Wert der letzten zwei Stunden gilt der längste Vorlauf.
- Geprüft wird bei jeder Meldung von Home Assistant (`ablauf.melden()` → `vorheizen.pruefen()`,
  etwa alle 30 Sekunden) mit der Außentemperatur von diesem Moment. Fällig ist ein Eintrag ab
  „Ankunft − Vorlauf“ bis zur Ankunft; er schaltet über die gewöhnlichen Aufträge
  (`ablauf.schalten()`), also nur, was freigegeben ist. `erledigt_fuer` hält fest, für welche
  Ankunft schon geschaltet wurde; ein einmaliger Eintrag ist danach nicht mehr aktiv.

## Begründung

Die Meldung von Home Assistant kommt ohnehin regelmäßig und holt die Aufträge ab; so braucht es
keinen eigenen Zeitdienst, und ohne Verbindung entsteht kein Auftrag, der später veraltet ankommt.
Die Außentemperatur erst kurz vor dem Start zu lesen, trifft den Vorlauf besser als eine Vorhersage.
Ein Sensor aus Home Assistant hält das Modul unabhängig vom Modul „Wetter“.
