# 0295 – Die .env steckt in der Sicherung

## Problem

Die Sicherung (ADR 0008) enthielt Datenbank und hochgeladene Dateien, nicht aber die `.env`. Darin steht
`DJANGO_SECRET_KEY`, aus dem der Schlüssel für Dokumente und gespeicherte Zugangsdaten entsteht
(ADR 0016). Wer die `.env` nicht getrennt aufbewahrt hatte, konnte nach einem Totalausfall zwar die
Daten zurückspielen, aber kein Dokument mehr öffnen. Die Umzugsanleitung wies nicht darauf hin.

## Entscheidung

- Jede Sicherung enthält die `.env` als `einstellungen.env.age`, mit demselben öffentlichen Schlüssel
  verschlüsselt wie der Rest. Klartext berührt das Sicherungsziel nie.
- Der Dienst `backup` sieht dafür den Projektordner nur lesend. Nicht die einzelne Datei: Werkzeuge
  ersetzen die `.env` beim Ändern, eine einzeln eingehängte Datei bliebe auf dem alten Stand.
- Ist die `.env` nicht lesbar, wird trotzdem gesichert; die Meldung der Sicherung sagt, dass sie fehlt.
- Beim Zurückspielen (auch in die Notfall-Kopie, ADR 0270) wird nur `DJANGO_SECRET_KEY` übernommen, und
  nur, wenn hier ein anderer steht. Datenbankpasswort, Domain, Ports und Sicherungsschlüssel gehören
  zum jeweiligen Server und bleiben.
- `./betrieb einstellungen NAME` zeigt die gesicherte `.env` an.
- Ältere Sicherungen ohne `.env` bleiben verwendbar.

## Begründung

- Eine vergessene `.env` ist wahrscheinlicher und folgenschwerer als der Nachteil: Wer Sicherung **und**
  privaten Sicherungsschlüssel hat, kann jetzt auch Dokumente und gespeicherte Zugangsdaten lesen;
  vorher fehlte dafür noch die `.env`. Die Sicherung allein bleibt wertlos, und der private
  Schlüssel liegt weiterhin nicht auf dem Server.
- Der private Sicherungsschlüssel kann nicht in die Sicherung, weil er sie erst öffnet.
