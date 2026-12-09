# ADR 0266: Keine Bescheinigung gewünscht – Vermerk je Spende

## Problem

Manche Spender schreiben in den Verwendungszweck, dass sie keine Spendenbescheinigung möchten.
bintafeln zählte solche Spenden trotzdem als offen und nahm sie in Einzel- und Sammelbestätigungen auf.
Der Wunsch gilt oft nur für diese eine Zahlung, nicht für den Spender überhaupt. Am Text des
Verwendungszwecks allein lässt sich das nicht sicher erkennen.

## Entscheidung

- Neues Feld `Spende.ohne_bescheinigung`, gesetzt und zurückgenommen nur von Hand auf der Seite der
  Spende (Knopf „Keine Bescheinigung gewünscht“ / „Doch eine Bescheinigung ausstellen“, über
  `views.versand_vermerk`, Recht `spenden.erfassen`). Nicht bei schon bestätigten Spenden.
- `bestaetigung.offene_geldspenden()` lässt solche Spenden weg – damit auch Sammelbestätigung,
  `jahresliste()`, „Alle offenen ausstellen“ und die Bestätigungen zu Dankesbriefen.
  `sach_ausstellen()` und `versand.planen()` lehnen sie mit `bestaetigung.OHNE_BESCHEINIGUNG` ab.
- Ein Dankesbrief bleibt möglich (`dank.auswahl()` schließt nur „anderswo verschickt“ aus).
- Der Verwendungszweck wird nur als Hinweis gelesen: `Spende.KEINE_BESCHEINIGUNG_MUSTER`
  (`keine_bescheinigung_im_text`, `keine_bescheinigung_im_text_q()` über Zweck und Anmerkung) zeigt
  in der Spendenliste „Zweck: keine Bescheinigung?“ und speist den Filter „Zweck nennt: keine
  Bescheinigung“. Markiert wird nie automatisch.
- Spendenliste: Stand „Keine Bescheinigung gewünscht“, Filter `bescheinigung=unerwuenscht`; die
  Spenderübersicht der Zuwendungsbestätigungen zählt sie gesondert (`unerwuenscht`). Die Auskunft
  zum Spender nennt den Vermerk.

## Begründung

Ein Vermerk an der einzelnen Spende passt zum Wunsch des Spenders und zum bestehenden Vermerk
„schon verschickt (von Hand)“. Eine automatische Erkennung könnte Formulierungen wie „bitte keine
Bescheinigung vergessen“ falsch lesen; deshalb entscheidet ein Mensch, bintafeln hilft nur beim Finden.
