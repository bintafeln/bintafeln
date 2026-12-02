# ADR 0213: Betriebsanleitung als PDF und Übergabe-Notizen

## Problem

Das Handbuch im Programm erklärt die tägliche Arbeit. Wer aber eine Installation betreut oder
eines Tages übernimmt, braucht etwas anderes: woraus sie besteht, wie man installiert, sichert,
aktualisiert, Bank und Home Assistant anbindet, was bei Störungen zu tun ist – und welche Zugänge
es bei dieser Tafel gibt. Das stand verstreut in README, Handbuch und in den Köpfen.

## Entscheidung

- **Teil A** ist ein Text im Repository: `docs/betriebsanleitung.md`, in einfacher Auszeichnung,
  die sich auch auf GitHub lesen lässt. Er wird mit jeder Änderung an Betrieb und Einrichtung
  mitgepflegt.
- bintafeln erzeugt daraus bei jedem Abruf ein **PDF** (`apps/core/anleitung.py`) und hängt an:
  **Teil B**, was in dieser Installation eingerichtet ist (Name, Adresse, Version, Module,
  Mailserver, über den Hook `Modul.anleitung` z. B. Bankzugänge mit Bankleitzahl, FinTS-Adresse
  und Inhaber), und **Teil C**, die Übergabe-Notizen der Tafel.
- **Übergabe-Notizen** (`core.UebergabeNotiz`) pflegt die Tafel in der Oberfläche; der Text wird
  verschlüsselt gespeichert und steht nicht im Änderungsprotokoll.
- **Nie im PDF**: Passwörter, PINs, Schlüssel, Anmeldenamen und Kundennummern von Bankzugängen.
  Die Seite sagt das deutlich, auch im Formular der Notizen.
- Zwei Rechte: `system.anleitung` (lesen, PDF laden) und `system.uebergabe` (Notizen pflegen);
  zunächst nur Admin, die Tafel gibt sie z. B. dem Vorstand.

## Begründung

Das Repository ist öffentlich; was eine einzelne Tafel betrifft, kann dort nicht stehen. Die
Trennung in einen allgemeinen Text und in Angaben, die erst in der Installation dazukommen, hält
beides richtig: Der allgemeine Teil veraltet nicht, weil er mit dem Programm kommt, und der eigene
Teil verlässt die Installation nur als PDF in der Hand einer berechtigten Person.

Bankzugänge sind persönlich (ADR 0187) und für andere nicht sichtbar. Für die Übergabe genügt,
dass es sie gibt, bei welcher Bank und wem sie gehören – mehr nennt Teil B nicht.

Bilder kann die Anleitung später aus den Handbuch-Bildern übernehmen.
