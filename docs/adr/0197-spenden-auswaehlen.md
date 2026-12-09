# ADR 0197: Viele Spenden auf einmal auswählen

## Problem

Viele Eingänge tragen „Spende“ im Verwendungszweck und sind damit sicher eine Spende, gelten aber
nicht als eindeutig (ADR 0194), weil der Spender nicht feststeht – meist, weil er noch nicht im
Adressbuch steht oder der Name auf mehrere Adressen passt. Jeden einzeln über „Als Spende“ zu
übernehmen ist bei Hunderten Eingängen zu mühsam.

## Entscheidung

- Seite „Spenden auswählen“ (`bank:spenden_auswaehlen`, Knopf oben unter „Verein → Finanzen →
  Kontoumsätze“, Recht `spenden.erfassen`): alle offenen Eingänge mit „Spende“ im
  Verwendungszweck, ohne Sammellastschriften, 100 je Seite, je Zeile ein Haken und ein
  Auswahlmenü für den Spender (Vorschläge aus `spenden.vorschlaege()` und „Neu anlegen“).
- Vorbelegung (`apps/bank/auswahl.py`): eindeutig → dieser Spender, angehakt; kein Vorschlag →
  „Neu anlegen“ (Name laut Bank, Anschrift aus dem Verwendungszweck), angehakt; genau ein
  Vorschlag ohne Bedenken → angehakt; mehrere Vorschläge oder Bedenken → erster Vorschlag, nicht
  angehakt.
- Übernehmen: gibt es genau eine gleiche Spende, wird zugeordnet (nie doppelt), bei mehreren wird
  ausgelassen. Neue Adressen nur mit dem Recht `adressen.bearbeiten`.
- `spenden.namensteile()` liest „NACHNAME, VORNAME“ (Schreibweise vieler Banken) richtig herum.

## Begründung

„Spende“ im Verwendungszweck macht die Spende sicher (Vorgabe der Tafel); offen ist nur, wer sie
gegeben hat. Die Vorbelegung nimmt die Arbeit ab, die Haken lassen jede Zeile prüfen, und jede
Übernahme lässt sich über „Zuordnung ändern“ zurücknehmen.

## Nachtrag: angehakte Umsätze (Dezember 2026)

Unter der Liste der Kontoumsätze bringt „Angehakte als Spenden übernehmen …“
(`views.angehakte_als_spenden`) die angehakten Eingänge auf dieselbe Seite, auch ohne „Spende“ im
Zweck. Die Auswahl kommt in die Sitzung, die Seite zeigt sie mit `?angehakt=1`
(`auswahl.angehakte()`, `zeilen(..., nur=…)`): nur offene Eingänge, keine Ausgaben, keine
Umbuchungen. Vorwahl und Haken wie oben – entschieden wird auf der Seite, nie ungesehen.
