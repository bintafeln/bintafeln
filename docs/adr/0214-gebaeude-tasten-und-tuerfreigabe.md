# 0214 – Gebäude: Tasten (Schranke, Tor) und Rufnummern der Türfreigabe

## Problem

Zwei Dinge am Gebäude ließen sich aus bintafeln nicht erledigen, obwohl Home Assistant sie kann:

- Eine Schranke oder ein Tor öffnen. In Home Assistant ist das eine **Taste** (`button`), kein
  Schalter mit An und Aus.
- Die Rufnummern pflegen, bei deren Anruf eine Türfreigabe öffnet. Eine Tafel hat dafür eine eigene
  Integration in Home Assistant: zwei Textfelder (Nummer, Name), zwei Tasten (speichern, entfernen),
  eine Auswahl mit den gespeicherten Nummern („Nummer - Name“) und zur Anzeige Schalter, Zielnummer
  und Status. Wer Nummern ändern soll, braucht bisher einen Zugang zu Home Assistant.

## Entscheidung

**Tasten**

- Neue Art `TASTE` für Kennungen aus dem Bereich `button`; einzige Aktion „Drücken“ (`button.press`),
  mit Rückfrage. Auf der Übersicht in der Gruppe „Schranke und Tore“.
- Drücken darf, wer die Seite ganz sehen darf (`gebaeude.sehen`) – kein eigenes Recht und nicht
  `gebaeude.schalten`. „Schaltbar“ muss wie bei allen Geräten angehakt sein.

**Türfreigabe**

- bintafeln kennt keine festen Kennungen. Die Tafel ordnet auf der Einrichten-Seite acht Aufgaben
  je einem gemeldeten Gerät zu (`GebaeudeEinstellungen.tuer_*`, Auswahl nach Bereich der Kennung).
  Erst mit den fünf nötigen gibt es Seite und Menüeintrag „Rufnummern der Türfreigabe“.
- Die Liste führt Home Assistant. Es meldet die Einträge der Auswahl mit (`optionen`, nur als Liste
  aus kurzen Texten); bintafeln zeigt sie und zerlegt sie am ersten „ - “.
- Hinzufügen und Entfernen sind Folgen von Aufträgen, zusammen angelegt (eine Transaktion), damit
  Home Assistant sie beim selben Melden und in dieser Reihenfolge abholt: Nummer setzen, Name
  setzen, „speichern“ drücken – bzw. Eintrag wählen, „entfernen“ drücken. Entfernt wird nur, was
  Home Assistant zuletzt als Eintrag gemeldet hat.
- Diese Aufträge (`Auftrag.tuer`) gehen nur an die zugeordneten Geräte, auch wenn sie weder gezeigt
  werden noch „schaltbar“ sind, und stehen nicht in der Liste „Was geschaltet wurde“.
- Sehen und ändern darf nur, wer `gebaeude.einrichten` hat: Wer eine Rufnummer einträgt, vergibt
  dauerhaft Zutritt zum Gelände.
- Die Schutzbedingung in Home Assistant (Nachtrag zu ADR 0212) erlaubt dafür `button.press` nur auf
  `button.…`, `text.set_value` nur auf `text.…` und `select.select_option` nur auf `select.…` –
  jeweils nur für Kennungen aus der Geräteliste.

## Begründung

- Die Schranke soll öffnen können, wer ohnehin sieht, was im Gebäude los ist; ein weiteres Recht
  wäre für die Tafeln nur eine weitere Stelle, an der etwas nicht eingestellt ist.
- Feste Kennungen einer einzelnen Integration gehören nicht in den Code (keine festen Werte). Mit
  der Zuordnung funktioniert jede Türfreigabe, die diese Bausteine hat – und ohne Zuordnung ist
  von alledem nichts zu sehen.
- bintafeln ruft Home Assistant weiterhin nie auf. Deshalb wirkt jede Änderung erst beim nächsten
  Melden, und die Seite zeigt so lange „Wartet auf Home Assistant“.

## Datenschutz

Rufnummern und Namen sind Personendaten. Sie liegen in Home Assistant und – weil es die Liste alle
30 Sekunden meldet – als Kopie in bintafeln (`Geraet.werte`), also auch in der Datensicherung. Die
Aufträge enthalten Nummer und Name (`Auftrag.daten`) und stehen damit im Änderungsprotokoll; der
Text des Auftrags nennt nur die letzten vier Ziffern. Aufträge werden nach 90 Tagen gelöscht
(ADR 0212). In die Auskunft nach Art. 15 gehen die Rufnummern nicht ein: Sie gehören zu keinem
Konto, keiner Adresse und keinem Kunden.

## Folgen

Wer Home Assistant schon verbunden hat, lädt die Konfiguration neu herunter. Mit der alten Fassung
führt Home Assistant Tasten und Türfreigabe nicht aus; die Aufträge verfallen nach zehn Minuten.
