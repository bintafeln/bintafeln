# ADR 0281: Anträge nur aus Deutschland – Aufrufe aus dem Ausland markieren oder abweisen

## Problem

Das Antragsformular ist öffentlich. Es kommen Anträge von Menschen, die gar nicht in Deutschland
sind und deshalb keine Kunden der Tafel werden können. Die Tafel möchte solche Aufrufe abweisen
und dabei in der Sprache des Landes sagen, warum.

## Entscheidung

- **Einstellung** `AntragEinstellungen.ausland` mit denselben drei Stufen wie das Einzugsgebiet
  (ADR 0083): nicht prüfen (Vorgabe), annehmen und markieren (`Antrag.gesendet_aus`), nicht
  annehmen (statt des Formulars die Seite `antraege/ausland.html`, Status 403).
- **Land erkennen** nur in `apps/antraege/herkunftsland.py`: aus der Adresse des Besuchers
  (`besucher_ip()`) und einer freien Länderliste (gemeinfrei, PDDL), die der Server einmal in der
  Woche selbst holt und in eine kleine Datei zum schnellen Nachschlagen umschreibt. Adressen der
  Quelle in `bintafeln/programm.py`, überschreibbar mit `BINTAFELN_LAENDERLISTE_V4`/`…_V6`.
- **Kein fremder Dienst:** Die Adresse der Besucher verlässt den Server nicht und wird nicht
  gespeichert. Gezählt wird nur je Tag und Land (`AuslandAbweisung`), gelöscht nach einem Jahr.
- **Im Zweifel annehmen:** Fehlt die Liste, ist sie nicht lesbar oder kennt sie die Adresse nicht
  (auch private Netze), wird niemand abgewiesen oder markiert.
- **Hinweis** immer auf Deutsch und in der Sprache des Landes (`sprachen.LAND_SPRACHE`), sonst in
  der gewählten Sprache des Formulars, sonst Englisch. Er nennt das erkannte Land und sagt, was
  tun kann, wer doch in Deutschland wohnt (WLAN statt ausländischer SIM-Karte, persönlich melden).
- **Notfall-Kopie:** Dort wird die Liste nicht geholt (`spiegel.aktiv()`).

## Begründung

- Ein Dienst im Internet, der zu jeder Adresse das Land nennt, bekäme die Adressen aller
  Besucher des Formulars. Eine Liste auf dem eigenen Server braucht das nicht.
- Die Erkennung ist nicht sicher: ausländische SIM-Karten und VPN-Dienste führen in beide
  Richtungen zu Fehlern. Deshalb ist die Vorgabe „nicht prüfen“, es gibt die mildere Stufe
  „markieren“, und der Hinweis nennt einen Ausweg.
- Die Liste ist rund 27 MB groß und ändert sich täglich ein wenig; ein Abruf je Woche genügt und
  gehört nicht ins Repository.

## Grenzen

- Die Texte in den 29 Sprachen sind nicht von Muttersprachlern geprüft.
- Wer das Formular umgehen will, kann es mit einem deutschen VPN-Dienst.
