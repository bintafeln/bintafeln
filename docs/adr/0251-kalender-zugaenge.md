# ADR 0251: Kalender – Zugänge und Kalender getrennt

## Problem

Nach ADR 0250 standen Server, Benutzername und Passwort an jedem einzelnen Kalender. Wer bei GMX
oder in der Nextcloud mehrere Kalender hat, musste jeden in bintafeln anlegen, jedes Mal dieselben
Zugangsdaten eintragen, suchen und einen Kalender wählen. Ein neues Passwort war an jedem Kalender
einzeln zu ändern. Die Seite mischte Konto und Kalender und war schwer zu verstehen.

## Entscheidung

- Neues Modell `Zugang`: Anbieter (Liste `KALENDER_ANBIETER` in `apps/core/auswahl.py`), Server,
  Benutzername, Passwort (verschlüsselt, ADR 0016). Bei bekannten Anbietern setzt bintafeln den
  Server selbst; nur bei Nextcloud und „Andere“ wird die Adresse eingetragen. Die Regeln aus
  ADR 0250 (nur `https`, öffentliche Adressen oder `BINTAFELN_KALENDER_SERVER`, Passwort nie zu
  einem anderen Anbieter) gelten unverändert.
- „Verbinden“ prüft den Zugang beim Server, bevor etwas gespeichert wird, und holt danach alle
  Kalender des Kontos (`abgleich.kalender_finden()`). Neue Kalender werden gleich gezeigt
  (`Kalender.zeigen`) und bekommen die nächste freie Farbe; bekannte behalten Name, Farbe und Rollen;
  verschwundene bleiben mit einem Hinweis stehen. „Kalender neu suchen“ wiederholt das.
- Ein Kalender eines Zugangs hat nur noch seine Adresse beim Anbieter; Name, Farbe, Rollen,
  „Zeigen“ und „Schreiben“ stellt man am Kalender ein. Abgehakt („Zeigen“ aus) holt bintafeln ihn
  nicht und vergisst seine Termine – sie sind ein Abbild, beim Anbieter bleibt alles.
- Entfernt wird ein Zugang mit seinen Kalendern (Papierkorb); einzelne Kalender eines Zugangs
  werden nur abgehakt, nicht gelöscht.
- Die Migration legt für vorhandene Kalender je Server und Benutzer einen Zugang an und übernimmt
  das verschlüsselte Passwort unverändert; rückwärts stehen die Angaben wieder am Kalender.

## Begründung

Ein Konto, viele Kalender ist der Normalfall bei allen Anbietern. Zugangsdaten an einer Stelle sind
einfacher zu pflegen und sicherer (ein Passwort statt vieler Kopien). Alle gefundenen Kalender gleich
zu zeigen entspricht dem, was Tafeln erwarten: verbinden, und die Termine sind da.
