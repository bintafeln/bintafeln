# ADR 0207: PayPal über die REST-API (ersetzt ADR 0200)

## Problem

Der PayPal-Abruf lief über AqPaypal und damit über die alte Schnittstelle von PayPal (NVP/SOAP mit
API-Benutzername, API-Passwort und Signatur). PayPal stellt sie ein. AqBanking kennt für PayPal
keinen anderen Weg.

## Entscheidung

- Der Dienst `bank` spricht für PayPal direkt mit der REST-API: Anmelden mit Client-ID und Secret
  (`/v1/oauth2/token`, je Auftrag ein frisches Zugriffszeichen), Umsätze über „Transaction Search“
  (`/v1/reporting/transactions`, in Abschnitten von höchstens 31 Tagen), Kontostand über
  `/v1/reporting/balances`. Es wird nur gelesen; Zahlungen annehmen oder Webhooks gibt es nicht.
- Das ist die einzige, bewusste Ausnahme von „Banking nur über AqBanking“ (ADR 0186). Der Code
  bleibt im Dienst, bintafeln selbst spricht weiter nie mit PayPal. Für Banken ändert sich nichts.
- Client-ID in `Bankzugang.anmeldename`, Secret verschlüsselt in `pin_verschluesselt` (über
  `apps.core.geheimnis`), dazu `sandbox`. Beides geht wie eine PIN mit jedem Auftrag an den Dienst
  und liegt dort nie auf der Platte. Das Secret wird nach dem Speichern nie angezeigt.
- „Speichern und mit PayPal verbinden“ und „Verbindung testen“ sind derselbe Auftrag `paypal`:
  anmelden und prüfen, ob die Umsätze lesbar sind.
- Abgerufen werden abgeschlossene Buchungen mit dem gezahlten Betrag; die Gebühr von PayPal als
  eigene Zeile. Die Transaktionsnummer steht im Verwendungszweck.
- Zugänge der alten Schnittstelle setzt die Migration auf „noch nicht verbunden“; Konto und
  Umsätze bleiben, das Konto wird beim neuen Verbinden weiterverwendet.

## Begründung

Ohne diesen Schritt fiele der PayPal-Abruf mit dem Ende der alten Schnittstelle weg. Die REST-API
braucht keine Bibliothek (nur HTTPS und JSON), der zusätzliche Code ist klein und liest nur.
Getestet wird gegen ein nachgebautes PayPal; mit echten Zugangsdaten prüft die Tafel zuerst in der
Sandbox von PayPal.

## Nachtrag: E-Mail-Adresse der zahlenden Person

PayPal liefert zu fast jeder Zahlung die E-Mail-Adresse mit. Der Dienst gibt sie als eigene Angabe
`email` weiter, bintafeln speichert sie am Umsatz (`Umsatz.email`) und schlägt sie beim Anlegen
eines neuen Spenders vor (`spenden.email_vorschlag()`, sonst eine Adresse aus dem
Verwendungszweck). Sie steht bewusst nicht im Verwendungszweck: An Datum, Betrag, Name und Zweck
erkennt bintafeln eine Buchung wieder – ein geänderter Zweck hätte jede schon abgeholte
PayPal-Buchung beim nächsten Abruf verdoppelt. Bei schon vorhandenen Umsätzen trägt der nächste
Abruf die Adresse nach. Die E-Mail-Adresse ist eine Personenangabe wie Name und IBAN am Umsatz und
wird mit ihm nach derselben Frist gelöscht.

Beim Übernehmen als Spende (einzeln, „Eindeutige Spenden“, „Spenden auswählen“, Zuordnen zu einer
vorhandenen Spende) trägt `spenden.email_eintragen()` diese Adresse beim Spender ein, wenn dort
noch keine steht. Eine vorhandene wird nie überschrieben; eine Adresse aus dem Verwendungszweck
bleibt ein Vorschlag im Formular, weil sie jeder hineinschreiben kann. Wird der Spender gerade von
Hand angelegt, gilt das Formular. Die Einwilligung in E-Mails setzt das Eintragen nicht.


## Nachtrag: weitere Angaben zur Zahlung

Der Abruf fordert bei PayPal zusätzlich `shipping_info` und `cart_info` an. Der Dienst liefert je
Buchung `angaben` mit (gespeichert in `Umsatz.angaben`): `rechnung` (`invoice_id`), `bezug`
(`paypal_reference_id`, die Buchung, auf die sich diese bezieht) und – nur bei eigenen Zahlungen –
`lieferung` (Empfänger und Anschrift) und `artikel` (höchstens zehn). Bei Eingängen bleiben
Anschrift und Artikel weg, sie beträfen die zahlende Person. Nichts davon steht im
Verwendungszweck oder im Namen: Aus Datum, Betrag, Name und Zweck entsteht der Schlüssel, an dem
bintafeln eine Buchung wiedererkennt; eine Änderung dort legte jede abgerufene Buchung doppelt an.
Früher abgerufene Buchungen bekommen die Angaben beim nächsten Abruf desselben Zeitraums
nachgetragen, vorhandene werden nicht überschrieben.

Zum Namen bei eigenen Zahlungen: Die Beschreibung der Transaction Search API nennt `payer_info`
nur „The payer information“ und sagt nicht, dass dort bei einer ausgehenden Zahlung der Empfänger
steht. In der Praxis liefert PayPal dort die Gegenseite – bei fast allen ausgehenden Zahlungen
einer Tafel stand so der Empfänger. Der Name bleibt deshalb, wie er ist; ein anderes Feld für den
Empfänger kennt die Schnittstelle nicht (`shipping_info.name` ist, wer die Ware bekommt).
