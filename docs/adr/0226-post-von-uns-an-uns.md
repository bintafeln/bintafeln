# ADR 0226: „Post von uns“ und „Post an uns“

## Problem

Unter „Post“ (ADR 0216) standen für die Verwaltung „Post an Ausgabestellen“ und „Post der
Verwaltung“ nebeneinander. Beide zeigen dieselbe Post: die eine als gesendet mit Lesestand, die
andere als Postfach der oben gewählten Ausgabestelle. Wer beides darf, las alles doppelt. Die
Namen sagten außerdem nicht, aus wessen Sicht die Post kommt oder geht. Filtern oder sortieren
ließ sich die Post nicht.

## Entscheidung

- Die Post an die Ausgabestellen hat **eine** Seite (`kunden:postfach`, `views_post.postfach`):
  - Mit dem Recht `kunden.nachrichten` heißt sie **„Post von uns“**. Oben steht „✉ Neue Post
    schreiben“, darunter alle gesendete Post mit Lesestand je Ausgabestelle und den Antworten.
    Ist oben im Menü eine Ausgabestelle gewählt, lässt sich Post an sie dort auch für sie als
    gelesen markieren und beantworten (`r.eigener`), so dass der Weg über die Eule bleibt.
  - Ohne dieses Recht heißt sie weiterhin „Post der Verwaltung“ und zeigt die Post an die eigene
    Ausgabestelle.
- Der Posteingang der Verwaltung heißt **„Post an uns“**. Die Adressen bleiben gleich;
  `post/schreiben/` leitet auf die eine Seite.
- **Filter und Sortierung** gibt es auf beiden Ansichten nur über `eulenpost.Filter`:
  - Stand: noch nicht gelesen, gelesen, mit Antwort, Antwort noch offen.
  - „Nur wichtige“ und Suche in Betreff, Text, Absender und Antworten.
  - Bei der Verwaltung zusätzlich die Ausgabestelle.
  - Sortierung: neueste zuerst, älteste zuerst, Betreff.
  - Angezeigt werden höchstens 100 Einträge.
- Das Menü zeigt der Verwaltung „Post an uns“ und „Post von uns“, einer Ausgabestelle „Post der
  Verwaltung“ und „Nachricht an die Verwaltung“.

## Begründung

„Von uns“ und „an uns“ beschreiben die Sicht der Verwaltung, die diese Seiten nutzt. Eine
Ausgabestelle schreibt die Verwaltung nicht an sich selbst, also bleibt dort der bekannte Name.
Die gesendete Post enthält schon alles, was das Postfach einer Stelle zeigt. Deshalb verliert die
Verwaltung nichts, wenn die zweite Seite wegfällt.
