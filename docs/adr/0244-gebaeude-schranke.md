# ADR 0244: Eigene Seite für die Schranke

## Problem

Der Schrankenöffner ist in Home Assistant eine Taste (`button.…`). Bisher stand er als kleine Karte
mit „Drücken“ auf der Seite „Heizung“ – dort sucht ihn niemand, und man sah nicht, ob der Auftrag
schon angekommen ist.

## Entscheidung

- Neue Seite „Gebäude → Schranke“ (`Abschnitt.Seite.SCHRANKE`, `Geraet.Schalterseite.SCHRANKE`).
  Dorthin kommen nur Tasten, die beim Gerät „Auch auf Seite: Schranke“ haben; andere Geräte
  lehnt das Formular ab. Der Menüeintrag erscheint nur, wenn es eine solche Taste gibt.
- Die Seite zeigt je Taste ein Bild der Schranke und einen großen Knopf „Schranke öffnen“ mit
  Rückfrage (Aktion `druecken`, wie bisher über `ablauf.schalten()`; Recht `gebaeude.sehen`,
  „schaltbar“ bleibt nötig).
- Das Bild folgt nur dem eigenen Auftrag (`ablauf.schranke()`): wartet auf Home Assistant → „öffnet“
  (gelbe Lampe, Baum halb oben), von Home Assistant abgeholt → eine Minute „offen“
  (`SCHRANKE_OFFEN`, grüne Lampe, Baum oben), sonst „zu“. Die Seite erneuert sich alle fünf Sekunden.

## Begründung

Eine Taste meldet keinen Zustand; ob die Schranke wirklich oben ist, weiß bintafeln nicht. Das
Bild zeigt deshalb ehrlich, was bintafeln ausgelöst hat und ob Home Assistant es abgeholt hat –
das ist die Rückmeldung, auf die man am Tor wartet. Eine eigene Seite lässt sich auf dem Handy als
Lesezeichen ablegen.

## Nachtrag: wer wann geöffnet hat

Mit dem Recht `gebaeude.schranke_protokoll` (keine Vorgabe für mitgelieferte Rollen, zunächst also
nur der Admin) zeigt die Seite bei jeder Schranke die letzte Öffnung mit Person und daneben die
letzten 10/25/50/100 Öffnungen (`ablauf.schranke_protokoll()`). Grundlage sind die vorhandenen
Schaltaufträge (`Auftrag.von`, `angelegt_am`, `abgeholt_am`); es wird nichts zusätzlich gespeichert,
und sie bleiben wie bisher 90 Tage (`ablauf.fristen()`).
