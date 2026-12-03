# ADR 0125: Wer bekommt welche Mail – eine zentrale Seite

## Problem

Wer eine Mail des Programms bekommt, war über das Programm verstreut und teils gar nicht
einstellbar: Korrekturwünsche vom Einlass und Sicherheitsupdates gingen immer an alle Konten mit
dem passenden Recht (also z. B. an jeden Admin), die Empfänger für neue Anträge standen in den
Antrags-Einstellungen, die für Ausfälle im Fahrdienst in den Fahrdienst-Einstellungen. Eine
Übersicht, welche Mails es überhaupt gibt, wann sie kommen und an wen, fehlte.

## Entscheidung

- **Eine Seite** „Einstellungen → Systemsteuerung → Mail-Empfänger“ (`core:mail_empfaenger`, Recht
  `einstellungen.mail`) zeigt jede Mail mit Anlass und Empfängern.
- **Benachrichtigungen an Mitarbeitende** beschreibt weiter `benachrichtigung.Art`, jetzt mit
  `wann` und `an`. Geht eine Mail an eine Gruppe, trägt die Art eine `Empfaengerwahl`
  (`berechtigte()`, `leer`): Die Tafel wählt auf der Seite die Personen aus den Berechtigten.
  Die Auswahl liegt in `MailEmpfaenger` (je Art die Konten).
- **Ohne Auswahl gilt die bisherige Vorgabe** – bei Korrekturwunsch, Sicherheitsupdate und
  Fahrdienst alle mit dem Recht, beim neuen Antrag niemand. Bestehende Installationen verhalten
  sich nach dem Update unverändert.
- **Bestehende Auswahlfelder ziehen nicht um:** `AntragEinstellungen.benachrichtigen` und
  `FahrdienstEinstellungen.benachrichtigen` bleiben, wo sie sind (`Empfaengerwahl.lesen` und
  `.speichern`); nur die Bedienung wandert auf die zentrale Seite. So braucht es keine
  Datenmigration, und eine ältere Version findet die Auswahl nach einem Zurückgehen wieder.
- **Eine Auswahl je Mail, ohne Häkchen niemand:** Im Auswahlmenü steht „Wie vorgesehen“
  (`MailEmpfaenger.vorgabe`, Vorgabe an) für die üblichen Empfänger, darunter die einzelnen
  Personen. Die Mail geht an die Vereinigung; ist nichts angehakt, bekommt sie niemand. Ein
  zunächst gebauter Extra-Haken „Niemand bekommt diese Mail“ neben einer Auswahl, die leer
  „alle“ bedeutete, war missverständlich und ist entfallen; die Migration `core/0033` übernimmt
  den bisherigen Stand (niemand bleibt niemand, ausgewählte Personen bleiben die einzigen).
- **Niemand fällt still weg:** Gesperrte Konten und Konten ohne das Recht bekommen nichts mehr.
  Bleibt bei der zentralen Auswahl so niemand übrig, geht die Mail wieder an alle Berechtigten.
- **Alle übrigen Mails** (an Kunden, Spender, einzelne Personen) stehen als `Mail` in
  `apps/core/mailuebersicht.py`, die der Module in `Modul.mails`. Sie werden nur erklärt und
  verlinken dorthin, wo Texte und Einstellungen stehen.
- **Vorgabe im Einzelfall** (`Empfaengerwahl.fest=False`): Bei Dienstplan (Teamleitung des
  betroffenen Tages), „wieder gesund“ und Tickets (Zuständige der Kategorie) hängt die Vorgabe
  vom Vorgang ab. Die auslösende Stelle übergibt sie an `benachrichtigung.an(kennung, vorgabe)`;
  die Seite entscheidet, ob sie gilt („Wie vorgesehen“) und wer zusätzlich dazukommt. Die Antwort zu einem
  Ticket geht an die meldende Person und lässt sich nur abstellen (`berechtigte=None`).
- **Nicht zentralisiert:** die persönliche Häufigkeit (sofort, gesammelt, nie) unter „Mein
  Konto“ (ADR 0086).

## Begründung

Die Frage „Wer bekommt das?“ soll eine Tafel an einer Stelle beantworten und ändern können, ohne
jedes Modul zu kennen. Die Auswahl auf Berechtigte zu beschränken verhindert, dass jemand Mails
über Dinge bekommt, die er im Programm nicht sehen darf. Dass die Mail bei ungültiger Auswahl
wieder an alle geht, ist die sichere Richtung: lieber eine Mail zu viel als ein Korrekturwunsch
oder Sicherheitsupdate, von dem niemand erfährt.
