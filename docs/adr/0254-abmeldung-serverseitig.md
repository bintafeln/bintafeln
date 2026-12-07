# ADR 0254: Abgelaufene Anmeldungen beendet der Server selbst

## Problem

Ein Ausgabestellen-Konto wird nach 30 Minuten ohne Eingabe abgemeldet (ADR 0059, 0249) – bisher
aber erst, wenn das Gerät die nächste Anfrage stellt. Ein Tablet, das schläft, oder ein Browser im
Hintergrund (auffällig bei Android-Tablets) fragt nichts mehr: Die Anmeldung blieb auf dem Server
bestehen, und im Anmeldeprotokoll stand nie eine Abmeldung. Ebenso endete die Sitzung von
Mitarbeitenden nach zehn Stunden still, ohne Eintrag. Im Protokoll sah es aus, als seien diese
Konten noch angemeldet.

## Entscheidung

`apps/konten/sitzungen.py` (`beenden()`) läuft alle fünf Minuten im Befehl
`benachrichtigungen_senden`. Es löscht

- Sitzungen von Ausgabestellen-Konten, deren letzte Eingabe länger als 30 Minuten her ist
  (Eintrag „Abmeldung (automatisch)“, Zeitpunkt = Ende der 30 Minuten), und
- abgelaufene Sitzungen (Eintrag „Abmeldung (Sitzung abgelaufen)“, Zeitpunkt = Ablauf).

IP und Browser der Anmeldung merkt sich die Sitzung beim Anmelden, damit der Eintrag dasselbe Gerät
nennt. Sitzungen ohne Anmeldung werden nur aufgeräumt. Für persönliche Konten bleibt es bei der
Dauer der Sitzung (zehn Stunden); eine Frist ohne Eingabe gibt es dort weiterhin nicht.

## Begründung

Die Abmeldung darf nicht davon abhängen, dass das Gerät wach ist. Erst so stimmt das
Anmeldeprotokoll: Wer weder abgemeldet noch abgelaufen ist, ist wirklich noch angemeldet.
