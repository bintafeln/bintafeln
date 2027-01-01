# 0297 – Sicherung im Browser einrichten und herunterladen

## Problem

Die Sicherung ließ sich nur auf dem Server mit `./betrieb schluessel` einrichten (ADR 0008). Mit dem
Installationsmedium (ADR 0296) installieren auch Tafeln ohne Linux-Kenntnisse. Im Fenster der VM lässt
sich der lange Schlüssel zudem nicht kopieren. Auch an die fertigen Sicherungen kam man nur auf dem Server;
in einer VM liegen sie auf derselben Festplatte wie die Daten.

## Entscheidung

- bintafeln erzeugt das Schlüsselpaar selbst, im Format von age, und zeigt den privaten Schlüssel **einmal**
  an, auch als PDF und Textdatei. Beides steckt in derselben Antwort; gespeichert wird der private
  Schlüssel nie.
- Eingetragen wird erst, wenn die letzten vier Zeichen des aufbewahrten Schlüssels eingetippt sind. Bis
  dahin stehen nur der öffentliche Schlüssel und diese vier Zeichen in der Sitzung.
- Eintragen lässt bintafeln den Dienst `updater` über den vorhandenen Weg für Zusatzdienste
  (`./betrieb schluessel age1…`). Er prüft das Format und startet gleich die erste Sicherung.
- Im Browser geht nur die **erste** Einrichtung. Einen vorhandenen Schlüssel ersetzt nur der Befehl auf dem
  Server.
- Sicherungen im Sicherungsordner lassen sich mit dem Recht `system.sicherung` als ZIP herunterladen,
  Stück für Stück und weiterhin verschlüsselt.
- Bei einer Installation mit `sudo` gehörte die `.env` root, obwohl Aufträge des `updater` als Besitzer des
  Projektordners laufen. Sie gehört jetzt dem Besitzer des Ordners; der `updater` gleicht das auch bei
  vorhandenen Installationen an.

## Begründung

- Der Server sieht den privaten Schlüssel kurz im Arbeitsspeicher. Beim Befehl auf dem Server ist das
  ebenso, und wer den Server beherrscht, kommt ohnehin an die Daten. Im Browser erzeugen geht nicht
  zuverlässig: Ohne https (im eigenen Netz) sperren Browser die nötigen Funktionen.
- Ohne https geht der Schlüssel einmal unverschlüsselt durchs eigene Netz, wie alle anderen Daten in
  diesem Betrieb auch. Für echte Kundendaten ist https Pflicht.
- Ohne die Kontrollfrage wäre ein weggeklickter Schlüssel erst im Notfall aufgefallen.
- Könnte man den Schlüssel im Browser ersetzen, könnte ein gekapertes Admin-Konto alle künftigen
  Sicherungen unbrauchbar machen.
