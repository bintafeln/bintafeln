# ADR 0210: Barkasse – Kategorie als Vorgabe, Namen aus dem Adressbuch

## Problem

In der Barkasse ist ein großer Teil der Buchungen von derselben Art (bei einer Tafel: Fahrgeld),
und die Namen bei „Von / An“ stehen meist schon im Adressbuch. Beides musste bei jeder Buchung
von Hand gewählt bzw. ausgeschrieben werden.

## Entscheidung

- Jedes Konto ohne Bank hat eine **Kategorie neuer Buchungen** (`Bankkonto.standard_kategorie`,
  einstellbar unter „Bestand und Kassensturz“). Sie ist beim Eintragen vorgewählt; jede Buchung
  kann eine andere bekommen. Welche Kategorie das ist, entscheidet die Tafel – nichts davon steht
  fest im Code.
- Die Migration legt die Kategorie „Fahrgeld“ an (wie die übrigen Vorgaben der Kategorienliste),
  trägt sie bei vorhandenen Konten ohne Bank als Vorgabe ein und ordnet Buchungen mit „Fahrgeld“
  im Verwendungszweck ein – nur solche ohne Kategorie, nie eine Spende.
- „Von / An“ schlägt ab drei Buchstaben Namen aus dem Adressbuch vor (`views.kasse_namen`, über
  htmx in eine Auswahlliste des Feldes; Suche wie bei den Spenden, `spenden.nach_namen()`).
  Vorschläge bekommt nur, wer das Adressbuch sehen darf. Gespeichert wird weiter der Name als
  Text; ein Name, der nicht im Adressbuch steht, bleibt möglich.

## Begründung

Eine Vorgabe je Konto statt einer festen Regel, weil andere Tafeln andere Schwerpunkte haben. Eine
Auswahlliste am Textfeld statt eines Pflichtverweises aufs Adressbuch, weil in der Kasse auch
Leute und Läden vorkommen, die niemand als Adresse führen will.
