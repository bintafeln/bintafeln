# ADR 0242: DATEV-Export der Buchungen

## Problem

Das Steuerbüro bucht in DATEV. Bisher musste die Kasse jede Buchung aus bintafeln abtippen oder
eine Liste weitergeben, die das Steuerbüro selbst umsetzt – auch die Barkasse und die Abrechnungen
der Ausgabestellen.

## Entscheidung

- Modul `bank` erzeugt einen DATEV-Buchungsstapel (Format EXTF, Version 700, Datenkategorie 21,
  Formatversion 13; Semikolon, CRLF, Windows-1252). Regeln nur in `apps/bank/datev.py`
  (`zusammenstellen()`, `datei()`, `vorschlaege_eintragen()`), Recht `bank.datev`, Seiten
  „Finanzen → Konten → DATEV-Export“ und „Finanzen → Einstellungen → DATEV-Export“.
- `DatevEinstellungen`: Kontenrahmen (SKR 03, 04, 49, 42), Berater- und Mandantennummer (von der
  Tafel eingetragen, nie im Code), Sachkontenlänge, Beginn des Geschäftsjahres, feste Gegenkonten
  (Spenden, Mitgliedsbeiträge, Geldtransit, Ungeklärtes, Einnahmen und Ausgaben der
  Ausgabestellen), Gegenkonto je Art der Ausgaben, Kostenstelle je Sphäre.
  `Bankkonto.datev_konto` ist das Geldkonto, `Kategorie.datev_konto`/`sphaere` (leer = wie die
  übergeordnete) das Gegenkonto.
- Gegenkonto in fester Reihenfolge: Umbuchung → Geldtransit, Spende → Spenden bzw.
  Mitgliedsbeiträge (Sphäre ideell), Kategorie → ihr Konto, sonst das Sammelkonto. Fehlt ein Konto,
  zeigt die Vorschau es und die Datei entsteht nicht.
- In ein Konto ohne Bank gebuchte Abrechnungen (Schlüssel `abrechnung-…`) werden in Einnahmen je
  Art und jede Ausgabe zerlegt, am Tag der Kassenbuchung; stimmt die Summe nicht, bleibt die
  Buchung, wie sie ist.
- Nicht umsatzsteuerpflichtig: kein BU-Schlüssel, Festschreibung 0, eine Datei je Geschäftsjahr.
- Vorschläge für Kontonummern nur, wo sie sicher sind (Kasse, Bank, Geldtransit, Sammelkonto);
  alles andere legt das Steuerbüro fest.

## Begründung

Der Buchungsstapel ist das Format, das jede DATEV-Kanzlei einliest. Weil die Kontenpläne der
Steuerbüros auseinandergehen, gibt bintafeln nur sichere Vorschläge vor. Die Sphäre geht als
Kostenstelle mit, weil Vereinskontenrahmen sie sonst über eigene Konten abbilden – beides ist so
möglich. Belege (Beleglink, Belegbilder) folgen in einem eigenen Schritt.

## Nachtrag: Belege als ZIP

Zum Export gibt es die zugeordneten Rechnungen und Belege des Zeitraums als ZIP
(`apps/bank/datev_belege.py`). Jede Datei heißt nach dem Belegfeld ihrer Buchung (`U<Nummer>`,
derselbe Wert wie in der DATEV-Datei), dazu der Name des Belegs; `belege.csv` im ZIP listet
Belegfeld, Datum, Betrag, Name, Verwendungszweck, Konto und Datei. Die Seite zeigt vorher, wie viele
Buchungen noch keinen Beleg haben – ohne Umbuchungen, Gebühren und übernommene Spenden. Das ZIP
gibt es auch, solange noch ein Konto fehlt. Die Spalte „Beleglink“ der DATEV-Datei bleibt leer:
Die Verknüpfung in DATEV braucht ein eigenes Format für den Belegtransfer und folgt erst, wenn
feststeht, auf welchem Weg das Steuerbüro Belege annimmt.
