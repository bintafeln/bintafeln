# ADR 0278: Spender per E-Mail um ihre Anschrift bitten

## Problem

Eine Zuwendungsbestätigung gibt es nur mit vollständiger Anschrift (ADR 0265). Viele Spender
überweisen aber ohne Anschrift und schreiben höchstens eine E-Mail-Adresse in den
Verwendungszweck. Die Tafel musste jeden einzeln von Hand anschreiben.

## Entscheidung

- **Wer:** `apps/spenden/anschrift.py`, `betroffene(jahr)` – Spender mit offenen Geldspenden im
  Jahr und ohne vollständige Anschrift, also genau die, denen deshalb eine Bestätigung fehlt.
- **Mail:** aus der Serienbrief-Vorlage mit der neuen Verwendung „Bitte um die Anschrift“
  (`serienbriefe.models.ANSCHRIFT`); eine fertige Vorlage legt die Migration an, wenn noch keine
  dafür gekennzeichnet ist. Gesendet wird nur an Angehakte und nur nach der Vorschau
  (`views_anschrift.py`), über `apps.core.mail.senden()` mit der Art „Spenden“.
- **Vermerk:** Jede Bitte steht als `AnschriftAnfrage` (Adresse, Zeit, an, von) am Spender; die
  Liste zeigt die letzte und hakt schon Gefragte nicht mehr vor. Sie steht in der Auskunft.
- **E-Mail-Adresse aus dem Zweck:** nur ein Vorschlag (`email_im_zweck()`, bei mehreren
  verschiedenen keiner). Eingetragen wird sie erst mit „übernehmen“ und nur mit dem Recht
  `adressen.bearbeiten`; eine vorhandene Adresse wird nie überschrieben.
- **Antwort:** kommt als gewöhnliche Mail. bintafeln liest keine Antworten; die Anschrift trägt
  die Tafel im Adressbuch ein.
- **Recht:** `spenden.bestaetigen`, wie das Ausstellen der Bestätigungen.

## Begründung

Die Bitte gehört zu den Zuwendungsbestätigungen, weil dort schon gezählt wird, wem die Anschrift
fehlt. Eine eigene Vorlage mit fester Verwendung hält den Text änderbar, ohne dass er im Code
steht. Antworten automatisch zu lesen hieße, das Postfach der Tafel abzurufen und freien Text als
Anschrift zu deuten – das bleibt bewusst Handarbeit.
