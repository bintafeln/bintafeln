# ADR 0260: Festtags-Schmuck in der Ecke und längere Überraschungen

## Problem

Die Überraschungen an Festtagen (ADR 0079) gibt es nur auf der Anmeldeseite. Wer angemeldet bleibt,
sieht davon nichts. Außerdem kam der Nikolaus nur am 5. und 6. Dezember.

## Entscheidung

- Nikolaus: 5. bis 7. Dezember (auch noch der Tag danach). Weihnachten bleibt 20. bis 26. Dezember
  und beginnt damit schon vier Tage vor Heiligabend.
- Auf angemeldeten Seiten steht in der Adventszeit (erster Advent bis Heiligabend,
  `anlaesse.erster_advent()`) ein kleines Gesteck mit flackernder Kerze unten rechts in der Ecke,
  von einer Woche vor bis eine Woche nach Ostersonntag ein Osterei (`anlaesse.schmuck()`).
- Er erscheint nicht auf jeder Seite, sondern zufällig auf etwa jeder vierten
  (`SCHMUCK_ANTEIL`), damit er überrascht und nicht stört. Der Kontext kommt aus
  `anlaesse.fuer_seite()` über den Kontextprozessor `tafel`; die Vorlage ist
  `includes/schmuck.html`, eingebunden in `base.html`.
- Ein Klick zeigt „Schöne Weihnachtszeit“ bzw. „Schöne Ostertage“; nach einigen Sekunden verblassen
  Gruß und Schmuck langsam. Reines CSS: ein unsichtbares Kästchen merkt sich den Klick, kein
  JavaScript. Mit der Tastatur erreichbar, bei „Bewegung reduzieren“ ohne Flackern, nie im Druck.
- Abschalten mit demselben Schalter wie die Überraschungen auf der Anmeldeseite
  (`AnmeldeEinstellungen.ueberraschungen`). `?schmuck=advent` bzw. `?schmuck=ostern` zeigt ihn
  zur Vorschau.

## Begründung

Ein kleiner Gruß zu den Festtagen macht die tägliche Arbeit freundlicher. Zufällig und klein in der
Ecke bleibt er eine Überraschung, verdeckt nichts Wichtiges und ist nach einem Klick verschwunden.

## Nachtrag: Häufigkeit einstellbar

Wie oft der Schmuck erscheint, stellt die Tafel jetzt selbst ein:
`AnmeldeEinstellungen.schmuck_prozent`, 1–100 %, Vorgabe 25. Das Feld steht neben dem Schalter für
die Überraschungen. `SCHMUCK_ANTEIL` bleibt nur, damit Tests einen festen Anteil setzen können.
