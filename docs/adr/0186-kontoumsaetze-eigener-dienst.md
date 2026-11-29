# ADR 0186: Kontoumsätze bei der Bank abholen – eigener Dienst mit AqBanking

## Problem

Spenden kommen als Überweisung aufs Konto der Tafel. Bisher gelangen sie über den Umweg eines
Vereinsprogramms nach bintafeln. Die Tafel möchte die Kontoumsätze direkt abholen, auch nachts
ohne Zutun. Ein eigenes Banking-Modul soll bintafeln dafür ausdrücklich **nicht** bekommen: Das
Protokoll der Banken (FinTS/HBCI), die TAN-Verfahren und ihre laufenden Änderungen sind eine
Aufgabe für sich. Außerdem darf der Prozess, der die Kundendaten verarbeitet, nicht selbst mit
Banken sprechen.

Ein Versuch (`docker/bankversuch/`) hat gezeigt, dass das freie Programm AqBanking die Umsätze
bei einer Sparkasse und einer Genossenschaftsbank ohne Bildschirm abholt – mit Freigabe in der
Banking-App (pushTAN, SecureGo plus) und danach auch ohne Rückfragen.

## Entscheidung

Ein eigener Dienst `bank` (`docker/bank/`, Debian mit AqBanking aus den Backports) spricht mit
der Bank. Er bedient AqBanking über dessen Befehle; bintafeln enthält keinen Banking-Code.

- Er steht im Compose-Profil `bank` und läuft nur, wenn die Tafel `COMPOSE_PROFILES=bank` und
  einen `BINTAFELN_BANK_SCHLUESSEL` in die `.env` einträgt.
- bintafeln spricht ihn im internen Netz über eine kleine HTTP-Schnittstelle an: Zugang
  einrichten, TAN-Verfahren wählen und Konten holen, Umsätze abholen, Stand abfragen, Freigabe
  melden, abbrechen, Ergebnis verwerfen, Zugang löschen. Jede Anfrage trägt den gemeinsamen
  Schlüssel.
- **Je Zugang ein eigener Ordner** (Kennung aus bintafeln) mit den Einstellungen von AqBanking:
  Bank, Anmeldename, Kennung dieses Geräts bei der Bank. Aufträge verschiedener Zugänge sind
  voneinander getrennt; je Zugang läuft höchstens einer.
- **Die PIN liegt nie im Dienst.** Sie kommt mit jedem Auftrag, steht für dessen Dauer in einer
  Datei im Arbeitsspeicher und wird danach gelöscht. Ob bintafeln sie verschlüsselt aufbewahrt
  oder jedes Mal abfragt, entscheidet die Person, der der Zugang gehört.
- **Freigabe in der Banking-App:** AqBanking fragt am Terminal, ob freigegeben wurde. Der Dienst
  führt die Befehle deshalb an einem Pseudo-Terminal aus und beantwortet diese eine Frage erst,
  wenn bintafeln die Freigabe meldet. Jede andere Rückfrage beendet den Auftrag. Ein Auftrag
  „allein“ (nachts) bricht bei der Frage ab und meldet „Freigabe nötig“ – ohne Bildschirm würde
  AqBanking die Bank sonst in einer Schleife fragen.
- **Nur die gewählten Konten:** Umsätze werden je Konto einzeln angefordert; ein Konto, das der
  Zugang nicht kennt, wird abgelehnt. Abgeholte Umsätze liegen nur im Arbeitsspeicher, bis
  bintafeln sie abgeholt hat.
- Alles, was als Argument an AqBanking geht, wird vorher geprüft (Bankleitzahl, Adresse nur
  https, Anmeldename, Kontokennungen). Fehlermeldungen gehen ohne längere Ziffernfolgen zurück.

## Begründung

- AqBanking ist freie Software, wird seit vielen Jahren gepflegt und folgt den Änderungen der
  Banken (zuletzt das Umsatzformat camt.052.001.08 der Genossenschaftsbanken). bintafeln muss das
  nicht nachbauen.
- Der getrennte Dienst hält Bankverbindungen und Zugangsdaten vom Programm mit den Kundendaten
  fern, so wie der Dienst `abruf` den Browser (ADR 0127). Tafeln, die das nicht brauchen, haben
  ihn nicht.
- Die Schnittstelle ist bewusst klein und kennt keine Überweisungen: Der Dienst kann nur lesen.

## Folgen

- Getestet ist der Dienst gegen ein nachgebautes AqBanking (`tests/bank/nachbau.py`,
  `tests/test_bank_dienst.py`); ob eine bestimmte Bank mitspielt, zeigt erst der Versuch mit ihr.
- Ändert AqBanking die Ausgabe seiner Befehle, müssen die Lesefunktionen in `docker/bank/bank.py`
  folgen (`verfahren_lesen()`, `konten_lesen()`, `umsaetze_lesen()`).
- Das Modul in bintafeln (Zugang auf „Mein Konto“, Liste der Umsätze, Übernehmen als Spende)
  folgt in eigenen Schritten.
