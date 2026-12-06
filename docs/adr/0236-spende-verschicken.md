# ADR 0236: Zuwendungsbestätigung zu einer Spende verschicken

## Problem

Wer eine Spende erfasst hatte und dem Spender die Zuwendungsbestätigung schicken wollte, musste
sie unter „Zuwendungsbestätigungen“ ausstellen, das PDF herunterladen und den Dank über die
Dankesbriefe bzw. Serienbriefe getrennt zusammenklicken. Was beim Spender ankommt, sah man vorher
nicht als Ganzes, und an der Spende stand nicht, ob und wie sie verschickt wurde.

## Entscheidung

- Ein Vorgang in drei Schritten von der Seite der Spende aus (Knopf „Zuwendungsbestätigung
  erstellen und verschicken“, Recht `spenden.bestaetigen`): ① Zusammenstellen (welche Spenden,
  Weg E-Mail oder Brief, Dankesbrief-Vorlage), ② Vorschau, ③ Ergebnis (verschickt, zum Drucken
  ausgestellt, abgebrochen, Mail gescheitert). Regeln nur in `apps/spenden/versand.py`, Ansichten
  in `views_versand.py`.
- Welche Spenden auf die Bestätigung kommen, entscheidet weiter nur
  `bestaetigung.offene_geldspenden()` (mehrere offene im Jahr = Sammelbestätigung).
- Die Vorschau stellt die Bestätigung in einer Transaktion aus, die danach zurückgerollt wird, und
  ohne die unterschriebene Ausfertigung zu speichern (`geld_ausstellen(…, ausfertigen=False)`,
  `bestaetigung.entwurf()`). So zeigt sie genau das spätere PDF samt Nummer, und Abbrechen lässt
  nichts zurück. Jede Seite erscheint als Bild (pypdfium2, PNG als data-URI); die Mail als
  `srcdoc` in einem `sandbox`-iframe. Vergrößern per Klick ohne JavaScript (Kästchen + `:has`).
- Der Dankesbrief kommt aus einer Serienbrief-Vorlage mit der Verwendung „Dank für eine
  Geldspende“ (`SPENDENDANK`, vorgewählt), bei Sachspenden „Dank für eine Sachspende“
  (`SPENDENDANK_SACH`, sonst die für Geldspenden; `versand.standard_vorlage(spende)`); per E-Mail
  ist er der gestaltete HTML-Text der Mail (Logo, Farbe der Tafel, Fußzeile –
  `gestaltung.mail_html()`), in der Vorschau nur für diese Mail änderbar (Betreff und Text,
  `versand.entwurf()`/`mail_inhalt(…, betreff, html)`), die Bestätigung hängt als PDF an, ein
  Dankes-PDF nie; zum Drucken stehen beide in einem PDF.
- An der Bestätigung wird festgehalten, wann, wie, an wen und von wem sie verschickt wurde
  (`versandt_am`, `versandt_weg`, `versandt_an`, `versandt_von`); mit Dankesbrief bekommen die
  Spenden `bedankt_am`. Scheitert die Mail, bleibt die Bestätigung ausgestellt, aber unverschickt.
- Senden ist in der Demo gesperrt (`nicht_in_demo`).

## Begründung

Ein durchgehender Weg mit „Weiter“ statt mehrerer Seiten, und man sieht vor dem Verschicken genau,
was der Spender bekommt. Nummern werden nicht durch bloßes Ansehen verbraucht. Die Regeln für
Bestätigungen und Dankesbriefe bleiben an ihrer bisherigen Stelle; der Vorgang setzt sie nur
zusammen.
