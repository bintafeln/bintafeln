# ADR 0194: Eindeutige Spenden gesammelt oder von selbst übernehmen

## Problem

Nach ADR 0188 wird jeder Kontoumsatz einzeln von einem Menschen zur Spende gemacht. Bei
regelmäßigen Spendern ist daran nichts zu entscheiden; hunderte solcher Klicks im Jahr sind
unnötige Arbeit und halten vom Blick auf die Zweifelsfälle ab.

## Entscheidung

- **Eindeutig** (`spenden.eindeutig()`) ist ein offener Eingang nur, wenn beides feststeht.
  - **Wer es ist:** Im Verwendungszweck steht eine Anschrift, an der genau eine Adresse mit
    passendem Namen wohnt (sie geht vor – dorthin soll die Bestätigung); oder die IBAN gehört zu
    genau einer Adresse (IBAN im Adressbuch, ADR 0190, oder frühere Zuordnungen von diesem Konto);
    oder der Name passt auf genau eine Adresse, die schon gespendet hat.
  - **Dass es eine Spende ist:** „Spende“ steht im Verwendungszweck (in jeder Schreibweise, auch
    „Spendenabo“), oder die Adresse hat schon einmal gespendet. Die IBAN allein genügt nicht: Eine
    Gutschrift von jemandem, an den die Tafel überwiesen hat, ist keine Spende.
  - **Nichts spricht dagegen:** keine ähnliche, noch nicht zugeordnete Spende; keine Anschrift im
    Verwendungszweck, zu der keine Adresse passt; keine Sammellastschrift (ADR 0192).
- **Lernen:** Jede Zuordnung merkt sich das Konto des Zahlers (über die zugeordneten Umsätze) –
  spätere Eingänge von dort sind eindeutig. Wurde von einem Konto schon etwas als „keine Spende“
  übergangen, wird dort ohne das Wort „Spende“ nachgefragt. Eine eigene Lerntabelle gibt es nicht.
- **Gesammelt:** Über der Liste der Kontoumsätze steht, wie viele solche Eingänge es gibt. Die
  Seite „Eindeutige Spenden übernehmen“ zeigt sie mit Spender; angehakte werden mit einem Knopf
  übernommen.
- **Von selbst:** Mit `BankEinstellungen.eindeutige_automatisch` (Vorgabe aus) werden genau diese
  Fälle nach jedem Abruf übernommen, eingetragen von „automatisch“.
- Jede Übernahme lässt sich über „Zuordnung ändern“ zurücknehmen (`spenden.loesen()`).

Das ändert ADR 0188 („nie automatisch“) für die eindeutigen Fälle und nur, wenn die Tafel es
einschaltet.

## Begründung

Die Regel ist bewusst eng: Sie stützt sich auf die Bankverbindung, nicht auf den Namen, und
verlangt eine frühere Spende. Alles, wobei ein Mensch etwas abwägen müsste, bleibt offen. So wird
die Routine erledigt, ohne dass falsche Spender – und damit falsche Zuwendungsbestätigungen –
entstehen.

## Nachtrag: Gründe anzeigen, vorhandene Spende zuordnen

In der Praxis galten viele Eingänge mit „Spende“ im Verwendungszweck nicht als eindeutig, ohne
dass man sah, warum. Häufigster Fall: Die Spende stand schon in der Spendenliste (aus WISO
MeinVerein eingelesen), und eine „ähnliche“ Spende schloss den Eingang aus. Deshalb:

- `spenden.pruefen_eindeutig()` liefert neben dem Spender den **Grund**, warum ein Eingang nicht
  eindeutig ist; die Liste der Kontoumsätze zeigt ihn bei jedem Eingang mit „vermutlich Spende“.
- Gibt es **genau eine** gleiche Spende (gleicher Spender und Betrag, höchstens `TAGE` entfernt,
  noch keinem Umsatz zugeordnet), ist der Eingang eindeutig: Er wird ihr zugeordnet, es entsteht
  keine zweite. Bei mehreren entscheidet weiter ein Mensch.
- Füllwörter der Banken („Eheleute“, „Herrn“, „Frau“, „und“) zählen beim Namensabgleich nicht;
  nennt der Umsatz zwei Personen und das Adressbuch nur eine (oder umgekehrt), gilt
  `nach_paar()` – aber nur bei genau einem Treffer.

## Nachtrag: Umbuchungen zwischen eigenen Konten

Eine Umbuchung von einem eigenen Konto der Tafel galt als eindeutige Spende, weil dieselbe IBAN im
Adressbuch bei einer Person stand, die schon gespendet hatte. Deshalb ist ein Eingang nie eine
Spende (nicht eindeutig, nicht „vermutlich Spende“, nicht in der Auswahl nach ADR 0197), wenn er
von einem Konto kommt, das bintafeln selbst abruft (`Bankkonto.iban`), oder der Auftraggeber der
Name der Tafel ist (`TafelEinstellungen.name`, `SpendenEinstellungen.koerperschaft`, ohne
Rechtsform). Von Hand lässt er sich weiter übernehmen.

## Nachtrag: „Spende“ und ein bekannter Name genügen

- Steht „Spende“ im Verwendungszweck und passt der Name auf genau eine Adresse, ist der Eingang
  eindeutig – auch wenn die Adresse noch nie gespendet hat (Vorgabe der Tafel). Ohne das Wort
  bleibt es bei „schon gespendet“.
- Die Prüfung für den Hinweis oben sieht alle Kandidaten an, nicht nur die 800 ältesten; vorher
  fehlte der Hinweis, solange unter den ältesten keine eindeutigen waren.
- „Spenden auswählen“ (ADR 0197) zeigt eindeutige Eingänge getrennt oben („Spender steht fest“)
  und fasst für die übrigen die Gründe zusammen.
