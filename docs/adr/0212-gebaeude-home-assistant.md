# ADR 0212: Modul „Gebäude“ – Geräte aus Home Assistant

## Problem

Die Tafel betreibt Home Assistant (Heizung, Fenster- und Türkontakte, Licht, Stromzähler). Wer in
bintafeln arbeitet, soll auf einer Seite sehen, was offen steht, und die Heizung stellen können –
ohne zweites Programm und zweite Anmeldung. bintafeln läuft bei einem Hoster, Home Assistant im
Netz der Tafel; dieses Netz soll nicht nach außen geöffnet werden.

## Entscheidung

- Zuschaltbares Modul `gebaeude`. **Home Assistant meldet sich selbst**: Alle 30 Sekunden schickt es
  die Zustände der gewählten Geräte an `gebaeude:melden` und bekommt als Antwort, was zu schalten
  ist. bintafeln ruft Home Assistant nie auf; die Verbindung geht immer von innen nach außen.
- Ausweis ist ein Schlüssel, den bintafeln erzeugt, einmal anzeigt und nur als Prüfwert speichert.
  Er lässt sich jederzeit ersetzen oder sperren.
- Gemeldete Geräte werden angelegt, aber erst sichtbar und schaltbar, wenn die Tafel es anhakt.
  Geschaltet wird nur über feste Aktionen (`ablauf.AKTIONEN`): Heizung wärmer, kälter (0,5 °C je
  Klick, 5–30 °C), an, aus; Licht und Schalter an, aus. Ein frei gewählter Dienst ist nicht
  möglich. Ein Auftrag, der zehn Minuten nicht abgeholt wird, verfällt.
- Rechte: Fenster und Türen sehen, alles sehen, schalten, einrichten – zunächst nur Admin. Jeder
  Schaltauftrag steht mit Namen im Änderungsprotokoll; gemeldete Zustände nicht (sie ändern sich
  laufend).
- Offene Fenster und Türen stehen oben auf der Seite und auf der Startseite.
- Die Konfiguration für Home Assistant liefert bintafeln als Datei mit (`rest_command` und eine
  Automation); der Schlüssel steht dort nur als Verweis auf `secrets.yaml`.

## Begründung

Ein offener Zugang zu Home Assistant aus dem Internet wäre das größte Risiko der ganzen Anlage. In
der umgekehrten Richtung kann selbst ein Angreifer mit Zugriff auf bintafeln nur die freigegebenen
Geräte in den festen Grenzen schalten. Der Preis ist eine Verzögerung von bis zu einer halben
Minute beim Schalten – für Heizung und Licht unerheblich. Soll es später sofort wirken, lässt sich
ein direkter Weg (VPN) ergänzen, ohne dass sich die Seite ändert.

Benachrichtigungen (Mail, Push) bei offenen Fenstern zu bestimmten Zeiten und Grenzwerte für
Messwerte sind ein eigener, späterer Schritt.

## Nachtrag: Home Assistant prüft die Aufträge selbst

Die erste Fassung der Konfiguration führte jeden Dienst aus, den bintafeln zurückgab, auf jeder
Kennung. Die Grenze „nur freigegebene Geräte, nur feste Aktionen“ setzte damit allein der Server:
Wer den Server übernimmt, hätte in Home Assistant alles schalten können – auch, was die Tafel nie
freigegeben hat.

- Die Geräteliste steht nur noch einmal in der Konfiguration (`variables: geraete` der Automation)
  und ist zugleich die Erlaubnisliste fürs Schalten.
- Vor jedem Auftrag prüft Home Assistant: Das Ziel ist eine einzelne Kennung aus dieser Liste, und
  der Dienst ist für den Bereich der Kennung erlaubt (`climate`, `light`, `switch`: An, Aus, bei
  `climate` zusätzlich die Solltemperatur). Alles andere wird nicht ausgeführt.
- Die erlaubten Dienste stehen einmal in `ablauf.DIENSTE`; die Konfiguration entsteht daraus, und
  ein Test prüft, dass jeder Dienst, den `ablauf.schalten()` erzeugen kann, darin steht. (Licht und
  Schalter schaltet bintafeln mit `homeassistant.turn_on`/`turn_off`, nicht mit `switch.turn_on` –
  eine zu enge Bedingung verwirft die Aufträge stillschweigend.)
- Die Automation hat eine feste `id`, damit Home Assistant ihre Abläufe aufzeichnet und man sieht,
  warum ein Auftrag nicht ausgeführt wurde.

bintafeln ist damit nicht mehr die einzige Grenze. Der Preis: Die Konfiguration kommt nicht von
selbst bei den Tafeln an. Wer schon verbunden ist, lädt sie neu herunter; ändert sich `DIENSTE`
später, steht das in den Neuerungen des Updates.

## Nachtrag: Seite „Heizung, Fenster, Licht“ entfällt

Die erste Seite des Moduls zeigte alle Geräte nach Art untereinander. Inzwischen hat jede Art ihre
eigene, anordenbare Seite (Heizung, Fenster und Türen, Kundenmonitore, Batterien, Energie); die
Übersicht war damit doppelt und entfällt. Ihre Adresse `/gebaeude/` führt zu „Fenster und Türen“
(mit dem Recht `gebaeude.fenster` oder `sehen`), damit Lesezeichen weiter gehen.

- Tasten (Schranke, Tore) standen nur dort. Sie kommen über „Auch auf Seite: Heizung“
  (`Geraet.schalterseite`) auf die Seite „Heizung“; eine andere Seite ist für Tasten nicht wählbar.
  Die Migration `0015_tasten_auf_heizung` stellt angezeigte Tasten ohne Seite dorthin.
- Was nur auf der Übersicht stand, entfällt: Schalter ohne „Auch auf Seite“, die Zahlen von
  „Stromverbrauch“ und „Weitere Werte“ (der Strom steht auf „Energie“) und die Liste der Schaltungen
  der letzten 24 Stunden (wer geschaltet hat, steht weiter im Änderungsprotokoll).
