# 0217 – Rollen „Ausgabestelle“ und „Verteilung“ statt „Ausgabe“

## Problem

Die mitgelieferte Rolle „Ausgabe“ meinte zweierlei: die Konten der Ausgabestellen (die Tablets am
Einlass, mit Einlass, Kasse und Kundenliste) und die Menschen, die Lebensmittel verteilen und im
Dienstplan stehen. Wer nur verteilt, hatte damit dieselben Rechte wie das Tablet am Einlass, und
unter „Rollen und Rechte“ ließ sich beides nicht getrennt einstellen.

## Entscheidung

- Zwei Rollen: **„Ausgabestelle“** (`rollen.AUSGABESTELLE`) für die Konten der Ausgabestellen und
  alle, die am Einlass arbeiten – mit den bisherigen Rechten der Rolle „Ausgabe“. **„Verteilung“**
  (`rollen.VERTEILUNG`) für die Menschen, die verteilen; Vorgabe nur „Dienstplan sehen“.
- Bestehende Installationen (Migration `konten/0051`): Die Rolle „Ausgabe“ wird in „Verteilung“
  umbenannt und behält ihre Personen. „Ausgabestelle“ entsteht als Kopie mit allen Rechten, die
  „Ausgabe“ bei dieser Tafel hatte; die Konten der Ausgabestellen wechseln dorthin. „Verteilung“
  gibt die Rechte für Einlass, Kasse, Kundenkonto, Korrekturwünsche, Sonderaktionen, Kunden,
  Aufruf, Abrechnung, Angebote und Listen ab. Gelöscht wird nichts; die Migration ist umkehrbar.
- Neue Konten der Ausgabestellen bekommen „Ausgabestelle“. Der Dienstplan teilt ohne eigene
  Auswahl die Rolle „Verteilung“ ein; eine gespeicherte Auswahl „Ausgabe“ wird umbenannt.
- Der Dienstplan heißt „Dienstplan der Verteilung“ (Menü „Dienstpläne → Verteilung“). Alles, was
  die Ausgabestellen betrifft, behält seinen Namen: „Einstellungen → Ausgabe“, Ausgabetag,
  Zusätzliche Ausgabe.

## Begründung

Wer verteilt, braucht keine Kundendaten; das ist Datensparsamkeit durch die Rolle statt durch
Vertrauen. Die Kopie der Rechte stellt sicher, dass an den Ausgabestellen nach dem Update alles
geht wie vorher. Wer bisher mit der Rolle „Ausgabe“ persönlich am Einlass gearbeitet hat (ohne
das Konto der Ausgabestelle), braucht zusätzlich die Rolle „Ausgabestelle“ – das entscheidet die
Tafel je Person und ist so gewollt.
