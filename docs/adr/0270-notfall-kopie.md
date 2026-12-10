# ADR 0270: Notfall-Kopie auf einem zweiten Server

## Problem

Fällt der Server einer Tafel aus, hilft die verschlüsselte Sicherung erst, wenn jemand einen
neuen Server aufsetzt und sie zurückspielt. Das dauert, und es braucht jemanden, der die Konsole
bedient. Wer ohnehin einen zweiten Server hat, möchte dort einen Stand bereithalten, der höchstens
einen Tag alt ist – und ihn im Notfall ohne Konsole in Betrieb nehmen.

## Entscheidung

- Eine zweite, ganz normale Installation wird mit `./betrieb spiegel einrichten` zur
  **Notfall-Kopie** (`BINTAFELN_SPIEGEL=true`). Sie liest einmal je Nacht die neueste vollständig
  angekommene Sicherung aus ihrem Sicherungsordner ein (`./betrieb spiegel einlesen`, gestartet
  vom Dienst `updater` zur eingestellten Uhrzeit).
- Die Sicherungen bringt die Hauptinstallation selbst dorthin: über die vorhandene Fernablage
  (ADR 0106). Die Hauptinstallation weiß sonst nichts von der Kopie, die Kopie holt nichts ab und
  kennt keine Zugangsdaten der Hauptinstallation. Sie braucht den privaten Sicherungsschlüssel
  als Datei auf ihrem Server und denselben `DJANGO_SECRET_KEY`.
- Die Kopie **bleibt still** (`apps/core/spiegel.py`, `spiegel.aktiv()`): keine Mails, kein Push,
  kein Telegram, keine Meldung im Verzeichnis, kein Abruf bei Bank, Kalender oder Vereinsportal,
  keine Hintergrundläufe, keine eigenen Sicherungen. Die Sperre sitzt an den wenigen Stellen, über
  die alles nach außen geht.
- Über jeder Seite steht „Notfall-Kopie – Stand: …“, bei einem Fehlschlag mit dem Grund.
- **Umstellen aus dem Programm:** Auf einer Installation, auf der eine Kopie eingerichtet ist,
  gibt es „Einstellungen → Systemsteuerung → Notfall-Kopie“ (Recht `system.update`). Dort macht
  ein Admin die Kopie zur echten Installation und später wieder zur Kopie – jeweils mit Häkchen
  und einer zweiten Rückfrage. bintafeln legt dafür nur einen Auftrag ab; der Dienst `updater`
  führt die festen Befehle `./betrieb spiegel aus` bzw. `an` aus (wie beim Bank-Dienst, ADR 0189).
- Eine gewöhnliche Installation lässt sich aus dem Programm nie zur Kopie machen: Der Menüpunkt
  fehlt, die Seite gibt es nicht, und `./betrieb spiegel an` verlangt die frühere Einrichtung.
- Nach „wieder zur Kopie“ wird nur eingelesen, was danach ankommt (`BINTAFELN_SPIEGEL_AB`), nie
  eine Sicherung, die die Installation als echte selbst angelegt hat.
- Vor dem Einlesen aktualisiert sich die Kopie auf die neueste Version; eine Sicherung aus einer
  neueren Version ließe sich sonst nicht lesen.

## Begründung

- Alle Bausteine gab es schon: verschlüsselte Sicherung, Fernablage, Wiederherstellen, der Dienst
  `updater`. Neu ist nur, sie nachts zusammenzuführen.
- Ein Abgleich laufender Änderungen (Replikation) wäre für kleine Tafeln zu aufwendig im Betrieb.
  Ein Tag Verlust ist ausdrücklich hingenommen.
- Ohne den stillen Modus bekämen Mitarbeitende und Kunden jede Nachricht doppelt, und Lastschriften
  könnten zweimal eingereicht werden.
- Das Umstellen muss ohne Konsole gehen, weil im Notfall oft niemand da ist, der sie bedient.
  Die doppelte Rückfrage schützt davor, dass zwei Installationen nebeneinander weiterlaufen.

## Grenzen

- Der Rückweg überträgt keine Daten: Wer auf der Kopie weitergearbeitet hat, bringt deren Stand
  selbst zur Hauptinstallation (sichern und dort wiederherstellen), bevor sie wieder Kopie wird.
- Bankzugänge sind an den Server gebunden und müssen nach dem Umstellen neu verbunden werden.
