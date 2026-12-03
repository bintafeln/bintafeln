# ADR 0189: Bank-Dienst aus der Oberfläche einrichten, Banking-Programm mit jedem Update

## Problem

Der Dienst „bank“ (ADR 0186) wurde bisher nur auf dem Server eingeschaltet (`sudo ./betrieb bank`).
Viele Tafeln haben niemanden, der sich auf der Konsole anmelden kann. Dazu kommt: Das
Banking-Programm AqBanking ist ein fremdes Programm im Abbild des Dienstes. Docker merkt sich
gebaute Schritte; ohne Zutun bliebe deshalb über Monate dieselbe Fassung stehen, auch wenn es
Korrekturen gibt (etwa wenn eine Bank ihr Verfahren ändert).

bintafeln selbst darf weiterhin keinen Zugriff auf Docker bekommen (ADR 0043).

## Entscheidung

- **Ein fester Auftrag an den Update-Dienst.** Die Seite „Einstellungen → Verein → Kontoumsätze“
  zeigt, ob der Bank-Dienst läuft, und bietet sonst „Bank-Dienst einrichten“ an. Einen Knopf zum
  Ausschalten gibt es nicht: Das Modul wird wie jedes andere unter „Einstellungen → Systemsteuerung → Tafel
  und Module“ ausgeschaltet; den Dienst selbst nimmt nur der Befehl auf dem Server heraus.
  bintafeln legt dafür nur die Datei `dienst_auftrag.txt` in den gemeinsamen Ordner
  (`dienst=bank`, `aktion=an|aus`). Der Update-Dienst nimmt ausschließlich Dienste aus seiner
  eigenen festen Liste (`ZUSATZDIENSTE`) und nur „an“ oder „aus“ an und führt dann genau
  `./betrieb bank` bzw. `./betrieb bank aus` aus – nichts aus der Datei wird je als Befehl
  ausgeführt. Während eines Updates wird nicht geschaltet und umgekehrt.
- **Wer darf:** nur, wer das Programm aktualisieren darf (Recht `system.update`), nicht in der
  Demo. Ohne laufenden Update-Dienst zeigt die Seite stattdessen den Befehl für den Server.
- **`./betrieb bank aus`** hält den Dienst an, nimmt ihn aus `COMPOSE_PROFILES` und leert den
  Schlüssel. Bankzugänge und Umsätze in bintafeln bleiben; die Einstellungen des
  Banking-Programms im Volume ebenfalls.
- **Banking-Programm mit jedem Update frisch.** Das Abbild des Dienstes bekommt den Tag des Baus
  als Argument (`BINTAFELN_BAU_STAND`). Dadurch holt jedes Update von bintafeln die aktuelle
  Fassung von AqBanking aus der Paketquelle; am selben Tag wird nicht doppelt gebaut. Ein eigener
  Knopf „Banking-Programm aktualisieren“ ist damit nicht nötig.

## Begründung

Der Update-Dienst hat den Zugriff auf Docker schon und ist genau für solche fest umrissenen
Aufträge gebaut. Eine feste Liste und zwei feste Aktionen halten die Angriffsfläche so klein wie
beim Update selbst: Wer bintafeln übernähme, könnte höchstens den Bank-Dienst an- oder
ausschalten. Dass der Schlüssel beim Einschalten neu entsteht, ist unkritisch – ihn kennen nur
bintafeln und der Dienst.
