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
