# ADR 0200: Umsätze des PayPal-Kontos abrufen

## Problem

Die Tafel bekommt Spenden auch über PayPal. Die Umsätze sollen wie die der Bank in den
Kontoumsätzen stehen. PayPal bietet kein FinTS/HBCI an; es gibt dafür API-Zugangsdaten
(API-Benutzername, API-Passwort, Signatur).

## Entscheidung

- **Über AqBanking, nicht selbst gebaut:** AqBanking bringt einen PayPal-Zugang mit (AqPaypal,
  Befehl `aqpaypal-tool`), der die Umsätze über diese API-Zugangsdaten holt. Der Dienst `bank`
  (ADR 0186) bedient ihn wie FinTS; bintafeln spricht nie selbst mit PayPal.
- **Zugang wie bisher persönlich** (ADR 0187): `Bankzugang.art = paypal`, angelegt unter „Mein
  Konto“ → „PayPal-Zugang einrichten“; `anmeldename` ist der API-Benutzername. Das eine
  PayPal-Konto wird ohne Auswahl übernommen (`ablauf.paypal_verbinden()`, `_paypal_konto()`).
- **Geheimnisse:** API-Passwort und Signatur gehen einmal an den Dienst (Auftrag `paypal`).
  AqPaypal legt sie verschlüsselt ab; das Kennwort dazu ist ein zufälliger Schlüssel, den
  bintafeln erzeugt und nur verschlüsselt speichert (`pin_verschluesselt`) und mit jedem Abruf
  mitschickt – wie die PIN, nur in einer Datei im Arbeitsspeicher. bintafeln speichert API-Passwort
  und Signatur nie; der Ordner im Dienst ist ohne den Schlüssel nicht lesbar. Weil der Schlüssel
  immer gespeichert ist, geht der automatische Abruf ohne PIN-Frage.

## Begründung

Kein eigenes Banking: Die Regel aus ADR 0186 gilt auch für PayPal. Der Schlüssel statt der
Zugangsdaten in bintafeln hält beide Seiten getrennt – weder die Datenbank noch der Ordner des
Dienstes allein verraten die API-Zugangsdaten.
