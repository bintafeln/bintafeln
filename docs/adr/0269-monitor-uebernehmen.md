# ADR 0269: Kundenmonitor vorübergehend für eine andere Seite

## Problem

Bei der Jahreshauptversammlung soll der Finanzbericht (ADR 0263) auf dem großen Kundenmonitor
laufen. Am Monitor will niemand etwas umstellen: Er hat einen festen Link (ADR 0050), keine
Tastatur und keinen Touchbildschirm. Gesteuert wird von einem Laptop im Saal.

## Entscheidung

- Der Monitor behält seinen Link. Läuft für seine Ausgabestelle eine `aufruf.MonitorUebernahme`
  (eine je Ausgabestelle, mit `bis`), meldet `aufruf:anzeige_stand?monitor=1` nur
  `{"uebernahme": true}`; die Monitorseiten laden darauf neu, und `aufruf:monitor` leitet zu
  `aufruf:uebernahme_anzeige` (mit dem Schlüssel des Monitors) weiter.
- Was dort läuft, bringt ein anderes Modul als `apps.core.module.Monitorinhalt` mit
  (Hook `Modul.monitorinhalte`: Kennung, Titel, Recht, `seite(request, daten, folgen)`,
  `zurueck(daten)`, erlaubte `parameter`). Das Modul mit Monitoren bietet über
  `Modul.auf_monitor` den Knopf bzw. den laufenden Stand an; die Seite des Inhalts holt ihn über
  `module.auf_monitor(request, kennung, daten)`. Kein modulspezifischer Code im Kern.
- Regeln nur in `apps/aufruf/uebernahme.py`: `starten()` (Dauer 30 Minuten bis 4 Stunden, Vorgabe
  2 Stunden), `beenden()` („Monitor zurückgeben“, setzt `bis` auf jetzt), `folgen()`.
- Steuern: Die steuernde Seite meldet jede Folie und jeden Schritt an `aufruf:uebernahme_folgen`
  (angemeldet, Recht des Inhalts); alle laufenden Übernahmen mit demselben Inhalt und denselben
  Angaben übernehmen ihn. Der Monitor holt ihn alle 0,7 Sekunden über `aufruf:uebernahme_stand`;
  ist die Übernahme vorbei, geht er zurück zu seinem Link.
- Wer darf (`uebernahme.darf()`): das eigene Recht `aufruf.monitor_uebernehmen` (keine Rolle
  bekommt es von selbst, also zunächst nur der Admin) und das Recht des Inhalts (beim
  Finanzbericht „Finanzbericht zeigen“), dazu nur Monitore der Ausgabestellen, denen die Person
  zugeordnet ist (`views.stellen_fuer()`).
- Umgeschaltet wird erst nach zwei ausdrücklichen Bestätigungen, dass dort gerade keine Ausgabe
  läuft: das Häkchen im Formular und eine eigene Rückfrage-Seite; beides prüft der Server. Ist der
  Aufruf heute gestartet und nicht zu Ende (`uebernahme.ausgabe_laeuft()`), warnt die Seite und
  verlangt ein weiteres Häkchen – die Kunden sähen sonst statt ihrer Nummern die andere Seite.
- Solange eine Übernahme läuft, lässt sich der Aufruf dort nicht starten (`ablauf.starten()`); am
  Handy und beim Starten steht ein Hinweis mit „Monitor zurückgeben“.
- Die Übernahme ist vorübergehend und nicht in der Datensicherung.

## Begründung

Der Monitor fragt ohnehin alle paar Sekunden nach dem Stand; daran hängt die Umschaltung, ohne
dass sich am Gerät etwas ändert. Der Laptop steuert wie gewohnt, der Monitor zeigt nur, was der
Inhalt freigibt (beim Finanzbericht Summen je Kategorie, keine Namen), und nur, solange die
Übernahme läuft. Über die Haken können später auch andere Seiten auf den Monitor.
