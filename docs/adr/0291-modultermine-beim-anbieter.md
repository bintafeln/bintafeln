# ADR 0291: Termine aus Modulen auch im Kalender beim Anbieter

## Problem

Die Tafel kann die Termine eines Moduls (z. B. die Neuanmeldungen der Warteliste) in einen
gemeinsamen Kalender legen (ADR 0250, `Kalender.mit_quellen`). Bisher blendete bintafeln sie dort
nur in der eigenen Ansicht ein. Liegt der Kalender bei einem Anbieter, standen sie deshalb auf
anderen Geräten, die diesen Kalender zeigen, nicht – anders als Termine, die jemand direkt in den
Kalender einträgt.

## Entscheidung

- Ein Modul kann seine Termine zusätzlich ohne Blick auf eine Person anbieten:
  `Modul.kalender_alle(von, bis)`. Nur was das Programm verlassen darf – nie Namen. Die Warteliste
  bietet so Tag, Uhrzeit, Ort und die Anmerkung des Termins an.
- Liegt eine solche Quelle in einem Kalender bei einem Anbieter, in den bintafeln schreiben darf,
  schreibt `apps/kalender/nach_aussen.py` (`abgleichen()`, alle fünf Minuten) die kommenden Termine
  dorthin. Jeder steht als `Termin` mit `quelle` in der Datenbank – ein Abbild mit der festen
  Kennung des Moduls als UID.
- Führend bleibt das Modul. Was anderswo an einem Abbild geändert oder gelöscht wird, stellt der
  nächste Lauf wieder her; was im Modul geändert oder gelöscht wird, folgt beim Anbieter.
- In bintafeln zeigt die Termine weiter das Modul mit seinen Rechten und seinem Link; die Abbilder
  blendet der Kalender aus (`quelle=""` in `termine._aus_kalendern()`), sonst stünden sie doppelt.
- Vergangene Termine bleiben beim Anbieter stehen. Liegt die Quelle nicht mehr in dem Kalender,
  gehen die kommenden wieder weg.
- Eine Notfall-Kopie schreibt nie (`spiegel.aktiv()`).

## Begründung

Der Weg über den Abo-Link zeigt die Termine nur lesend in einem zusätzlichen Kalender und nur alle
paar Stunden. Die Tafel will sie dort haben, wo auch ihre übrigen Termine stehen. Das Abbild als
`Termin` nutzt den vorhandenen Abgleich (ETag, Konflikte, Fehler am Kalender) und braucht keine
zweite Schreiblogik. Dass das Modul führt, hält die Regel einfach: Es gibt nie zwei Stände, über
die jemand entscheiden müsste.
