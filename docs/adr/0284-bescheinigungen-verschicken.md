# ADR 0284: Bescheinigungen für viele Spender in einem geführten Ablauf verschicken

## Problem

Jede Spende mit vollständiger Anschrift soll bescheinigt werden – per E-Mail, wo es eine Adresse
gibt, sonst per Post. Das ging, aber verteilt: „Zuwendungsbestätigungen“ stellte aus, ohne zu
verschicken; „Dankesbriefe“ verschickte mit Beilage, hatte aber eine eigene Auswahl; die Seite
einer Spende hatte ihren eigenen Vorgang (ADR 0236). Wer das ganze Jahr abarbeiten wollte, musste
selbst wissen, wer auf welchem Weg dran ist.

## Entscheidung

- Eine Seite „Finanzen → Spenden → Bescheinigungen verschicken“ führt in vier Schritten:
  Auswählen → Vorschau → Senden bzw. Ausstellen → Ergebnis.
- Die Übersicht eines Jahres sortiert von selbst in drei Gruppen: per E-Mail (Anschrift
  vollständig, E-Mail-Adresse, Mailserver eingerichtet), per Post (Anschrift vollständig), geht
  noch nicht (Anschrift fehlt, mit Weg zu „Anschrift per E-Mail erfragen“, ADR 0278). Dazu
  gehören auch ausgestellte, aber noch nicht verschickte Bestätigungen.
- Angehakt ist zunächst niemand; vor dem Senden kommt immer die Vorschau jedes gewählten
  Spenders. Sie stellt nichts aus.
- Was je Spender geschieht, bleibt in `apps/spenden/versand.py` (ADR 0236): ausstellen, Mail mit
  der Bestätigung als Anhang oder Brief, Vermerk an der Bestätigung. Der neue Ablauf
  (`apps/spenden/sammelversand.py`) wählt nur aus und arbeitet ab.
- Der Versand läuft in Portionen von wenigen Sekunden; die Seite schickt das Formular von selbst
  wieder ab. Der Stand des Laufs liegt in der Sitzung (nur Nummern). Ein Fehler bei einem Spender
  hält die anderen nicht auf. Lässt sich eine Mail nicht senden, hält der Lauf an; scheitert
  dieselbe Mail beim nächsten Versuch wieder, kommt sie zu den Fehlern und es geht weiter.
- Für Mails gibt es eine eigene Vorlage (`Vorlage.verwendung = spendendank_mail`); fehlt sie,
  gilt die des Briefs.
- Briefe kommen als PDF zum Drucken, je Spender Dankesbrief und Bestätigung hintereinander,
  höchstens 100 je PDF.

## Begründung

Die Regeln, wer bescheinigt wird (einzeln oder gesammelt, nie doppelt zu einem fremden Beleg,
nie ohne Anschrift), gab es schon an einer Stelle; der Ablauf nutzt sie, statt sie zu
wiederholen. Portionen sind nötig, weil mehrere hundert Mails mit Anhang nicht in eine Anfrage
passen. „Zuwendungsbestätigungen“ bleibt zum Nachschlagen, Stornieren und Löschen,
„Dankesbriefe“ für Briefe ohne Bescheinigung. Sachspenden bleiben beim Vorgang der einzelnen
Spende.
