# ADR 0271: Eine Seite per Link auf einem anderen Bildschirm zeigen

## Problem

Bei der Jahreshauptversammlung läuft der Finanzbericht (ADR 0263) nicht immer auf einem
Kundenmonitor (ADR 0269), sondern oft auf einem anderen Bildschirm: einem Fernseher im Saal, einem
Rechner am Beamer, einem Tablet. Hängt er per Kabel am Laptop, genügt das Vollbild. Ohne Kabel
fehlte ein Weg: Der Bildschirm ist nicht angemeldet und soll es auch nicht sein, gesteuert wird vom
Laptop.

## Entscheidung

- Wer einen Monitorinhalt (`apps.core.module.Monitorinhalt`, ADR 0269) zeigen darf, kann dafür
  einen Link erzeugen: `core.BildschirmLink` mit einem Code aus acht Kleinbuchstaben und Ziffern
  (ohne verwechselbare Zeichen), Inhalt, Angaben, `bis`, Folie und Schritt. Die Seite danach zeigt
  den Link und einen QR-Code.
- Der andere Bildschirm öffnet `core:bildschirm` mit dem Code, ohne Anmeldung. Die Seite kommt
  wie beim Kundenmonitor aus `Monitorinhalt.seite()` und holt Folie und Schritt alle 0,7 Sekunden
  über `core:bildschirm_stand`. Nach dem Ende, mit unbekanntem Code oder bei ausgeschaltetem Modul
  zeigt die Adresse nur „Die Präsentation ist beendet“.
- Regeln nur in `apps/core/bildschirmlink.py`: `starten()` (Dauer 30 Minuten bis 4 Stunden,
  Vorgabe 2 Stunden; ein laufender Link zum selben Inhalt endet dabei, abgelaufene werden nach
  einem Tag gelöscht), `beenden()`, `folgen()`, `zum_code()`.
- Steuern: Die steuernde Seite meldet jeden Schritt an jede Stelle, die `module.auf_monitor()`
  ihr nennt – an den Aufruf (ADR 0269) und an `core:bildschirm_folgen`. `module.auf_monitor()`
  hängt den Knopf „Auf anderem Bildschirm zeigen“ bzw. den laufenden Stand immer an, auch ohne
  ein Modul mit Monitoren.
- Wer darf (`bildschirmlink.darf()`): das Recht des Inhalts (beim Finanzbericht „Finanzbericht
  zeigen“). Kein eigenes Recht und keine Rückfragen – anders als ADR 0269 wird hier keinem Kunden
  etwas weggenommen: Kein Kundenmonitor schaltet um, der Aufruf läuft weiter.
- Der Link ist vorübergehend und nicht in der Datensicherung.

## Begründung

Der Mechanismus liegt im Kern und nicht im Modul „Aufruf“, weil er keinen Monitor einer
Ausgabestelle braucht und auch ohne dieses Modul gehen soll; die Inhalte kommen weiter nur über den
Hook der Module, im Kern steht nichts Modulspezifisches.

Der Code steht im Klartext in der Datenbank (nicht nur als Prüfwert), damit die steuernde Person
Link und QR-Code während der Laufzeit noch einmal aufrufen kann. Das ist vertretbar: Er gilt
höchstens vier Stunden, wird mit jedem Start neu gewürfelt, und was er zeigt, ist ohnehin für die
Mitgliederversammlung bestimmt (Summen je Kategorie, nie Personen). Kurz und ohne verwechselbare
Zeichen ist er, damit man ihn an einem Fernseher eintippen kann; bei 31 Zeichen und acht Stellen
ist Raten in der kurzen Laufzeit aussichtslos.
