# 0216 – Hauptbereich „Post“ und Antworten auf die Post der Verwaltung

## Problem

Die Post zwischen Verwaltung und Ausgabestellen lag an drei Stellen: Schreiben unter den
Einstellungen der Ausgabe, das Postfach unter „Ausgabestelle“, und was die Ausgabestellen
schrieben, unter den Nachrichten zu Kunden in einem Reiter, der nur erschien, solange etwas offen
war. Auf eine Post der Verwaltung ließ sich nicht antworten; wer es über „Nachricht an die
Verwaltung“ tat, schrieb eine neue Nachricht ohne Bezug zur Post. Die Verwaltung fand Antworten
im Nachhinein am ehesten in der E-Mail.

## Entscheidung

- Eigener Hauptbereich **„Post“** im Menü, nach „Anträge und Warteliste“. Für die Verwaltung
  (Recht `kunden.nachrichten`): „Posteingang“ und „Post an Ausgabestellen“; für die Ausgabestelle
  (Recht `einlass.nutzen`): „Post der Verwaltung“ und „Nachricht an die Verwaltung“. Keine dieser
  Seiten steht noch an anderer Stelle im Menü.
- **Antworten an der Post:** Unter jeder Post im Postfach und im Hinweis der Eule (wichtige Post)
  steht „✉ Antwort an die Verwaltung“. Die Antwort ist eine `StellenNachricht` mit dem neuen Bezug
  `rundschreiben` (`eulenpost.antworten()`); sie geht wie jede Nachricht an die Verwaltung auch per
  E-Mail (Benachrichtigung `nachricht_verwaltung`, unverändert). Wer antwortet, hat gelesen.
- **Posteingang** (`views_post.eingang`): alle `StellenNachricht` – Antworten auf Post und
  Nachrichten ohne Kunden –, offene oben, erledigte darunter. Die Verwaltung antwortet dort
  zurück. Die Antworten stehen außerdem unter der gesendeten Post, bei der Ausgabestelle unter
  der Post im Postfach (nur die eigenen).
- Der Reiter „ohne Kunde“ auf „Kunden → Nachrichten der Ausgabestellen“ entfällt; die Seite zeigt
  nur noch Nachrichten zu Kunden. Alte Links aus Mails führen in den Posteingang.

## Begründung

Ein Ort für alles, was mit Post zu tun hat, und ein Bezug zwischen Post und Antwort – so lässt
sich später nachlesen, wer worauf was geantwortet hat, ohne im E-Mail-Postfach zu suchen. Die
Antwort bleibt eine `StellenNachricht`: Mail, Rückantwort, Lesestand, Löschfrist (90 Tage nach dem
Erledigen) und Auskunft gelten ohne neue Regeln. Wird die Post gelöscht, bleibt die Antwort ohne
Bezug im Posteingang stehen (`SET_NULL`). Nachrichten zu einem Kunden bleiben bei „Kunden“, weil
sie zur Arbeit am Kundenstamm gehören (Ausweise verlängern, drucken).
