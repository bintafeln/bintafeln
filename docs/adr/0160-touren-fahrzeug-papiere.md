# ADR 0160: Touren – Fahrzeugart, Erstzulassung und Papiere zum Fahrzeug

Ergänzt ADR 0151 (Fahrzeuge und Fahrtenbuch).

## Problem

Zu den Fahrzeugen standen nur Name, Kennzeichen und Kilometerstand. Die Fahrdienstleitung will
auch wissen, was für ein Fahrzeug es ist und wie alt, und sie braucht Fahrzeugschein und
Fahrzeugbrief griffbereit – nicht im Ordner im Büro.

## Entscheidung

- **Fahrzeugart** (`Fahrzeug.typ`) als freier Text mit Vorschlägen aus den schon eingetragenen
  Arten. Keine feste Liste: Jede Tafel hat andere Fahrzeuge.
- **Erstzulassung** (`Fahrzeug.erstzulassung`) als Datum.
- **Papiere** als `FahrzeugDokument` je Fahrzeug: Fahrzeugschein, Fahrzeugbrief oder Sonstiges mit
  eigener Bezeichnung; Foto oder PDF bis 10 MB, verschlüsselt über `apps.core.privatdateien`.
  Mehrere je Art sind möglich (z. B. nach einer Ummeldung).
- **Wer darf:** sehen mit `touren.planen` oder `touren.fahrten` (Fahrdienstleitung), hinterlegen
  und entfernen nur mit `touren.planen`. Die Fahrer sehen die Papiere nicht. Entferntes kommt in
  den Papierkorb.
- Eine eigene Seite je Fahrzeug, erreichbar aus „Touren → Einrichten“.

## Begründung

- „Auswahl statt Freitext“ gilt, wo es feste Werte gibt; Fahrzeugmodelle sind je Tafel
  verschieden. Die Vorschläge halten die Schreibweise trotzdem einheitlich.
- Der Fahrzeugbrief ist ein Eigentumsnachweis und gehört nicht in jede Hand; deshalb verschlüsselt
  und nur für die Fahrdienstleitung.
- Kein neues Recht nötig: Wer Fahrzeuge einrichtet, pflegt auch ihre Papiere.

## Nachtrag: Verkaufte Fahrzeuge

- `Fahrzeug.verkauft_am`: Mit einem Verkaufsdatum ist das Fahrzeug archiviert. `Fahrzeug.save()`
  schaltet es dann aus (`aktiv = False`); es steht den Fahrern nicht mehr zur Wahl.
- Unter „Einrichten“ zeigt die Liste nur Fahrzeuge ohne Verkaufsdatum; verkaufte stehen darunter
  aufklappbar im Archiv mit dem Datum.
- Nichts wird gelöscht: Fahrten, Meldungen und Papiere bleiben, die Seite des Fahrzeugs ist weiter
  erreichbar. Ein Fahrzeug zu löschen würde das Fahrtenbuch lückenhaft machen.

## Nachtrag: Erinnerung an den TÜV

- Problem: Der „Nächste TÜV“ stand nur farbig in der Liste; ein naher Termin fiel niemandem auf.
- Zwei Monate und noch einmal einen Monat vor `Fahrzeug.tuev_bis` geht eine Mail über die
  Benachrichtigung `touren_tuev` (Empfänger unter „Post → Einstellungen → Mail-Empfänger“, zur
  Wahl alle mit `touren.fahrten`); das Fahrzeug steht bei ihnen auf der Startseite. Regeln nur in
  `apps/touren/tuev.py` (`stufe()`, `offene()`, `erinnern()` – je Stufe einmal, über
  `Modul.regelmaessig`; wer erst im letzten Monat dazukommt, bekommt nur die zweite Mail).
- „TÜV-Termin ist vereinbart“ (`tuev.bestaetigen()`, Recht `touren.fahrten` oder `touren.planen`)
  merkt sich, für welchen TÜV-Tag bestätigt wurde (`tuev_bestaetigt_fuer`), dazu wer, wann und auf
  Wunsch den Termin. Ein neuer „Nächster TÜV“ beginnt die Erinnerung deshalb von selbst von vorn,
  ohne dass jemand etwas zurücksetzen muss.
- Die Merker für gesendete Mails (`tuev_erinnert_*`) stehen nicht im Änderungsprotokoll.
