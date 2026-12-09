# ADR 0265: Zuwendungsbestätigung und Dankesbrief nur mit vollständiger Anschrift

## Problem

In der Spendenliste stand der Knopf „Bescheinigung verschicken“ auch bei Spendern ohne Anschrift. Eine
Zuwendungsbestätigung darf aber nur an eine vollständige Anschrift gehen. Wer seine Anschrift erst später
mitteilt, soll trotzdem leicht zu finden sein. Der Knopf war außerdem zu auffällig und falsch benannt:
Zuerst wird erstellt, dann gedruckt oder gesendet.

## Entscheidung

- Vollständig ist eine Anschrift mit Name, Straße, Ort und PLZ; im Ausland genügt das Land statt der PLZ
  (`Adresse.anschrift_vollstaendig`, für Abfragen `adressen.models.vollstaendig_q()`).
- `bestaetigung.geld_ausstellen()` und `sach_ausstellen()` lehnen ohne sie ab (`anschrift_pruefen()`).
  `jahresliste()` – und damit „Alle offenen ausstellen“ – nimmt nur Spender mit vollständiger Anschrift;
  `ohne_anschrift()` zählt die übrigen für den Hinweis auf der Seite.
- `versand.planen()` nennt die fehlende Anschrift als Hindernis (`Plan.anschrift_fehlt`). Die Seite der Spende
  zeigt dann statt des Knopfs den Grund.
- Dankesbriefe (`dank.auswahl()`) gehen nur an Spender mit vollständiger Anschrift.
- In der Spendenliste und beim Spender im Adressbuch steht ein kleiner Link „Bescheinigung erstellen“ statt
  des Knopfs, ohne Anschrift „Anschrift fehlt“ (Link zur Adresse).
- Der Filter „Bescheinigung“ der Spendenliste trennt die offenen in „Anschrift vollständig“ und „Anschrift
  fehlt“. So erscheinen Spender, die ihre Anschrift nachgereicht haben, von selbst unter den bereiten.

## Begründung

Eine Bestätigung ohne Anschrift des Zuwendenden ist unvollständig. Die Sperre gehört deshalb in die Regeln
selbst, nicht nur in die Oberfläche, damit kein Weg – einzeln, gesammelt oder über den Dankesbrief – daran
vorbeiführt.
