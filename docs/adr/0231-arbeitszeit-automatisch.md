# 0231 – Arbeitszeit automatisch erfassen am Arbeitsort

> **Zurückgenommen** durch ADR 0276: Die automatische Erfassung ist wieder ausgebaut.

## Problem

Wer in der Tafel arbeitet, vergisst das Stempeln leicht. Gewünscht ist, dass die Arbeitszeit von
selbst zählt, sobald sich jemand an der Tafel anmeldet – erkannt an der Internet-Adresse des
Anschlusses der Tafel. Wer auch von zu Hause arbeitet (mit wechselnder Adresse), möchte sein
eigenes Gerät als Arbeitsplatz kennzeichnen können.

## Entscheidung

- Bis zu drei Adressen oder Netze der Arbeitsorte in den Einstellungen der Arbeitszeit
  (`ArbeitszeitEinstellungen.arbeitsort_1…3`, geprüft mit `ipaddress`, auch IPv6). Ändern nur mit
  dem neuen Recht `einstellungen.arbeitsorte` (keine Rolle bekommt es vorgegeben, also nur Admin);
  wer die Seite sonst öffnen darf, sieht die Adressen nur. Keine Adresse steht fest im Code.
- Gerät als Arbeitsplatz: unter „Mein Konto“ ein signiertes Cookie (`django.core.signing`) mit
  Konto und `Benutzer.arbeitsplatz_stand`. Nur mit dem Recht `arbeitszeit.geraet` (ebenfalls ohne
  Vorgabe); fehlt das Recht später, zählt das Cookie nicht mehr. „Alle meine Geräte vergessen“
  erhöht den Stand – alle bisherigen Cookies gelten dann nicht mehr.
- `AutomatischMiddleware` (nach der Zwei-Faktor-Prüfung) ruft höchstens einmal je Minute und
  Sitzung `automatisch.vorbeikommen()` auf, nur bei echten Seitenaufrufen (kein htmx, kein
  Nachladen per JavaScript). Am Arbeitsort und mit `arbeitszeit.erfasst()`: automatisch „Kommen“
  (`Zeitbuchung.automatisch`), außer in der Pause oder wenn heute schon von Hand „Gehen“
  gestempelt wurde; läuft die Zeit schon, wird `Zeitbuchung.zuletzt_aktiv` vermerkt.
- „Gehen“ je Person (`Benutzer.zeit_gehen`): von Hand oder nach der Ruhezeit
  (`ArbeitszeitEinstellungen.ruhe_minuten`, Vorgabe 60). Nach der Ruhezeit beendet
  `automatisch.ruhe_beenden()` die laufende Zeit zum Zeitpunkt des letzten Aufrufs am Arbeitsort
  (`Zeitbuchung.ende_automatisch`) – beim nächsten Seitenaufruf und alle fünf Minuten im Befehl
  `benachrichtigungen_senden`. Eine Zeit, die nie am Arbeitsort gelaufen ist, bleibt offen.
- Die Adresse des Besuchers wird nie gespeichert; die Buchung trägt nur das Kennzeichen
  „automatisch“ (Zeitlisten, Auskunft).

## Begründung

Die Adresse des Anschlusses ist das einfachste Zeichen für „in der Tafel“, ohne Gerät am
Eingang. Sie lässt sich aber mit einem fremden Anschluss nicht vortäuschen, wohl aber teilen
(Gäste-WLAN) – deshalb bleibt das Ändern der Adressen beim Admin. Für wechselnde Adressen ist ein
an das Konto gebundenes Cookie die schlichteste Lösung, die ohne zusätzliche Programme auskommt;
weil es auch zu Hause gilt, braucht es ein eigenes Recht. Mit „Gehen nach Ruhezeit“ endet der Tag
zur letzten echten Tätigkeit statt zu einer geschätzten Zeit; wer das nicht möchte, stempelt
„Gehen“ wie bisher von Hand.
