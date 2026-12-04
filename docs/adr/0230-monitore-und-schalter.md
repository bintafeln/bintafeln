# 0230 – Seite „Monitore und Schalter“ mit kleiner Vorschau des Kundenmonitors

## Problem

Die Kundenmonitore werden über Home Assistant ein- und ausgeschaltet. Gewünscht ist dafür eine
eigene, übersichtliche Seite mit schönen Schaltern – und daneben ein kleiner, echter
Kundenmonitor, auf dem man sieht, was gerade wirklich auf dem Monitor steht.

Der große Monitor ist eine Seite ohne Anmeldung, geschützt nur durch den Schlüssel im Link. Mit
dem Schlüssel lässt sich auch die Aufteilung des Monitors ändern. Wer die Gebäudeseite sieht, darf
diesen Schlüssel deshalb nicht in die Hand bekommen.

## Entscheidung

- Neue Seite „Monitore und Schalter“ im Modul Gebäude (`Abschnitt.Seite.SCHALTER`,
  `ablauf.schalter()`), anordenbar wie die anderen Seiten. Schalter kommen über
  `Geraet.schalterseite` („Auch auf Seite“) darauf – dieselbe Auswahl wie für die Heizung; der
  Kippschalter mit Rückmeldung ist ein gemeinsamer Baustein (`gebaeude/_kippschalter.html`).
- `Geraet.bildschirm` nennt den Monitor, der daneben erscheint. Welche Monitore es gibt, liefern
  die Module über den neuen Haken `Modul.bildschirme` (`apps.core.module.Bildschirm`: Kennung,
  Titel, Adresse der Vorschau, Recht). Das Gebäude-Modul kennt das Aufruf-Modul nicht.
- Das Modul Aufruf bietet je aktiver Ausgabestelle eine **Vorschau für angemeldete Konten** an
  (`aufruf:vorschau`, `views_vorschau.py`): dieselbe Monitorseite, aber über die Nummer der
  Einstellungen statt über den Schlüssel, mit eigenem Recht `aufruf.vorschau`, nur von Seiten
  dieser Installation einbettbar (`X-Frame-Options: SAMEORIGIN`), stumm (`VORSCHAU`), ohne Zahnrad
  und ohne Speichern der Aufteilung.
- Die Gebäudeseite bettet die Vorschau als verkleinerten Rahmen ein (in voller Größe geladen,
  per CSS verkleinert); beim Erneuern alle 30 Sekunden bleibt er stehen (`hx-preserve`). Ist der
  Schalter aus, liegt ein dunkles Bild darüber. Ohne das Recht steht nur ein Hinweis da.
- Das neue Recht bekommen per Datenmigration alle Rollen, die den Aufruf einstellen oder Gebäude
  schalten dürfen, und das Büro.

## Begründung

Der echte Monitor im Rahmen zeigt genau, was die Kunden sehen – ein nachgebautes Bild würde
früher oder später davon abweichen. Über die eigene Vorschau-Adresse bleibt der Schlüssel der
Geräte geheim, und wer das Bild sieht, entscheidet ein Recht, nicht die Gebäudeseite. Über den
Haken bleiben die Module voneinander unabhängig: Ein späteres Modul kann eigene Monitore anbieten,
ohne dass das Gebäude-Modul geändert wird.

## Nachtrag

Die Seite heißt in der Oberfläche „Kundenmonitore“ (im Code weiter `schalter`, damit Adressen und
gespeicherte Anordnungen bleiben).
