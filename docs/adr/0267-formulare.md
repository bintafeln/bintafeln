# ADR 0267: Formulare zum Ausdrucken unter „Post und Formulare“

## Problem

Am Einlass und im Fahrdienst braucht man immer wieder dieselben Vordrucke, zuerst einen Zettel,
wenn jemand den Kundenausweis vergessen hat. Bisher lagen solche Vordrucke irgendwo auf einem
Rechner und waren nicht wiederzufinden. Serienbriefe standen unter „Verein“, obwohl sie Post sind.

## Entscheidung

- Der Hauptbereich „Post“ heißt jetzt „Post und Formulare“. Darunter stehen die Post an und von
  den Ausgabestellen, die Serienbriefe (bisher unter „Verein“) und der neue Abschnitt
  „Formulare“.
- Die Seite „Formulare“ (`apps/core/views_formulare.py`) zeigt alle Formulare aus
  `apps/core/formulare.py` (`FORMULARE`) mit Beschreibung und Knopf „Drucken“. Jedes Formular
  ist ein PDF, das bei jedem Aufruf frisch entsteht.
- Neues Recht `formulare.drucken` („Formulare ausdrucken“). Die mitgelieferten Rollen Büro,
  Ausgabestelle und Verteilung bekommen es (Datenmigration `konten/0058`), der Admin hat es
  ohnehin. Ein Formular kann zusätzlich ein eigenes Recht verlangen (`Formular.recht`).
- Erstes Formular „Karte vergessen“: drei gleiche Zettel auf einer A4-Seite zum Abschneiden, groß genug zum Hineinschreiben, mit
  Logo und Namen der Tafel und Feldern für Datum, Ausgabestelle, Kundennummer, Personen gesamt,
  davon Erwachsene, davon Kinder und Kürzel des Einlasses.

## Begründung

Ein fester Platz im Menü, den Ausgabestellen und Fahrdienst ohnehin sehen, macht die Vordrucke
auffindbar. Ein eigenes Recht hält die Seite von Konten fern, die sie nicht brauchen, und die
Tafel kann es weiteren Rollen (z. B. der Fahrdienstleitung) geben. Die Vordrucke entstehen wie
alle Ausdrucke als PDF und tragen keine Personendaten.
