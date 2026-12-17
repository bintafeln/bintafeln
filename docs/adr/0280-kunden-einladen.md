# ADR 0280: Kunden per E-Mail zu einer zusätzlichen Ausgabe einladen

## Problem

Kommt kurz vor Feiertagen eine große Lieferung, die bald abläuft, muss die Tafel sie schnell
verteilen. Sie will dann viele Kunden auf einmal einladen, außer der Reihe zu kommen – auch
frühere Kunden, aber nie gesperrte. Die Mail soll kurz sein, als Mail der Tafel erkennbar und in
der Sprache des Kunden. Mail-Anbieter lassen nur eine begrenzte Zahl Mails je Stunde zu.

## Entscheidung

- **Regeln** nur in `apps/ausgabe/einladung.py`, Seiten in `views_einladung.py`, Menü
  „Ausgabestelle → Kunden einladen“, eigenes Recht `ausgabe.einladen` (zunächst nur der Admin).
- **Wer:** `kandidaten()` – „aktiv“ = gültiger Ausweis und Kundengruppe (auf Wunsch nur einzelne
  Ausgabestellen); frühere Kunden je Jahr des Ausscheidens (dieses und die drei davor) und ohne
  bekanntes Jahr. Nie: gesperrt, verstorben, laufende Sperre, „möchte keine Einladungen“
  (`EinladungAbmeldung` an der Kundennummer, gesetzt auf der Kundenseite). Jede E-Mail-Adresse
  einmal.
- **Erst ansehen:** Eine `Einladung` entsteht als Entwurf mit ihren `EinladungEmpfaenger`; die
  Seite zeigt Mail, Zahlen je Gruppe und Sprache und jeden Empfänger zum Abhaken. Gesendet wird
  nur mit Knopf und Rückfrage.
- **Mail:** über `mail.gestaltet()` im Rahmen der Tafel, immer Deutsch, darunter die Sprache nach
  der Staatsangehörigkeit (`wechsel.zweitsprache_von()`); feste Sätze in
  `apps/ausgabe/einladung_texte/<code>.json`, neue Texte in allen Dateien. Produkt und eigener
  Satz der Tafel werden nicht übersetzt. Jede Mail sagt, dass der Vorrat nicht garantiert ist und
  wie man künftige Einladungen abbestellt.
- **Versand in Portionen:** `Einladung.je_stunde` (Vorgabe 100), ein Zwölftel alle fünf Minuten im
  Befehl `benachrichtigungen_senden` (`faellige_senden()`). Nach drei Fehlern hintereinander hält
  der Versand an; anhalten und fortsetzen von Hand; nach dem Tag der Ausgabe geht nichts mehr
  hinaus.
- **Aufbewahrung:** Die Empfänger werden 30 Tage nach der Ausgabe gelöscht, die Einladung behält
  nur die Zahlen; ein Entwurf verschwindet nach 24 Stunden (`fristen_anwenden()`). Die Empfänger
  sind vorübergehend und stehen nicht in der Datensicherung; in der Auskunft stehen sie, solange
  es sie gibt.

## Begründung

Der Serienbrief richtet sich ans Adressbuch, nicht an Kunden, und kennt weder Sperren noch
Sprachen noch eine Grenze je Stunde. Eine eigene, schmale Funktion hält die Regeln an einer
Stelle: Wer nie eine Mail bekommen darf, steht in `kandidaten()` und nirgends sonst. Der Versand
in Portionen verhindert, dass der Anbieter das Postfach der Tafel sperrt. Die Einladung ändert
bewusst nichts am Einlass – ob an dem Tag jeder durchgelassen wird, entscheidet weiter die
zusätzliche Ausgabe (ADR 0072).

## Offen

Die Sätze in den anderen Sprachen sind nicht von Muttersprachlern geprüft. Ob die Tafel ihre
Kunden ohne ausdrückliche Einwilligung einladen darf, entscheidet sie selbst; die Abmeldung je
Kunde ist dafür vorgesehen.
