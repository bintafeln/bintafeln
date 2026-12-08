# ADR 0261: Modul „Anrufbeantworter“ – Nachrichten der Fritzbox über Home Assistant

**Aufgehoben (Dezember 2026):** Das Modul ist wieder entfernt. Code, Handbuch und Anleitung sind
gelöscht. Die Tabellen `anrufbeantworter_*` und der Ordner `anrufbeantworter` der privaten Dateien
bleiben in bestehenden Installationen unangetastet, damit kein Update Daten löscht und ein Wechsel
auf eine ältere Version weiter funktioniert.

## Problem

Die Tafel hat einen Anrufbeantworter auf der Fritzbox. Wer ihn abhören will, muss an das Telefon
oder in die Oberfläche der Fritzbox – beides geht nur vor Ort. Die Nachrichten sollen in bintafeln
stehen, damit sie auch abhören kann, wer gerade nicht in den Räumen der Tafel ist, und damit man
sieht, ob sich schon jemand darum gekümmert hat.

## Entscheidung

- Zuschaltbares Modul `anrufbeantworter`. Wie beim Modul „Gebäude“ (ADR 0212) geht die Verbindung
  nur von innen nach außen: **Home Assistant** führt alle fünf Minuten ein kleines Hilfsprogramm
  aus (`home_assistant/bintafeln_anrufbeantworter.py`, nur Standardbibliothek von Python, gestartet
  über `shell_command`). Es liest über TR-064 (`X_AVM-DE_TAM`, `GetMessageList`) die Liste der
  Nachrichten, meldet sie an `anrufbeantworter:melden` und lädt die Aufnahmen, die bintafeln
  anfordert, einzeln hoch (`anrufbeantworter:aufnahme_hochladen`). bintafeln ruft die Fritzbox nie
  auf.
- Eigener Schlüssel (nur als Prüfwert gespeichert), unabhängig vom Gebäude-Modul, damit jedes
  Modul für sich ein- und ausgeschaltet und gesperrt werden kann. Passwort der Fritzbox und
  Schlüssel stehen nur in Home Assistant (`bintafeln_anrufbeantworter.ini`).
- Eine Nachricht erkennt bintafeln am Prüfwert aus Anrufbeantworter, Zeitpunkt, Rufnummer und
  angerufener Nummer – die laufende Nummer der Fritzbox wird nach dem Löschen neu vergeben.
- Aufnahmen liegen verschlüsselt über `privatdateien`; die Art (WAV, MP3, Ogg) bestimmt bintafeln
  aus dem Inhalt. Alles andere wird nur zum Herunterladen angeboten, nie im Browser angezeigt.
  Abgespielt wird mit Teilabrufen (Range), sonst spielt Safari nichts ab.
- Rechte: abhören (`anrufbeantworter.hoeren`, auch „abgehört“ markieren), löschen (Papierkorb),
  einrichten. Gelöschte Nachrichten merkt sich bintafeln (`Geloescht`), damit die Fritzbox sie
  nicht wieder hineinbringt.
- Löschfrist: nach `aufbewahrung_tage` (Vorgabe 90) ab Eingang werden Nachricht und Aufnahme
  gelöscht. Ältere Nachrichten nimmt bintafeln gar nicht erst an.

## Begründung

Home Assistant läuft bei der Tafel ohnehin im Netz der Fritzbox und meldet sich schon bei
bintafeln. Ein Zugang zur Fritzbox aus dem Internet wäre ein großes Risiko; so bleibt das Netz
der Tafel geschlossen. Ein Hilfsprogramm statt einer reinen Konfiguration ist nötig, weil Home
Assistant Aufnahmen nicht selbst als Datei weitergeben kann; es kommt ohne zusätzliche Pakete aus.

Die Nachrichten bleiben auf der Fritzbox; dort löscht man sie wie gewohnt. Löschen auf der
Fritzbox aus bintafeln heraus wäre ein Auftrag in die Gegenrichtung und ist ein eigener, späterer
Schritt.
