# ADR 0288: Dateien, Links und der Finanzbericht an den Tagesordnungspunkten

## Problem

In der Versammlung (ADR 0287) soll zu einem Punkt etwas gezeigt werden können: ein Dokument, ein
Bild, ein kurzer Film – und beim Kassenbericht der Finanzbericht des Programms (ADR 0263). Das
soll auf jedem Bildschirm erscheinen, der der Tagesordnung folgt, also auch auf dem Kundenmonitor
und einem anderen Bildschirm ohne Anmeldung.

## Entscheidung

- `mitglieder.PunktInhalt` je Tagesordnungspunkt: eine hochgeladene **Datei** (PDF, Bild, Video),
  ein **Link** oder eine **Seite des Programms** (jeder Monitorinhalt eines Moduls, z. B. der
  Finanzbericht – der Kern nennt kein Modul beim Namen). Pflegen auf der Seite des Punkts mit
  `mitglieder.bearbeiten`; Entfernen über den Papierkorb.
- Dokumente und Bilder liegen verschlüsselt (`apps.core.privatdateien`). **Videos liegen
  unverschlüsselt** im selben Ordner unter `MEDIA_ROOT/privat/` und werden wie alles dort nur über
  Ansichten ausgeliefert: Verschlüsselte Dateien müsste der Server bei jedem Abruf ganz in den
  Arbeitsspeicher laden, Spulen ginge nicht, und das iPad spielt ohne Teilabrufe (`Range`) nichts ab.
- Hochgeladen wird in Stücken von 4 MB (`static/js/hochladen_stuecke.js`,
  `versammlung.stueck_annehmen()`): So begrenzen weder der Arbeitsspeicher noch die Zeitgrenze einer
  Anfrage die Größe. Die Höchstgröße stellt die Tafel ein (`MitgliederEinstellungen.
  versammlung_max_mb`, Vorgabe 500 MB). Der Anfang der Datei muss zum genannten Typ passen.
- In der Versammlung stehen die Inhalte als Knöpfe unter ihrem Punkt (nur für die steuernde
  Person). Eine Datei wird **statt der Tagesordnung** gezeigt – der Stand steht im
  `Versammlungslauf` (`inhalt`, `seite`), alle Bildschirme folgen; PDFs werden Seite für Seite als
  Bild gezeigt und mit den Pfeiltasten geblättert. Ein Link öffnet ein neues Fenster am steuernden
  Gerät. Eine Seite des Programms öffnet deren eigene Präsentation; ihr ✕ führt über `?zurueck=`
  zurück zur Tagesordnung (nur Adressen des Programms).
- Bildschirme ohne Anmeldung holen die gezeigte Datei über eine signierte Marke im Link
  (`versammlung.marke()`/`aus_marke()`); sie gilt nur, solange genau diese Datei gezeigt wird.

## Begründung

Was in der Versammlung gezeigt wird, ist für die Mitglieder bestimmt und kein Geheimnis; trotzdem
bleibt alles hinter Ansichten, und ohne Anmeldung ist nur erreichbar, was gerade auf dem Bildschirm
steht. Große Videos füllen den Server und jede Sicherung – deshalb gibt es daneben den Link (z. B.
auf die eigene Dateiablage) und eine einstellbare Grenze statt einer festen.

## Grenzen

Ein Video startet auf einem Bildschirm ohne Bedienung von selbst (erlaubt der Browser den Ton nicht,
dann stumm); Anhalten und Spulen am steuernden Gerät überträgt sich nicht auf andere Bildschirme.
Die Präsentation einer Programmseite (Finanzbericht) erscheint auf einem anderen Bildschirm nur,
wenn sie dort über ihren eigenen Knopf „Auf Monitor zeigen“ gestartet wird.
