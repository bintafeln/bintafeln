# ADR 0259: Kontoumsätze direkt von der Umsatzseite abrufen

## Problem

„Abrufen: …“ auf den Kontoumsätzen führte immer erst auf die Seite des Bankzugangs; dort musste man
den Abruf noch einmal starten. Ob der letzte Abruf geklappt hat und wann er war, sah man auf den
Kontoumsätzen nicht.

## Entscheidung

- Der Knopf startet den Abruf sofort (`bank:schnell_abrufen`, htmx), wenn der Zugang eingerichtet
  ist und die PIN gespeichert (oder PayPal). Daneben läuft ein kleiner Balken; `bank:schnell_stand`
  fragt alle zwei Sekunden `ablauf.fortschreiben()`.
- Eingelesen → die Seite lädt neu (`HX-Refresh`). Freigabe in der Banking-App nötig, Fehler,
  fehlende PIN oder eine liegengebliebene Meldung → weiter zur Seite des Bankzugangs
  (`HX-Redirect`), die alles Nötige zeigt. Abgebrochen gilt nicht als Fehler.
- Farbe des Knopfs nach dem letzten beendeten Abruf: grün eingelesen, rot fehlgeschlagen oder
  Freigabe nötig.
- Kontokarten: Uhrzeit des letzten erfolgreichen Abrufs (`Abruf.beendet_am`) hinter „laut Bank am …“,
  wenn es derselbe Tag ist, sonst als Zeile „zuletzt abgerufen am …“ (`konten.Stand.abgerufen`).

## Begründung

Der Abruf mit gespeicherter PIN braucht keine Eingabe; die Seite des Bankzugangs ist nur nötig, wenn
etwas zu tun ist. Keine neue Logik zum Abruf selbst: dieselben Funktionen wie auf der Zugangsseite.
