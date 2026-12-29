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

## Nachtrag: Außentemperatur aus dem Wetter

Einen Außenfühler am Gebäude haben die wenigsten Tafeln, und auf ein Grad genau muss der Vorlauf
nicht sein. Deshalb nimmt „Raum vorheizen“ die Temperatur, die das Modul „Wetter“ oben rechts in
der Kopfzeile zeigt (erste aktive Ausgabestelle mit PLZ oder Ort, `wetter.aussentemperatur()`).
Ein zugeordneter Außenfühler geht vor, solange er sich in den letzten zwei Stunden gemeldet hat;
er ist aber nicht mehr nötig. Ist das Modul „Wetter“ aus oder liefert es nichts, gilt wie bisher
der längste Vorlauf. Das Wetter wird nur abgerufen, wenn ein Vorheizen geplant ist.

## Nachtrag: „Jetzt vorheizen“ – ein Knopf je Raum

Das Planen mit Uhrzeit, Tagen und Heizkörpern ist für viele zu viel. Die Seite „Raum vorheizen“
zeigt deshalb zuerst je Raum einen großen Knopf: Ein Tipp stellt alle freigegebenen Heizkörper des
Raums sofort auf die Komforttemperatur (`vorheizen.jetzt_heizen()`,
`GebaeudeEinstellungen.komfort_grad`, Vorgabe 21 °C). Welche Räume einen Knopf bekommen, hakt die
Tafel in den Einstellungen an (`vorheizen_raeume`; ohne Häkchen alle Räume mit freigegebenen
Heizkörpern) – Raumnamen stehen nie im Code. Zurückgestellt wird nicht: Das übernimmt wie beim
geplanten Vorheizen die Automatik in Home Assistant, deshalb braucht es keinen eigenen Zeitdienst
und nichts, was sich einen früheren Wert merkt. Das Planen bleibt als zweite Seite erreichbar.

Nachtrag dazu: Einen Knopf bekommt ein Raum auch über seine Komfortschaltung (Schalter oder Taste
der Seite „Heizung“ mit diesem Raum) – der Knopf schaltet sie mit ein. Ein Gerät ohne eingetragenen
Raum steht unter seinem eigenen Namen (`vorheizen.knopfname()`), damit die Seite nicht leer bleibt,
nur weil kein Raum eingetragen ist. Steht kein Knopf da, nennt die Seite dem Admin den Grund.

Nachtrag: Die Seite heißt im Menü und in der Oberfläche jetzt „Räume heizen“, der Knopf je Raum
„Jetzt heizen“; der Knopf zum Planen steht oben neben der Überschrift.

Nachtrag: Knopf „Alle Räume absenken“ (`vorheizen.alle_absenken()`): stellt nach einer Rückfrage die
Heizkörper aller Räume der Seite auf `GebaeudeEinstellungen.absenk_grad` (Vorgabe 16 °C) und schaltet
ihre Komfortschaltung aus; Tasten bleiben aus dem Spiel. Kein neuer Dienst für Home Assistant.
