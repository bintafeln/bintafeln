# Versuch: Kontoumsätze automatisch abholen

Dieser Ordner gehört **nicht** zum laufenden Programm. Er dient nur dazu auszuprobieren, ob sich
die Umsätze eines Bankkontos mit der freien Software AqBanking (FinTS/HBCI mit PIN und TAN) ohne
Bildschirm abholen lassen – als Vorarbeit für einen möglichen Dienst „bank“ in bintafeln.

**Stand:** ungeprüft. Das Skript ist nur so weit getestet, wie es ohne Bank geht (Zugang anlegen,
Aufbau der PIN-Datei). Ob der Abruf mit einer bestimmten Bank und pushTAN klappt, zeigt erst der
Versuch.

## Wo ausführen

Auf einem Rechner mit Docker, der ins Internet kommt und **nicht öffentlich erreichbar** ist –
z. B. der Test-Server im eigenen Netz. Nie auf einer öffentlichen Demo.

## Ablauf

```bash
cd docker/bankversuch
docker build -t bankversuch .
docker run -it --rm bankversuch
```

Das Skript fragt nach Bankleitzahl, FinTS-Adresse (mit Vorschlag), Anmeldename und – verdeckt –
nach der Online-Banking-PIN. Verlangt die Bank eine Freigabe, bestätigen Sie sie in der
Banking-App. Laufen über den Zugang mehrere Konten, fragt es nach der Kontonummer des Kontos, das
abgerufen werden soll – die anderen fragt es dann nicht ab. Am Ende steht eine **Zusammenfassung**: Programmversion, angebotene TAN-Verfahren, ob
die Schritte geklappt haben und wie viele Buchungen kamen. Inhalte der Umsätze zeigt es nicht,
längere Ziffernfolgen sind durch „…“ ersetzt.

## Was mit den Zugangsdaten geschieht

Sie liegen nur im Container. Wegen `--rm` wird er nach dem Lauf samt allem, was darin eingegeben
wurde, gelöscht. Das Abbild selbst enthält keine Zugangsdaten; entfernen lässt es sich mit:

```bash
docker rmi bankversuch
```

## Wenn es nicht klappt

- **Falsche Adresse:** Die FinTS-Adresse aus dem Verzeichnis kann veraltet sein. Die gültige
  nennt die Bank (Suche nach „FinTS“ oder „HBCI“ auf deren Seiten).
- **Kein passendes TAN-Verfahren / Freigabe kommt nicht an:** Die App-Freigabe („decoupled“)
  kennt AqBanking erst in neueren Versionen. Die Version steht oben in der Zusammenfassung.
