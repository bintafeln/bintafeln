# 0219 – Batteriewarnung mit Eule

## Problem

Die Seite „Batterien“ (Modul Gebäude) zeigt den Ladestand, aber nur, wer sie öffnet, sieht eine
fast leere Batterie. Fällt ein Thermostat oder Fensterkontakt aus, merkt das oft niemand. Wer
zuständig ist, soll von selbst erinnert werden – auch, wenn eine schwache Batterie danach ganz
verstummt, und so lange, bis sie gewechselt ist.

## Entscheidung

- Grenze und Ruhe stehen in `GebaeudeEinstellungen` (`warnen_unter`, Vorgabe 20 %, weil Home Assistant meist nur 10er-Schritte meldet, 0 = aus;
  `erinnern_nach`, Vorgabe 3 Tage), einstellbar auf der Seite „Home Assistant und Geräte“.
- Nach jeder Meldung merkt sich `ablauf.batterien_pruefen()` je Batterie, seit wann sie unter der
  Grenze liegt (`Geraet.batterie_tief_seit`). Liefert sie danach keine Zahl mehr, bleibt das
  stehen; liegt sie wieder darüber, ist es vergessen – samt aller Ruhe.
- `ablauf.batterie_warnungen()` kennt zwei Arten: „tief“ (unter der Grenze) und „stumm“ (war
  darunter, meldet jetzt keinen Wert). Nur Batterien, die auf der Seite stehen.
- Neues Recht `gebaeude.batterie_warnung` („Batteriewarnungen bekommen“), anfangs nur beim Admin.
  Wer es hat, sieht über `Modul.kopfzeile` eine Eule mit der Zahl der Warnungen; ein Klick klappt
  einen Brief mit Batterie, Raum und Prozent auf. Sie bleibt, bis „Gelesen“ bestätigt ist.
- „Gelesen“ legt je Person, Batterie und Art eine `BatterieRuhe` bis jetzt + `erinnern_nach`
  Tage an. Weil die Arten getrennt sind, kommt eine verstummte Batterie sofort, auch während
  der Ruhe nach „tief“. Abgelaufene Ruhe räumt `ablauf.fristen()` weg; sie ist nicht Teil der
  Datensicherung.
- Auf der Seite „Batterien“ steht oben ein roter Hinweis mit allen Warnungen; die Kacheln unter
  der Grenze bekommen die Stufe „kritisch“ (dunkelrot mit Rahmen).
- Zur Eule eine Push-Nachricht über `apps/core/push.py` (`ablauf.batterie_push()` nach jeder
  Meldung): je Person und Warnung einmal (`BatteriePush`), nach „Gelesen“ fällt der Eintrag weg,
  sodass nach der Ruhe wieder eine kommt. Keine Mail. Nicht die Eulenpost (ADR 0142) – die gilt je
  Ausgabestelle, die Batteriewarnung je Person.

## Begründung

Eine Eule in der Kopfzeile sieht man auf jeder Seite, ohne dass Mails das Postfach füllen. Die
Ruhe je Person verhindert, dass dieselbe Warnung bei jedem Seitenwechsel stört, und die
Wiederholung sorgt dafür, dass eine schwache Batterie nicht vergessen wird. Dass „stumm“ eigens
warnt, deckt den häufigsten Fall ab: Die Batterie ist inzwischen ganz leer.
