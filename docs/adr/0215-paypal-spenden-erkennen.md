# 0215 – PayPal: Spenden erkennen und Gegenbuchungen aussortieren

## Problem

Die Regeln für „eindeutige Spenden“ (ADR 0194) stützen sich auf die IBAN und auf das Wort „Spende“
im Verwendungszweck. Bei PayPal gibt es keine IBAN, und im Text steht selten „Spende“ – obwohl
dort fast jeder Eingang eine ist. PayPal-Eingänge wurden deshalb gar nicht erst geprüft und mussten
alle einzeln übernommen werden.

Dazu kommt Lärm: Zu vielen Zahlungen der Tafel mit PayPal steht neben der Zahlung ein Eingang in
derselben Höhe – auch wenn Guthaben da ist –, mit fast demselben Text oder ganz ohne Namen und
Text (nur die PayPal-Nummer). Er stand als offener Eingang da, als käme eine Spende in Frage.

## Entscheidung

**Wer es ist** – bei Eingängen ohne IBAN zusätzlich über die E-Mail-Adresse, die der
Zahlungsdienst mitliefert (`Umsatz.email`, ADR 0207): Sie steht bei genau einer Adresse im
Adressbuch, oder von ihr wurde schon eine Zahlung als Spende übernommen. Mehrere Adressen dazu:
nicht eindeutig. Ohne Treffer gilt wie bisher der Name, wenn er auf genau eine Adresse passt.

**Ob es eine Spende ist** – unverändert: „Spende“ steht im Verwendungszweck, oder die Adresse hat
schon gespendet. Neu ist nur, dass offene PayPal-Eingänge überhaupt geprüft werden und der Hinweis
„vermutlich Spende“ auch über die E-Mail-Adresse kommt. Wurde bei einer E-Mail-Adresse schon einmal
„keine Spende“ gewählt, ist ein weiterer Eingang ohne das Wort nicht eindeutig.

**Gegenbuchungen** – `apps/bank/ausgleich.py` nimmt nach jedem Abruf offene PayPal-Eingänge aus
den offenen, zu denen es eine Zahlung mit gleichem Betrag (umgekehrtes Vorzeichen), höchstens drei
Tagen Abstand und gleich beginnendem Verwendungszweck gibt (die PayPal-Nummer am Ende zählt nicht).
Ein Eingang ganz ohne Namen und Text (nur „PayPal <Nummer>“) braucht keinen gleichen Text – eine
Zahlung von außen hat immer einen Namen.
Sie werden Umbuchung (`umbuchung`, `ausgleich`) mit dem Stand „keine Spende“: nie Spende, in
keiner Summe, für den Kontostand weiter da. Nie bei „Spende“ im Text, nie nach einer Entscheidung
von Hand; jede Zahlung gleicht höchstens ein Eingang aus. Über die Ändern-Seite lässt es sich
zurücknehmen und kommt dann nicht wieder.

## Begründung

- Die E-Mail-Adresse ist bei PayPal das, was bei der Bank die IBAN ist: Sie gehört zur zahlenden
  Person und bleibt gleich. Wie bei der IBAN genügt sie allein nicht – es muss feststehen, dass die
  Person spendet.
- Unbekannte Personen bleiben eine Entscheidung von Hand. „Bei PayPal ist fast alles eine Spende“
  als Regel hätte Erstattungen und Zahlungen Dritter zu Spenden gemacht.
- Die Gegenbuchung wird nicht gelöscht: Mit ihr und der Zahlung zusammen stimmt der Kontostand.

## Die Abbuchung auf dem Bankkonto

Auf dem Bankkonto steht derselbe Betrag als Abbuchung durch PayPal. Die Ausgabe ist die Zahlung im
PayPal-Konto; die Abbuchung ist Geld zwischen zwei eigenen Konten. `ausgleich.bankseite()`
kennzeichnet sie nach jedem Abruf ebenfalls als Umbuchung (`ausgleich`, `umbuchung`), sonst zählte
dieselbe Ausgabe zweimal: „PayPal“ im Auftraggeber oder Verwendungszweck und eine PayPal-Buchung
über denselben Betrag in den sieben Tagen davor (bis einen Tag danach); je Zahlung eine Abbuchung.
Eine schon gesetzte Kategorie bleibt, zählt aber nicht mehr mit. Ohne angeschlossenes PayPal-Konto
geschieht nichts – dann ist die Abbuchung die einzige Spur der Ausgabe.

`Umsatz.ausgleich` kennt drei Werte: leer (nicht beurteilt), Ja (erkannt) und Nein (von Hand
zurückgenommen – wird nicht wieder erkannt).

## Grenzen

Überweisungen von PayPal aufs Bankkonto (Guthaben auszahlen) behandelt diese Entscheidung nicht.

## Nachtrag: Zahler ohne E-Mail-Adresse

Eingänge, die vor der Übernahme der E-Mail-Adresse abgerufen wurden, haben keine. Dort blieb nur
der Name, und der passt bei der Suche im Adressbuch oft auch auf eine zweite Adresse – derselbe
Spender musste jedes Mal neu ausgewählt werden. Deshalb lernt bintafeln bei Eingängen ohne IBAN
auch über den Namen (`spenden.frueher_unter_namen()`): Wurden frühere Eingänge unter genau diesem
Namen immer derselben Adresse zugeordnet, steht fest, wer es ist. Bei mehreren Adressen oder einem
„keine Spende“ unter diesem Namen bleibt es eine Entscheidung von Hand. Auf der Seite „Als Spende“
ist die so gefundene Adresse vorgewählt.

## Nachtrag: Gegenbuchung bei der Zahlung, keine Warnung, Buchungsart

Die erkannten Gegenbuchungen standen als eigene Zeilen in der Liste und galten seit ADR 0246 als
„Umbuchung ohne Gegenbuchung“ – bei jeder PayPal-Zahlung eine Warnung, die nichts zu klären hat.

- `Umsatz.ausgleich_zu` verweist auf die Zahlung; die Liste zeigt die Gegenbuchung dort („von PayPal
  ausgeglichen“), wie die Gebühr. Einzeln über den Filter „PayPal-Gegenbuchungen“ (`ausgleich.FILTER`),
  beim Suchen und bei „nur Eingänge“. Für den Kontostand bleibt die Buchung bestehen; gelöscht wird nichts.
- `umbuchungen.ohne_gegenbuchung_q()` lässt alles mit `ausgleich = Ja` aus. Abbuchung auf dem Bankkonto
  und Eingang bei PayPal verknüpft `ausgleich._bank_verbinden()` als Gegenbuchungen.
- Der Dienst liefert die Buchungsart von PayPal mit (`art`, gespeichert in `Umsatz.buchungsart`);
  `ausgleich.art_text()` nennt die Gruppe im Klartext, das Kürzel steht immer dabei. So lässt sich
  künftig sagen, was PayPal mit dem Eingang meint. Für früher Abgerufenes fehlt die Angabe, bis der
  Zeitraum noch einmal abgerufen wird.
- Schon erkannte Gegenbuchungen verknüpft die Migration `bank/0038` mit ihrer Zahlung.
- Nachtrag: Gegenbuchung und Zahlung gehören auch zusammen, wenn die Texte nicht gleich anfangen
  (`ausgleich.gehoert_zu()`): PayPal nennt die Zahlung als Bezug (`angaben.bezug`), beide tragen
  dieselbe Rechnungsnummer (`angaben.rechnung`), oder – für früher Abgerufenes ohne diese Angaben –
  der Eingang hat keinen Namen und jeder Teil seines Textes steht auch bei der Zahlung. Anlass: Die
  Gegenbuchung trug nur eine fünfstellige Rechnungsnummer, die Zahlung begann mit der Mitteilung
  des Händlers; der Vergleich „gleicher Anfang, mindestens sechs Zeichen“ fand sie nicht. Betrag
  und höchstens drei Tage Abstand bleiben Bedingung. Was PayPal selbst zusammen nennt, geht vor dem,
  was nur nach Text passt. An der Gegenbuchung stehen Name und Text ihrer Zahlung.
- Nachtrag: Reicht das Guthaben nur für einen Teil, ist die Gegenbuchung kleiner als die Zahlung
  (`ausgleich.teilweise()`): nur ein Eingang ohne Namen, nur bei genau einer größeren Zahlung in
  höchstens drei Tagen Abstand, zu der er nach `gehoert_zu()` gehört – ohne eigenen Text die einzige
  größere Zahlung desselben Tages. `gehoert_zu()` gilt überhaupt nur für Eingänge ohne Namen: Auch
  die Erstattung eines Händlers bezieht sich bei PayPal auf die Zahlung und bleibt eine Einnahme.
