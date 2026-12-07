# ADR 0250: Kalender mit CalDAV (GMX)

## Problem

Vorstand und Gruppen einer Tafel führen ihre Termine heute in eigenen Kalendern, oft bei GMX. In
bintafeln stehen dazu Termine, die ohnehin bekannt sind (Schließzeiten der Ausgabestellen, Termine
der Neuanmeldung), aber nirgends zusammen. Gewünscht: ein Kalender in bintafeln, der GMX-Kalender
liest, auf Wunsch auch hineinschreibt, und sich exportieren und aufs Handy holen lässt.

## Entscheidung

- Zuschaltbares Modul `kalender` (ADR 0049) mit den Rechten „Kalender sehen“ (Vorgabe Büro) und
  „Kalender einrichten“. Je Kalender legt die Einrichtung fest, welche Rollen ihn sehen (leer = alle
  mit dem Recht) und welche eintragen (`termine.sichtbare()`, `darf_eintragen()`).
- Ein Kalender gilt nur in bintafeln oder wird über CalDAV (RFC 4791) abgeglichen. Der Client in
  `apps/kalender/caldav.py` braucht nur die Standardbibliothek. Sicherheit:
  - nur `https://` und nur Server mit öffentlichen Adressen (`pruefen()`, auch bei Weiterleitungen)
    – bintafeln wird kein Werkzeug, um Rechner im eigenen Netz anzusprechen. Ausnahme: Hostnamen,
    die der Betreiber in der `.env` unter `BINTAFELN_KALENDER_SERVER` freigibt (z. B. eine Nextcloud
    im Vereinsheim); in der Oberfläche lässt sich das nicht ändern;
  - Weiterleitungen und Verweise des Servers (Principal, Kalender-Heimat) nur beim selben Anbieter
    (gleiche Domain, `gleicher_anbieter()`; iCloud verteilt Konten auf mehrere Server), sonst Abbruch
    – das Passwort landet nie bei einem fremden Anbieter;
  - Antworten höchstens 10 MB, Zeitlimit 20 s, XML ohne DOCTYPE/ENTITY;
  - das Passwort liegt verschlüsselt (`apps.core.geheimnis`, ADR 0016) und wird nie angezeigt; bei
    der Suche nach Kalendern nur verschlüsselt in der Sitzung.
- Anbieter: jeder mit CalDAV (GMX, WEB.DE, Nextcloud/ownCloud, mailbox.org, iCloud, Posteo …).
  `kalender_suchen()` probiert die angegebene Adresse, dann `/.well-known/caldav` (RFC 6764) und
  `/remote.php/dav/` (Nextcloud/ownCloud). Google und Microsoft 365 verlangen OAuth und bleiben
  außen vor; für sie gibt es den Abo-Link in der Gegenrichtung.
- Lesen: `abgleich.abrufen()` holt die Termine von einem Jahr zurück bis zwei Jahre voraus, alle
  15 Minuten über `Modul.regelmaessig` und auf Knopfdruck. Die Termine sind ein Abbild des Servers:
  was dort fehlt, wird hier gelöscht (nicht über den Papierkorb).
- Schreiben nur, wenn beim Kalender „Änderungen an den Server schicken“ an ist. Jede Änderung geht
  zuerst an den Server und erst danach in die Datenbank (`abgleich.speichern()`), mit `If-Match` bzw.
  `If-None-Match: *` – hat jemand den Termin inzwischen anderswo geändert, meldet bintafeln das statt
  zu überschreiben. Bei vorhandenen Einträgen ändert bintafeln nur die eigenen Felder; Erinnerungen
  und Teilnehmer bleiben.
- Serien (RRULE) zeigt der Kalender mit `dateutil` aufgelöst, auch ausgelassene (EXDATE) und einzeln
  geänderte Termine (RECURRENCE-ID). Ändern lassen sich in bintafeln nur einfache Serien (täglich,
  wöchentlich, monatlich, jährlich, auf Wunsch mit Ende) ohne Ausnahmen (`termine.aenderbar()`);
  alles andere im Kalenderprogramm. Löschen geht immer.
- Termine aus bintafeln: Schließzeiten aktiver Ausgabestellen und, was Module über den neuen Hook
  `Modul.kalender(benutzer, von, bis)` liefern (zuerst die Warteliste: Tag, Uhrzeit, Ort, keine
  Namen). Sie lassen sich im Kalender ein- und ausblenden.
- Export: der gezeigte Zeitraum als `.ics`. Abo fürs Handy oder Outlook: persönlicher Link auf
  „Mein Konto“; gespeichert ist nur der SHA-256-Prüfwert des Schlüssels, der Link erscheint einmal.
  Bei jedem Abruf gelten die aktuellen Rechte der Person, gesperrte Konten bekommen nichts.
- Termine in Kalendern nur in bintafeln und ganze Kalender kommen beim Löschen in den Papierkorb
  (ADR 0073); auf dem CalDAV-Server bleibt beim Löschen eines Kalenders alles, wie es ist.

## Begründung

CalDAV ist der offene Standard, den GMX, Nextcloud, mailbox.org und andere anbieten; ein eigener
schlanker Client vermeidet eine weitere Abhängigkeit und lässt die Sicherheitsregeln an einer Stelle
prüfen. Das Abbild mit „Server zuerst“ verhindert zwei verschiedene Stände. Die Rechte je Rolle
erlauben Kalender nur für den Vorstand neben Kalendern für alle. Das Abo nur zum Lesen mit gehashtem
Schlüssel folgt dem Muster der Links für Monitore, ohne den Schlüssel im Klartext zu speichern.

## Nachtrag: leere Antwort auf die Abfrage nach Zeitraum

GMX beantwortet die Abfrage nach dem Zeitraum (`calendar-query`) bei manchen Kalendern mit einer
leeren Antwort, obwohl Termine darin liegen. Dann listet bintafeln alle Einträge des Kalenders auf
(`PROPFIND`), holt sie in Portionen (`calendar-multiget`), notfalls einzeln (`GET`), und behält nur
die im Zeitraum. Liefert der Server auch so nichts Lesbares, bleibt es ein Fehler, damit die
Termine in bintafeln nicht verschwinden.

## Nachtrag: gepackte Antworten

bintafeln bittet um ungepackte Antworten (`Accept-Encoding: identity`). Schickt ein Server
trotzdem gepackt (gzip/deflate), packt bintafeln aus, höchstens bis zur Größengrenze; der
Zeichensatz kommt aus `Content-Type`, eine Byte-Order-Mark am Anfang wird übergangen. Eine leere
Antwort hat eine eigene Meldung, damit sie sich von einer unlesbaren unterscheiden lässt.

## Nachtrag: Termine ziehen, Ansicht „Tag“

Termine lassen sich in Monat und Woche per Ziehen auf einen anderen Tag legen, ohne die Seite des Termins zu öffnen
(`views.termin_verschieben`, `static/js/kalender_ziehen.js`). Verschoben wird um ganze Tage in Ortszeit, damit die
Uhrzeit auch über die Zeitumstellung gleich bleibt; Dauer bleibt. Gespeichert wird wie beim Ändern über
`abgleich.speichern()`, ein CalDAV-Kalender bekommt die Änderung also sofort, ein Konflikt wird gemeldet und nichts
verschoben. Ziehbar ist nur ein einzelner Termin in einem Kalender, in dem die Person eintragen darf
(`Eintrag.verschieben`); Serien und ihre Ausnahmen bleiben beim Formular „Ändern“, weil unklar wäre, ob der eine
Termin oder die ganze Serie gemeint ist. Neu ist außerdem die Ansicht „Tag“ mit Ort und Beschreibung jedes Termins.
