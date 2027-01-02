# bintafeln

Freie Verwaltungssoftware für Tafeln – lizenziert unter der
[GNU Affero General Public License v3.0](LICENSE). Ohne Gewährleistung, siehe
[Gewährleistung und Haftung](#gewährleistung-und-haftung).

## 👉 [bintafeln installieren – hier klicken](#bintafeln-installieren--schritt-für-schritt)

Mit Anleitung Schritt für Schritt, ohne Vorkenntnisse.

> **Stand:** bintafeln läuft und wird laufend erweitert. Immer dabei sind:
>
> - **Kunden:** Kundenstamm mit Import und Bearbeitung, Kundenausweis, Online-Anträge in
>   29 Sprachen mit Aufnahme in den Kundenstamm
> - **Ausgabe:** Einlass mit Ampel, Kundenkonto und Kasse mit Kassenabschluss, Sonderaktionen
> - **Verein:** Adressen, Mitglieder, Spenden mit Zuwendungsbestätigungen, Serienbriefe
> - **Team:** Mitarbeitende, Rollen und Rechte, Personal mit Arbeitszeiterfassung
> - **Auswertung und Datenschutz:** Statistik, Datenimport aus CSV und Excel, Löschfristen,
>   Auskunft nach Art. 15 DSGVO
>
> Weitere Module schaltet jede Tafel in den Tafel-Einstellungen nach Bedarf ein:
>
> - **Rund um die Ausgabe:** Aufruf der Kundennummern (Monitor, Handy, Kiosk), Warteliste,
>   Wochenübersicht, Abrechnung der Ausgabestellen, Angebote mit Anmeldung, Listen
> - **Dienste und Touren:** Dienstplan der Verteilung, Fahrdienst, Touren mit Lieferscheinen am
>   Handy, Aushang-Monitore
> - **Finanzen:** Kontoumsätze von der Bank und PayPal, Spendenbelege aus WISO MeinVerein
> - **Organisation:** Kalender, Newsletter, Einladungen mit Zu- und Absage, Tickets, Links auf der
>   Startseite, Wetter, Gebäude (Anbindung an Home Assistant)
> - **Umstieg:** Übernahme aus einem anderen Tafelprogramm

**Gleich ausprobieren:** Die Demoversion läuft unter **<https://demo.bintafeln.de>** – ohne
Installation, mit erfundenen Daten. Die Zugänge stehen dort auf der Anmeldeseite; die Daten
werden jede Nacht zurückgesetzt.

## bintafeln installieren – Schritt für Schritt

**Für alle, die so etwas noch nie gemacht haben.** Sie brauchen keine Linux-Kenntnisse. Nehmen Sie
sich etwa eine Stunde Zeit; das meiste davon arbeitet der Rechner allein.

**Was passiert hier?** bintafeln läuft auf *einem* Rechner, der immer eingeschaltet bleibt. Alle
anderen (PC, Tablet, Handy) öffnen es einfach im Browser. Dort muss nichts installiert werden.

| Was haben Sie? | Ihr Weg |
|---|---|
| Einen alten PC oder Laptop, den Sie nicht mehr brauchen | **[Weg A: USB-Stick](#weg-a-alter-pc-mit-usb-stick)** – empfohlen |
| Nur einen Windows-PC, der weiter benutzt wird | **[Weg B: bintafeln-setup.exe doppelt anklicken](#weg-b-auf-einem-windows-pc-ohne-etwas-zu-löschen)** |
| Proxmox, Hyper-V oder VMware | [Weg C: fertige virtuelle Maschine](#weg-c-proxmox-hyper-v-vmware) |
| Einen Server mit Debian 13 | [Eine Zeile eingeben](#in-einer-zeile-installieren) |
| Noch gar nichts, erst einmal ansehen | [Demoversion im Browser](https://demo.bintafeln.de) |

### Weg A: Alter PC mit USB-Stick

> [!CAUTION]
> **Auf dem alten PC wird alles gelöscht** – Windows, Fotos, Dokumente. Sichern Sie vorher, was Sie
> noch brauchen. Auch der USB-Stick wird gelöscht.

**Das brauchen Sie**

- den alten PC oder Laptop (nicht älter als etwa 12 Jahre, mindestens 2 GB, besser 4 GB
  Arbeitsspeicher, 20 GB Festplatte) mit Bildschirm und Tastatur
- einen leeren USB-Stick mit mindestens 2 GB
- ein Netzwerkkabel vom alten PC zum Router (WLAN geht oft auch, Kabel ist einfacher)
- einen zweiten Rechner mit Internet, um den Stick vorzubereiten

**1. USB-Stick vorbereiten (am zweiten Rechner)**

1. Diese Datei herunterladen: **[bintafeln-installation.iso](https://github.com/bintafeln/bintafeln/releases/download/installationsmedium/bintafeln-installation.iso)**
   (nicht öffnen, nur speichern).
2. Das kostenlose Programm [balenaEtcher](https://etcher.balena.io) herunterladen und starten.
3. Den USB-Stick einstecken.
4. In balenaEtcher: „Flash from file“ anklicken und die heruntergeladene Datei wählen → „Select
   target“ anklicken und den USB-Stick wählen → „Flash!“ anklicken.
5. Warten, bis „Flash Complete!“ erscheint. Meldet Windows danach, der Datenträger müsse formatiert
   werden: **Abbrechen** anklicken. Den Stick herausziehen.

**2. Alten PC vom USB-Stick starten**

1. Den alten PC **ausschalten**. USB-Stick und Netzwerkkabel einstecken.
2. Einschalten und sofort mehrmals hintereinander die Taste für das Startmenü drücken. Welche das
   ist, hängt vom Hersteller ab:

   | Hersteller | Taste |
   |---|---|
   | Dell, Lenovo, Toshiba | F12 |
   | HP | F9 (oder Esc, dann F9) |
   | Acer | F12 |
   | Asus | F8 oder Esc |
   | Fujitsu | F12 |
   | MSI | F11 |

3. In der Liste den USB-Stick auswählen (oft steht dort „USB“ oder der Name des Sticks) und Enter
   drücken.
4. Es erscheint ein Menü. **„bintafeln installieren“** ist schon ausgewählt: Enter drücken.

Startet stattdessen Windows, waren Sie zu langsam – einfach noch einmal ab Punkt 1.

**3. Die Fragen beantworten**

Es kommen nur wenige Fragen:

1. *Nur ohne Netzwerkkabel:* Ihr WLAN auswählen und das WLAN-Passwort eingeben.
2. **Passwort** ausdenken und zweimal eingeben. Schreiben Sie es auf und bewahren Sie es gut auf. Es
   gehört zum Rechner selbst (Anmeldename `tafel`) und wird nur selten gebraucht.
3. **Festplatte:** „Geführt – vollständige Festplatte verwenden“ wählen, dann die Festplatte des
   PCs. Der USB-Stick steht oft auch in der Liste – das ist der mit der kleinen Größe, den **nicht**
   nehmen.
4. In der Übersicht „Partitionierung beenden und Änderungen übernehmen“ wählen.
5. **„Änderungen auf die Festplatten schreiben?“ – Ja.** Ab jetzt wird gelöscht.
6. *Nur bei manchen älteren PCs:* Wird gefragt, wohin der Bootloader „GRUB“ soll, dieselbe Festplatte
   wie bei Punkt 3 wählen.

Dann arbeitet der PC etwa 10 bis 20 Minuten. Erscheint „Installation abgeschlossen“, den
**USB-Stick herausziehen** und „Weiter“ wählen. Der PC startet neu.

**4. Warten, bis die Adresse erscheint**

1. Nach dem Neustart fragt der PC nach einer Domain. Wenn Sie nicht wissen, was das ist: **einfach
   Enter drücken.**
2. Jetzt richtet sich bintafeln ein. Das dauert 10 bis 30 Minuten, dabei läuft viel Text durch. Das
   ist richtig so, **nicht ausschalten**.
3. Am Ende steht auf dem Bildschirm eine Adresse, zum Beispiel
   `http://192.168.178.20`. Schreiben Sie sie auf.

**5. bintafeln öffnen**

1. An einem anderen Rechner, Tablet oder Handy **im selben Netz** den Browser öffnen und die Adresse
   oben in die Adresszeile eintippen, genau so, mit `http://`.
2. Namen Ihrer Tafel eingeben, erstes Konto anlegen – **fertig!**

Der alte PC muss eingeschaltet bleiben. Bildschirm und Tastatur brauchen Sie dort nicht mehr. Nach
einem Stromausfall einfach wieder einschalten, bintafeln startet von selbst.

### Weg B: Auf einem Windows-PC, ohne etwas zu löschen

bintafeln läuft hier in einem eigenen, abgetrennten Bereich auf Ihrem Windows-PC. Ihre Dateien und Windows
bleiben, wie sie sind. Der PC braucht Windows 10 oder 11, mindestens 8 GB Arbeitsspeicher und 20 GB
freien Platz. bintafeln ist nur erreichbar, solange dieser PC läuft und jemand angemeldet ist – gut zum
Ausprobieren, für den Alltag ist Weg A besser.

1. Diese Datei herunterladen: **[bintafeln-setup.exe](https://github.com/bintafeln/bintafeln/releases/download/installationsmedium/bintafeln-setup.exe)**
2. Die Datei **doppelt anklicken**. Erscheint „Der Computer wurde durch Windows geschützt“: auf „Weitere
   Informationen“ und dann „Trotzdem ausführen“ klicken. (Windows kennt das Programm noch nicht.
   Laden Sie es deshalb nur über den Link hier herunter.)
3. Fragt Windows, ob das Programm Änderungen vornehmen darf: **Ja**.
4. „Weiter“ und „Installieren“ anklicken und warten. Die Internetverbindung kann dabei kurz weg sein.
5. Ein schwarzes Fenster öffnet sich. Dort ein Passwort ausdenken und zweimal eingeben. Beim Tippen
   sieht man nichts, das ist richtig so. Aufschreiben!
6. Bei der Frage nach der Domain **einfach Enter drücken**. Dann 10 bis 30 Minuten warten, bis in dem
   Fenster eine Adresse steht.
7. Auf dem Desktop das Symbol **„bintafeln“** doppelt anklicken, Namen der Tafel eingeben, erstes Konto
   anlegen – **fertig!** Öffnet sich dort nichts, die Adresse aus dem schwarzen Fenster in den Browser
   eintippen; mit ihr kommen auch andere Geräte im selben Netz zu bintafeln.

Ist die Maus im schwarzen Fenster gefangen: die **linke Strg- und die linke Alt-Taste** zusammen drücken. Steht
unten rechts am Fenster etwas anderes, gilt diese Taste.
Das Fenster können Sie danach minimieren oder schließen („im Hintergrund weiterlaufen lassen“). bintafeln startet
künftig von selbst, sobald Sie sich an Windows anmelden. Der PC darf nicht in den Energiesparmodus gehen.

### Weg C: Proxmox, Hyper-V, VMware

Alle Abbilder: 40 GB Platte (wächst mit), 2 Prozessoren und 4 GB Arbeitsspeicher empfohlen. Beim ersten
Start an der Konsole Passwort und Domain eingeben, dann richtet sich bintafeln ein.

- **Proxmox:** [bintafeln-vm.qcow2](https://github.com/bintafeln/bintafeln/releases/download/installationsmedium/bintafeln-vm.qcow2) auf den
  Proxmox-Server laden, eine VM ohne Festplatte anlegen (BIOS: SeaBIOS) und die Platte einbinden:
  `qm importdisk VMID bintafeln-vm.qcow2 SPEICHER`. Danach die Platte unter „Hardware“ hinzufügen und
  unter „Optionen → Boot-Reihenfolge“ anhaken.
- **Hyper-V:** [bintafeln-vm-hyperv.zip](https://github.com/bintafeln/bintafeln/releases/download/installationsmedium/bintafeln-vm-hyperv.zip)
  entpacken, neue VM der **Generation 1** anlegen, „Vorhandene virtuelle Festplatte verwenden“, als
  Netzwerk einen externen Switch.
- **VMware oder VirtualBox von Hand:** [bintafeln-vm.ova](https://github.com/bintafeln/bintafeln/releases/download/installationsmedium/bintafeln-vm.ova) öffnen.

### Wenn etwas nicht klappt

| Was ist los? | Was hilft? |
|---|---|
| Der PC startet nicht vom Stick | Andere Taste probieren (Tabelle oben), anderen USB-Anschluss, Stick neu beschreiben |
| „Keine Verbindung zu GitHub“ | Netzwerkkabel prüfen, dann den PC neu starten – er versucht es von selbst noch einmal |
| Die Seite öffnet sich nicht | Ist das Gerät im selben Netz (kein Gast-WLAN, nicht mobiles Internet)? Steht `http://` davor, nicht `https://`? |
| Die Adresse vergessen | Bildschirm an den PC anschließen: Sie steht über der Anmeldung |
| Windows: Die Maus ist im schwarzen Fenster gefangen | Linke Strg- und linke Alt-Taste zusammen drücken. Steht unten rechts am Fenster etwas anderes (z. B. „Strg-Rechts“), diese Taste. Hilft nichts: Strg + Alt + Entf, dann „Abbrechen“ |
| Windows: Die Einrichtung dauert sehr lange | Steht unten im Fenster eine grüne Schildkröte, bremst Windows (Hyper-V) das Programm VirtualBox. Einfach warten, es läuft trotzdem |
| Windows: „Virtualisierung ausgeschaltet“ | Muss im BIOS des PCs eingeschaltet werden (Intel VT-x bzw. AMD-V/SVM). Lassen Sie sich helfen oder nehmen Sie Weg A |
| Nichts davon hilft | Bildschirm abfotografieren und [hier melden](https://github.com/bintafeln/bintafeln/issues) – bitte ohne Kundendaten |

### Bevor Sie echte Kundendaten eingeben

Bis hierher ist es eine Installation **zum Ausprobieren mit erfundenen Daten**. Für den echten Betrieb
fehlen noch zwei Dinge. Holen Sie sich dafür ruhig Hilfe:

1. **Eine Domain mit https**, damit alles verschlüsselt übertragen wird:
   [Entwicklungs- und Produktionsmodus](#entwicklungs--und-produktionsmodus)
2. **Eine Sicherung:** auf der Startseite „Jetzt einrichten“ anklicken, mehr dazu unter
   [Sicherung einrichten](#sicherung-einrichten)

Die Programm-Updates gehen ohne Technik: in bintafeln unter „Einstellungen → Systemsteuerung →
Update“ auf den Knopf drücken.

## In einer Zeile installieren

Für alle, die sich mit Linux auskennen: Auf einem frischen Server mit **Debian 13** anmelden und diese Zeile eingeben:

```bash
curl -fsSL https://raw.githubusercontent.com/bintafeln/bintafeln/main/installieren.sh | sudo bash
```

Das Skript prüft den Server, installiert alles Nötige (auch Docker), fragt nach Domain und
Zeitzone und nennt am Ende die Adresse für den Browser. Dort legen Sie den Namen der Tafel und
das erste Admin-Konto an – fertig. Einzelheiten und der Weg Schritt für Schritt von Hand stehen
unter [Installation](#installation-auf-debian-13-trixie-mit-docker).

## Ausprobieren auf einem alten Rechner im Heimnetz

Einfacher geht es mit dem [fertigen USB-Stick](#weg-a-alter-pc-mit-usb-stick). Hier steht der Weg von
Hand mit dem gewöhnlichen Debian.

Für einen Test braucht es **keinen gemieteten Server, keine Proxmox-Umgebung und keine Domain**.
Ein ausgedienter PC, Laptop oder Mini-PC im eigenen Netz genügt:

1. **Rechner:** 64-Bit-Prozessor, möglichst 4 GB Arbeitsspeicher (mindestens 2 GB) und 20 GB
   freier Platz; per Netzwerkkabel oder WLAN mit dem Router verbunden. Alles, was darauf ist,
   wird bei der Installation gelöscht. (Ein Raspberry Pi ist nicht erprobt.)
2. **Debian 13 installieren:** Das Installationsabbild „netinst“ von
   <https://www.debian.org/download> auf einen USB-Stick schreiben (z. B. mit
   [balenaEtcher](https://etcher.balena.io) oder Rufus), den Rechner davon starten und der
   Installation folgen. Bei der Softwareauswahl genügen **„SSH-Server“** und
   **„Standard-Systemwerkzeuge“** – eine Desktop-Oberfläche ist nicht nötig.
3. **Anmelden** – direkt am Rechner oder von einem anderen Rechner mit `ssh benutzer@IP` – und
   die Zeile von oben eingeben. Wer kein `sudo` eingerichtet hat (bei der Installation wurde ein
   root-Passwort vergeben), wechselt vorher mit `su -` zu root und lässt das `sudo` weg:

   ```bash
   apt update && apt install -y curl
   curl -fsSL https://raw.githubusercontent.com/bintafeln/bintafeln/main/installieren.sh | bash
   ```

4. Fragt das Skript nach der **Domain, einfach Enter drücken** (leer lassen). bintafeln läuft dann
   ohne https im Heimnetz, und das Skript nennt am Ende die Adresse, z. B. `http://192.168.178.20`.
5. Diese Adresse auf einem beliebigen Rechner, Tablet oder Handy im selben Netz im Browser
   öffnen, den Namen der Tafel und das erste Admin-Konto anlegen – fertig.

Die eigene IP-Adresse zeigt auch `hostname -I` auf dem Rechner oder die Geräteliste im Router.
Am besten gibt man dem Rechner im Router eine feste IP-Adresse, damit sie gleich bleibt. Für die
Kamera am Handy (Scanner, Fotos) braucht der Browser https – das lässt sich im Heimnetz
zuschalten, siehe [Testen im Heimnetz mit https](#testen-im-heimnetz-mit-https-für-die-kamera-am-handy).

Zum Test nur **erfundene Daten** verwenden. Für den echten Betrieb mit Kundendaten gehört
bintafeln auf einen Server mit Domain und https, eine Sicherung und regelmäßige Updates – siehe
[Installation](#installation-auf-debian-13-trixie-mit-docker).

**Schnell zum Ziel**

- [Demoversion ansehen](https://demo.bintafeln.de) – im Browser ausprobieren, nichts zu
  installieren
- [Ausprobieren auf einem alten Rechner](#ausprobieren-auf-einem-alten-rechner-im-heimnetz) –
  Debian 13 installieren, eine Zeile eingeben, im Heimnetz testen
- [Installation](#installation-auf-debian-13-trixie-mit-docker) – eine Tafel auf einem eigenen
  Server einrichten
- [Eigene Demoversion einrichten](docs/demo-einrichten.md) – neben einer bestehenden
  Installation oder öffentlich unter eigener Domain
- [So sieht es aus](#so-sieht-es-aus) – Bilder vom Programm
- [Mehrere Installationen auf einem Server](#mehrere-installationen-auf-einem-server)
- [Aktualisieren und Versionen](#aktualisieren)
- [Fachkonzept](docs/fachkonzept.md) · [Importformat](docs/importformat.md) ·
  [Entscheidungen (ADR)](docs/adr/README.md)

## So sieht es aus

Die Bilder stammen aus dem Handbuch im Programm und zeigen ausschließlich erfundene Daten. Die
orangen Nummern und Rahmen gehören zu den Erklärungen dort. Ein Klick zeigt das Bild groß; alle
weiteren liegen in [`static/hilfe/bilder`](static/hilfe/bilder).

<table>
<tr>
<td width="50%" valign="top"><a href="static/hilfe/bilder/erste-schritte-startseite.png"><img src="static/hilfe/bilder/erste-schritte-startseite.png" alt="Startseite"></a><br><strong>Startseite</strong><br>Menü links, Suche oben, Hinweise für den Tag.</td>
<td width="50%" valign="top"><a href="static/hilfe/bilder/einlass-kunde.png"><img src="static/hilfe/bilder/einlass-kunde.png" alt="Einlass mit Ampel"></a><br><strong>Einlass mit Ampel</strong><br>Kundennummer scannen: Grün, Gelb oder Rot mit dem Grund – dann die Abholung eintragen.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="static/hilfe/bilder/kunden-finden-liste.png"><img src="static/hilfe/bilder/kunden-finden-liste.png" alt="Kundenliste"></a><br><strong>Kundenliste</strong><br>Suchen beim Tippen, Filter nach Status, Kundengruppe und Ausgabetag, Spalten wählbar.</td>
<td width="50%" valign="top"><a href="static/hilfe/bilder/kasse-tag.png"><img src="static/hilfe/bilder/kasse-tag.png" alt="Kasse"></a><br><strong>Kasse</strong><br>Einnahmen des Tages je Ausgabestelle, mit Kassenabschluss als PDF.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="static/hilfe/bilder/antraege-formular.png"><img src="static/hilfe/bilder/antraege-formular.png" alt="Online-Antrag"></a><br><strong>Online-Antrag</strong><br>Öffentliches Formular in 29 Sprachen, mit Nachweisen als Foto.</td>
<td width="50%" valign="top"><a href="static/hilfe/bilder/warteliste-liste.png"><img src="static/hilfe/bilder/warteliste-liste.png" alt="Anträge und Warteliste"></a><br><strong>Anträge und Warteliste</strong><br>Anträge bearbeiten, zu Terminen einladen, in den Kundenstamm aufnehmen.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="static/hilfe/bilder/dienstplan-plan.png"><img src="static/hilfe/bilder/dienstplan-plan.png" alt="Dienstplan"></a><br><strong>Dienstplan</strong><br>Aufgaben je Ausgabetag, feste Besetzung, Ausfälle und Ersatz.</td>
<td width="50%" valign="top"><a href="static/hilfe/bilder/fahrdienst-plan.png"><img src="static/hilfe/bilder/fahrdienst-plan.png" alt="Fahrdienst"></a><br><strong>Fahrdienst</strong><br>Touren mit Fahrern und Beifahrern, Springer für Ausfälle.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="static/hilfe/bilder/statistik-abschnitt.png"><img src="static/hilfe/bilder/statistik-abschnitt.png" alt="Statistik"></a><br><strong>Statistik</strong><br>Abholungen, Haushalte und Personen als Diagramm, Tabelle und CSV.</td>
<td width="50%" valign="top"><a href="static/hilfe/bilder/ausweis-gestalten.png"><img src="static/hilfe/bilder/ausweis-gestalten.png" alt="Kundenausweis"></a><br><strong>Kundenausweis</strong><br>Ausweis mit Barcode selbst gestalten und als PDF drucken.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="static/hilfe/bilder/aushang-monitor.png"><img src="static/hilfe/bilder/aushang-monitor.png" alt="Aushang-Monitor"></a><br><strong>Aushang-Monitor</strong><br>Pläne und Hinweise auf einem Bildschirm im Lager, ohne Anmeldung.</td>
<td width="50%" valign="top"><a href="static/hilfe/bilder/mail-empfaenger.png"><img src="static/hilfe/bilder/mail-empfaenger.png" alt="Wer bekommt welche Mail"></a><br><strong>Wer bekommt welche Mail</strong><br>Alle Mails des Programms an einer Stelle einstellen.</td>
</tr>
</table>

Zum Ausprobieren gibt es die Demoversion unter <https://demo.bintafeln.de> mit rund 300
erfundenen Haushalten; wie man eine eigene einrichtet, steht in
[docs/demo-einrichten.md](docs/demo-einrichten.md).

## Funktionen des Grundgerüsts

- **Einstellungen ohne Speichern-Knopf** (ADR 0076): Auf allen Einstellungsseiten wird jede
  Änderung sofort gespeichert (Häkchen und Auswahl gleich, Textfelder kurz nach dem Tippen),
  neben dem Feld steht kurz „✓ gespeichert“; ungültige Werte zeigen eine rote Meldung am Feld,
  gespeichert bleibt der alte Wert. Nur Löschen fragt nach. Ohne JavaScript bleibt der Knopf.

- **Einrichtung im Browser:** Solange es keinen Admin gibt, öffnet sich automatisch
  die Einrichtungsseite. Dort werden der Name der Tafel und das erste Admin-Konto angelegt.
  Danach ist die Seite gesperrt.
- **Rollen und Rechte:** Rollen sind frei anlegbar und löschbar; jede Rolle bekommt einzeln
  ausgewählte Rechte (rund 45, z. B. „Kundenliste“, „Anschrift sehen“, „Abholungen buchen“,
  „Dokumente hochladen“). Mitgeliefert: Admin, Büro, Ausgabestelle,
  Verteilung, Kiosk, Fahrer, Beifahrer, Personal (siehe „Rollen und Rechte“ unten). Konten bekommen ihre Rollen unter
  „Mitarbeitende“.
- **Tafel-Einstellungen:** Name, Logo, Farbe (voreingestellt Tafel-Orange) und Anschrift der
  Tafel – in der Datenbank, nicht im Code. Dazu ein **Hintergrundbild** für die Anmeldeseite
  (volle Stärke) und wahlweise ein eigenes für die übrigen Seiten; dort regelt ein Schieber die
  Stärke von 0 % (nicht sichtbar) bis 100 %. Die Inhalte stehen weiter auf weißen Karten.
  Je Bereich lassen sich **weitere Bilder** hochladen (Modell `Hintergrundbild`); dann blendet
  `static/js/hintergrund.js` alle paar Sekunden (Einstellung, Vorgabe 60) langsam zum nächsten
  über, und der nächste Seitenaufruf beginnt mit dem nächsten Bild (sessionStorage).
  Ein eigenes **App-Symbol** (quadratisch, am besten 512 × 512 Pixel) erscheint im Browser-Tab
  und auf dem Startbildschirm von Handy und Tablet („Zum Home-Bildschirm“); ohne eigenes Bild
  das Symbol von bintafeln (`static/img/bintafeln-*.png`). Ausgeliefert unter
  `/app/symbol-<32|180|192|512>.png` und `/app/manifest.webmanifest`, auch vor der Anmeldung.
  In der App vom Home-Bildschirm öffnen PDFs (Ausweise, Serienbriefe, Vorschauen, Listen,
  Dankesbriefe) in einem eigenen Fenster mit „Fertig“; nach Formularen erst über „PDF öffnen“.
  Hintergrundbilder und Logo werden beim Hochladen verkleinert (`apps/core/bilder.py`: längste
  Seite 1920 bzw. 800 Pixel, ohne Bilddaten wie den Aufnahmeort); große, schon vorhandene Bilder
  verkleinert das Update einmalig (das Original bleibt als Datei liegen). Caddy lässt sie einen
  Tag zwischenspeichern. Vorher dauerte das Anmelden mit einem Handyfoto als Hintergrund über
  eine langsame Leitung viele Sekunden.
- **Speicher und Fotos** (ADR 0064, „Einstellungen → Systemsteuerung → Speicher und Fotos“):
  Hochgeladene Fotos (Quittungen, Dokumente, Belege, Führerscheinkopien, Antragsanhänge) werden
  beim Speichern verkleinert – Größe (Vorgabe 1600 Pixel), Qualität (Vorgabe 75 %) und
  Graustufen sind einstellbar, PDFs bleiben unverändert. Die Seite zeigt den belegten Platz,
  verkleinert vorhandene Fotos nachträglich (Originale bleiben daneben) und löscht die Originale
  erst, wenn eine Sicherung höchstens 24 Stunden alt ist. **Alle Dateien** listet jede
  hochgeladene Datei mit Bereich, wozu sie gehört, Größe und Datum (filtern nach Bereich,
  sortieren nach Größe oder Datum, ohne Inhalte). Dateien, die zu keinem Datensatz mehr gehören
  (auch nicht im Papierkorb) und älter als ein Tag sind, lassen sich nach einer frischen
  Sicherung löschen.
- **Änderungsprotokoll:** Wer hat wann welchen Datensatz geändert (mit Feldern vorher/nachher).
  Passwörter werden nie protokolliert.
- **Zwei-Faktor-Anmeldung:** Jede Person richtet sie unter „Mein Konto“ selbst ein
  (QR-Code für die Authenticator-App, dazu 10 Notfallcodes). Für welche Rollen sie Pflicht ist,
  steht in der jeweiligen Rolle; voreingestellt sind Admin, Büro und Personal.
- **Sicherung:** täglich und verschlüsselt, mit Wiederherstellung und Update per Befehl
  (`./betrieb`). Die Startseite zeigt Admins den Stand der Sicherung.
- **Kundenstamm (im Aufbau):** Datenmodell für Haushalte, Personen, Abholberechtigte, Sperren,
  Anmerkungen und Kundengruppen. Unter „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“ legt ein Admin fest, welche
  Angaben erfasst werden, und richtet eigene **Zusatzfelder** ein (z. B. „Schwerbehindert“).
  **Import** mit Prüfbericht unter „Kunden“; Liste und Suche folgen.
- **Hilfe im Programm:** ein ausführliches Handbuch („Hilfe“ im Menü), das nur die Kapitel
  zeigt, die zu den Rechten des Kontos passen (ADR 0038). Bilder mit Pfeilen und Rahmen in
  Tafel-Orange zeigen in allen Kapiteln mit einer Oberfläche, wo man was tut; ein
  Klick zeigt sie groß. Sie entstehen automatisch mit erfundenen Daten:
  `BINTAFELN_HILFE_BILDER=1 .venv/bin/pytest -m e2e tests/e2e -k hilfe_bild` legt sie
  neu in `static/hilfe/bilder/` ab. Ohne die Variable prüft der e2e-Lauf in CI nur, dass jedes
  markierte Element noch da ist.
- **Menü links** mit wenigen, aufklappbaren Bereichen: Start, **Ausgabestelle** (Einlass, Kasse,
  Kundenliste, Abrechnung, Wochenübersicht, Sonderaktionen, Korrekturwünsche, alle
  Ausgabestellen), **Kunden**, **Finanzen** (Konten: Kontoumsätze, Personalkosten,
  Lastschriften; Spenden), **Kalender**, **Dienstpläne und Touren** (Meine Einsätze, Plan
  Verteilung, Plan Fahrdienst, darunter alles zu den Touren), **Gebäude**, **Statistik und
  Listen**, **Verein** (Mitglieder, Adressen, Team), **Anträge und Warteliste**, **Post und
  Formulare** (Post an und von den Ausgabestellen, Serienbriefe, Formulare), Einstellungen, Hilfe.
  „Meine Arbeitszeit“ steht nur bei Mitarbeitenden, die stempeln, unter „Dienstpläne und Touren“; „Mein
  Konto“ öffnet der eigene Name oben rechts. Module hängen sich in die passenden Bereiche ein
  (`apps/core/menue.py`). Der Knopf « oben im Menü fährt es ein, » holt es zurück (Wahl bleibt im
  Browser, `static/js/menue_einfahren.js`). Ein Bereich klappt erst seine Einträge und Untergruppen auf, eine
  Untergruppe (z. B. Wochenübersicht, Kundenstamm) erst beim Anklicken ihre Einträge. Liegt ein
  aufgeklappter Punkt weit unten, schiebt sich das Menü (auf dem Handy die Seite) so weit hoch,
  dass alle Unterpunkte zu sehen sind; der Titel bleibt sichtbar. Die
  Kundenliste steht nur einmal im Menü: am Einlass (ohne „alle Ausgabestellen“) unter
  „Ausgabestelle“, sonst als „Kunden einsehen“ unter „Kunden“. Die Einstellungen haben Untermenüs (Tafel, Kunden, Ausgabe, Verein,
  Mitarbeitende, Systemsteuerung). Jede Rolle sieht nur, was sie darf. Auf Handys (unter 768 Pixel Breite) öffnet „☰ Menü“ das Menü.
- Deutsche, mobilfreundliche Oberfläche (Django-Templates + HTMX, ohne externe CDNs). Nach dem
  Absenden eines Formulars bleibt die Seite an der Stelle, an der man war; „Vorschau“ und „Prüfen“
  springen direkt zum Ergebnis (`static/js/position.js`, Knöpfe mit `data-ziel`).

## Aufbau

| Dienst  | Aufgabe |
|---------|---------|
| `app`   | Django-Anwendung (gunicorn). Führt beim Start die Migrationen automatisch aus. |
| `db`    | PostgreSQL 17 |
| `proxy` | Caddy: liefert statische Dateien aus und sorgt im Produktionsmodus für TLS. |
| `backup` | Tägliche, verschlüsselte Sicherung von Datenbank und hochgeladenen Dateien. |

Die gesamte Konfiguration steht in der Datei `.env` (Vorlage: [`.env.example`](.env.example)).

## Installation auf Debian 13 (Trixie) mit Docker

Die folgenden Befehle als Benutzer mit `sudo`-Rechten ausführen.

### Schnell: ein Befehl

Auf einem frischen Debian 13 genügt eine Zeile (als Benutzer mit `sudo`-Rechten oder als root):

```bash
curl -fsSL https://raw.githubusercontent.com/bintafeln/bintafeln/main/installieren.sh | sudo bash
```

Fehlt `curl`, vorher `sudo apt update && sudo apt install -y curl`. Das Skript

1. installiert, was fehlt (`git`, `curl`, `openssl`),
2. lädt bintafeln nach `/opt/bintafeln`,
3. **prüft den Server** und sagt verständlich, was nicht passt: zu wenig Arbeitsspeicher
   (empfohlen 2 GB) oder Plattenplatz (mindestens 5 GB), Port 80/443 schon von einem anderen
   Programm belegt, Domain zeigt noch nicht auf diesen Server,
4. installiert Docker, falls nötig (nach Rückfrage),
5. legt die `.env` mit zufälligen Schlüsseln an und fragt dabei nach **Domain** (leer lassen =
   Betrieb ohne https über `http://<IP>`, zum Ausprobieren) und **Zeitzone**,
6. startet bintafeln, wartet, bis es bereit ist, und nennt die Adresse für den Browser.

Danach weiter mit „5. Einrichten“. Nichts Vorhandenes wird überschrieben: Ein zweiter Aufruf
macht dort weiter, wo der erste aufgehört hat. Anderer Ordner: `… | sudo BINTAFELN_ORDNER=/pfad bash`.

Wer das Programm lieber selbst herunterlädt (Schritt 2 unten), ruft danach im Ordner
`./betrieb installieren` auf – das erledigt die Punkte 3 bis 6 genauso. Wer jeden Schritt selbst
nachvollziehen will, folgt der ausführlichen Anleitung.

### 1. Docker installieren

```bash
sudo apt update
sudo apt install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

sudo tee /etc/apt/sources.list.d/docker.sources > /dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Signed-By: /etc/apt/keyrings/docker.asc
EOF

sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Optional, damit `docker` ohne `sudo` funktioniert (danach ab- und wieder anmelden):

```bash
sudo usermod -aG docker "$USER"
```

### 2. bintafeln herunterladen

```bash
sudo git clone https://github.com/bintafeln/bintafeln.git /opt/bintafeln
sudo chown -R "$USER": /opt/bintafeln
cd /opt/bintafeln
```

### 3. Konfiguration anlegen

```bash
cp .env.example .env
chmod 600 .env
# Zufällige Schlüssel eintragen:
sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$(openssl rand -hex 32)|" .env
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" .env
```

Die beiden `sed`-Zeilen tragen die Schlüssel von selbst ein; abtippen muss man nichts. Danach
stehen in der `.env` zwei Zeilen dieser Art – ein langer Zufallswert hinter dem Gleichheitszeichen,
ohne Leerzeichen und ohne Anführungszeichen:

```ini
DJANGO_SECRET_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
POSTGRES_PASSWORD=0123456789abcdef0123456789abcdef0123456789abcdef
```

Das ist nur ein **Beispiel, wie es aussieht** – diese Werte nicht übernehmen. Jede Installation
braucht eigene, zufällige Werte. Prüfen lässt sich das mit
`grep -E "^(DJANGO_SECRET_KEY|POSTGRES_PASSWORD)=" .env` (zeigt die beiden Zeilen an). Wer lieber
von Hand einträgt: mit `openssl rand -hex 32` einen Wert erzeugen und hinter `DJANGO_SECRET_KEY=`
einfügen, mit `openssl rand -hex 24` einen zweiten für `POSTGRES_PASSWORD=`.

Weitere Werte (Domain, Ports, Zeitzone) bei Bedarf in `.env` anpassen – siehe Kommentare
in der Datei.

### 4. Starten

```bash
docker compose up -d
```

Der erste Start baut das Image und dauert einige Minuten. Den Zustand zeigt
`docker compose ps`; alle Dienste sollten nach kurzer Zeit laufen (`app` als *healthy*).

### 5. Einrichten

Im Browser `http://<IP-des-Servers>` öffnen. Die Einrichtungsseite erscheint automatisch:
Namen der Tafel und das erste Admin-Konto eintragen. Direkt danach richtet der Admin die
[Zwei-Faktor-Anmeldung](#zwei-faktor-anmeldung) ein; dafür eine Authenticator-App auf dem Handy
bereithalten. Anschrift und Logo lassen sich danach unter **Einstellungen** ergänzen.

### Testen im Heimnetz mit https (für die Kamera am Handy)

Im Entwicklungsmodus läuft bintafeln über `http://IP`. Browser geben die Kamera aber nur über
https frei. Für Tests im Heimnetz in der `.env` die IP des Servers eintragen:

```bash
BINTAFELN_HEIMNETZ_ADRESSE=192.168.178.20   # Beispiel, eigene IP einsetzen
docker compose up -d
```

Dann ist bintafeln zusätzlich unter `https://192.168.178.20` erreichbar; `http://` geht weiter.
Caddy stellt das Zertifikat selbst aus, deshalb warnt der Browser beim ersten Aufruf: „Erweitert“
→ „Weiter zu …“ wählen. Danach fragt das Handy wie gewohnt nach der Kamera. Im Produktionsmodus
(`BINTAFELN_DOMAIN` gesetzt) wird die Variable nicht gebraucht (ADR 0041).

### 6. Sicherung einrichten

In bintafeln unter „Einstellungen → Systemsteuerung → Sicherungen“ auf „Sicherung einrichten“ klicken und
den angezeigten privaten Schlüssel sicher und getrennt vom Server aufbewahren, siehe
[Sicherung einrichten](#sicherung-einrichten).

### Servergröße und Swap (wichtig bei kleinen Servern)

bintafeln läuft gut auf einem kleinen VPS. Einige Aufgaben brauchen aber kurzzeitig viel
Arbeitsspeicher – vor allem die **Ausweisprüfung** (sie liest Ausweis-Fotos mit rechenstarken
Bibliotheken). Hat der Server **nur 2 GB RAM** und **keinen Swap**, kann der Speicher in solchen
Spitzen volllaufen; dann reagiert der Server auf nichts mehr und lässt sich nur durch einen
Neustart beim Hoster wieder erreichen.

Dagegen hilft zweierlei. bintafeln bringt den ersten Teil schon mit: In `docker-compose.yml` hat
jeder Dienst eine **Speicherobergrenze**. Läuft ein Dienst aus dem Ruder, wird nur dieser Container
beendet und automatisch neu gestartet – der Server selbst bleibt erreichbar (ADR 0111). Die Grenzen
lassen sich in der `.env` an die Servergröße anpassen (`BINTAFELN_APP_SPEICHER`, `BINTAFELN_WORKER`;
siehe Kommentare dort).

Den zweiten Teil – eine **Swap-Datei** – richtet man einmalig auf dem Server ein. Swap ist
ausgelagerter Speicher auf der Festplatte; er fängt kurze Spitzen ab, statt dass der Server
einfriert. Einmalig als Benutzer mit `sudo`:

```bash
sudo fallocate -l 2G /swapfile        # 2 GB Swap-Datei anlegen
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
# Dauerhaft (bleibt nach einem Neustart aktiv):
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
# Schonender swappen (erst spät auf die Platte ausweichen):
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swappiness.conf
sudo sysctl -p /etc/sysctl.d/99-swappiness.conf
```

Mit `free -h` lässt sich prüfen, dass unter „Swap“ jetzt 2 GB stehen. Auf einem Server mit 4 GB RAM
oder mehr ist Swap weniger wichtig, schadet aber nicht.

## Zwei-Faktor-Anmeldung

Bei der Anmeldung wird zusätzlich zum Passwort ein 6-stelliger Code aus einer
Authenticator-App verlangt (z. B. Aegis, FreeOTP, Google Authenticator). Das Anmeldefenster
fragt zuerst nur Benutzername und Passwort; ist Zwei-Faktor eingerichtet, folgt ein eigenes
Fenster für den Code (5 Minuten gültig, höchstens 5 Versuche).

**Schutz vor Durchprobieren:** Nach 5 falschen Passwörtern ist ein Benutzername 15 Minuten
gesperrt (beides einstellbar unter „Einstellungen → Systemsteuerung → Anmeldung und Zwei-Faktor“;
ein Admin hebt die Sperre bei der Person mit „Anmelde-Sperre aufheben“ sofort auf, ADR 0120) – auch das richtige Passwort wird dann kurz abgewiesen (eine richtige Anmeldung setzt den
Zähler sofort zurück). Der Zähler liegt im gemeinsamen Datenbank-Cache (ADR 0093), gilt also über
alle Server-Prozesse und übersteht ein Update.

- **Einrichten:** „Mein Konto“ → „Jetzt einrichten“, QR-Code scannen, Code eingeben. Danach
  erscheinen einmalig **10 Notfallcodes**. Jeder funktioniert einmal anstelle der App.
- **Pflicht je Rolle:** in der Rolle („Verein → Einstellungen → Rollen und Rechte“) per Häkchen.
  Voreingestellt: Admin, Büro und Personal.
  Wer eine Pflicht-Rolle hat, wird nach der Anmeldung direkt zur Einrichtung geleitet und kann
  bis dahin nichts anderes öffnen. Auch der erste Admin richtet sie direkt nach der
  Einrichtungsseite ein.
- **Handy verloren:**
  1. mit einem Notfallcode anmelden und unter „Mein Konto“ neu einrichten, oder
  2. ein Admin setzt sie unter „Mitarbeitende“ → Person → „Zwei-Faktor zurücksetzen“ zurück, oder
  3. als letzter Ausweg auf dem Server, falls sich kein Admin mehr anmelden kann:

     ```bash
     docker compose exec app python manage.py zwei_faktor_zuruecksetzen BENUTZERNAME
     ```

- **Gerät merken:** Unter „Einstellungen → Systemsteuerung → Anmeldung und Zwei-Faktor“ stellt
  ein Admin ein, wie lange ein Gerät vertraut werden darf (aus, 1, 7, 14, 30 oder 90 Tage; gilt
  für alle Rollen). Wer bei der Anmeldung mit Code „Diesem Gerät … vertrauen“ anhakt, braucht auf
  diesem Browser so lange keinen Code, das Passwort weiterhin. Im Browser liegt nur ein
  signiertes Cookie, in der Datenbank eine Prüfsumme. Ungültig wird das Gerät nach Ablauf, nach
  einer Passwortänderung, nach neuer Einrichtung oder Zurücksetzen der Zwei-Faktor-Anmeldung und
  wenn es unter „Mein Konto“ (eigene Geräte) oder bei „Mitarbeitende“ (Admin) entfernt wird.
- **Anmeldefeld schwebt herein:** Beim Aufruf der Anmeldeseite schwebt das Anmeldefeld von links
  unten an seinen Platz (nicht nach einer falschen Eingabe und nicht bei „Bewegung reduzieren“).
- **Überraschungen an Festtagen** (ADR 0079): Auf der Anmeldeseite fliegen zu Halloween
  (24.–31.10.) Fledermäuse, zu Karneval (Weiberfastnacht bis Veilchendienstag) Luftschlangen und
  Konfetti, zu Ostern (Palmsonntag bis Ostermontag) hoppeln zwei Osterhasen, zu Nikolaus (5./6.12.)
  und Weihnachten (20.–26.12.) kommt der Nikolaus im Schlitten – einmal je Aufruf, nur
  Dekoration, aus bei „Bewegung reduzieren“. Abschaltbar unter „Anmeldung und Zwei-Faktor“.
  Vorschau: `/konten/anmelden/?anlass=halloween` (auch `karneval`, `ostern`, `nikolaus`).
  „Aus“ entfernt alle vertrauten Geräte.

Einrichten und Entfernen stehen im Änderungsprotokoll, Schlüssel und Codes nie.

## Rollen und Rechte

„Verein → Einstellungen → Rollen und Rechte“ (Admin; andere nur mit dem Recht „Rollen und Rechte“):

- **Liste** aller Rollen mit Zahl der Rechte, Zahl der Konten und Pflichten.
- **Neue Rolle** oder eine Rolle öffnen: Name, Beschreibung, Pflichten (Zwei-Faktor-Anmeldung,
  Belehrung nach Infektionsschutzgesetz, Führerschein; die beiden letzten erzeugen
  Wiedervorlagen bei den Mitarbeitenden) und die **Rechte**, gruppiert nach Bereich (Einlass und
  Kasse, Kunden, Anträge, Mitarbeitende und Personal, Einstellungen) mit „alle“/„keine“ je
  Bereich.
- Seiten ohne Recht fehlen im Menü und lassen sich auch über die Adresse nicht öffnen; Teile
  einer Seite (z. B. Anschrift, Kundenkonto, Dokumente) erscheinen nur mit dem passenden Recht.
  Hat ein Konto mehrere Rollen, gelten alle ihre Rechte zusammen.
- **Admin** hat immer alle Rechte und lässt sich weder beschneiden noch löschen, damit sich
  niemand aussperrt.
- **Nur eigene Rechte weitergeben:** Wer nicht Admin ist, kann nur Rechte setzen oder entfernen,
  die er selbst hat (andere sind grau und bleiben), und nur Rollen löschen oder vergeben, deren
  Rechte er alle selbst hat.
- **Löschen** einer Rolle nimmt sie allen Konten weg.
- Die mitgelieferten Rollen haben nach dem Update genau die Rechte, die sie vorher hatten. Die
  früheren Schalter „Zwei-Faktor Pflicht für …“, „Büro darf Mitarbeitende verwalten“ und
  „Ausgabe sieht Zusatzfelder der besonderen Kategorie“ sind in die Rollen gewandert
  (ADR 0033).

### Mitarbeitende einer Ausgabestelle

Unter „Verein → Team“ (Ehrenamtliche bzw. Angestellte) lässt sich jedes Konto einer oder mehreren **Ausgabestellen**
zuordnen. Wer zugeordnet ist, ruft nur Kunden auf, deren Kundengruppe zu einer dieser
Ausgabestellen gehört: in der Kundenliste, auf der Haushaltsseite und am Einlass. Bei einem
anderen Kunden erklärt bintafeln, warum („Kunde 200 gehört zur Ausgabestelle „Nord“ …
Sie sind der Ausgabestelle „Mitte“ zugeordnet …“). Ohne Zuordnung gibt es keine Einschränkung;
mit dem Recht „Kunden aller Ausgabestellen aufrufen“ (Vorgabe: Admin und Büro) ebenfalls nicht
(ADR 0034).

Gibt eine Ausgabestelle an mehreren Tagen aus, filtert die Kundenliste nach **Ausgabetag**. Sie
startet mit dem eigenen Tag (Feld „Ausgabetage“ bei den Mitarbeitenden; sonst der heutige, falls
an dem Tag Ausgabe ist). „Anzeigen“ wählt 25 (Vorgabe), 50, 100 oder alle Haushalte je Seite. Mit dem Recht „Kundenliste als CSV-Datei exportieren“ (Vorgabe: Büro und
Ausgabe) lädt „Als CSV exportieren (Excel)“ die gefilterte Liste herunter; die Spalten wählt der
Admin unter „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“, Kontaktdaten, Kontostand und Art.-9-Felder
bleiben ohne das passende Recht leer, und jeder Export steht im Zugriffsprotokoll (ADR 0058).
Die Kundenliste zeigt dieselben Spalten wie der Export (Einstellung „Spalten der Kundenliste und
des Exports“); unter „Spalten wählen“ blendet jede Person einzelne für ihr Konto aus
(`Benutzer.kundenliste_aus`). Die Spalten sind per Klick sortierbar (der Export übernimmt die
Sortierung; Spalten mit Recht nur mit diesem Recht),
„Letzter Besuch“ steht wie überall mit Uhrzeit der letzten Abholung, und in allen Listen mit
mehreren Seiten steht die Blätterleiste oben und unten (`{% blaettern seite %}` aus
`apps/core/templatetags/liste.py`). Kundenliste, Anträge, Adressen, Spenden, Mitglieder und das
Modul Listen haben ganz links ein **Auswahlkästchen** je Zeile (im Kopf: alle/keine); Export und
Druck nehmen die angehakten Zeilen, ohne Haken alle (`{% auswahl_formular %}`,
`apps/core/listenauswahl.py`, `static/js/auswahl.js`).

## Mitarbeitende

**Konten der Ausgabestellen** (ADR 0059): Für Einlass-Tablets, die wechselnde Personen bedienen,
bekommt jede Ausgabestelle unter „Ausgabestelle → Einstellungen → Ausgabestellen-Konten“ ein eigenes Konto. Anmeldung mit
dem **Namen der Ausgabestelle** und Passwort, ohne Zwei-Faktor; Rolle Ausgabestelle, nur Kunden dieser
Ausgabestelle; Abmeldung nach 30 Minuten ohne Eingabe (nur Seitenaufrufe, Formulare, Suchen und Klicks zählen,
nicht das Nachladen im Hintergrund, ADR 0249). Auch ein Tablet, das schläft oder dessen Browser im
Hintergrund liegt, wird so abgemeldet: Der Server beendet solche Anmeldungen alle fünf Minuten
selbst und trägt sie im Anmeldeprotokoll ein; ebenso endet die Anmeldung von Mitarbeitenden nach
spätestens zehn Stunden ohne Seitenaufruf mit dem Eintrag „Sitzung abgelaufen“ (ADR 0254). Nach 5 falschen Passwörtern ist die
Anmeldung eines Kontos 15 Minuten gesperrt (gilt für alle Konten). Zwei-Faktor sehen diese
Konten nur, wenn unter „Einstellungen → Systemsteuerung → Anmeldung und Zwei-Faktor“ freigeschaltet
(Vorgabe aus; beim Ausschalten werden eingerichtete Geräte dieser Konten entfernt). „Meine Daten“
(Auskunft) gibt es für sie nicht.

„Mitarbeitende“ im Menü (mit dem Recht „Mitarbeitende anlegen, bearbeiten, sperren“; Admin
immer). Rollen vergeben kann man nur, wenn man selbst alle Rechte der Rolle hat; Admin-Konten
bearbeitet nur ein Admin. Rollen, die man nicht vergeben darf, bleiben beim Bearbeiten erhalten.

- **Anlegen:**
  - Benutzername, Name, E-Mail (optional), Beschäftigung (ehrenamtlich oder fest angestellt)
    und Rollen per Häkchen.
  - bintafeln zeigt danach **einmal** ein Startpasswort, das man persönlich weitergibt.
  - Bei der ersten Anmeldung muss die Person ein eigenes Passwort wählen, danach gegebenenfalls
    die Zwei-Faktor-Anmeldung einrichten.
- **Einladung per Mail** statt Startpasswort, wenn ein Mailserver eingerichtet ist (siehe
  „E-Mail“): Die Person bekommt einen Link, über den sie ihr Passwort selbst festlegt. Der Link
  gilt 3 Tage und nur einmal.
- **Bearbeiten:** Name, E-Mail, Beschäftigung, Rollen.
- **Passwort zurücksetzen** (neues Startpasswort), **Link zum neuen Passwort per Mail** und
  **Zwei-Faktor zurücksetzen** (z. B. Handy verloren).
- **Werkseinstellungen:** setzt die persönlichen Anpassungen zurück (Spalten der Kundenliste,
  gewählte Ausgabestelle, im Browser gemerkte Ansichten wie das eingefahrene Menü, angefangene
  Importe). Rollen, Rechte und Zuordnungen bleiben.
- **Sperren statt löschen:** Die Person ist sofort abgemeldet und steht im **Archiv** mit „dabei
  seit“, „gesperrt am“ und „gesperrt von“. So bleibt auch Jahre später nachvollziehbar, wer was
  eingetragen hat. Ein gesperrtes Konto lässt sich wieder freischalten.
- **Schutzregeln:**
  - Niemand kann sich selbst sperren oder sich die Admin-Rolle nehmen.
  - Das Büro bearbeitet keine Admin-Konten.
- Jede Person kann unter „Mein Konto“ ihr **Passwort ändern**. Überall, wo ein neues Passwort
  festgelegt wird, stehen die Bedingungen unter dem Feld und werden beim Tippen grün.
- „Mein Konto“ ist der eine Ort für persönliche Angaben: PIN für Aushang-Monitore, Zugangsdaten
  zu WISO MeinVerein und eingescannte Unterschrift werden nur dort eingetragen, geändert und
  gelöscht; andere Seiten zeigen nur, ob etwas hinterlegt ist, und verweisen dorthin.
- **Benachrichtigungen** (ADR 0086): Unter „Mein Konto → Benachrichtigungen“ wählt jede Person je
  Art (neuer Antrag, Korrekturwunsch, Ausfall und Gesundmeldung in Dienstplan und Fahrdienst,
  Sicherheitsupdate, Tickets) sofort, stündlich/täglich/wöchentlich gesammelt oder nie, dazu
  Uhrzeit und Wochentag. Vor dem Versand fällt Erledigtes weg; der App-Container verschickt
  gesammelte Mails alle fünf Minuten (`benachrichtigungen_senden` in `docker/entrypoint.sh`).
- **Wer bekommt welche Mail** (ADR 0125): „Post und Formulare → Einstellungen → Mail-Empfänger“ zeigt jede
  Mail des Programms mit Anlass und Empfängern. Bei Mails an eine Gruppe (Korrekturwunsch,
  Sicherheitsupdate, neuer Antrag, Ausfall im Fahrdienst) wählt die Tafel dort die Personen aus;
  ohne Auswahl gilt die Vorgabe (alle mit dem passenden Recht, beim neuen Antrag niemand).
- **Stammdaten** (Person → „Stammdaten, Führerschein, Belehrungen, Schulungen“):
  - Anschrift, Telefon, Handy, Notfallkontakt, Eintritt und Austritt
  - Führerschein-Vermerk (Klassen, gültig bis, gesehen am / von)
  - Belehrung nach § 43 IfSG und Schulungen mit Ablaufdatum
- **Fällig:** Die Liste zeigt oben, wann ein Führerschein wieder angesehen werden muss, wann
  eine IfSG-Folgebelehrung fällig ist und welche Schulungen ablaufen. Die Startseite weist
  darauf hin. Unter „Verein → Einstellungen → Fristen und Dokumente“ heißt 0 Monate beim
  Führerschein bzw. bei der Belehrung: keine Wiedervorlage dazu (Vorgabe für neue Installationen).
- **Führerschein-Kopie** nur, wenn unter „Fristen einstellen“ erlaubt (Vorgabe: aus). Sie wird
  verschlüsselt gespeichert, und jeder Abruf wird protokolliert.
- Anrede, Führerscheinklassen (Mehrfachauswahl) und „gesehen von“ (registrierte Mitarbeitende)
  sind Auswahlfelder.
- **Dokumente** (z. B. Schulungsnachweise, Verträge):
  - je Person auf der Stammdaten- und der Personal-Seite
  - verschlüsselt gespeichert, jeder Abruf protokolliert
  - Kategorien unter „Fristen einstellen“ pflegbar; Kategorien „nur Personal“ (Vorgabe:
    Arbeitsvertrag, Lohnunterlagen) sehen nur Admin und die Rolle Personal
  - nach der Löschfrist gelöscht
- **Löschfrist:** 3 Jahre (einstellbar) nach Austritt bzw. Sperre werden die persönlichen
  Angaben geleert. Name, Rollen und Zeiträume bleiben im Archiv.

## Personal

„Personal“ im Menü (mit dem Recht „Personal“, vorgegeben für Admin und Rolle **Personal**):

- Liste der Festangestellten mit Tätigkeit, Wochenstunden, Vertragsende, Resturlaub und
  Stundenkonto.
- **Arbeitsvertrag:**
  - Beginn, Ende, Tätigkeit, Wochenstunden, Urlaubstage pro Jahr, Stundenlohn.
  - Das Vertragsdokument (PDF oder Foto) wird verschlüsselt gespeichert.
  - Bei einer Änderung den alten Vertrag beenden und einen neuen eintragen.
- **Urlaub und Krankheit:**
  - Zeitraum und Arbeitstage (ohne Angabe Mo–Fr ohne gesetzliche Feiertage; halbe Tage und
    regionale Feiertage selbst eintragen).
  - Bei Krankheit nur, ob eine AU-Bescheinigung vorliegt, nie eine Diagnose.
  - Der Anspruch wird anteilig berechnet.
  - Der Resturlaub wird automatisch übertragen und verfällt zum 31.03. Das Datum lässt sich
    unter „Mitarbeitende → Fristen einstellen“ und je Person und Jahr ändern.
- **Stundenkonto:**
  - Gestempelte Arbeitszeit (siehe unten) zählt automatisch. Stunden außerhalb der Stempeluhr
    (z. B. Dienstreise, Ausgleich) lassen sich von Hand nachtragen.
  - Soll (Wochenstunden ÷ 5 je Arbeitstag ohne Feiertage), Urlaub und Krankheit rechnet
    bintafeln je Monat.
  - Der Saldo läuft über die Jahre weiter.
- **Auskunft (PDF):** alle zu einer Person gespeicherten Daten nach Art. 15 DSGVO, auch unter
  „Mitarbeitende“. Jede Person ruft ihre eigene unter „Mein Konto → Meine Daten“ ab.

### Arbeitszeit

- Fest Angestellte stempeln unter **„Meine Arbeitszeit“** mit einem großen Knopf **Kommen** und
  **Gehen**, am eigenen Handy oder an einem gemeinsamen Gerät nach Anmeldung. Darunter stehen
  die Tage des Monats mit Pause und Arbeitszeit sowie der Stand des Stundenkontos.
- **Pausen:** Fehlt die gesetzliche Pause (mehr als 6 Stunden: 30 Minuten, mehr als 9 Stunden:
  45 Minuten), zieht bintafeln den Rest ab. Als Pause zählt die Zeit zwischen Gehen und erneutem
  Kommen. Eingestempelt gibt es dafür den Knopf **Pause**, danach **Pause beenden**
  (`arbeitszeit.in_pause()`, gemerkt in `Zeitbuchung.pause`); nach **Gehen** steht wieder
  **Kommen** da, auch am selben Tag.
- **Gehen vergessen?** Ein Kommen, das länger als 14 Stunden offen ist, zählt nicht. Die Person
  kann am nächsten Tag normal stempeln; die Personal-Seite listet es zum Nachtragen.
- **Korrigieren und nachtragen** nur durch Admin und Personal: bei der Person auf
  „Arbeitszeiten“, mit Grund; Datum, Kommen, Pause von/bis und Gehen in einer Zeile. Eine
  eingetragene Pause teilt die Zeit in zwei Buchungen (vor und nach der Pause). Die Korrektur trägt den Namen und steht im Änderungsprotokoll.
- Unter „Personal → Arbeitszeiterfassung einstellen“: auch Ehrenamtliche stempeln lassen
  (alle oder nur ausgewählte),
  automatischen Pausenabzug ab- oder einschalten, Grenze für vergessenes Gehen.
- Wer nicht stempelt, sieht weder „Meine Arbeitszeit“ noch das Handbuch-Kapitel dazu. Eine
  automatische Erfassung über Anmeldung und Eingaben gibt es nicht mehr (ADR 0276).

**Feiertage:** Unter „Einstellungen“ das **Bundesland** der Tafel wählen. Dann zählen dessen
gesetzliche Feiertage weder als Arbeitstag (Urlaub, Krankheit, Stundenkonto) noch als Abholtag im
Vorschlag für Vorauszahlungen am Einlass. Die Kachel „Ausgabe heute“ zeigt an Feiertagen „Heute
geschlossen“, und die Homepage-Seite des Aufrufs überspringt sie bei der nächsten Ausgabe; eine
zusätzliche Ausgabe gilt trotzdem.

## bintafeln-Verzeichnis

Unter „Einstellungen → Systemsteuerung → bintafeln-Verzeichnis“ kann sich eine Tafel **freiwillig** beim
Herausgeber melden (ADR 0089). Gemeldet werden nur Name der Tafel, Kontakt-Mail, Version und eine
zufällige Kennung der Installation, nie Kunden- oder Personendaten: beim Einschalten, nach jedem
Update und einmal pro Woche. Ausschalten löscht den Eintrag. Ziel ist
`BINTAFELN_VERZEICHNIS_URL` (leer = Adresse des Herausgebers). Die Installation des Herausgebers
nimmt Meldungen mit `BINTAFELN_VERZEICHNIS_EMPFANG=true` an und zeigt sie unter
„Einstellungen → Systemsteuerung → Gemeldete Tafeln“.

## E-Mail

Unter „Post und Formulare → Einstellungen → E-Mail“ trägt ein Admin den Mailserver der Tafel ein: Server, Port,
Verschlüsselung, Benutzer, Passwort und Absender. Die Angaben gibt es beim Mail-Anbieter unter
dem Stichwort „SMTP“ – gemeint ist der Server zum **Senden** (z. B. `smtp.strato.de`, nicht
`imap.…`). Nach dem Speichern im Bereich **„Testen“**:

- **„Verbindung prüfen“** verbindet sich mit dem Server und meldet sich an, ohne eine Mail zu
  senden. Klappt es nicht, steht dort verständlich, woran es liegt (Adresse/Port,
  Verschlüsselung, Benutzername/Passwort).
- **„Testmail senden an“** schickt eine Testmail an eine frei wählbare Adresse (vorbelegt mit der
  eigenen, falls hinterlegt).

- **Kopie in „Gesendet“** (ADR 0277): Die meisten Anbieter legen per SMTP verschickte Mails
  nicht im Postfach ab. Mit „Kopie in den Ordner ‚Gesendet‘ beim Anbieter ablegen“ und dem
  IMAP-Server (meist `imap.…`, Port 993; 143 mit STARTTLS) legt bintafeln jede gesendete Mail
  dort ab, mit denselben Zugangsdaten. Den Ordner erkennt bintafeln selbst oder Sie tragen ihn
  ein; „Verbindung prüfen“ zeigt ihn. Mails mit Zugangsdaten werden nie abgelegt. Scheitert
  die Ablage, ist die Mail trotzdem verschickt, und das Archiv „Gesendete Mails“ nennt den Grund.

- Das Passwort wird **verschlüsselt** gespeichert und nie wieder angezeigt. Der Schlüssel
  stammt aus `DJANGO_SECRET_KEY` in `.env`. Wird dieser geändert, muss das Passwort neu
  eingegeben werden.
- Mit eingerichtetem Mailserver gibt es Einladungen per Mail und auf der Anmeldeseite
  **„Passwort vergessen?“**. Beides verschickt einen Link, nie ein Passwort.

## Kundenstamm importieren

Der Kundenstamm wird aus dem bisherigen Programm übernommen, im
[offenen Importformat](docs/importformat.md) oder über den Import-Assistenten aus beliebigen
Excel- und CSV-Dateien (siehe „Daten importieren“). Nach der Prüfung wählt man die Art: **nur neue
hinzufügen**, **hinzufügen und aktualisieren** (Vorgabe, löscht nichts) oder **Vollaustausch**
(ADR 0078).

1. Vorher unter „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“ festlegen, welche Angaben erfasst werden, und
   benötigte **Zusatzfelder** anlegen (ihre Schlüssel bestimmen die Spalten `zusatz_…`).
2. „Kunden“ → „Neuen Stand importieren“ (führt in den Import-Assistenten, siehe „Daten
   importieren“) → „Kundenstamm“, Dateien auswählen → Zuordnung prüfen → **Prüfen und abgleichen**.
3. Der **Prüfbericht** nennt Fehler (Import nicht möglich) und Warnungen (Import möglich), jeweils
   mit Datei und Zeile, aber ohne Inhalte.
4. Ohne Fehler: Vorschau mit „bisher / nach dem Import“ ansehen und **Import übernehmen**.
5. **Abgleich:** Die Vorschau zeigt, welche Haushalte neu sind, welche entfallen und was sich
   bei den übrigen ändert (z. B. „Anschrift: alt → neu“). Bei Haushalten, die in bintafeln
   geändert oder aufgenommen wurden, wählt man je Haushalt **bintafeln-Stand behalten** (der
   Import lässt ihn aus) oder **Import übernehmen**; Vorgabe ist „behalten“. „Für alle den Import
   übernehmen“ ersetzt alles, z. B. beim endgültigen Umstieg (ADR 0028).
6. **Ergänzen statt ersetzen:** Bei „nur neue hinzufügen“ und „hinzufügen und aktualisieren“
   zeigt der Abgleich je Haushalt und Feld, was sich unterscheidet; ein
   **Konflikt** (beide Werte vorhanden, verschieden) ist markiert. Ein Haken je Feld entscheidet,
   ob der Wert aus der Datei übernommen wird; leere Zellen überschreiben nie etwas. Mögliche
   Dubletten (neue Kundennummer, aber gleiche Hauptperson mit Geburtsdatum) werden erst einmal
   nicht angelegt. Haushalte, die nicht mehr in der Datei stehen, bleiben, außer man stellt sie
   einzeln auf „löschen“ (Papierkorb). Ein anderer Kontostand wird als Korrekturbuchung
   eingetragen.

Regeln:

- Übernehmen geht nur, wenn die letzte erfolgreiche Sicherung höchstens **24 Stunden** alt ist
  (sonst vorher `./betrieb sichern`).
- Die geprüften Daten liegen bis zur Bestätigung höchstens **eine Stunde** in der Datenbank und
  werden danach, beim Übernehmen oder beim Verwerfen gelöscht. Die hochgeladenen Dateien selbst
  werden nicht gespeichert.
- Jeder Import erscheint im Änderungsprotokoll und unter „Kunden“ (wer, wann, wie viele
  Datensätze), nicht jeder einzelne Datensatz.
- Importieren dürfen Admin und Büro.
- Abholungen und Ausnahmen werden nur innerhalb der **Aufbewahrungsfrist** übernommen
  („Kunden → Einstellungen → Kundenstamm und Zusatzfelder“, Vorgabe 3 Jahre). Ältere löscht bintafeln automatisch.

### Kundenstamm selbst führen (Import sperren)

Sobald die Tafel die Kundendaten übernommen hat und nicht mehr aus einem Altsystem importiert,
unter „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“ **„Kundenstamm wird in bintafeln selbst geführt“** einschalten
(ADR 0103). Dann verschwinden die Hinweise, dass ein Import Änderungen überschreiben kann, und der
Kundenstamm-Import wird gesperrt (das Ziel „Kundenstamm“ wird im Import-Assistenten nicht mehr
angeboten), damit nichts versehentlich überschrieben wird. Zum erneuten Importieren die Einstellung
wieder abschalten.

## Daten importieren (CSV, Excel)

„Einstellungen → Systemsteuerung → Daten importieren (CSV, Excel)“ übernimmt Daten aus anderen Programmen,
ohne die Datei vorher umzubauen (ADR 0078): **Kundenstamm** (mit Angehörigen, Abholungen,
Ausnahmen, Sperren, Anmerkungen und Kontobuchungen), **Ausgabestellen** (mit Plätzen, Helfern,
Barrierefreiheit, WLAN, Ausgabezeiten und bis zu drei Ansprechpartnern), **Kundengruppen**,
**Mitarbeitende** mit Anschrift, **Adressbuch** und **Mitglieder**.

1. Was importiert wird wählen, eine oder mehrere Dateien hochladen: CSV (Trennzeichen und
   Zeichenkodierung werden erkannt) oder Excel `.xlsx` (jedes Blatt einzeln). Titelzeilen über
   den Überschriften werden übersprungen.
2. **Spalten zuordnen:** bintafeln schlägt je Spalte das passende Feld vor, auch bei anderen
   Schreibweisen („Kd.-Nr.“, „Geb.-Datum“, „E-Mail-Adresse“). Zwei Spalten auf demselben Feld
   werden verbunden (Straße + Hausnummer), „Name“ und „PLZ Ort“ lassen sich aufteilen. Nicht
   zugeordnete Spalten werden nicht übernommen. Die Zuordnung lässt sich als Vorlage speichern und
   wird beim nächsten Mal von selbst vorgeschlagen.
3. **Abgleich** mit Art (nur neue / hinzufügen und aktualisieren / ersetzen), Konflikten je
   Feld, möglichen Dubletten, mehrfachen Zeilen in der Datei und der Wahl je Eintrag, was mit
   nicht mehr gelieferten geschieht (behalten, inaktiv, löschen in den Papierkorb; Mitarbeitende
   nur sperren).

Neue Mitarbeitende bekommen kein Passwort; den Zugang gibt man danach per Einladungslink oder
neuem Passwort. Rollen aus der Datei bekommen nur neue Konten, und nur solche, die man selbst
vergeben darf. Der Kundenstamm wird nach der Zuordnung wie im Importformat geprüft. Hochgeladene
Daten werden höchstens zwei Stunden aufbewahrt. Wer es darf: Kundenstamm mit „Kundenstamm
importieren“, Ausgabestellen mit dem Recht für Kundengruppen, Ausgabestellen und
Einkommensarten, Mitarbeitende mit „Mitarbeitende verwalten“, Adressen mit „Adressen
importieren“, Mitglieder mit „Mitglieder bearbeiten“.

**Große Kundenstämme** (über 10.000 Haushalte mit allen Abholungen) gehen in Teilen: zuerst die
Haushalte (auch aufgeteilt), danach Angehörige, Abholungen, Kontobuchungen usw., auch ohne
Haushalte-Datei und je Jahr aufgeteilt – immer mit „Hinzufügen und aktualisieren“. Was es schon
gibt, kommt nicht doppelt. Eine Datei darf bis 60 MB und 300.000 Zeilen haben; der Server wartet
bis zu fünf Minuten auf einen Import. Abholungen und Buchungen werden nur innerhalb der
Aufbewahrungsfristen übernommen.

## Suche

Im Seitenkopf steht auf jeder Seite ein **Suchfeld**. Ab 3 Zeichen erscheinen die Treffer
darunter, Enter öffnet eine Ergebnisseite – bei einer genauen Kundennummer („k 10141“ oder
nur „10141“, führende Nullen egal) gleich den Kunden. Auch auf dem iPad lassen sich die Treffer
antippen. Ohne Kürzel sucht es **Seiten des Programms**
(Menüpunkte, z. B. „ausgabestellen“ führt zu „Ausgabestelle → Einstellungen → Ausgabestellen“), **Listen und
Einstellungen** (Ausgabestellen, Kundengruppen, Einkommens- und Dokumentarten, Notiz- und
Serienbrief-Vorlagen, Rollen, Mitgliedsnummern, Belegnummern von Spenden, aus Modulen z. B.
Selbstabholer und Termine), Kunden (Vor- und
Nachname, auch Teile wie „mül“, Kundennummer, Abholberechtigte), Anträge, Adressen,
Mitarbeitende und **Abschnitte des Handbuchs**. Ein Kürzel mit Leerzeichen davor sucht nur in
einem Bereich:

| Kürzel | Bereich | Beispiel |
|---|---|---|
| `k` | Kunden | `k müller` |
| `n` | Notizen (Text) | `n bescheid` |
| `a` | Anmerkungen zu Haushalten und Anträgen | `a deutsch` |
| `s` | Anschrift (Straße, PLZ, Ort) | `s linden` |
| `t` | Telefon und E-Mail | `t 0171` |
| `d` | Dokumente zum Haushalt (Titel) | `d jobcenter` |
| `an` | Anträge (Name, Antragsnummer) | `an müller` |
| `m` | Mitarbeitende | `m anna` |
| `p` | Programm (Menüpunkte) | `p ausgabestellen` |
| `l` | Listen und Einstellungen | `l zentrale` |
| `h` | Handbuch | `h ampel` |

`?` im Suchfeld zeigt die Kürzel. Jeder Bereich erscheint nur mit dem passenden Recht; wer einer
Ausgabestelle zugeordnet ist, findet nur deren Kunden (ADR 0040). Alle Suchfelder in Listen (Kunden,
Anträge, Warteliste, Spenden, Mitglieder, Adressbuch, Zugriffsprotokoll, Seite „Suche“,
Handbuch) suchen beim Tippen ab 2 Zeichen (Suche und Handbuch ab 3) und tauschen nur die
Trefferliste aus; „Suchen“ bleibt möglich. Neue Listen: Feld mit `{% live_suche %}`
(`apps/core/templatetags/liste.py`), Treffer in `<div id="ergebnis">`.

## Kunden ansehen und bearbeiten

Unter „Kunden“ stehen alle Haushalte des Kundenstamms.

Ausgabestellen (Recht „Einlass“, aber nicht „Status, Kunde seit, Einkommensart …“) landen beim
Aufruf eines Kunden aus Listen oder Suche gleich im **Einlass**; dort sehen sie alles Nötige.
Die Haushaltsseite der Verwaltung hat zwei Spalten ohne Lücken: links Angaben, Abholungen,
Nachrichten, Anmerkungen; rechts Personen, Notizen, Sperren, Ausnahmen; darunter Kundenkonto,
Dokumente, Historie.

- **Suche** nach Kundennummer oder Name; Status und Kundengruppe lassen sich filtern. Eine
  vollständige Kundennummer mit Enter (z. B. vom Scanner) öffnet den Haushalt direkt.
- Die **Detailseite** zeigt je nach Rechten unterschiedlich viel. Vorgaben der mitgelieferten
  Rollen (änderbar unter „Verein → Einstellungen → Rollen und Rechte“):

  | Rolle | sieht |
  |---|---|
  | Admin, Büro | alles: Anschrift, Kontakt, Personen, Abholberechtigte, alle Sperren, Ausnahmen, Abholungen, Kontostand, Anmerkungen, Notizen, Dokumente, Zusatzfelder |
  | Ausgabe | nur, was der Einlass braucht: Kundennummer, Haushaltsgröße, alle Personen des Haushalts und die Abholberechtigten mit Geburtsdatum, Ausgabestelle, Karte gültig bis, Kontostand (abschaltbar), aktive Sperren, die letzten 5 Abholungen, Notizen, freigegebene Zusatzfelder (Art. 9 nur mit dem Recht „besondere Kategorie“). Keine Anschrift, keine Kontaktdaten, keine Ausnahmen, keine internen Anmerkungen, keine Dokumente |
  | Kiosk | nichts |

- **Bearbeiten (nur Admin):** Auf der Haushaltsseite „Bearbeiten“ ändert alles zum Haushalt:
  Angaben und Zusatzfelder, Personen, Abholberechtigte, Sperren, Ausnahmen, Anmerkungen
  (Erwachsene und Kinder sind kein Eingabefeld mehr: bintafeln zählt sie aus den Angehörigen,
  nach „Kind bis“; nur ohne erfasste Angehörige gelten die Zahlen aus dem Altsystem);
  Abholungen lassen sich löschen (eine zugehörige Buchung wird zurückgenommen), der ganze
  Haushalt ebenfalls. „Neuer Haushalt“ steht in der Kundenliste und im Menü. Die Seite folgt
  der Reihenfolge im Büro: 1. Hauptperson (deren Name auf den Ausweis kommt), 2. Anschrift und
  Kontakt, 3. weitere Angaben (Zusatzfelder der Tafel, z. B. Ernährung), 4. Angehörige (Nachname
  leer = wie Hauptperson), 5. Bescheid und Gültigkeit des Ausweises, 6. Kundengruppe (nur mit
  freiem Platz). Die **Kundennummer** vergibt bintafeln (nächste freie Zahl); ändern darf sie nur,
  wer das Recht „Kundennummer vergeben und ändern“ hat (Vorgabe nur Admin), auch beim Bearbeiten.
  **Merkmale** (ADR 0071): Mitgeliefert und eingeschaltet sind die Ja/Nein-Felder je Person
  Schwerbehindert, Vegetarier, Braucht Hilfe beim Einkauf, Taub, Stumm und Blind. Beim Bearbeiten
  sind sie Ankreuzkästchen; nicht angekreuzt heißt „nein“. Statt der Häkchen Schwerbehindert,
  Taub, Stumm und Blind fragen „Neuer Haushalt“ (Hauptperson und jede angehörige Person) und
  „Person bearbeiten“ nach der **Behinderung (Art. 9)**: keine Angabe, keine Behinderung oder der
  Grad (GdB 20 bis 100), mit GdB dazu die Merkzeichen zum Ankreuzen wie im Antrag und
  „Schwerbehindertenausweis vorgelegt“. Wann „Schwerbehindert“ gilt, legt die Tafel unter
  „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“ fest (ADR 0092): ab GdB (Vorgabe 50), optional eines bestimmter
  Merkzeichen, optional nur mit vorgelegtem Ausweis; geänderte Bedingungen bewerten alle Personen
  mit GdB neu, ohne GdB bleibt der Haken. Bl und TBl setzen „Blind“; gespeicherte Werte bei Taub und Stumm bleiben. Was auf „ja“ steht, sieht der Einlass
  unter „Merkmale“; Schwerbehindert, Taub, Stumm und Blind (Art. 9) nur mit dem Recht „besondere
  Kategorie“. Mit dem Element „Merkmale“ der Ausweis-Vorlage kommt bei „ja“ das Rollstuhl-Symbol
  bzw. ein Kürzel auf den Ausweis. Jedes Merkmal lässt sich ab- und zuschalten, aber nicht löschen;
  eigene legt die Tafel als Zusatzfeld an (Schalter „Am Einlass anzeigen“, „Auf dem Ausweis“).
  Mitgeliefert sind außerdem ausgeschaltete Zusatzfelder als Vorschlag (Ernährung, kein Schweinefleisch,
  Allergien, Haustiere, keine Kochmöglichkeit), einzuschalten unter „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“; die zwei mit Art.-9-Bezug sind entsprechend markiert. Kundengruppen, Ausgabestellen
  und Einkommensarten pflegt der Admin unter „Kunden → Einstellungen“ und „Ausgabestelle → Einstellungen → Ausgabestellen“.
  **Achtung:** Ein Vollaustausch aus dem Altsystem ersetzt alle Änderungen; der Prüfbericht nennt
  die Zahl der geänderten Haushalte (ADR 0025). Beim Ergänzen bleiben sie, Konflikte sind je Feld
  wählbar (ADR 0078).
- **Ausgabestellen** („Ausgabestelle → Einstellungen → Ausgabestellen“, ADR 0048): Übersicht und eigene Seite je
  Ausgabestelle mit Anschrift, Telefon, E-Mail, allgemeinen Anmerkungen, Zeiten (Ausgabe,
  Anlieferung, Sortieren …), Ansprechpartnern (Mitarbeitende per Auswahl oder extern) und ihren
  Kundengruppen. „In Google Maps öffnen“ zeigt den Weg; die eingebettete Karte lädt erst nach
  Klick auf „Karte anzeigen“, vorher gehen keine Daten an Google. Pflegen mit dem Recht
  „Kundengruppen, Ausgabestellen …“ („Bearbeiten“ auf der Seite).
- **Notizen:** Ausgabestelle, Büro und Admin schreiben Notizen zum Haushalt, auf der Haushaltsseite
  oder direkt am Einlass. **Notiz-Vorlagen** („Kunden → Einstellungen → Notiz-Vorlagen“, Admin) erscheinen abgesetzt unter den Notizen als umrandete „+“-Knöpfe (deutlich anders als Notizen): ein Klick speichert den Text als Notiz. Jede
  Notiz lässt sich einzeln löschen: Büro und Admin jede, die Ausgabe ihre eigenen (auch an
  späteren Tagen), nie die anderer. Notizen hängen an der Kundennummer und
  bleiben beim Import erhalten; gibt es die Kundennummer nicht mehr, werden sie gelöscht
  (ADR 0026). Die **internen Anmerkungen** aus dem Altsystem sehen nur Büro und Admin.
- **Krankmeldung** (ADR 0075, einschalten unter „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“): Einlass und
  Verwaltung tragen ein, dass ein Kunde von … bis … krank, in Reha oder im Krankenhaus ist (Notiz
  mit Zeitraum, Anmerkung freiwillig, auch rückwirkend). Der Einlass zeigt sie unter der Ampel; sie
  bleibt auch nach dem Ende stehen („entschuldigt“) und wird erst gelöscht, wenn der Kunde wieder
  abgeholt hat – nie allein, weil der Zeitraum vorbei ist. Abholberechtigte legt weiter nur die Verwaltung fest.
- **Notizen an die Ausgabestelle** (ADR 0070): Mit dem Haken „An die Ausgabestelle schicken“
  steht eine Notiz zusätzlich auf der Startseite der Ausgabestelle (eine ganz, mehrere als
  Link), bis dort „✓ gelesen“ geklickt wird. Meldet die Ausgabestelle „Neuen Ausweis drucken“
  (fester Notiz-Knopf oder Nachricht), antwortet „Ausweis drucken“ von selbst: „Neuer Ausweis
  ist gedruckt und wird zur Ausgabestelle geschickt“ bzw. „… liegt im Schrank“ bei einer
  Ausgabestelle mit „Gedruckte Ausweise liegen hier“ (z. B. Zentrale). Die Knöpfe
  „Bescheide geprüft – bitte Ausweis verlängern“ und „Neuen Ausweis drucken“ sind fest (Text
  änderbar, Anliegen nicht, nicht löschbar). Auf jede **Nachricht einer Ausgabestelle** kann die
  Verwaltung mit „Antworten“ reagieren: Die Antwort steht auf der Startseite der Ausgabestelle,
  die geschrieben hat (auch bei fremden Kunden), die Nachricht ist danach erledigt.
- **Dokumente** (Admin, Büro): Auf der Haushaltsseite unter „Dokumente“ Bescheide,
  Einwilligungen usw. als PDF oder Foto hochladen (höchstens 10 MB), mit Dokumentart, Titel und
  Dokumentdatum. Sie werden verschlüsselt gespeichert, nie öffentlich ausgeliefert, und jeder
  Abruf steht im Zugriffsprotokoll und im Änderungsprotokoll. Jede **Dokumentart** hat eine
  eigene Aufbewahrungsfrist („Kunden → Einstellungen → Dokumentarten“, Admin; Vorgaben: Bescheid 24,
  Datenschutzeinwilligung 36, Sonstiges 12 Monate), gezählt ab dem Dokumentdatum, ohne Datum ab
  dem Hochladen. Danach löscht bintafeln das Dokument automatisch; die Tabelle zeigt den Tag.
  Dokumente hängen an der Kundennummer und überstehen den Import; wird der Haushalt gelöscht,
  werden sie mitgelöscht (ADR 0030).
- **Historie** (Admin, Büro): unten auf der Haushaltsseite, was sich wann geändert hat: neu im
  Kundenstamm bzw. aufgenommen (mit Antragsnummer), Status, Kundengruppe, Ausweis verlängert,
  Personen hinzugekommen oder entfallen, jeweils mit Quelle (Import, Aufnahme, Bearbeitung) und
  wer es war. Beim Import entsteht sie aus dem Vergleich mit dem vorherigen Stand. Sie hängt an
  der Kundennummer und wird nach 3 Jahren gelöscht (einstellbar unter „Kunden → Einstellungen →
  Kundenstamm und Zusatzfelder“; ADR 0031).
- **Nachrichten der Ausgabestellen** (ADR 0062): Gehört ein gesuchter Kunde nicht zur eigenen
  Ausgabestelle, schreibt man mit „✉ Nachricht an die Verwaltung“ (Einlass und Kundenliste) eine
  Nachricht zur Kundennummer, ohne Daten des Kunden zu sehen. Das Büro (Recht „Nachrichten der
  Ausgabestellen zu Kunden lesen“) sieht sie unter „Kunden → Nachrichten der Ausgabestellen“, auf
  der Startseite und auf der Haushaltsseite; erledigte werden nach 90 Tagen gelöscht. Am Einlass
  geht das Fenster auch bei eigenen Kunden; jede Nachricht hat ein **Anliegen** (Liste in
  `apps/core/auswahl.py`), die Startseite zählt die offenen je Anliegen.
- **Post** (ADR 0142, 0216, 0226): eigener Hauptbereich im Menü. Die Verwaltung schreibt unter
  „Post und Formulare → Post von uns“ und sieht dort alles Geschriebene mit Lesestand und Antworten, filter- und
  sortierbar (bei der Ausgabestelle bringt eine Eule die Post in die Kopfzeile, dort steht sie unter
  „Post der Verwaltung“); die Ausgabestelle antwortet direkt an der Post oder schreibt unter
  „Post und Formulare → Nachricht an die Verwaltung“. Alles, was die Ausgabestellen schreiben, kommt per E-Mail
  und bleibt unter „Post und Formulare → Post an uns“ zum Nachlesen stehen.
- **Formulare** (ADR 0267): Vordrucke, die man öfter braucht, unter „Post und Formulare →
  Formulare“ als PDF, z. B. „Karte vergessen“ (drei große Zettel je A4-Seite: Datum,
  Kundennummer, Personen, davon Erwachsene und Kinder, Kürzel des Einlasses). Drucken dürfen alle
  mit dem Recht „Formulare ausdrucken“ (Vorgabe: Büro, Ausgabestelle, Verteilung); einzelne
  Formulare können ein weiteres Recht verlangen. Eigene Vordrucke (ADR 0268, z. B. Aufnahmeantrag,
  Lieferschein, Fahrtenbuch) lädt hoch, wer Formulare pflegen darf (Vorgabe Büro): PDF, Word, Excel,
  OpenOffice, JPG oder PNG bis 20 MB, verschlüsselt abgelegt, mit Überschrift zum Ordnen und auf
  Wunsch nur für bestimmte Rollen.
- **Ausweise zusammen verlängern** (ADR 0068): Meldet eine Ausgabestelle „Bescheid geprüft –
  Ausweis verlängern“ (Nachrichten-Fenster oder ein Notiz-Knopf mit „Meldet der Verwaltung“ unter
  „Kunden → Einstellungen → Notiz-Vorlagen“), steht der Haushalt unter „Kunden → Ausweise verlängern“ (Recht „Haushalte
  anlegen und bearbeiten“). Jeder wird nach den Bedingungen in „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“
  geprüft: ohne Bedingung, jede Person oder mindestens eine Person erfüllt eine Bedingung
  (Mindestalter oder Ja/Nein-Zusatzfelder wie „Schwerbehindert“); sind Einkommensarten gewählt,
  muss der Haushalt **zusätzlich** eine davon haben (z. B. Bürgergeld, Wohngeld); gesperrte, beendete
  Haushalte und solche mit aktiver Sperre nicht, fehlende Geburtsdaten als „selbst prüfen“. Je Person
  steht da, womit sie die Bedingung erfüllt oder was fehlt („✗ 40 Jahre, nicht schwerbehindert“). Alle gewählten werden
  mit einem Klick um die gewählten Monate verlängert (ab bisherigem Ablauf, sonst ab heute); wer
  die Bedingung nicht erfüllt, bekommt (einstellbar) eine Notiz an die Ausgabestelle mit Grund
  und Pausenjahr – der Status bleibt, der Ausweis läuft ab –, wird pausiert oder nur angezeigt.
  Die Notiz beginnt fett mit „Ausweis kann **NICHT!** verlängert werden.“, nennt die Regel mit
  ihren Bedingungen und je Person, was fehlt (z. B. „33 Jahre, nicht schwerbehindert“). `**…**`
  in einer Notiz erscheint fett (`apps/core/templatetags/notiz.py`).
  Die gemeldete Notiz wird gestrichen. Jede Änderung steht in der Historie, die Meldungen sind
  danach erledigt. Verlängert wird höchstens 60 Tage (einstellbar, 0 = jederzeit) vor dem Ablauf;
  wer früher gemeldet wird, bekommt eine Notiz, ab wann es geht. Je Haushalt „verlängern“,
  „ablehnen“ oder „offen lassen“; ablehnen geht auch bei erfüllten Bedingungen, dann mit
  Begründung, die als Notiz („Ausweis wird **NICHT!** verlängert. Begründung: …“) an die
  Ausgabestelle geht. Umgekehrt lässt sich ein Haushalt, der die Bedingungen nicht erfüllt (auch
  zu früh gemeldet), „trotzdem verlängern“, ebenfalls nur mit Begründung; sie steht in der
  Historie und im Ergebnis der Meldung. Erledigte Meldungen bleiben 90 Tage unter der Liste stehen (mit Ergebnis,
  wann, von wem); „Nochmal prüfen“ holt einen Haushalt zurück in die offene Liste (auch ein abgelehnter
  lässt sich dort trotzdem verlängern).
- **Kundengruppe nur mit gültigem Ausweis** (ADR 0061): Pausierte, gesperrte, beendete Kunden
  und Kunden mit abgelaufenem Ausweis fallen automatisch aus der Kundengruppe, bei Änderungen
  sofort, sonst täglich und beim Import. Abschaltbar unter „Kunden → Einstellungen →
  Kundenstamm und Zusatzfelder“. Die Haushaltsseite zeigt unter der Historie, von wann bis wann ein Kunde in
  welcher Kundengruppe war (auch in der Auskunft; gelöscht wie die Historie).
- Jeder Aufruf einer Detailseite steht im **Zugriffsprotokoll** („Kunden“ → „Zugriffsprotokoll“,
  nur Admin). Die Einträge werden nach 365 Tagen gelöscht, einstellbar unter
  „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“.
- Oben auf der Detailseite stehen die wichtigsten Knöpfe: **Zum Einlass** (öffnet den Einlass
  mit diesem Kunden), **Ausweis drucken** (Admin, Büro), **Bearbeiten** und **Löschen …**
  (Admin). Löschen zeigt erst eine Seite, die aufzählt, was mitgelöscht wird; erst „Ja, …
  endgültig löschen“ löscht. Auch alle anderen Löschknöpfe fragen nach und nennen, was gelöscht
  wird.
- Admin und Büro finden auf der Detailseite zwei PDFs:
  - **Kundenausweis drucken:** Karte im Scheckkartenformat, mit Kundennummer als Barcode für den
    Scanner am Einlass. In 100 % Größe drucken. **Gestalten** (Admin): „Kunden →
    Einstellungen → Kundenausweis“. Elemente (Ausweisname, Name der Tafel, Logo, Name,
    Kundengruppe, Ausgabestelle, Gültig bis, Kunde seit, Anzahl Personen, „Personen/Minderjährige“
    (z. B. 6/3: 6 Personen, davon 3 unter dem Alter aus „Kind bis“), freier Text mit
    Platzhaltern, farbige Fläche) einfügen, mit der Maus verschieben und in der Größe ändern;
    Hintergrundbild, optional eine Rückseite, Druck auf A4 mit Schnittmarken oder in
    Kartengröße für Kartendrucker. **Kundennummer und Barcode** sind immer auf der Vorderseite;
    der Barcode enthält nur die Kundennummer. „Vorschau als PDF“ zeigt den Ausweis mit
    erfundenen Daten.
  - **Sammeldruck:** In der Kundenliste druckt „Ausweise dieser … drucken (PDF)“ die Ausweise
    aller Haushalte der aktuellen Suche bzw. Filter (z. B. einer Kundengruppe), einen je Seite,
    höchstens 500 auf einmal. Unter „Nachrichten der Ausgabestellen“ druckt „Alle gemeldeten Ausweise
    drucken“ alle offenen Meldungen „Neuen Ausweis drucken“ (die Ausgabestellen bekommen die Antwort);
    unter „Ausweise verlängern“ lassen sich verlängerte Haushalte anhaken und gezielt neu drucken.
  - **Auskunft nach Art. 15 DSGVO:** alle gespeicherten Daten des Haushalts samt Hinweisen zu
    Zweck, Speicherdauer und Rechten. Der Abruf steht im Zugriffsprotokoll.

## Online-Anträge

Menschen können sich online anmelden oder ihre Berechtigung verlängern (ADR 0024).

- **Einschalten:** „Anträge“ → „Formular einstellen“ (Admin). Dort je Feld wählen: nicht
  abfragen, freiwillig oder Pflicht; Links zu Datenschutzerklärung, Impressum, Erklärungen
  (z. B. Ablauf der Lebensmittelausgabe), Voraussetzungen (wer berechtigt ist, welche
  Nachweise nötig sind) und Einverständniserklärung (z. B. PDF zum Unterschreiben) eintragen.
  Datenschutzerklärung, Impressum und Einverständniserklärung gelten für die ganze Tafel und lassen
  sich statt als Link auch **direkt im Programm** als Text hinterlegen (Admin:
  „Einstellungen → Systemsteuerung → Rechtstexte“, mit HTML-Editor, ADR 0094). Ist für eine dieser drei
  **kein externer Link** eingetragen, führt der Link auf eine eigene Seite mit diesem Text; ein
  eingetragener Link hat Vorrang (der Impressum-Link steht auch auf der Anmeldeseite und unten auf jeder Seite); die drei
  letzten stehen gut sichtbar über dem Formular; vor dem Absenden müssen Häkchen bestätigt
  werden (Speichern der Angaben, Datenschutzerklärung gelesen, Einverständniserklärung gelesen;
  dazu zuschaltbar „Voraussetzungen gelesen“ und „Erklärungen gelesen“, z. B. für einen Flyer –
  Beschriftung „Ich habe gelesen: …“ in allen 29 Sprachen), jedes einzeln ab- und zuschaltbar,
  Vorgabe: die ersten drei; ist ein Link eingetragen, steht er unter dem Häkchen
  (der Antrag hält die Bestätigungen fest); unter „Texte“ je Sprache ein **Hinweis zu den
  Nachweisen** (z. B. welche Unterlagen nötig sind; ohne eigenen Hinweis gilt der deutsche). Die
  Nachweise lassen sich in ein Feld ziehen, auswählen oder direkt mit dem Handy fotografieren;
  die eigenen Texte lassen sich im Reiter „Gestalten“ wie in einem Schreibprogramm (fett,
  Überschrift, Ausrichtung links/Mitte/rechts/Blocksatz, Liste, Text- und Markierfarbe,
  farbige Kästen, Link, Bild) oder im Reiter „HTML“ bearbeiten;
  mit eigenem API-Schlüssel von Claude (Anthropic) übersetzt „Mit KI in alle Sprachen
  übersetzen“ auf der Seite „Texte: Deutsch“ die eigenen Texte in alle Sprachen (nur diese Texte
  verlassen den Server, nie Angaben aus Anträgen; ADR 0082);
  Aufbau der Seite: Kopfzeile mit Logo und Name, Überschrift und Fußzeile lassen sich je einzeln
  ausblenden (die Sprachwahl bleibt); unter „Texte je Sprache“ gibt es zusätzlich einen eigenen
  Kopf- und Fußbereich im Editor „Gestalten/HTML“ (leer in einer Sprache = der deutsche, wird
  mit übersetzt);
  „Behinderung (GdB) je Person“ (Vorgabe: nicht abfragen, weil Gesundheitsdaten nach Art. 9
  DSGVO) fragt für jede Person ab: keine Behinderung oder GdB 20 bis 100; der
  Aufnahme-Assistent übernimmt den Wert in das Zusatzfeld „Grad der Behinderung“ und setzt nach
  den Bedingungen der Tafel (Vorgabe ab GdB 50) das Merkmal „Schwerbehindert“; ist ein GdB gewählt, erscheinen die Merkzeichen aus dem
  Schwerbehindertenausweis zum Ankreuzen, mehrere möglich: G (erheblich gehbehindert),
  aG (außergewöhnlich gehbehindert), H (hilflos), Bl (blind), Gl (gehörlos, mit kleinem L),
  TBl (taubblind), B (Begleitperson berechtigt) und RF (Rundfunkbeitrag ermäßigt) (früher
  angebotene wie 1. Kl., VB, EB bleiben bei schon erfassten Personen sichtbar); übernommen mit Bedeutung ins Zusatzfeld „Merkzeichen
  (Schwerbehindertenausweis)“, Bl und TBl setzen dazu das Merkmal „Blind“;
  „Anschrift prüfen (Einzugsgebiet)“ (Vorgabe: nicht prüfen) vergleicht PLZ und Ort mit den
  eingetragenen Postleitzahlen (einzeln oder Bereiche wie `45127-45359`) und Orten (Ortsteile
  wie „Essen-Steele“ passen dazu; sind beide eingetragen, muss beides passen): *annehmen, aber
  markieren* zeigt „außerhalb des Gebiets“ in Liste, Ansicht und Aufnahme-Assistent, *nicht
  annehmen* lehnt das Formular mit einer Meldung in der gewählten Sprache ab. Ob es die
  Anschrift wirklich gibt, prüft bintafeln nicht, weil Anschriften dafür an einen fremden Dienst
  gehen müssten (ADR 0083);
  „Aufrufe aus dem Ausland“ (Vorgabe: nicht prüfen, ADR 0281): *annehmen, aber markieren*
  zeigt am Antrag „aus … gesendet“, *nicht annehmen* zeigt statt des Formulars den Hinweis,
  dass nur Anträge aus Deutschland angenommen werden – auf Deutsch und in der Sprache des
  Landes. Das Land wird am Internetanschluss erkannt, mit einer freien Länderliste, die der
  Server einmal in der Woche selbst holt (dafür muss er `github.com` erreichen; andere Quelle
  über `BINTAFELN_LAENDERLISTE_V4`/`…_V6`). Die Adresse der Besucher geht an keinen fremden
  Dienst und wird nicht gespeichert, gezählt wird nur je Tag und Land. Ohne Liste oder bei
  unbekanntem Land wird niemand abgewiesen. Grenzen: ausländische SIM-Karten und VPN-Dienste
  (wer hier wohnt, kann abgewiesen werden; wer einen deutschen VPN-Dienst nutzt, kommt durch);
  festlegen, wer bei neuen Anträgen eine Mail bekommt. Danach „Online-Anträge annehmen“
  einschalten.
- **Adresse für die Webseite der Tafel:** `https://<domain>/antrag/`. Die Seite ist in
  **29 Sprachen** umstellbar und erkennt die Sprache des Browsers. Oben stehen Logo und Name
  der Tafel in der Farbe der Tafel (siehe Einstellungen). Beim ersten Aufruf zeigt ein roter,
  blinkender Pfeil einige Sekunden auf die Sprachwahl („Hier können Sie die Sprache
  umstellen“); passt die gewählte Staatsangehörigkeit nicht zur Sprache (z. B. Syrien und
  Deutsch), erscheint der Hinweis in der passenden Sprache mit Knopf zum Umstellen
  (`static/js/sprachhinweis.js`, Zuordnung `LAND_SPRACHE` in `apps/antraege/sprachen.py`). Beim
  Umstellen bleiben die schon eingetragenen Angaben erhalten (nur im Browser-Tab, danach
  gelöscht); hochgeladene Dateien muss man neu wählen.
- **Pflichtangaben vor dem Absenden** (`static/js/antrag_pruefen.js`): Solange Pflichtangaben
  fehlen, ist „Antrag absenden“ grau und darunter steht, wie viele noch offen sind. Ein Tippen
  darauf schickt nichts ab, sondern markiert die fehlenden Felder rot und zeigt über dem Knopf
  den Kasten „Ihr Antrag wurde noch NICHT abgeschickt!“ mit jedem fehlenden Feld zum Antippen.
  Lehnt der Server eine Angabe ab, steht derselbe Kasten oben auf der Seite.
- **Eigene Texte je Sprache** („Texte je Sprache“): Überschrift, Einleitung, Seite nach dem
  Absenden, Betreff und Inhalt der Antwortmail. Die Texte dürfen **HTML** enthalten
  (Überschriften, Absätze, Listen, Links, Bilder, Tabellen, Farben über `style="…"`);
  Skripte und Ähnliches werden beim Anzeigen entfernt. Platzhalter: `{nummer}`, `{tafel}`,
  in der Mail auch `{vorname}` und `{nachname}`. „Vorschau“ zeigt alles mit Beispielwerten,
  ohne zu speichern. Ohne eigene Texte gelten die mitgelieferten.
- **Staatsangehörigkeit** ist eine Auswahlliste aller Staaten (dazu „staatenlos“ und
  „ungeklärt“). Gespeichert wird der deutsche Name; in anderen Sprachen zeigt der Browser den
  Namen zusätzlich in der Sprache der Seite. Beim Bearbeiten von Personen gilt dieselbe Liste;
  importierte Werte, die nicht darin stehen, bleiben wählbar. Wird sie abgefragt, hat auch jede
  weitere Person im Haushalt ihre eigene Staatsangehörigkeit (im Antrag, in der Bearbeitung durch
  das Büro und im Aufnahme-Assistenten; sie geht mit in den Kundenstamm).
- **Eigene Gestaltung:** Im Feld „Eigene Gestaltung (CSS)“ lassen sich zusätzliche CSS-Regeln
  für das öffentliche Formular hinterlegen (nur für Kundige).
- Nach dem Absenden sehen Antragstellende eine Bestätigungsseite und bekommen eine gestaltete
  **Antwortmail** (HTML mit Logo, dazu eine Klartextfassung), wenn sie eine Adresse angeben
  (Mailserver nötig). Die Mail kommt **auf Deutsch und darunter in der Sprache zur angegebenen
  Staatsangehörigkeit** (z. B. Türkei → Türkisch; ohne passende Sprache in der des Formulars).
  Die Antragsnummer steht bewusst **weder auf der Seite noch in der Mail** (auch `{nummer}` in
  eigenen Texten bleibt leer), damit niemand sie als Platz in einer Reihenfolge versteht.
- **Antragsliste** (Admin, Büro) unter „Anträge“ (die Zahl im Menü zeigt die offenen Anträge): fortlaufende **Antragsnummern** (Startwert
  unter „Formular einstellen“ → „Nächste Antragsnummer ab“, z. B. 4201), neueste zuerst; Spalten
  #, Status, Kundennummer, Nachname, Vorname, Antrag vom, E-Mail, Telefon, Art,
  Staatsangehörigkeit, letzte Anmerkung; Klick auf eine Spaltenüberschrift sortiert; Suche;
  25/50/100/alle Zeilen; **CSV-Export** der angezeigten Liste. Je Zeile: Ansehen, Bearbeiten,
  Anmerkung, Löschen (Papierkorb, mit Rückfrage) und **Aufnehmen**. Reiter „Papierkorb“: dort
  endgültig löschen (Admin).
- **Aufnehmen** (Aufnahme-Assistent, ADR 0028) führt Schritt für Schritt:
  1. **Gibt es den Kunden schon?** Ähnliche Kunden mit Punkten, auch bei vertauschten Vor- und
     Nachnamen und Tippfehlern, dazu Geburtsdatum (auch mit vertauschtem Tag/Monat) und
     Anschrift. Bestehenden Kunden wählen oder „Neuer Kunde“.
  2. **Daten abgleichen:** je Angabe Kundenstamm oder Antrag wählen; Unterschiede sind markiert.
  3. **Angehörige** aus Haushalt und Antrag (mit eigener Staatsangehörigkeit), ergänzen oder
     entfernen.
  4. **Bescheid und Gültigkeit:** Bescheidart (Liste „Einkommensarten“) und Gültigkeit des
     Ausweises; Vorschlag aus „Kunden → Einstellungen → Kundenstamm und Zusatzfelder“ (Vorgabe 12 Monate bis Monatsende).
  5. **Kundengruppe:** nur Gruppen mit freiem Platz (Höchstzahl Haushalte der Kundengruppe;
     beendete Haushalte zählen nicht).
  6. **Prüfen und speichern:** neuer Kunde mit der nächsten freien Kundennummer oder bestehender
     Kunde aktualisiert; der Antrag ist danach erledigt. Anschließend **Ausweis drucken** (PDF,
     auf jedem Drucker, z. B. einem Kartendrucker in Kartengröße).
- Die Übersetzungen stehen in `apps/antraege/uebersetzungen/`, eine Datei je Sprache.
  Korrekturen von Muttersprachlern sind willkommen.

## Einlass

„Einlass“ im Menü (Admin, Büro, Ausgabestelle):

1. Oben im linken Menü die **Ausgabestelle** wählen, an der man arbeitet. Die Wahl steht am
   Benutzer und gilt auch nach dem Abmelden, bis man eine andere wählt; Einlass, „Nachricht an
   die Verwaltung“ und Abrechnung nehmen sie. Konten einer Ausgabestelle und Personen mit nur
   einer zugeordneten Stelle haben sie fest. Oben rechts steht dazu der **Fortschritt des Tages**,
   z. B. `3/236`: heute an dieser Stelle abgeholt / heute erwartet. Hinten zählen alle
   Kundengruppen zusammen, die heute hier dran sind (regulär oder per zusätzlicher Ausgabe), dazu jede
   Gruppe, aus der heute hier trotzdem jemand abgeholt hat, und Abholungen ohne Kundengruppe; vorne
   ist also nie mehr als hinten. Die Zahl zählt nach jeder Abholung sofort weiter (ADR 0067). Maus
   darüber oder antippen zeigt je Kundengruppe abgeholt/erwartet, Ausnahmen und wer noch fehlt,
   darunter „Letzter Kunde vor … Minuten“,
   bei einer zusätzlichen Ausgabe auch, wer laut zusätzlicher Ausgabe dran ist. Die Zahl lädt sich alle 30
   Sekunden neu (Abholungen an anderen Geräten). Über „Abmelden“ steht der Name der angemeldeten
   Person.
2. Kundennummer **scannen** oder eintippen und Enter. Führende Nullen sind egal. Drei Wege,
   die sich beliebig mischen lassen; Eintippen geht immer:
   - **Handscanner** per USB oder Bluetooth (am PC oder Handy): Er arbeitet als Tastatur, das
     Feld hat den Fokus, der Scanner schickt die Nummer samt Enter. Im Scanner „Enter als
     Abschluss“ (Suffix CR) einstellen.
   - **Kamera** (Handy, Tablet oder Laptop): Knopf **📷 Kamera**, Barcode des Ausweises in den
     Rahmen halten; die Nummer wird eingetragen und geprüft. Beim ersten Mal fragt der Browser
     nach der Kamera-Erlaubnis; bintafeln kündigt das an. Ist die Kamera gesperrt, zeigt
     bintafeln passend zum Gerät, wo man sie freigibt, und „Erneut versuchen“. Der Browser
     erlaubt die Kamera nur über **https**: im Produktionsmodus immer, im Heimnetz mit
     `BINTAFELN_HEIMNETZ_ADRESSE` (siehe „Testen im Heimnetz mit https“). Über `http://IP`
     erscheint ein Hinweis, mit https im Heimnetz ein Knopf „Über https öffnen“. Die Erkennung
     läuft vollständig im Browser; es werden keine Bilder gespeichert oder versendet.
3. Die **Ampel** zeigt, ob abgeholt werden darf, und warum nicht:
   - 🔴 Sperre, Status gesperrt/beendet, Ausweis abgelaufen, heute schon so oft abgeholt wie
     erlaubt, Höchstzahl je Woche/14 Tage/Monat erreicht, keine Kundengruppe, heute nicht dran
     (einstellbar rot oder gelb)
   - 🟡 Ausweis läuft bald ab (Vorwarnung in Wochen, Vorgabe 5, einstellbar) oder fehlt,
     andere Ausgabestelle, Status pausiert, heute schon abgeholt, wenn mehrfaches Abholen erlaubt ist, Kundengruppe ohne Wochentage (dann lässt sich
     nicht prüfen, ob heute dran ist; für „jeden Tag“ alle Tage anhaken)
   - Unter „Ausgabestelle → Einstellungen → Ausgabe, Ampel und Beiträge“: **Abholungen am selben Tag** (1 = einmal,
     2 = zweimal, 0 = beliebig oft) und **Höchstzahl je Zeitraum** (0 = keine Grenze).
   - **Eigene Texte der Ampel:** Ebenda lässt sich jede Meldung in eigenen Worten formulieren
     (leer = Standardtext), mit Platzhaltern wie `{datum}`, `{gruppe}` oder `{tage}`; welche
     es gibt, steht unter jedem Feld. Farbe und Regel bleiben gleich, nur der Text ändert sich.
   - 🟢 alles in Ordnung, oder eine Ausnahme für heute hebt eine Terminregel auf
   Daneben stehen Haushaltsgröße, alle Personen und Abholberechtigten mit Geburtsdatum,
   Ausgabestelle, Karte gültig bis, Kontostand, die letzten Abholungen und die **Notizen**;
   eine neue Notiz lässt sich gleich dort speichern. **Was der Einlass zeigt**, stellt der Admin
   unter „Ausgabestelle → Einstellungen → Ausgabe, Ampel und Beiträge“ ein (Haken „Einlass zeigt: …“):
   Haushaltsgröße, Geburtsdaten, Abholberechtigte, Anschrift (Vorgabe aus), Begründung aktiver
   Sperren, letzte Abholungen, Farbe der Kundengruppe, Kontostand. Jede **Kundengruppe** kann eine
   **Farbe** bekommen („Kunden → Einstellungen → Kundengruppen“); am Einlass erscheint dann ein farbiges
   Band mit dem Gruppennamen.
4. **Kunde anmelden:** Solange ein Kunde angezeigt wird, ist das Suchfeld ausgeblendet. Oben
   rechts stehen Beitrag, „Gezahlt“ und die Knöpfe **„Abholung eintragen“** und **„Abbrechen“**.
   Das Aufrufen allein trägt nichts ein; erst „Abholung eintragen“ meldet den Kunden für heute
   an, danach erscheint sofort wieder das Suchfeld mit einer Bestätigung (und einem Link zurück
   zum Kunden). „Abbrechen“ führt ohne Eintrag zurück zur Suche; der Kunde lässt sich jederzeit
   wieder aufrufen (ADR 0039). Ein Versehen nimmt nur
   zurück, wer das Recht dazu hat (Admin immer); alle anderen schicken einen **Korrekturwunsch**
   (siehe unten). Entschiedene Korrekturwünsche der letzten 14 Tage stehen auf der Einlass-Karte;
   eine zurückgenommene Abholung von heute bringt die Nummer im Aufruf an ihren alten Platz. Admin und Büro können bei Rot wegen einer Terminregel eine
   **Ausnahme für heute** erteilen.
   Unter dem Suchfeld klappt **„Letzte Kunden heute“** die letzten 20 Kunden auf: an dieser
   Ausgabestelle eingetragene Abholungen und die selbst aufgerufenen Kunden, mit Uhrzeit und
   „abgeholt“ oder „aufgerufen“; ein Klick öffnet den Kunden wieder.
5. **Bezahlen:** Der Beitrag ist vorgeschlagen und änderbar. Im Pflichtfeld **„Gezahlt“** steht
   genau der Betrag, den der Kunde zahlt, **auch 0**. Vorgeschlagen ist, was nach Verrechnung des
   Guthabens fehlt (bei ausreichendem Guthaben also 0).
   - weniger als der Beitrag: Rest aus Guthaben, sonst angeschrieben (nur wenn in den
     Einstellungen erlaubt, sonst kommt eine Meldung und nichts wird gebucht)
   - mehr als der Beitrag: der Überschuss wird Guthaben
   - Danach steht groß da, was bar eingenommen, aus Guthaben verrechnet, angeschrieben oder
     gutgeschrieben wurde, und der neue Kontostand.
6. **Vorauszahlung:** läuft ebenfalls über „Gezahlt“: Was über den Beitrag hinaus gezahlt wird,
   wird Guthaben. Sind bis Monatsende noch mindestens drei Abholungen möglich, steht oben links
   neben „Beitrag“ der Knopf **„Vorauszahlung Rest <Monat>“** mit dem Betrag (Abholtage bis
   Monatsende × Beitrag, abzüglich vorhandenen Guthabens; die Rechnung zeigt die Maus). Er trägt
   den Betrag nur ins Feld „Gezahlt“ ein; ins Kassenbuch kommt er erst mit „Abholung eintragen“. Ist heute keine Abholung möglich, gibt es stattdessen das Feld
   **„Gezahlt ohne Abholung“**. Auch eine Zahlung nimmt nur zurück, wer das Recht dazu hat;
   sonst geht ein Korrekturwunsch.
7. Den **Kontoverlauf** mit allen Buchungen und Korrekturbuchungen gibt es auf der Haushaltsseite
   (Admin, Büro).

Die Regeln stehen unter „Ausgabestelle → Einstellungen → Ausgabe, Ampel und Beiträge“. Jeder Scan steht im
Zugriffsprotokoll. **Achtung:** Ein Vollaustausch des Kundenstamms ersetzt auch die am Einlass
eingetragenen Abholungen und Ausnahmen; der Prüfbericht warnt davor (ADR 0013). Beim Ergänzen
bleiben sie.

### Beiträge

Unter „Ausgabestelle → Einstellungen → Ausgabe, Ampel und Beiträge“:

- **Beitrag je zahlender Person** (Vorgabe 1,50 €) und **ab welchem Alter** gezahlt wird
  (Vorgabe 18). Personen ohne Geburtsdatum zahlen mit. Beispiel: 2 Erwachsene und 3 Kinder
  zahlen 2 × 1,50 € = 3,00 €.
- **Höchstens je Haushalt**: auf Wunsch ein Höchstbetrag für die zahlenden Personen eines
  Haushalts. Beispiel: 1,50 € je Person, höchstens 3,00 € – dann zahlen auch vier Erwachsene
  zusammen 3,00 €. Leer (Vorgabe) = kein Höchstbetrag, jede zahlende Person zählt.
  Zusatzbeiträge kommen dazu.
- **Zusatzbeiträge** (je Abholung, je Erwachsenem, je Kind) gelten nur, wenn eingeschaltet
  (Vorgabe aus). Nach dem Update behalten Installationen mit bisher eingestellten Beträgen ihre
  Berechnung: Zusatzbeiträge sind dort eingeschaltet, der Beitrag je Person ist 0.
- **Beitragsfreie Zeiträume** („Ausgabestelle → Einstellungen → Beitragsfreie Zeiträume“, z. B. vor
  Weihnachten): Der Einlass schlägt dann 0 € vor und zeigt „Heute beitragsfrei“; Vorschläge
  für Vorauszahlungen zählen diese Tage nicht.
- **Zusätzliche Ausgaben** (ADR 0072, „Ausgabestelle → Einstellungen → Zusätzliche Ausgaben“): außerplanmäßige
  Ausgabe an einem Datum und einer Ausgabestelle, z. B. Mi 23.12. mit den Kunden vom Donnerstag.
  Gewählt werden ein Wochentag (alle Kundengruppen der Stelle mit diesem Ausgabetag) und/oder
  einzelne Kundengruppen, auch mehrere und auch von anderen Ausgabestellen. An dem Tag sind genau
  diese Kunden dran, die regulären des Tages nicht: Ampel, Zähler oben rechts, Aufruf und
  Kundenliste richten sich danach (`apps/ausgabe/ausgabetag.py`); am Einlass nennt die Ampel
  bei nicht gewählten Kunden die zusätzliche Ausgabe als Grund (ein eigener Hinweis oben entfällt,
  damit auf dem Handy die Ampel gleich zu sehen ist).

### Abholungen nachtragen

Ging am Einlass einmal nichts und die Kunden stehen auf einer Papierliste (ADR 0091):
„Ausgabestelle → Abholungen nachtragen“.

- Tag und Ausgabestelle wählen; die Liste zeigt alle Kunden der Kundengruppen, die an dem Tag dran
  waren (schon eingetragene grau). Anhaken, Betrag je Zeile bei Bedarf ändern (vorbelegt mit dem
  Beitrag, gilt als bar gezahlt), „Angehakte nachtragen“. Einzelne Kunden auch über die Kundennummer.
- Abholung und Buchung zählen für den gewählten Tag, also in dessen Kasse; die Abholung ist als
  „nachgetragen“ markiert.
- Recht „Abholungen von heute und gestern nachtragen“ (Ausgabestelle, Büro): nur heute und gestern, nur
  eigene Ausgabestellen, nicht bei roter Ampel. Recht „… ohne Zeitgrenze und trotz Rot“ (Admin):
  jeder vergangene Tag, auch rote Fälle.

### Korrekturwünsche

Am Einlass sollen Kunden nicht nachträglich verändert werden. Wer eine Abholung, Zahlung oder
Sonderaktion zurücknehmen will, aber nicht das Recht „Abholungen, Zahlungen und Sonderaktionen
selbst zurücknehmen“ hat (Vorgabe: nur Admin), klickt **„Korrektur beantragen“**, wählt einen
Grund (z. B. „Versehentlich gebucht“, „Falscher Kunde aufgerufen“) und schreibt optional eine
Anmerkung.

- Alle mit dem Recht „Korrekturwünsche vom Einlass entscheiden“ (Admin immer; z. B. dem Büro
  geben) bekommen eine Mail, wenn ein Mailserver eingerichtet ist, und sehen auf der Startseite
  die Zahl der offenen Wünsche.
- „Ausgabestelle → Korrekturwünsche“: **Zurücknehmen** führt die Korrektur aus (Kundenkonto und Kasse
  werden mitkorrigiert), **Ablehnen** lässt alles, wie es ist; beides optional mit Antwort.
- Am Einlass steht beim Eintrag „Korrektur beantragt …, wartet auf Entscheidung“.
- Wer das Recht zum Zurücknehmen hat, kann es direkt tun, auch an späteren Tagen.
- Entschiedene Wünsche werden nach der Frist für Abholungen gelöscht (ADR 0035).

### Sonderaktionen

„Ausgabestelle → Sonderaktionen“ (Admin, Büro): Aktionen neben der normalen Ausgabe, z. B.
Weihnachtsgutscheine oder Schulranzen.

- **Anlegen:** Bezeichnung, Zeitraum, wie viel je Haushalt (einmal je Haushalt, je Kind oder je
  Person), optional „nur Haushalte mit Kindern“, ein Hinweis für den Einlass und
  Auswahlmöglichkeiten (z. B. „Spielzeug“ und „Kleidung“, eine je Zeile).
- **Am Einlass:** Solange eine Aktion läuft, erscheint sie bei jedem Haushalt als eigene Karte mit
  Knöpfen („2× Spielzeug“, „2× Kleidung“). Ein Klick trägt die Teilnahme ein; jeder Haushalt kann
  je Aktion einmal teilnehmen. Danach zeigt die Karte „✓ Erhalten am …“. Zurücknehmen wie bei
  Abholungen nur mit Recht, sonst per Korrekturwunsch.
- **Auswertung:** Die Seite einer Aktion zeigt Teilnahmen und Stückzahlen je Auswahl, mit
  CSV-Export (nur Kundennummern, keine Namen). Filtern lässt sie sich nach Ausgabestellen,
  Kundengruppen und Ausgabetagen (jeweils mehrere zugleich, alle zusammen; es zählt die heutige
  Kundengruppe des Haushalts und der Tag, an dem die Teilnahme eingetragen wurde).
- Teilnahmen hängen an der Kundennummer, überstehen den Import, stehen in der Auskunft nach
  Art. 15 und werden nach derselben Frist gelöscht wie Abholungen (ADR 0032).

## Zusätzliche Module

Programme, die nicht jede Tafel braucht, sind **zuschaltbare Module** (ADR 0049). Ein Admin
schaltet sie unter „Einstellungen → Systemsteuerung → Tafel und Module → Zusätzliche Module“ ein. Ausgeschaltete Module
erscheinen nirgends (kein Menü, keine Seiten, keine Rechte, keine Hilfe); ihre Daten bleiben
erhalten. Welche bisherigen Zusatzprogramme als Module kommen, steht in `docs/altprogramme.md`.

### Kunden per E-Mail einladen

„Kunden → Kunden einladen“ (zunächst nur Admin, Recht „Kunden per E-Mail einladen“): bei
einer großen Lieferung, die bald abläuft, Kunden zu einer Ausgabe außer der Reihe einladen
(ADR 0280).

- Wählbar: aktive Kunden (gültiger Ausweis, Kundengruppe; auf Wunsch nur einzelne Ausgabestellen)
  und frühere Kunden je Jahr des Ausscheidens. Nie gesperrte oder verstorbene Kunden und nie, wer
  auf der Kundenseite „Möchte keine Einladungen“ vermerkt hat.
- Erst die Vorschau mit Mail und allen Empfängern zum Abhaken, dann senden. Die Mail kommt auf
  Deutsch und darunter in der Sprache des Kunden.
- Versand in Portionen (Vorgabe 100 Mails je Stunde), anhalten und fortsetzen möglich; nach drei
  Fehlern hintereinander hält er von selbst an.
- Die Empfängerliste wird 30 Tage nach der Ausgabe gelöscht.

### Aufruf (Monitor, Handy, Kiosk)

Ruft die Kundinnen und Kunden im Wartebereich der Reihe nach auf (ADR 0050). Die Kundennummern
kommen direkt aus dem Kundenstamm, ein Download von Listen entfällt.

- **Reihenfolge:** alle aktiven Haushalte der Kundengruppen, die heute an der Ausgabestelle dran
  sind, Gruppe für Gruppe nach Uhrzeit (fehlt sie, zählt die erste Zeit im Namen, z. B.
  „Zentrale 13:00-13:30“; noch nicht begonnene Gruppen ordnen sich beim Abgleich neu), in der
  Gruppe zufällig gemischt. Haushalte mit Vorrang
  (ein Ja/Nein-Zusatzfeld, z. B. „Schwerbehindert“) zuerst.
- **Immer aktuell:** Neue Haushalte werden während des Tages fair einsortiert, entfernte fallen
  heraus. Wer heute schon am Einlass war (Abholung gebucht, z. B. mit Ausnahme vorgezogen),
  verschwindet aus der Warteschlange – auch sofort aus „Bitte eintreten“ (der Platz bleibt bis
  zum nächsten „Weiter“ leer, niemand wird nachgerufen).
- **Steuern** (Recht „Kunden aufrufen“, Vorgabe Büro und Ausgabestelle): Menü
  „Aufruf ↗“ im Kasten unter dem Menü (öffnet die Handy-Steuerung der Ausgabestelle in einem
  neuen Tab); die ganze Steuerung am PC ist unter „Einstellungen → Monitore → Aufruf, Monitor und Kiosk“
  verlinkt. Weiter, Zurück, Abfrage einer Nummer und „zu spät
  gekommen“ (so viele wartende Plätze nach hinten wie eingestellt). Reihenfolge des Tages als CSV.
- **Unter dem Menü:** Wer aufrufen darf, sieht links unter dem Menü die laufende Kundengruppe
  mit Fortschritt (z. B. „5/19“), die Nummern der gewählten Ausgabestelle, die gerade eintreten
  sollen, und „Danach“. **Nur auf der Einlass-Seite** stehen dazu die Knöpfe „Nächste 3
  hereinrufen“ (Anzahl wie eingestellt), „letzten Schritt zurück“ und „Aufruf starten“, nach der
  letzten Nummer „neu starten“ – damit niemand von einer anderen Seite aus versehentlich
  weiterschaltet. Handy- und PC-Steuerung behalten alle Knöpfe. Die
  Anzeige aktualisiert sich alle 5 Sekunden (auch wenn ein anderes Gerät weiterschaltet) und
  sofort, wenn am Einlass eine Abholung eingetragen wird. Hat die
  Ausgabestelle heute keine Kundengruppe, erscheint der Kasten nicht. Einen
  eigenen Menüeintrag gibt es nicht mehr; die Überschrift „Aufruf ↗“ öffnet die Handy-Steuerung.
- **Wer ist schon da:** Scannt ein Kunde am Kiosk seinen Ausweis, merkt sich bintafeln das für den
  Tag (`KioskMeldung`, am nächsten Tag gelöscht). Kasten unter dem Menü, Handy- und PC-Steuerung
  zeigen gemeldete Nummern grün, alle anderen dunkelrot – erst, wenn sich heute jemand gemeldet
  hat. Monitor und Geräte ohne Anmeldung sehen das nicht. Die Abfrage-Seite meldet nicht an.
  Am Einlass Eingetragene verschwinden sofort aus „Bitte eintreten“ und „Danach“; nur der große
  Monitor zeigt die aufgerufenen Nummern bis zum nächsten „Weiter“. Weiter geht es immer nur mit
  dem Knopf, nie von selbst.
- **Geräte im Wartebereich:** Monitor (Nummern, Infos im Wechsel, Ton, Layout per Zahnrad),
  Nummern-Anzeige, Kiosk (Karte scannen, Antwort auf Deutsch und in der Sprache zur
  Staatsangehörigkeit) und Abfrage. Sie brauchen keine Anmeldung, sondern den geheimen Link aus
  „Einstellungen → Monitore → Aufruf, Monitor und Kiosk“. „Links der Geräte ungültig machen“ sperrt die alten
  Links; weil danach jedes Gerät neu eingerichtet werden muss, geht das nur auf einer eigenen
  Seite nach Bestätigung mit dem eigenen Passwort. Auch die Links der Steuerung (PC und Handy)
  enthalten einen zufälligen Schlüssel statt der Nummer der Ausgabestelle; sie brauchen
  zusätzlich immer die Anmeldung.
  Steht eine Nummer gerade auf dem Monitor („Bitte eintreten“), sagen Kiosk, Abfrage und
  Handy-Steuerung „jetzt dran“ – egal an welcher Stelle. „Gleich dran“ heißt: Die Nummer kommt
  mit den nächsten Aufrufen auf den Monitor; sonst steht da, wie viele Kunden noch davor sind.
  „Danach“ (Kasten am Einlass, Handy-Steuerung) geht am Ende einer Kundengruppe mit den ersten
  Nummern der nächsten Gruppe weiter („dann Gruppe …: …“), statt leer zu bleiben.
- **Am Einlass:** Die Einlass-Karte zeigt beim Scannen, ob und wann die Nummer aufgerufen
  wurde, „Zu spät“ (ab einstellbarer Minutenzahl nach dem Aufruf, Vorgabe 15) oder wie viele
  Nummern der Kunde zu früh ist. Bei „zu früh“ und „zu spät“ leuchtet die Ampel grün und Gelb
  blinkt dazu. Bei „Zu spät“ steht darunter der
  Knopf „15 Nummern verschieben“ (Zahl = „Plätze für zu spät Gekommene“ der Ausgabestelle), der
  den Kunden wie am Handy neu einsortiert; die Maus darauf zeigt die genaue Erklärung.
- **Einstellungen je Ausgabestelle:** „Aufruf an dieser Ausgabestelle“ (aus: kein Kasten unter dem
  Menü, keine Steuerung, am Einlass dieser Stelle nichts vom Aufruf – auch nicht für Kunden
  anderer Stellen), Nummern je Aufruf (Vorgabe 3), Vorrang-Feld und Symbol,
  schon Eingelassene herausnehmen, Plätze für zu spät Gekommene, „zu spät“ am Einlass nach
  Minuten, Infos ein/aus, Probelauf als anderer Wochentag. **Infos:** Text, Bild, PDF oder Webseite mit Anzeigedauer, für alle oder
  bestimmte Ausgabestellen.
- Die Geräte zeigen nur Kundennummern. Die Reihenfolge eines Tages wird nach vier Wochen
  gelöscht.

- **Wartezeit aufs Handy** (ADR 0090, zentral aus, an allen oder an ausgewählten
  Ausgabestellen, die gleich dort angekreuzt werden): Kunden öffnen `/warten/`
  (Aushang mit QR-Code als PDF unter „Aufruf, Monitor und Kiosk“, einmal drucken), melden sich
  einmal mit Kundennummer und Geburtsdatum der Hauptperson an und sehen dann auf dem Handy nur
  ihren eigenen Platz an ihrer Ausgabestelle („noch 7 vor Ihnen, ca. 20 Minuten“, „Bitte jetzt
  eintreten“), immer auf Deutsch und darunter in einer zweiten Sprache (gewählt, Sprache des Handys
  oder nach Staatsangehörigkeit; 29 Sprachen), ohne Namen. Klappt die Anmeldung nicht, weist die
  Seite auf ein möglicherweise falsch gespeichertes Geburtsdatum hin (Korrektur am Einlass).
  Höchstens 2 Handys je Haushalt (zentral einstellbar),
  „Handys zurücksetzen“ am Einlass, Fehlversuche begrenzt. Neu gedruckte Ausweise können einen
  persönlichen QR-Code tragen (Element in der Ausweis-Vorlage, jeder Druck ein neuer Code).
- **Push-Nachricht aufs Handy** (ADR 0134): Auf `/warten/` schaltet der Kunde „🔔 Benachrichtigung
  aufs Handy“ ein und bekommt dann – auch bei geschlossener Seite – „Gleich sind Sie dran“, sobald
  nur noch wenige Nummern vor ihm aufgerufen werden (einstellbar, Vorgabe 3), und „Sie sind dran!“
  beim Aufruf, auf Deutsch und in seiner Sprache. Web Push ohne App und ohne fremde Dienste außer dem Push-Dienst
  des Browsers (Inhalt verschlüsselt); auf dem iPhone ab iOS 16.4 nach „Zum Home-Bildschirm“. Der
  Schlüssel der Tafel wird beim ersten Mal erzeugt und verschlüsselt gespeichert; nichts einzurichten.
- **Push-Nachricht an Mitarbeitende** (ADR 0158): Dieselbe Technik steht im Kern (`apps/core/push.py`)
  allen Modulen offen. Mitarbeitende schalten sie je Gerät unter „Mein Konto → Nachrichten auf dieses
  Gerät“ ein (mit Probe-Nachricht); Module schicken Eiliges mit `push.an_benutzer(...)`.

### Angebote mit Anmeldung

Für Angebote mit begrenzten Plätzen, z. B. einen Kochkurs (ADR 0131). Nur Kunden können sich
eintragen lassen, und nur am Einlass.

- **Anlegen** („Kunden → Angebote mit Anmeldung“, Büro und Admin): Bezeichnung, Beschreibung,
  Zeitraum der Anmeldung, **Plätze** (z. B. 12) und **Interessierte höchstens** (z. B. 20).
- **Am Einlass:** Solange die Anmeldung läuft, steht das Angebot bei den Hinweisen auf der Karte
  jedes Haushalts („Kochkurs – 7 von 20 Interessierten“). „Interesse eintragen“ zeigt die
  Personen des Haushalts; jede angehakte Person zählt einzeln. Bei der Höchstzahl schließt die
  Liste von selbst („Liste voll“), der Einlass fragt dann nicht weiter.
- **Plätze vergeben:** Die Seite des Angebots zeigt die Interessierten in der Reihenfolge der
  Anmeldung mit Kundennummer, Name, Telefon und Ausgabestelle (sortierbar, als PDF und CSV).
  „Plätze nach Reihenfolge vergeben“ gibt den ersten einen Platz und macht die übrigen zu
  Nachrückern; jeder Stand lässt sich danach einzeln ändern. Die Anmeldung lässt sich von Hand
  schließen und wieder öffnen.
- **Datenschutz:** Die Einträge hängen an der Kundennummer, stehen in der Auskunft nach Art. 15
  und werden eine einstellbare Zahl von Tagen nach dem Ende des Angebots gelöscht.

### Warteliste mit Einladungen

Ersetzt das bisherige Neuanmeldungs-Programm (ADR 0051) und arbeitet direkt mit den Anträgen.

- **Status** je Antrag: neu → wartend → eingeladen (mit Termin) → erschienen oder entschuldigt;
  „Wartezeit bis“ ein Datum; ohne Rückmeldung nach einstellbaren Tagen „Streichen möglich“ oder
  direkt gestrichen; aufgenommen, sobald der Aufnahme-Assistent den Antrag übernommen hat.
- **Liste herunterladen und versenden:** die gefilterte Warteliste als CSV (Excel/LibreOffice) oder
  PDF herunterladen oder per E-Mail (PDF + CSV im Anhang) verschicken (ADR 0096). Das PDF
  enthält – wie in allen Listen mit Spaltenauswahl – nur die eingeblendeten Spalten, die CSV alle.
- **Einladen:** Anträge auswählen (Filter nach Status, Art, Termin, Staatsangehörigkeit „nur“ oder
  „nicht“), Termin wählen oder neu anlegen. Einladung per Mail mit eigenen Texten und
  Platzhaltern; ohne E-Mail-Adresse nur eintragen (anrufen oder Brief).
  Einladung und Absage gehen **auf Deutsch und in der Sprache zur Staatsangehörigkeit** (sonst der
  des Antrags). Für die Vorgabetexte liegen Übersetzungen in allen 29 Sprachen bei
  (`apps/warteliste/uebersetzungen/`); geänderte Texte übersetzt man unter „Texte in anderen
  Sprachen“ von Hand oder mit KI (ADR 0082). Fehlt eine Übersetzung, kommt die Mail nur deutsch.
- **Termine:** Liste der Eingeladenen, Druckliste (PDF), Status für mehrere setzen, **Absagen**
  per Mail (danach wieder „wartend“).
- **Abgleich mit dem Kundenstamm:** ähnliche Haushalte mit Hinweis, ob der Ausweis noch gilt oder
  die Sperrzeit nach Ablauf läuft (Monate, Altersgrenze und Ausnahme-Zusatzfeld einstellbar).
- **Doppelte Anträge** erkennen und mit Vermerk streichen; **Streichungsliste** (PDF), nach
  einstellbaren Tagen gelöscht.
- Rechte „Warteliste ansehen“ und „Einladen, absagen …“ (Vorgabe Büro), Einstellungen unter
  „Anträge und Warteliste → Einstellungen → Warteliste und Einladungen“. Einladungen stehen in der Auskunft zum
  Antrag.

### Wochenübersicht der Ausgabestellen

Ersetzt die bisherige „Ausgabestellen-Übersicht“ (ADR 0054) und rechnet direkt mit dem
Kundenstamm, ohne Import aus anderen Programmen.

- Je Wochentag und Ausgabestelle: **Soll Haushalte** („Maximum“ der Kundengruppen), **Ist
  Haushalte** (aktiv), Erwachsene, Kinder, Gesamt; Tagessummen und „GESAMT ALLE PERSONEN“. Alle
  Kundengruppen einer Ausgabestelle an einem Tag ergeben eine Zeile; eine Gruppe zählt an jedem
  ihrer Wochentage.
- **Selbstabholer** (Einrichtungen mit Tagen und Personenzahl) zählen nur zu „alle Personen“.
  Je Einrichtung: Anschrift, Telefon, E-Mail, Hinweise, beliebig viele **Ansprechpersonen**
  (Name, Funktion, Telefon, E-Mail) und **Gesprächsnotizen** mit Datum und Verfasser.
- Wahlweise die **Abholungen einer Kalenderwoche** je Tag und Ausgabestelle aus dem Einlass.
- Druck als PDF im Hochformat (je Tag) oder Querformat (alles auf einem Blatt wie die bisherige
  Excel-Liste). Rechte „Wochenübersicht ansehen“ und „… pflegen“ (Vorgabe Büro).

### Abrechnung der Ausgabestellen

Jede Ausgabestelle macht ihre Monatsabrechnung in bintafeln (ADR 0060), Menü „Ausgabestelle → Abrechnung“.

- **Einnahmen** automatisch aus der Kasse am Einlass der Ausgabestelle: bar gezahlte Beiträge und
  Einzahlungen; Guthaben und Angeschriebenes zur Information.
- **Ausgaben** trägt die Ausgabestelle selbst ein (Datum, Betrag, Art, bezahlt an, Anmerkung), mit
  **Foto der Quittung** direkt aus der Handy- oder Tablet-Kamera oder als Datei (verschlüsselt
  gespeichert).
- **Einreichen** hält die Einnahmen fest und sperrt die Ausgaben; das Büro **bestätigt** oder
  **gibt zurück** (mit Grund). Übersicht aller Ausgabestellen je Monat mit Saldo, **Quittungen als
  ZIP** (alle Ausgabestellen fürs Büro; je Abrechnung auch für die Ausgabestelle selbst), jede
  Quittung einzeln zum Herunterladen, jede Abrechnung als **PDF**.
- Rechte „Abrechnung der eigenen Ausgabestelle führen“ (Vorgabe Ausgabestelle und Büro, nur für die
  zugeordneten Ausgabestellen) und „Abrechnungen aller Ausgabestellen prüfen“ (Vorgabe Büro).
  Arten der Ausgaben und Aufbewahrung (Vorgabe 5 Jahre) unter „Ausgabestelle → Einstellungen →
  Abrechnung“.

### Listen

Zuschaltbares Modul „Listen“ (ADR 0063): fertige Listen zum Kundenstamm, jede mit Filtern,
wählbaren und sortierbaren Spalten, Gliederung mit Anzahl und Summen, Auswahlkästchen je Zeile
und Ausgabe als CSV (Excel) oder PDF (Auswahl oder alles; jeder Export im Zugriffsprotokoll).
Ein geändertes Kriterium zeigt die Liste sofort an (`data-sofort`, `static/js/sofort.js`; ebenso
Statistik, Kasse, Zugriffsprotokoll, Warteliste, Wochenübersicht); nur die Spaltenwahl wartet
auf „Anzeigen“.
Die Kundennummer heißt in den Listen kurz „Nr.“ und hat eine schmale Spalte.
„Letzter Besuch“ steht mit Uhrzeit da (z. B. 24.10.2026 15:52), sofern die Abholung eine hat.
Die Kundenlisten lassen sich auch nach dem Ausgabetag filtern (Wochentage der Kundengruppe); die
Auswahl erscheint wie in der Kundenliste nur, wenn an mindestens zwei Tagen ausgegeben wird.

- **Kunden:** Kundenliste einer Ausgabestelle, alle Kunden, nach Einkommensart, Bürgergeld,
  Rentnerinnen und Rentner, Ausweis läuft ab, lange nicht gekommen, neue Kunden, große Haushalte,
  Haushalte mit Kindern unter 6, ohne Kundengruppe, pausiert/gesperrt/beendet, Abholungen im
  Zeitraum, Anschriftenliste, offene Beträge (Kontostand im Minus).
- **Personen:** nach Staatsangehörigkeit, Kinder unter 6, Kinder und Jugendliche (Alter von–bis),
  Schulanfänger, Seniorinnen und Senioren, nach Altersgruppen, alle Personen.
- **Zählungen:** je Staatsangehörigkeit, je Altersgruppe, je Ausgabestelle, je Kundengruppe, je
  Einkommensart, nach Haushaltsgröße, neue Kunden je Monat, Ausweise: Ablauf je Monat (in welchem
  Monat wie viele Ausweise enden).
- Nur Kunden der eigenen Ausgabestellen; Listen mit Staatsangehörigkeit oder Einkommensart nur
  mit „Stammdaten sehen“, Kontaktdaten und Kontostand nur mit den Rechten dazu.
- **Eigene Listen** speichern die Einstellungen unter einem Titel (privat oder für alle).
- Rechte „Listen ansehen, drucken und exportieren“ (Vorgabe Büro und Ausgabestelle) und „Eigene Listen
  für alle speichern“ (Büro). Neue Listen sind ein Eintrag in `apps/listen/katalog.py`.

### Fahrdienst

Ersetzt den gedruckten Fahrerplan mit den gelben Aufklebern (ADR 0074).

- **Fahrerplan** (Recht „Fahrerplan sehen“, Vorgabe Fahrer, Beifahrer, Büro): ein Monat, Zeilen
  die Fahrtage, Spalten die Touren mit Fahrer und Beifahrern. Wer ausfällt, ist gelb markiert und
  der Platz „offen“; ein Ersatz steht grün daneben.
- **Feste Besetzung** je Tour und Wochentag unter „Dienstpläne und Touren → Einstellungen → Fahrdienst:
  Touren und Springer“ (Recht „Fahrdienst planen“, Vorgabe Büro); daraus entsteht jede Woche der
  Plan. Dazu Springer (auf jeder Tour, auf Wunsch nur an bestimmten Tagen), Fahrtage, Feiertage.
- **Wer im Fahrdienst mitfährt**, wird an der Person im **Adressbuch** eingestellt (ADR 0097):
  „nur Beifahrer“ oder „Fahrer (darf fahren)“. Auf den **Fahrerplatz (Platz 1) kommt nur ein
  Fahrer**; als Beifahrer sind beide einsetzbar. Nur diese Personen stehen im Fahrdienst zur Wahl.
- **Tour streichen** (ADR 0234): Wer plant, streicht eine ganze Tour an einem Tag (Grund aus einer
  Liste, z. B. „Ausgabestelle geschlossen“). Im Plan steht „Tour gestrichen“ statt der Namen; die
  Mannschaft fällt nicht aus, sondern hat frei. Push-Nachricht aufs Handy bis zu zwei Wochen
  vorher und am Vortag. Mit dem Modul Touren auch direkt unter einer **Schließzeit** der
  Ausgabestelle: je Tour „fällt aus“, „nur der Halt entfällt“ oder „fährt normal“.
- **Selbst austragen:** Fahrer und Beifahrer tippen im Plan auf ihren eigenen Namen (oder in „Meine
  Einsätze“ auf „kann nicht“) und wählen, wie lange: nur dieser Tag, 1–4 Wochen oder ein genaues Ende.
- **Ausfall melden:** „Meine Einsätze → Ich kann nicht“ (wenn die Tafel Selbstmelden erlaubt)
  oder durch die Fahrdienstleitung; Zeitraum und Grund (krank, Urlaub, Sonstiges). Den Grund
  sieht nur, wer plant. Die eingestellten Personen (sonst alle, die planen) bekommen eine E-Mail
  mit den betroffenen Einsätzen und den freien Springern.
- **Ausfall melden, mit oder ohne Ersatz:** Wer plant, tippt im Plan auf den Namen. Eine Maske,
  ein Knopf: Grund und „Wie lange?“ wählen; bleibt „Wer springt ein?“ leer, steht der Platz
  „offen“. Mit Ersatz (zur Wahl stehen die freien Springer, dann weitere freie Fahrer und
  Beifahrer) wird er für dieselbe Zeit eingetragen – an jedem Fahrtag, an dem die ausgefallene
  Person auf dem Platz eingeteilt ist. Tage, die nicht gehen, bleiben aus und werden genannt.
- **Ersatz später eintragen:** Ist der Ausfall schon gemeldet, zeigt die Maske nur noch den Ersatz
  (wer, für wie lange: nur dieser Tag oder 1 bis 4 Wochen).
- **Jeden Monat öffnen und bearbeiten:** Monat und Jahr oben im Fahrerplan wählen (oder
  Vormonat/Folgemonat). Der Plan wird nie abgeschlossen, er ergibt sich aus der festen Besetzung mit
  Ausfällen und Ersatz. Wer plant, kommt über den Namen der Tour (✎) direkt zu ihrer festen
  Besetzung und danach zurück zum Monat.
- **Touren dazunehmen oder herausnehmen:** je Tour „Fährt ab“ und „Fährt bis“ (leer = immer bzw.
  dauerhaft); frühere Monate bleiben unverändert, an Tagen außerhalb steht ein Strich.
- **Mindestbesetzung und Gäste:** Jede Tour hat Plätze (z. B. 3) und eine Mindestbesetzung
  (z. B. 2). Ein leerer Pflichtplatz steht als „unbesetzt“ da; freie Plätze darüber sind für
  Gäste ohne Konto (Name eintragen).
- **Beispiel:** „Beispiel anlegen“ in den Einstellungen des Fahrdienstes (oder
  `python manage.py fahrdienst_beispiel`) legt die Touren Katernberg, Innenstadt, Steele,
  Frohnhausen und Sondertour mit erfundenen, zufällig verteilten Fahrern an; „Beispiel entfernen“
  (bzw. `--entfernen`) löscht nur diese erfundenen Konten (ohne Passwort, Name beginnt mit
  `beispiel-fd-`).
- Ausfälle und Ersatz werden nach 12 Monaten gelöscht (einstellbar) und stehen in der Auskunft
  für Mitarbeitende.
- **Drucken:** „Drucken (PDF)“ im Fahrerplan, A3 quer wie der bisherige Papierplan, Springer darunter.
  Der Plan füllt die Seite: die größte Schrift, mit der der Monat auf eine Seite passt.
- **Telegram** (zusätzlich zur E-Mail): Bot-Schlüssel von @BotFather in den Einstellungen des
  Fahrdienstes (verschlüsselt gespeichert), Empfänger schreiben dem Bot „/start“, „Chats suchen“
  zeigt ihre Chat-IDs, „Testnachricht senden“ prüft. Telegram bekommt nie den Grund eines
  Ausfalls. WhatsApp geht nur über die kostenpflichtige WhatsApp-Business-Plattform von Meta
  (Firmenkonto, vorab genehmigte Nachrichtenvorlagen) und ist deshalb nicht eingebaut.

### Touren

Führt die Fahrer am Handy durch ihre Abholtour (ADR 0147, 0148): Stationen – Märkte, Bäckereien,
Lieferanten, Lager … – in einer eigenen Liste, Touren als Stationsfolge, Navigation in Google
Maps. Lieferscheine bauen darauf auf.

- **Unterwegs** („Dienstpläne und Touren → Touren heute“, Recht „Touren sehen und fahren“, Vorgabe
  Büro, Fahrer, Beifahrer): die Touren des Tages, die eigene oben und zusätzlich auf der
  Startseite. In der Tour je Station eine Karte mit Anschrift, Abholzeit, Anfahrt, Telefon und
  dem Knopf „Navigation starten“. „Ganze Tour in Google Maps“ öffnet alle Stationen als Route
  (höchstens zehn je Link, längere Touren in Abschnitten).
- **Touren planen** („Dienstpläne und Touren → Touren planen“, Recht „Touren planen“, Vorgabe Büro): Stationen anhängen, mit ↑/↓ ordnen, je Station
  auf Wochentage beschränken. Eine Tour nimmt Fahrtage und Besetzung **aus dem Fahrerplan**
  (mit Ersatz und Ausfällen) oder ist eine **eigene Tour** mit eigenen Fahrtagen und Personen.
- **Kurzfristige Tour** für einen Tag: Personen (Fahrer, Beifahrer, Angestellte) und Stationen
  wählen, „An die Fahrer schicken“ – sie bekommen eine E-Mail mit den Stationen und dem Link zur
  Tour (Benachrichtigung „Touren: Tour für Sie eingetragen“). Gelöscht 90 Tage nach ihrem Tag.
- **Lieferscheine** (ADR 0149; Recht „Lieferscheine ausfüllen und unterschreiben“, Vorgabe Büro,
  Fahrer, Beifahrer): in der Tour bei der Station „Lieferschein ausfüllen“ – je Warengruppe Menge
  in Kisten, kg, Paletten oder Kartons, Anmerkung, Unterschrift mit dem Finger. Der Lieferschein bekommt eine
  fortlaufende Nummer, liegt als PDF verschlüsselt in bintafeln und geht per E-Mail nur an die
  Station. Ohne E-Mail-Adresse oder bei einem Versandfehler bleibt er gespeichert und „nicht
  verschickt“; das Büro sendet unter „Dienstpläne und Touren → Lieferscheine“ nach. Warengruppen,
  Mailtext, Aufbewahrung (Vorgabe 10 Jahre) und der Hauptschalter unter „Dienstpläne und Touren → Einrichten“ und
  „Dienstpläne und Touren → Einstellungen → Touren: Mailversand, Karte und Aufbewahrung“ (Admin); je Station abschaltbar.
- **Stationsfolgen importieren:** `tourstationen.csv` nach
  [docs/importformat-touren.md](docs/importformat-touren.md); je Tour ersetzt die Datei die
  Stationsfolge.
- **Stationen** („Dienstpläne und Touren → Stationen“, Recht „Stationen sehen und hinnavigieren“,
  Vorgabe Büro, Fahrer, Beifahrer): Name, Art, Kette, Anschrift mit Ortsteil, Telefon,
  Ansprechpartner, Öffnungszeiten, Abholtage und -zeit, Anfahrt für die Fahrer. Filter nach Art
  und Stand, Suche, auch über die Suche im Seitenkopf.
- **Navigation:** Der Knopf „🧭 Navigation (Google Maps)“ öffnet Google Maps mit der Route zur
  Anschrift (am Handy die App). Kein API-Schlüssel; an Google geht erst etwas, wenn jemand den
  Knopf antippt. Breiten- und Längengrad nur eintragen, wenn die Anschrift nicht zur richtigen
  Zufahrt führt.
- **Pflegen** (Recht „Stationen anlegen, bearbeiten, importieren und löschen“, Vorgabe Büro):
  von Hand anlegen (Kennung wird vorgeschlagen), bearbeiten, „Aktiv“ ausschalten, wenn eine
  Station nicht mehr angefahren wird, Löschen in den Papierkorb.
- **Import** („Daten importieren → Stationen der Touren“): `stationen.csv` nach
  [docs/importformat-touren.md](docs/importformat-touren.md). Die Kennung entscheidet, ob eine
  Station neu ist oder aktualisiert wird; nur gefüllte Zellen überschreiben, gelöscht wird nie.
  Erst Prüfbericht, dann übernehmen. „CSV herunterladen“ liefert dasselbe Format.
- **Ins Adressbuch übertragen** (zusätzlich Recht „Adressen anlegen und bearbeiten“): einzeln
  oder alle aktiven Stationen auf einmal; legt eine Organisation an oder verknüpft eine
  vorhandene mit gleichem Namen und gleicher PLZ. Märkte, Bäckereien und Lieferanten bekommen
  die Kategorie „Märkte und Lieferanten“, Einrichtungen „Soziale Einrichtung“ (Namen unter
  „Dienstpläne und Touren → Einstellungen → Touren: Mailversand, Karte und Aufbewahrung“). Danach gleichen sich Station
  und Adresse in beide Richtungen ab (ADR 0184): Name, Ansprechpartner, Anschrift, Telefon,
  E-Mail – jeweils die gerade geänderte Angabe. Ist die Station eine Ausgabestelle der Tafel,
  gleichen sich Ausgabestelle, Station und Adresse ab.

### Dienstplan der Verteilung

Ersetzt den ausgehängten Papierplan der Ausgabe (ADR 0077), wie der Fahrdienst aufgebaut.

- **Je Ausgabestelle** einzeln zuschaltbar, mit beliebigen Ausgabetagen (z. B. Mo, Mi, Fr), je Tag
  eine **Teamleitung** und „Abmeldungen unter“ (Telefon). Einstellungen unter „Dienstpläne und Touren →
  Einstellungen → Verteilung: Aufgaben und Besetzung“ (Recht „Dienstplan planen“, Vorgabe Büro).
- **Aufgaben** je Ausgabetag mit Uhrzeit (z. B. Teamleitung 09:00–15:00, Kasse, 4× Obst, Springer),
  „muss besetzt sein“ abschaltbar; „Übernehmen von“ kopiert einen anderen Tag; „Standard-Aufgaben
  anlegen“ füllt alle Ausgabetage ohne Aufgaben mit den Aufgaben des Papierplans (ohne Namen),
  „Standard-Aufgaben für … anlegen“ ersetzt die Aufgaben eines Tages, an dem schon welche stehen.
- **Helfer** werden im **Adressbuch** gepflegt (ADR 0097): eine Person dort als „Ehrenamtlicher
  Helfer“ markieren und auf aktiv stellen. Aktive Helfer stehen im Dienstplan und im Fahrdienst zur
  Auswahl; wer ein Konto hat, sieht den Plan und meldet sich selbst ab. Die Einstellungsseite zeigt
  die aktiven Helfer und verlinkt ins Adressbuch.
- **Plan** „Dienstpläne und Touren → Plan Verteilung“: Ausgabestelle, Ausgabetag und Monat wählen; Zeilen Aufgaben,
  Spalten Termine. Ausfall (krank, Urlaub, Sonstiges, wie lange) selbst oder durch die Teamleitung;
  der Platz steht dann „offen“, Ersatz (nur wer frei ist) oder Gast eintragen.
- **Benachrichtigung** per E-Mail an die Teamleitung des betroffenen Tages (sonst an alle, die
  planen), auf Wunsch Telegram ohne Grund.
- **PDF** A4 quer wie der Papierplan: je Ausgabetag eine Seite „Freitag | November“, Termine,
  Aufgaben, Namen; fehlende gelb; unten „Abmeldungen bitte bei … unter …“.
- **Beispiel** zum Ausprobieren (Knopf oder `python manage.py dienstplan_beispiel`, `--entfernen`).
- Ausfälle und Ersatz werden nach 12 Monaten gelöscht (einstellbar) und stehen in der Auskunft.

### Tickets

Wer etwas findet (Gerät defekt, Lager, Fahrzeug, Fehler im Programm), eröffnet unter „Tickets →
Ticket eröffnen“ ein Ticket mit Kategorie, Beschreibung und auf Wunsch Fotos/PDF (verschlüsselt
abgelegt). Zuschaltbares Modul (ADR 0087).

- **Kategorien** unter „Einstellungen → Systemsteuerung → Ticket-Kategorien“ (Recht „Ticket-Kategorien und
  Zuständige einstellen“): je Kategorie Personen und/oder Rollen, die benachrichtigt werden und
  die Tickets bearbeiten dürfen. Das Recht „Alle Tickets sehen und bearbeiten“ (Vorgabe Büro)
  gilt für alle Kategorien.
- **Ablauf:** offen → in Arbeit → erledigt, eine zuständige Person (Auswahl aus den Konten) und
  Antworten. Die meldende Person erfährt Antworten und Statuswechsel per Mail.
- **Benachrichtigungen** wie alle anderen (ADR 0086): jede Person wählt unter „Mein Konto →
  Benachrichtigungen“, wie oft; ein übernommenes Ticket fällt aus der Sammelmail heraus.
- Jede Person sieht ihre eigenen Tickets, fremde nur als Zuständige. Erledigte werden nach der
  eingestellten Frist gelöscht (Vorgabe 365 Tage); eigene Tickets stehen in der Auskunft.

### Aushang-Monitore

Zeigt Dienstplan und Fahrerplan ganzseitig auf einem Monitor, ohne Menü und ohne Anmeldung
(ADR 0080). Zuschaltbares Modul, Einstellungen unter „Einstellungen → Monitore →
Aushang-Monitore“ (Recht „Aushang-Monitore einrichten“, Vorgabe Büro).

- **Ein Aushang je Monitor** mit eigenem geheimen Link; „Neuen Link erzeugen“ sperrt den alten,
  ein gesperrter oder abgeschalteter Monitor leert sich binnen einer Minute.
- **Seiten** zusammenstellen: „Dienstplan einer Ausgabestelle“ (je Ausgabetag eine Seite) und
  „Fahrerplan“ (je Monat eine Seite), je mit Zeitraum „dieser Monat“ oder „dieser und nächster
  Monat“ oder „die nächsten Wochen ab heute“ mit einstellbarer Anzahl Wochen (Vorgabe 9; der
  Fahrerplan dann als eine Seite). Vergangene Tage fallen immer weg. Der Zeitraum lässt sich
  je Seite nachträglich ändern. Seiten eines Plans nur mit dem Recht, ihn zu planen.
- **Fortschritt der Ausgabe** (ADR 0135) je Ausgabestelle für einen Monitor in der Verteilung:
  groß „200 von 225“ mit Balken, alle 20 Sekunden neu. Läuft heute der Aufruf, zählen die
  aufgerufenen Nummern („aufgerufen“), sonst die Abholungen von den heute erwarteten Haushalten
  („da gewesen“, wie der Fortschritt in der Kopfzeile). Nur Zahlen, keine Namen.
- **Nacheinander** im Wechsel (Sekunden je Seite) oder **zwei nebeneinander**.
- Die Schrift passt sich an, damit jede Seite ganz zu sehen ist; neuer Stand jede Minute;
  Vollbild per Knopf oder Browser mit `--kiosk`. Nur Namen, nie Kontaktdaten.
- **Antippen** zeigt einen Plan groß und ganz (ohne Schieben); oben je Seite ein Knopf („Fahrer
  Oktober“, „Ausgabe Mitte Freitag“ …), „Übersicht“ oder 30 Sekunden ohne Eingabe führen zurück.
  Dort ein **QR-Code** zum Ändern am eigenen Handy (mit Anmeldung) und, wenn eingeschaltet,
  **Ändern am Monitor mit persönlicher PIN**: sich austragen (auch für mehrere Wochen oder bis
  zu einem Datum), wieder gesund melden, einspringen, wer plant auch Ersatz und Gäste.
  **Wieder gesund** (auch im Programm unter „Meine Dienste/Einsätze“, ADR 0085): Die Person steht
  ab heute wieder auf ihren Plätzen und kann einspringen; nur an Tagen, für die schon ein Ersatz
  eingetragen ist, bleibt der Ersatz stehen. Auch wer eingesprungen ist, kann sich so austragen.
  Jede Person legt ihre PIN (mindestens 6 Ziffern, gehasht gespeichert) unter
  „Mein Konto → PIN für Aushang-Monitore“ fest; nach 5 Fehlversuchen 15 Minuten gesperrt. Im
  Änderungsprotokoll steht die Person.
- **Am Handy** zeigt derselbe Link eine Seite zum Rollen in lesbarer Schrift, ohne Wechsel: oben die
  Knöpfe der Seiten, darunter je Tag eine Karte, der nächste Tag aufgeklappt.
- Weitere Module können über `Modul.aushang` eigene Seiten anbieten.

### Kalender

Gemeinsame Kalender für Vorstand und Gruppen (ADR 0250, 0251). Alles steht unter „Kalender →
Einstellungen → Kalender einrichten“ (Recht „Kalender einrichten“): oben die **Zugänge** – je ein
Konto bei GMX, WEB.DE, Nextcloud/ownCloud, mailbox.org, iCloud, Posteo oder einem anderen Anbieter
mit CalDAV –, darunter die Kalender, die es nur in bintafeln gibt. „Zugang hinzufügen“: Anbieter
wählen (den Server kennt bintafeln, bei Nextcloud und „Andere“ die Adresse eintragen; den Einstieg
findet bintafeln selbst, auch über `/.well-known/caldav`), Benutzername und Passwort (bei
Zwei-Faktor ein App-Passwort), „Verbinden“. bintafeln prüft den Zugang sofort, holt alle Kalender
des Kontos und zeigt sie; was nicht erscheinen soll, wird bei „Zeigen“ abgehakt. Je Kalender:
Name, Farbe, welche Rollen ihn sehen und welche eintragen. bintafeln liest alle 15 Minuten; mit
„Änderungen an den Server schicken“ gehen neue, geänderte und gelöschte Termine sofort an den
Anbieter. Nur `https`, das Passwort liegt verschlüsselt am Zugang und geht nie an einen anderen
Anbieter. Server im eigenen Netz (z. B. eine Nextcloud im Vereinsheim) lässt bintafeln nur zu,
wenn sie in der `.env` unter `BINTAFELN_KALENDER_SERVER` stehen (Hostnamen mit Komma getrennt). Dazu zeigt der Kalender die Schließzeiten der Ausgabestellen und die Termine der
Warteliste. Monat, Woche und Liste, Export als `.ics` und ein persönlicher Abo-Link fürs Handy
oder Outlook auf „Mein Konto“ (nur lesen, folgt den Rechten der Person).

**Mein Kalender** (ADR 0253, Recht „Mein Kalender“, alle Rollen von Personen; neue Rolle
„Beisitzer“ nur damit): die eigenen Fahrten und Dienste aus Fahrerplan und Dienstplan (nur lesen),
private Termine, die nur die Person selbst sieht – auch der Admin nicht –, und die für sie
freigegebenen Kalender. Freigeben lässt sich ein Kalender für Rollen, einzelne Personen, alle
Mitarbeitenden oder alle Mitglieder. Termine können erinnern (1 Stunde bis 1 Woche vorher): als
Eule in der Kopfzeile und aufs Handy, je Person auf „Mein Konto“ abschaltbar; bei Kalendern mit
„Erinnerungen auch per Mail“ zusätzlich als Mail. An Fahrten und Dienste erinnert bintafeln nie.

### Links auf der Startseite

Ersetzt die bisherige „App-Übersicht“ (ADR 0057): Kacheln mit Symbol oder eigenem Bild (PNG,
JPG, WebP oder SVG; SVG wird beim Hochladen von Skripten bereinigt), Titel, Untertitel,
Beschreibung und Adresse unter der Begrüßung, in Gruppen geordnet, auf Wunsch mit rotem
Warnhinweis. „Sichtbar für“ zeigt eine Kachel nur den angehakten Rollen (mehrere möglich, z. B.
Serververwaltung nur für Admins; Admins sehen immer alle). Pflege unter „Einstellungen → Systemsteuerung → Links auf der Startseite“
(Recht „Links auf der Startseite pflegen“, Vorgabe nur Admin). Nur http(s)-Adressen und Pfade in
bintafeln; die Suche findet die Links mit.

### Wetter in der Kopfzeile

Zeigt rechts in der Kopfzeile Außentemperatur und Wetter der Ausgabestelle, z. B. „☁️ 12 °C
bedeckt“ (ADR 0053). Ort ist die Ausgabestelle, der die angemeldete Person zugeordnet ist, sonst
die erste aktive mit PLZ oder Ort.

- Quelle: [Open-Meteo](https://open-meteo.com/) (kostenlos, ohne Schlüssel). Der **Server** fragt
  an, höchstens alle 30 Minuten je Ausgabestelle, und übermittelt nur PLZ und Ort. Der App-Container
  braucht dafür Zugang ins Internet (https); ohne ihn fehlt die Anzeige einfach.
- Die Anzeige wird nachgeladen; die Seiten werden dadurch nicht langsamer.

### Spendenbelege aus WISO MeinVerein

Für Tafeln, die ihre Spendenbescheinigungen weiterhin in WISO MeinVerein ausstellen (ADR 0126,
0128). Die Spenden von dort kommen in denselben Spendenpool wie von Hand erfasste Spenden.

- **Einlesen:** Finanzexport (ZIP) und Liste „Spender mit E-Mail“ (Excel) hochladen. Je Beleg
  entsteht eine Spende mit Spendendatum, Betrag und Belegnummer, das PDF hängt daran; der Spender
  kommt ins Adressbuch (vorhandene Adresse mit gleichem Namen und gleicher PLZ, sonst neu).
- **Was schon versendet ist,** steht in der Übersicht des Finanzexports in den Spalten
  „Versendet am“, „SQ-verschickt“ und „SQ-erstellt Datum“. Sie kommen nur mit, wenn sie beim
  Erstellen unter „Erweiterte Einstellungen → Spalten“ angekreuzt sind; der automatische Abruf
  kreuzt sie an und erzeugt einen vorhandenen Export ohne diese Spalten neu.
  Auf der neuen Seite „Auswertungen“ von WISO MeinVerein (seit Ende 2026) schaltet er sie in der
  Tabelle „Spenden“ über „Spalten anpassen“ ein und holt die Datei aus dem Downloadcenter.
- **Nie zwei Bestätigungen:** Was WISO MeinVerein schon versendet hat, bestätigt bintafeln
  nicht noch einmal. Alles dort noch nicht Versendete bestätigt bintafeln selbst: eine Spende als
  **Einzelbestätigung**, mehrere im Jahr als **Sammelbestätigung**; die Belege aus
  WISO MeinVerein liegen dann nicht bei. Die Seite „Zuwendungsbestätigungen“ zeigt alle Spender des
  Jahres mit dem Stand ihrer Bescheinigung (in WISO MeinVerein verschickt, von bintafeln bestätigt,
  offen).
- **Dankesbriefe:** über „Spenden → Dankesbriefe“, als ein Druck-PDF (Brief und dahinter die
  Bescheinigung) oder per E-Mail – auch die Sammelbestätigung.
- **Automatischer Abruf (optional, ADR 0127):** bintafeln meldet sich selbst in WISO MeinVerein an
  und holt die Dateien; Sie geben nur den 2FA-Code ein. Dafür läuft ein zusätzlicher Dienst mit
  einem Browser (rund 1 GB). Einschalten in der `.env`:

  ```bash
  COMPOSE_PROFILES=abruf
  BINTAFELN_ABRUF_SCHLUESSEL=<langer zufälliger Text, z. B. aus: openssl rand -hex 32>
  ```

  Danach `./betrieb update`. Die Adressen der Seiten in WISO MeinVerein stehen unter „Finanzen
  → Einstellungen → WISO MeinVerein“. Die **Zugangsdaten sind persönlich** (ADR 0129): Jede Person mit dem
  Recht „Automatischer Abruf mit eigenen Zugangsdaten“ trägt ihre eigene Anmeldung unter „Mein
  Konto“ ein (Passwort verschlüsselt; ändern und löschen nur dort); niemand sonst sieht sie oder ruft
  damit ab. Die Seite zeigt außerdem die bisherigen Abrufe mit Zeitraum und Ergebnis. Der Abruf bedient die
  Seiten von WISO MeinVerein wie ein Mensch und kann scheitern, wenn sie sich ändern; das Hochladen
  von Hand geht immer.

Welche Dateien und Spalten gebraucht werden, steht im Handbuch im Programm.

### Kontoumsätze bei der Bank abholen (Dienst „bank“, ADR 0186)

Für Tafeln, die Spenden direkt aus den Kontoumsätzen übernehmen wollen. bintafeln selbst spricht
nie mit der Bank: Das übernimmt ein zusätzlicher Dienst mit dem freien Banking-Programm AqBanking
(FinTS/HBCI mit PIN und Freigabe in der Banking-App). Er kann nur lesen, keine Überweisungen.
Einrichten in bintafeln unter „Finanzen → Einstellungen → Kontoumsätze“ mit dem Knopf
**„Bank-Dienst einrichten“** (wer das Programm aktualisieren darf; den Auftrag führt der
Update-Dienst aus, ADR 0189) – oder auf dem Server, im Ordner der Installation, mit **einem Befehl**:

```bash
cd ~/bintafeln        # der Ordner der Installation, in dem `betrieb` und `.env` liegen
sudo ./betrieb bank
```

(`sudo` braucht es dort, wo auch `./betrieb update` nur mit `sudo` läuft.)

Der Befehl erledigt alles Nötige selbst und lässt sich gefahrlos wiederholen:

- Er erzeugt einen **Schlüssel** und trägt ihn als `BINTAFELN_BANK_SCHLUESSEL` in die `.env` ein.
  Das ist ein langer Zufallstext, den nur bintafeln und der Bank-Dienst kennen: Damit weist sich
  bintafeln beim Dienst aus, sodass ihm nichts anderes auf dem Server Aufträge geben kann. Er hat
  nichts mit Ihrer Bank oder Ihrer PIN zu tun; Sie müssen ihn weder kennen noch sich merken.
- Er schaltet den Dienst in der `.env` ein (`COMPOSE_PROFILES`; ein schon eingetragener Dienst
  wie `abruf` für WISO MeinVerein bleibt erhalten).
- Er baut und startet den Dienst (beim ersten Mal einige Minuten) und nennt die nächsten Schritte
  in bintafeln.

Das Modul selbst wird unter „Einstellungen → Systemsteuerung → Tafel und Module“ ein- und ausgeschaltet.
Den Dienst auf dem Server nimmt `sudo ./betrieb bank aus` wieder heraus; Bankzugänge und Umsätze in bintafeln bleiben dabei erhalten. Das
Banking-Programm AqBanking wird mit jedem Update von bintafeln frisch aus der Paketquelle geholt.

Der Dienst bewahrt je Zugang nur die Einstellungen des Banking-Programms auf
(Bank, Anmeldename, Kennung des Geräts bei der Bank), **nie die PIN**. Ob Ihre Bank mitspielt,
lässt sich vorher mit `docker/bankversuch/` ausprobieren (Anleitung dort in `LIESMICH.md`).

In bintafeln gehört dazu das Modul **„Kontoumsätze“** (ADR 0187, einschalten unter „Einstellungen →
Systemsteuerung → Tafel und Module“):

- **Der Bankzugang ist persönlich.** Wer das Recht „Eigenen Bankzugang einrichten und abrufen“
  hat, trägt seinen Online-Banking-Zugang unter „Mein Konto“ ein. Niemand sonst sieht ihn oder
  ruft damit ab, auch kein Admin.
- **Einrichten in drei Schritten:** Angaben zur Bank und PIN, Freigabe-Verfahren wählen (die
  Banking-App bittet um eine Freigabe), dann die Konten der Tafel anhaken. Laufen über den Zugang
  auch andere Konten, werden sie nicht gespeichert.
- **PIN:** Sie wird nur gespeichert (verschlüsselt), wenn die Person das anhakt; sonst gibt sie
  sie bei jedem Abruf ein. Mit gespeicherter PIN lässt sich „Jede Nacht automatisch abrufen“
  einschalten. Verlangt die Bank dabei eine neue Freigabe, bekommt die Person eine Nachricht und
  der automatische Abruf ruht, bis sie einmal selbst abruft und freigibt.
- **Rechnungen und Belege** (ADR 0273): Unter „Finanzen → Konten → Rechnungen und Belege“ lassen
  sich Rechnungen als PDF oder Foto hochladen, auch viele auf einmal oder als ZIP-Datei. Fotos und
  eingescannte PDFs werden verkleinert, alles liegt verschlüsselt. Jede Rechnung wird danach einer
  Buchung zugeordnet (Suche nach Name, Verwendungszweck, IBAN oder Betrag) – Eingang oder Ausgang,
  auch in einem Konto ohne Bank. Die Liste der Kontoumsätze zeigt „📎 Beleg: “ mit dem Dateinamen und filtert nach
  „ohne Beleg“. Rechnungen werden nie von selbst gelöscht. „Buchungen vorschlagen“ liest die
  Rechnungen von selbst (PDF-Text, sonst Texterkennung auf dem Server) und schlägt zu jeder nur
  Buchungen mit genau dem Rechnungsbetrag vor: angehakt, wenn dazu Nummer, IBAN oder – nah am
  Rechnungsdatum – der Name oder ein Teil der Nummer stimmt, sonst nur nah am Rechnungsdatum.
  Dieselbe Datei wird nicht zweimal abgelegt; zugeordnet wird erst nach Bestätigung.
- **Die Umsätze** stehen unter „Finanzen → Konten → Kontoumsätze“ für alle mit dem Recht
  „Kontoumsätze sehen und bearbeiten“. Gespeichert werden Eingänge und Ausgänge; nur Eingänge
  lässt sich unter „Finanzen → Einstellungen → Kontoumsätze“ einstellen.
- **Als Spende übernehmen** (ADR 0188): Bei jedem Eingang wählt man über „Als Spende“ den
  Spender – bintafeln schlägt passende Adressen vor – und bestätigt. Steht dieselbe Spende schon
  in der Spendenliste (von Hand erfasst oder aus WISO MeinVerein eingelesen), lässt sich der
  Umsatz ihr zuordnen, statt eine zweite anzulegen. Beide Wege funktionieren nebeneinander.

### Kopfzeile

Links Menü, Name der Tafel und Suche, daneben der Programmname (einstellbar an einer Stelle:
`bintafeln/programm.py`), rechts Beiträge der Module (Wetter) und „Abmelden“. Reicht der Platz
nicht, kürzt `static/js/kopfzeile.js` die Zeile nach und nach: Untertitel des Programms,
Wettertext, Programmname, Name der Tafel (wenn ein Logo da ist), das Wort „Menü“.

## Adressbuch

„Verein → Adressen → Adressbuch“ (Rechte „Adressbuch ansehen …“, „Adressen anlegen und bearbeiten“,
„Adressen löschen“, „Adressen importieren“; Büro hat alle außer Löschen) sammelt Spender, Märkte,
Lieferanten, Partner, Presse, Behörden, Mitglieder und ehrenamtliche Helfer (Kategorie
„Helfer“ für alle, die mithelfen, ohne Mitglied zu sein). Es ist die Grundlage für Spenden, Mitglieder und
Serienbriefe (Modul 5, ADR 0044); Kunden stehen weiter im Kundenstamm.

- **Adresse**: Organisation (mit Ansprechperson) oder Person, Anschrift, Telefon, Mobil, E-Mail,
  Webseite, Kategorien (Mehrfachauswahl, gepflegt unter „Verein → Einstellungen → Adresskategorien“),
  Notiz.
- **Nummern** (ADR 0133): Mitglieder haben ihre Mitgliedsnummer, alle anderen Adressen bekommen
  automatisch eine Adressnummer aus einem eigenen Bereich ab 2000 (einstellbar unter
  „Verein → Einstellungen → Mitglieder“). Spalte „Nr.“ in der Liste, sortier- und durchsuchbar. Beim Update
  bekommen alle vorhandenen Adressen ohne Mitgliedschaft einmal eine Nummer.
- **Kategorie „Spender“ automatisch** (ADR 0132): Wer eine Spende hat (von Hand, Import oder
  WISO MeinVerein; reine Mitgliedsbeiträge zählen nicht), bekommt die Kategorie „Spender“
  zusätzlich zu seinen anderen. Beim Update werden alle vorhandenen Spender einmal nachgetragen.
- **Mitarbeit** (nur bei einer Person, ADR 0097): Kennzeichen **Helfer** mit **aktiv/inaktiv** – wer
  als aktiver Helfer markiert ist, lässt sich später im Dienstplan und Fahrdienst einteilen. Wer
  Mitarbeitende verwalten darf, kann die Person zusätzlich mit ihrem **Anmelde-Konto** verknüpfen;
  dann führt von der Adresse ein Verweis direkt zu den Stammdaten des Kontos. Die Spalte und der
  Filter „Helfer“ zeigen die Helfer in der Liste.
- **Einwilligungen** jeweils mit Datum: Post, E-Mail, Name veröffentlichen.
- **Filter „Im Verein“**: Mitglieder (aktuell), aktive Mitglieder (helfen mit), passive Mitglieder
  (Stimmrecht, helfen nicht mit; Mitgliedsart „Passives Mitglied“), ehrenamtliche Helfer
  (Kategorie oder aktives Mitglied) und Spender (Kategorie oder mit Spenden); die Mitglieder-Filter
  nur mit dem Recht „Mitglieder ansehen“.
- **Liste** mit Suche und Filtern, Export als CSV (Excel), **Auskunft** nach Art. 15 als PDF,
  jede Änderung im Änderungsprotokoll. Im Suchfeld oben mit dem Kürzel `ad`.
- **Import** aus CSV (Semikolon, UTF-8 oder Windows-1252): Prüfbericht, dann übernehmen. Nur neue
  Adressen werden angelegt; gleicher Name mit gleicher PLZ oder gleiche E-Mail gilt als
  vorhanden. Spalten: `art;organisation;ansprechperson;anrede;vorname;nachname;strasse;plz;ort;`
  `land;telefon;mobil;email;webseite;kategorien;notiz;einwilligung_post;einwilligung_email;`
  `veroeffentlichen;email_weitere` (alle freiwillig außer `organisation` oder `nachname`; Kategorien durch Komma
  getrennt, unbekannte werden angelegt; Daten als TT.MM.JJJJ). Der CSV-Export hat dieselben
  Spalten.

## Mitglieder

„Mitglieder“ (Rechte „Mitglieder und Beiträge ansehen …“ und „Mitglieder anlegen, bearbeiten
und löschen“; Büro hat beide) führt die Mitglieder des Trägervereins (ADR 0046). Jedes Mitglied
ist eine Adresse aus dem Adressbuch. Die Mitgliedschaft lässt sich direkt beim Anlegen oder
Bearbeiten der Adresse eintragen (Abschnitt „Vereinsmitgliedschaft“, Häkchen „Ist
Vereinsmitglied“, Recht „Mitglieder bearbeiten“); löschen geht nur auf der Seite des Mitglieds.
„Neues Mitglied“ führt mit „+ Neue Adresse anlegen“ dorthin. Das Adressbuch zeigt bei
Mitgliedern „Mitglied Nr.“ mit Link, beide Listen verweisen aufeinander.

- **Mitglied**: fortlaufende Mitgliedsnummer (Vorschlag), Art (Auswahl: ordentlich, aktiv,
  Förder-, Ehrenmitglied, juristische Person), Eintritt, Austritt mit Grund, Jahresbeitrag,
  Zahlweise, Zahlungsart, optional verknüpftes Konto (zugleich Mitarbeiter/in), Notiz.
- **Beiträge**: Liste je Jahr mit Soll, gezahlt und offen, Filter „nur mit offenem Beitrag“,
  CSV-Export. Beitragszahlungen sind Spenden mit dem Häkchen „Mitgliedsbeitrag“ („Zahlung
  erfassen“ auf der Seite des Mitglieds belegt alles vor) und lassen sich daher auch mit
  Zuwendungsbestätigungen bestätigen.
- **Verein → Einstellungen → Mitglieder** (nur Admin): „Mitglieder zahlen Beiträge“ (Vorgabe aus, weil
  die meisten Tafeln keine Beiträge erheben), nächste Nummer; bei Beiträgen zusätzlich Vorgabe
  Jahresbeitrag und Beitrag im Ein-/Austrittsjahr anteilig oder voll. Ist „Mitglieder zahlen
  Beiträge“ aus, erscheint nirgends etwas zu Beiträgen: kein Jahresbeitrag im Formular, kein
  Soll/gezahlt/offen in Liste, Mitgliedsseite und CSV, kein Häkchen „Mitgliedsbeitrag“ bei
  Spenden, keine Beitrags-Platzhalter und kein Filter „offener Beitrag“ bei Serienbriefen.
  Bereits erfasste Werte bleiben gespeichert und erscheinen nach dem Einschalten wieder. Beim
  Update wird die Einstellung eingeschaltet, wenn schon Beiträge erfasst sind.
- Mitgliedschaft steht in der Auskunft der Adresse (und als Hinweis in der Auskunft eines
  verknüpften Kontos). SEPA-Lastschriften folgen später.

## Serienbriefe

„Serienbriefe“ (Recht „Serienbriefe und -mails …“, Büro; an Kunden zusätzlich „Serienbriefe
auch an Kunden“, nur Admin) schreibt viele Empfänger auf einmal an (ADR 0047).

- **Vorlagen** mit Betreff und Text, Platzhalter in geschweiften Klammern: `{anrede}`
  (automatisch „Sehr geehrte Frau …,“ usw.), `{name}`, `{vorname}`, `{nachname}`,
  `{organisation}`, `{mitgliedsnummer}`, `{jahresbeitrag}`, `{beitrag_offen}`,
  `{spendensumme}`, `{kundennummer}`, `{jahr}`, `{datum}`, `{tafel}`. Mitgeliefert: Dank für
  Spenden, Erinnerung Mitgliedsbeitrag, Einladung Mitgliederversammlung.
- **Gestalten wie in einem Schreibprogramm** (ADR 0088): fett, kursiv, unterstrichen,
  Überschrift, Ausrichtung (links/Mitte/rechts/Blocksatz), Aufzählung und Nummerierung; im Menü
  „Mehr“ Schriftgröße (klein/normal/groß), Text- und Markierfarbe, farbiger Kasten, Format weg;
  im Reiter „HTML“ der Quelltext. **Grafiken** (ADR 0138): Knopf „Grafik“ lädt Bilder (PNG/JPG)
  hoch oder wählt vorhandene; klein/mittel/ganze Breite, ausgerichtet wie Text; sie stehen im
  PDF und in der E-Mail an derselben Stelle im Text (in der Mail eingebettet, kein Anhang).
  Beim Hochladen verkleinert und ohne Metadaten gespeichert. Die Platzhalter stehen mit verständlichem Namen („Briefanrede“,
  „Spendensumme“ …) unter dem Text: in den Text ziehen oder antippen (fügt an der Schreibmarke
  ein, auch auf dem iPad; zuletzt im Betreff gewesen, dann dort). Im Text erscheinen sie als
  farbige Felder. Je Vorlage **Briefkopf** (Logo und Kontakt der Tafel oben rechts, abschaltbar
  für eigenes Briefpapier) und **Fußzeile** (z. B. Bankverbindung, auf jeder Seite und unter
  jeder E-Mail). **Vorschau (PDF)** zeigt den Brief mit einem erfundenen Empfänger, ohne zu
  speichern. Auf breiten Bildschirmen steht rechts neben dem Text eine **Live-Vorschau** der
  ersten Seite (das echte PDF als Bild), die sich kurz nach jeder Änderung selbst erneuert. Ältere Vorlagen aus reinem Text werden beim Update zu Absätzen.
- **Empfänger** in einem Feld zum Anhaken, auch mehrere zugleich (jede Person nur einmal):
  Mitglieder (Arten, nur offener Beitrag), Ehrenamtliche, Angestellte, Ehemalige, Spender eines
  Jahres (Mindestsumme), Kunden (aktive Haushalte, Kundengruppen) und jede Kategorie aus dem
  Adressbuch. „Nur mit Einwilligung“ (Post bzw. E-Mail) gibt es für Spender, Adresskategorien
  und zusammengestellte Listen; der Haken ist zunächst aus.
- **Vorschau** mit Empfängerliste, Übersprungenen (ohne Anschrift/E-Mail) und Beispielbrief.
- **Briefe** als ein PDF (Anschrift für Fensterumschlag DIN lang, Faltmarken, mit der Gestaltung
  der Vorlage) oder **E-Mails** einzeln über den eingerichteten Mailserver (gestaltet als HTML,
  dazu eine Klartext-Fassung). Jeder Versand wird vermerkt und erscheint in der
  Auskunft der Empfänger.

## Spenden und Zuwendungsbestätigungen

„Spenden“ (Rechte „Spenden ansehen …“, „Spenden erfassen …“, „Zuwendungsbestätigungen ausstellen
und stornieren“; Büro hat alle drei) verwaltet Geld- und Sachspenden. Jede Spende gehört zu einer
Adresse im Adressbuch (ADR 0045).

- **Geldspende**: Datum, Betrag, Zahlungsweg (Auswahl), Mitgliedsbeitrag, Verzicht auf
  Erstattung von Aufwendungen. **Sachspende**: Bezeichnung, Menge und Einheit (Auswahl), Wert,
  Herkunft (Privat-/Betriebsvermögen), Unterlagen zur Wertermittlung.
- **Übersicht** je Jahr mit Summen, Geldspenden je Monat, Filter und CSV-Export; auf der Seite
  einer Adresse deren Spenden und Summen je Jahr.
- **Import** aus einer CSV-Datei (ADR 0055), z. B. dem Export von WISO MeinVerein: Prüfbericht
  vorab, Spender über E-Mail oder Name+PLZ zugeordnet bzw. neu angelegt, eine **Belegnummer**
  verhindert doppelte Spenden bei erneutem Import. Spalten und Beispiel:
  [docs/beispiele/spenden/spenden.csv](docs/beispiele/spenden/spenden.csv).
- **Dankesbriefe** (ADR 0056) aus einer Serienbrief-Vorlage, getrennt für Einfach- und
  Mehrfachspender, mit Zuwendungsbestätigung aus bintafeln (fehlende werden ausgestellt) und/oder
  **hochgeladenen Belegen** aus einem anderen Programm (z. B. WISO MeinVerein; Zuordnung über die
  Belegnummer im Dateinamen oder von Hand). Ein PDF für den Druck oder E-Mails mit PDF-Anhang an
  Spender mit E-Mail-Einwilligung; danach gelten die Spenden als bedankt.
- **Spendenentwicklung** („Spenden → Spendenentwicklung“): Grafiken zu den Geldspenden eines
  Jahres – Summe im Jahresverlauf mit dem Vorjahr zum Vergleich, Spenden je Monat, Anzahl je
  Monat, Spenden nach Höhe, Einmal- und Mehrfachspender, Summe je Jahr. Jede Grafik auch als
  Tabelle und CSV.
- **Zuwendungsbestätigungen** als PDF nach den amtlichen Mustern: Einzel-, Sammel- (mit Anlage)
  und Sachbestätigung, Betrag in Ziffern und ziffernweise in Buchstaben, fortlaufende Nummer.
  Aufbau wie der bekannte Vordruck (ADR 0136): gerahmte Kästen, Ankreuzfelder zur
  Steuerbegünstigung, Linie für Ort, Datum und Unterschrift, Anlage mit allen Spenden (neueste
  zuerst). Ist die maschinelle Erstellung dem Finanzamt angezeigt (Einstellung), steht der Satz
  dazu unten auf jeder Bestätigung. „Alle ausstellen“
  erstellt am Jahresende für alle Spender auf einmal. Jede Spende wird nur einmal bestätigt;
  Stornieren lässt die Nummer bestehen. Bestätigte Spenden sind nicht mehr änderbar, Adressen
  mit Spenden nicht löschbar.
- **Eingescannte Unterschrift (ADR 0130):** Wer ausstellt, kann seine eigene Unterschrift mit
  Name und Funktion hinterlegen („Mein Konto → Meine Unterschrift“; ändern und löschen nur dort). Sie gehört nur
  zum eigenen Konto; niemand sonst sieht sie oder stellt damit aus. Unterschriebene
  Bestätigungen werden als fertiges PDF gespeichert und bleiben unverändert. Eine andere Person
  kann dieselbe Bestätigung mit ihrer eigenen Unterschrift neu ausfertigen. Ob das Finanzamt
  eingescannte Unterschriften anerkennt, hängt davon ab, ob das Verfahren dort angezeigt wurde
  (R 10b.1 Abs. 4 EStR) – bitte mit der Steuerberatung klären.
- **Stempel der Tafel (ADR 0137):** unter „Finanzen → Einstellungen → Spenden und Zuwendungsbestätigungen“
  als Bild hinterlegen; er steht leicht schräg rechts neben der Unterschrift auf jeder
  Bestätigung. Bei Stempel und Unterschrift macht bintafeln den weißen Hintergrund durchsichtig,
  damit kein Text der Bestätigung verdeckt wird.
- **Einrichten** (nur Admin) unter „Finanzen → Einstellungen → Spenden und Zuwendungsbestätigungen“: Name
  und Anschrift der Körperschaft, steuerbegünstigte Zwecke, Art des Bescheids
  (Freistellungsbescheid, Anlage zum KSt-Bescheid, Feststellung nach § 60a AO), Finanzamt,
  Steuernummer, Datum, Veranlagungszeitraum, Startnummer, „Maschinelle Erstellung
  dem Finanzamt angezeigt“. Ob die Angaben zur
  Tafel passen, bitte mit der Steuerberatung klären.

## Statistik

„Statistik“ im Menü (Recht „Statistik ansehen“, Vorgabe: Admin und Büro). Oben Zeitraum
(dieses/letztes Jahr, letzte 12 Monate, dieser/letzter Monat, letzte 30 Tage oder eigener
Zeitraum) und Ausgabestelle wählen. Das Auswahlfeld „Springen zu“ neben den Kennzahlen führt
direkt zu einem Abschnitt (`static/js/sprung.js`). Ein Klick auf eine Grafik (oder „⤢ Groß“)
zeigt sie bildschirmfüllend, „← Zurück“ schließt und lässt die Seite an ihrer Stelle
(`static/js/diagramm_gross.js`).

- **Kennzahlen:** Abholungen, verschiedene Haushalte, erreichte Personen (Summe der
  Haushaltsgrößen je Abholung), Bareinnahmen, aktive Haushalte mit Personen, neue Kunden,
  eingegangene Anträge.
- **Diagramme:**
  - Abholungen je Monat (bis gut drei Monate je Woche, bis 31 Tage je Tag)
  - Abholungen je Ausgabestelle im Verlauf und insgesamt
  - Abholungen nach Wochentag und nach Uhrzeit
  - Bareinnahmen je Monat
  - neue Kunden und eingegangene Anträge
  - aktive Haushalte nach Größe, Personen nach Altersgruppe
  - Haushalte nach Status und Einkommensart
  - Auslastung der Kundengruppen
  - Sonderaktionen im Zeitraum
- **Spenden und Mitglieder** (nur ohne Auswahl einer Ausgabestelle, weil sie zum Verein gehören,
  und nur mit dem Recht „Spenden ansehen“ bzw. „Mitglieder ansehen“): Kennzahlen Geldspenden,
  Sachspenden, Mitglieder (und Mitgliedsbeiträge, wenn eingeschaltet); Diagramme Geldspenden im
  Verlauf (Tabelle mit Zahl der Sachspenden), Geldspenden nach Zweck, Eintritte und Austritte,
  Mitglieder nach Art.
- Zu jedem Diagramm gibt es die Zahlen als Tabelle und als **CSV-Datei**. Beim Überfahren mit
  der Maus zeigt jedes Diagramm die genauen Werte.
- Nur Summen, keine Personendaten. Wer einer Ausgabestelle zugeordnet ist, sieht nur deren Zahlen.
- Die Diagramme zeichnet bintafeln selbst (SVG), ohne fremde Dienste (ADR 0036).
- **Jahresbericht (PDF):** Auf der Statistik-Seite Jahr wählen, „Jahresbericht erstellen“. Das
  PDF enthält alle Kennzahlen und jeden Abschnitt als Tabelle, Abschnitte mit einer Zahlenreihe
  zusätzlich als Säulendiagramm; im laufenden Jahr bis heute. Mit gewählter Ausgabestelle nur
  deren Zahlen. Gut als Grundlage für Mitgliederversammlung, Vorstand oder Förderanträge.
- **Verbandsstatistik** (Menü „Statistik und Listen → Verbandsstatistik“, ADR 0081): die jährliche
  Abfrage des Dachverbands (Fragen 2.1–2.7, 3.1–3.3, 5.1) für einen Stichmonat (Vorgabe Juni) mit
  Vergleich zum Vorjahresmonat und Stufen −3 … +3; Kund:innen, Kinder, Erwachsene, Senior:innen ab
  63, Geflüchtete aus der Ukraine, Staatsangehörigkeiten, Haushalte nach Einkommensart,
  Tafel-Aktive. Als Seite, CSV und PDF; auf Wunsch je Ausgabestelle.

## Kasse

„Kasse“ im Menü (Admin, Büro, Ausgabestelle) wertet die Kontobuchungen aus:

- **Tag** (je Ausgabestelle), **Monat** (je Tag) und **Jahr** (je Monat). Jeder Tag, Monat und
  jedes Jahr lässt sich rückwirkend wählen oder mit „früher“/„später“ durchblättern; ein Klick
  auf einen Tag oder Monat öffnet die feinere Ansicht.
- Filter nach Ausgabestelle.
- Kennzahlen:
  - **Bar eingenommen** (bar gezahlte Beiträge + Einzahlungen)
  - Abholungen mit Beitrag und Beiträge gesamt, aufgeteilt in bar, aus Guthaben und angeschrieben
  - Einzahlungen und Korrekturen
- Admin und Büro sehen in der Tagesansicht zusätzlich die einzelnen Buchungen mit Kundennummer.
- **Drucken (PDF):** Die Tagesansicht ergibt den **Kassenabschluss** mit Feldern für gezähltes
  Bargeld und Unterschriften, Monat und Jahr einen **Kassenbericht**. Der Filter nach
  Ausgabestelle gilt mit.

Die Kasse bleibt auch nach einem Neuimport des Kundenstamms vollständig (ADR 0014).

## Papierkorb

Gelöschtes kommt mit allem, was dazugehört, in den Papierkorb (ADR 0073): Haushalte samt Personen,
Abholungen, Notizen, Dokumenten und Historie, Teile eines Haushalts, Notizen, Adressen,
Mitgliedschaften, Spenden und Belege, Ausgabestellen, Kundengruppen und die übrigen
Einstellungslisten, Rollen samt Zuordnung zu den Konten, Dokumente und Schulungen von
Mitarbeitenden, Arbeitsverträge, Abwesenheiten, Stunden, Zeitbuchungen, Sonderaktionen und die
Daten der Module (Selbstabholer, Links, Termine der Warteliste, eigene Listen, Serienbrief-Vorlagen).

- Der Menüpunkt „Papierkorb“ erscheint, sobald etwas darin liegt, das man sehen darf: gleiches
  Recht wie zum Löschen, bei Kundendaten auch nur die eigenen Ausgabestellen. Die Zahl daneben
  zählt nur, was seit dem letzten Öffnen des Papierkorbs neu dazugekommen ist – ohne Notizen:
  Gelöschte Notizen liegen still darin, auch die automatisch entfernten (Krankmeldung nach der
  nächsten Abholung, Notizen zu nicht mehr vorhandenen Kundennummern), und lassen sich so
  wiederherstellen.
- **Wiederherstellen** legt alles mit denselben Nummern wieder an, Kontobuchungen hängen danach
  wieder am Haushalt. Ist die Kundennummer inzwischen neu vergeben oder fehlt etwas (z. B. die
  Kundengruppe), ändert sich nichts und es gibt eine Meldung. Eine Rolle stellt nur wieder her, wer
  alle ihre Rechte hat.
- Nach 30, 60, 90 oder 365 Tagen („Einstellungen → Systemsteuerung → Tafel und Module“, Feld „Papierkorb
  leeren nach“, Vorgabe 30) löscht bintafeln
  endgültig, mit den verschlüsselten Dateien; „Endgültig löschen“ geht auch sofort. Die Auskunft
  zum Haushalt nennt, was noch im Papierkorb liegt.
- Nicht über den Papierkorb: Löschfristen, der Import, Abholungen beim Bearbeiten (die Rücknahme
  bucht das Konto zurück), Anträge (eigener Papierkorb), Mitarbeitende (nur sperren) und
  Sicherungsaufträge.
- Für Entwickler: in Ansichten `papierkorb.loeschen(benutzer, art, bezeichnung, *objekte,
  recht=…, kundennummer=…)` statt `delete()`; Modelle mit verschlüsselter Datei nennen sie in
  `PRIVATDATEI = (ordner, feld)`.

## Datensicherung in der Oberfläche (Export und Zurücklesen)

„Einstellungen → Systemsteuerung → Export und Zurücklesen“ (Rechte „Alle Daten exportieren“ und „Daten zurücklesen“,
Vorgabe: nur Admin). Ergänzt die tägliche Server-Sicherung (siehe „Betrieb“) um eine Datei, die
man selbst extern aufbewahrt.

- **Exportieren:** Bereiche wählen (Einstellungen und Listen; Kunden und Ausgabe; Anträge;
  Mitarbeitende, Rollen und Personal; Änderungsprotokoll; hochgeladene Dateien), ein Passwort
  festlegen (mindestens 10 Zeichen) und die Datei `bintafeln-export-….bintafeln`
  herunterladen. Sie ist mit dem Passwort verschlüsselt; ohne Passwort lässt sie sich nicht
  öffnen. Alle Bereiche zusammen ergeben eine vollständige Sicherung.
- **Zurücklesen:** Datei und Passwort wählen, „Prüfen“. Die Vorschau zeigt Herkunft (Tafel,
  Datum, Version; Warnung bei einer anderen Installation) und je Tabelle, wie viele Datensätze
  neu sind und wie viele überschrieben würden. Dann:
  - **Aktualisieren** (immer möglich, auch mit einer Teildatei): neue Datensätze hinzufügen,
    gleiche überschreiben, **nichts löschen**.
  - **Vollständig ersetzen** (nur mit einer vollständigen Exportdatei, nur mit einer
    Server-Sicherung von heute und ausdrücklicher Bestätigung): alle Daten dieser Installation
    durch die Datei ersetzen, z. B. beim Umzug auf einen neuen Server.
- Eine Datei aus einer neueren bintafeln-Version wird abgelehnt (erst aktualisieren). Fehlen
  Daten, auf die eine Teildatei verweist, wird nichts verändert und bintafeln sagt, welcher
  Bereich fehlt.
- Nicht enthalten: Zwei-Faktor-Geräte (nach einem Umzug neu einrichten). Das Passwort des
  Mailservers bleibt mit dem Schlüssel des alten Servers verschlüsselt und muss auf einem neuen
  Server neu eingegeben werden (ADR 0037).

## Entwicklungs- und Produktionsmodus

Umgeschaltet wird über **eine** Zeile in `.env`:

| `BINTAFELN_DOMAIN` | Modus | Zugriff |
|---|---|---|
| leer | Entwicklung / internes Netz | `http://<IP>` ohne TLS |
| z. B. `tafel.example.org` | Produktion | `https://tafel.example.org` mit automatischem Zertifikat (Let's Encrypt) |

Für den Produktionsmodus:

1. Einen DNS-Eintrag (A/AAAA) der Domain auf den Server zeigen lassen.
2. Ports **80** und **443** aus dem Internet zum Server freigeben (80 wird für die
   Zertifikatsausstellung und die Weiterleitung auf HTTPS gebraucht).
3. `BINTAFELN_DOMAIN=tafel.example.org` in `.env` setzen.
4. `docker compose up -d` ausführen – Caddy holt das Zertifikat selbstständig.

Im Produktionsmodus setzt bintafeln zusätzlich sichere Cookies und HSTS und nimmt
Anfragen nur noch für die eingetragene Domain an.

> Der Entwicklungsmodus überträgt Passwörter unverschlüsselt. Er ist nur für Tests oder ein
> abgeschottetes internes Netz gedacht.

## Betrieb

Wer eine Installation betreut oder übernimmt, findet alles Nötige in der **Betriebsanleitung**:
[docs/betriebsanleitung.md](docs/betriebsanleitung.md). In bintafeln lässt sie sich unter
„Einstellungen → Systemsteuerung → Betriebsanleitung und Übergabe“ als PDF laden – ergänzt um die
Angaben zur eigenen Installation und die Übergabe-Notizen der Tafel (ADR 0213).

Alle Betriebsaufgaben erledigt das Werkzeug `./betrieb` im Projektordner:

```bash
./betrieb installieren            # Docker installieren (Debian), .env anlegen, starten (Erstinstallation)
./betrieb status                  # Dienste, letzte Sicherung, vorhandene Sicherungen
./betrieb update                  # sichern, neuen Stand holen, neu bauen, starten
./betrieb sichern                 # sofort sichern
./betrieb schluessel              # Schlüsselpaar für die Sicherungen erzeugen
./betrieb wiederherstellen NAME   # eine Sicherung zurückspielen
./betrieb einstellungen NAME      # die .env aus einer Sicherung anzeigen (enthält Geheimnisse)
```

Weitere nützliche Befehle:

```bash
docker compose logs -f app        # Protokoll der Anwendung
docker compose logs backup        # Protokoll der Sicherungen
docker compose down               # anhalten (Daten bleiben erhalten)
```

### Sicherung einrichten

Der Dienst `backup` sichert die Datenbank, die hochgeladenen Dateien und die `.env` nach den
**Sicherungsaufträgen**, die man in bintafeln unter „Einstellungen → Systemsteuerung → Sicherungen“ einstellt
(siehe [Sicherungsaufträge](#sicherungsaufträge)). Die Sicherungen werden mit
[age](https://age-encryption.org) verschlüsselt. Auf dem Server liegt nur der **öffentliche**
Schlüssel. Wer den Server oder die Sicherungen stiehlt, kann sie also nicht lesen. Ohne
Schlüssel wird nicht gesichert, unverschlüsselt wird nie gesichert.

Einmalig einrichten, ganz ohne Befehle (ADR 0297): auf der Startseite „Jetzt einrichten“ oder auf der
Seite „Sicherungen“ den Knopf **„Sicherung einrichten“** anklicken. bintafeln zeigt den **privaten**
Schlüssel einmal an (eine Zeile, beginnt mit `AGE-SECRET-KEY-`, auch als PDF zum Ausdrucken), fragt zur
Kontrolle seine letzten vier Zeichen ab, trägt den öffentlichen Schlüssel in die `.env` ein und startet
die erste Sicherung. Den privaten speichert es nicht.

Auf dem Server geht dasselbe mit `./betrieb schluessel`; nur so lässt sich ein vorhandener Schlüssel
durch einen neuen ersetzen.

Der private Schlüssel:

- **nicht auf dem Server speichern**, sondern getrennt aufbewahren: im Passwortmanager,
  ausgedruckt im Tresor oder auf einem USB-Stick, am besten an zwei Orten;
- wird nur zum Wiederherstellen gebraucht. **Ohne sie lassen sich die Sicherungen nicht öffnen.**

Danach zeigt die Startseite allen Admins, wann zuletzt gesichert wurde, und warnt, wenn die
letzte erfolgreiche Sicherung älter ist: bis 5 Tage grün, bis 10 Tage gelb, darüber rot.

Jede Sicherung ist ein Ordner in `sicherungen/` (z. B. `2026-01-31_023000`) mit
`datenbank.dump.age`, `medien.tar.age`, `einstellungen.env.age` (die `.env`, ADR 0295) und `info.txt`. Ältere Stände löscht der Dienst nach der
Aufbewahrung des Auftrags.

### Sicherungsaufträge

Unter „Einstellungen → Systemsteuerung → Sicherungen“ (Recht „Sicherungen starten, Sicherungsaufträge
einstellen“, Vorgabe nur Admin) gibt es:

- **„Jetzt sichern“** bei jedem Auftrag, immer möglich, auch bei ausgeschaltetem Zeitplan. Der
  Dienst startet die Sicherung innerhalb von etwa 15 Sekunden; die Seite zeigt Fortschritt und
  Ergebnis.
- **Beliebig viele Aufträge**, je Auftrag:
  - **Ziel**: der Sicherungsordner des Servers (`BINTAFELN_SICHERUNG_PFAD`) oder ein Ordner unter
    `/media` oder `/mnt`, also z. B. eine USB-Platte oder ein eingehängtes NAS. Der Dienst
    zeigt diese Ordner mit freiem Platz zur Auswahl; später angesteckte Platten erscheinen
    spätestens nach 30 Minuten (so oft startet sich der Dienst neu, wenn er nichts zu tun hat).
    Gesichert wird in einen Unterordner `bintafeln`.
  - **Wochentage und Uhrzeit**.
  - **Aufbewahrung**: höchstens so viele Stände und/oder so viele Tage. Die neueste Sicherung
    bleibt immer.
- **Übersicht** je Auftrag: letzte Sicherung, Ergebnis, Stände, freier Platz. Fehlgeschlagene
  Aufträge stehen auf der Startseite.

Der Auftrag „Tägliche Sicherung auf dem Server“ ist immer da (ausschaltbar, nicht löschbar):
`./betrieb sichern`, das Update und `./betrieb wiederherstellen` arbeiten mit seinem Ordner.
`BINTAFELN_SICHERUNG_UHRZEIT` und `BINTAFELN_SICHERUNG_ANZAHL` in `.env` gelten nur für seine
erste Einrichtung. Stände von einem externen Ziel zum Wiederherstellen in den Sicherungsordner
kopieren (ADR 0042).

Externe Platte einhängen (Beispiel, als root auf dem Server):

```bash
mkdir -p /mnt/usb-sicherung
mount /dev/sdb1 /mnt/usb-sicherung     # dauerhaft: Eintrag in /etc/fstab
```

Unter Debian mit Desktop hängt sich eine angesteckte Platte oft selbst unter `/media/…` ein.

### Sicherungen herunterladen

Auf der Seite „Sicherungen“ stehen unter „Sicherungen herunterladen“ alle Stände, die auf dem Server
liegen. „Herunterladen“ speichert einen davon als ZIP-Datei, zum Beispiel auf eine USB-Platte. Der Inhalt
bleibt verschlüsselt. Zum Wiederherstellen die ZIP-Datei auf dem Server in den Ordner `sicherungen/`
entpacken, dann weiter wie gewohnt mit `./betrieb wiederherstellen`.

### Sicherungen auf einen anderen Rechner kopieren

Eine Sicherung auf demselben Server schützt nicht vor einem Plattenschaden oder Verlust des
Servers. Kopieren Sie den Ordner `sicherungen/` regelmäßig an einen anderen Ort. Weil die Dateien
verschlüsselt sind, darf das auch ein fremder Speicher sein. Beispiel mit `rsync` von einem
anderen Linux-Rechner aus, täglich per Cronjob:

```bash
rsync -a --delete benutzer@tafel-server:/opt/bintafeln/sicherungen/ /pfad/zu/tafel-sicherungen/
```

### Wiederherstellen

1. Die Zeile mit dem privaten Schlüssel in eine Datei auf dem Server schreiben,
   z. B. `schluessel.txt` (nach dem Wiederherstellen wieder löschen).
2. Die gewünschte Sicherung aussuchen: `./betrieb status`
3. Wiederherstellen:

   ```bash
   ./betrieb wiederherstellen 2026-01-31_023000 --schluessel schluessel.txt
   rm schluessel.txt
   ```

Das Werkzeug prüft zuerst, ob sich die Sicherung mit dem Schlüssel öffnen lässt, fragt nach,
**sichert den aktuellen Stand** und ersetzt dann Datenbank und hochgeladene Dateien vollständig.
Danach startet die Anwendung wieder, Migrationen laufen automatisch.

Aus der gesicherten `.env` übernimmt das Werkzeug nur `DJANGO_SECRET_KEY`, falls hier ein anderer
steht: Ohne ihn blieben Dokumente und gespeicherte Zugangsdaten unlesbar. Danach melden sich alle neu
an. Domain, Datenbankpasswort und alles Weitere gehören zum Server und bleiben. Die damalige `.env`
zeigt `./betrieb einstellungen NAME --schluessel schluessel.txt`.

Auf einem **neuen Server** siehe [Umzug auf einen eigenen Server](#umzug-auf-einen-eigenen-server).

### Notfall-Kopie auf einem zweiten Server

Eine zweite Installation kann jede Nacht von selbst die neueste Sicherung der Hauptinstallation
einlesen (ADR 0270). Fällt der Hauptserver aus, steht dort ein Stand bereit, der höchstens einen
Tag alt ist.

1. Auf dem zweiten Server bintafeln ganz normal installieren.
2. Auf dem eigenen Rechner ein Schlüsselpaar für SFTP erzeugen
   (`ssh-keygen -t ed25519 -f tafelsicherung -N ""`) und auf dem **zweiten Server** die Ablage
   anlegen:

   ```bash
   sudo ./betrieb spiegel ablage --oeffentlich tafelsicherung.pub
   ```

   Das legt ein Konto an, das nur Dateien übertragen kann (keine Konsole, kein Passwort) und
   nur den Ordner `/srv/tafelsicherung` sieht. Der SSH-Zugang des zweiten Servers muss von der
   Hauptinstallation aus erreichbar sein.
3. Auf der **Hauptinstallation** unter „Einstellungen → Systemsteuerung → Sicherungen“ die
   Fernablage eintragen (SFTP, dieses Konto, der private Teil des Schlüssels, Ordner
   `bintafeln`) und einen Sicherungsauftrag dorthin anlegen, der kurz nach der nächtlichen
   Sicherung läuft. Die Sicherungen sind verschlüsselt.
4. Auf dem **zweiten Server** den privaten Sicherungsschlüssel der Hauptinstallation in eine
   Datei legen, die nur der Betreiber lesen kann, und die Kopie einrichten:

   ```bash
   ./betrieb spiegel einrichten --schluessel /pfad/zur/schluesseldatei \
       --ordner /srv/tafelsicherung/bintafeln
   ```

   Die Frage nach `DJANGO_SECRET_KEY` mit der Eingabetaste übergehen: Der Wert kommt mit der
   Sicherung. Nur wenn die Sicherungen der Hauptinstallation noch keine `.env` enthalten (ältere
   Version), ihn von dort eintragen. Ohne ihn kann die Kopie Dokumente nicht lesen.
5. Sofort ausprobieren: `./betrieb spiegel einlesen`, Stand ansehen: `./betrieb spiegel status`.

**Einfacher, wenn die Hauptinstallation schon auf eine Fernablage sichert** (z. B. eine
Nextcloud): Die Kopie holt sich die neueste Sicherung selbst von dort. Die Schritte 2 und 3
entfallen, am zweiten Server muss von außen nichts erreichbar sein, und die Hauptinstallation
behält ihre Fernablage:

```bash
./betrieb spiegel einrichten --schluessel /pfad/zur/schluesseldatei --von-fernablage --uhrzeit 23:00
```

Gefragt wird nach WebDAV-Adresse, Anmeldename und einem App-Passwort (am besten ein eigenes nur
für die Kopie) und nach dem Ordner der Sicherungen dort. Die Kopie liest auf der Fernablage nur;
eine Sicherung, deren Hochladen abgebrochen ist, überspringt sie und nimmt die davor. Für andere
Arten von Fernablage: `--fernablage-konfig DATEI` mit einer rclone-Konfiguration, deren Abschnitt
`[fern]` heißt.

Die Kopie zeigt über jeder Seite „Notfall-Kopie – Stand: …“, verschickt keine Mails und
Push-Nachrichten, ruft keine Bank ab und sichert sich nicht selbst. Vor dem Einlesen bringt sie
sich auf die neueste Version, damit sie nie älter ist als die Hauptinstallation.

**Im Notfall** macht ein Admin die Kopie im Programm zur echten Installation: „Einstellungen →
Systemsteuerung → Notfall-Kopie“ (auf dem Server: `./betrieb spiegel aus`). Zurück geht es am
selben Ort (`./betrieb spiegel an`); eingelesen wird dann nur, was danach von der
Hauptinstallation ankommt. Die Domain muss im Notfall auf den zweiten Server zeigen, oder die
Mitarbeitenden rufen dessen eigene Adresse auf.

### Umzug auf einen eigenen Server

So zieht eine Tafel von einer bestehenden Installation (z. B. der Demo oder einem anderen Hoster)
auf einen eigenen Server um. Der ganze Datenbestand kommt über eine **Sicherung** mit; das Programm
selbst wird frisch installiert.

Ein gemieteter Server wird über die **Konsole (SSH)** bedient, ohne grafische Oberfläche. Beim
Hoster das Betriebssystem **Debian 13** auswählen (wird automatisch installiert); du bekommst eine
IP-Adresse und ein Passwort bzw. hinterlegst einen SSH-Schlüssel. Dann vom eigenen Rechner:
`ssh root@SERVER-IP`.

1. **System aktualisieren:** `apt update && apt full-upgrade -y` (danach bei Kernel-Update einmal
   `reboot`).
2. **Server absichern** (empfohlen): eigenen Benutzer mit `sudo` statt `root`, Anmeldung per
   SSH-Schlüssel statt Passwort (`PermitRootLogin no`, `PasswordAuthentication no` in
   `/etc/ssh/sshd_config.d/`), Firewall `ufw` (nur SSH sowie 80/443 erlauben), automatische
   Sicherheitsupdates (`unattended-upgrades`) und `fail2ban`. Die Firewall des Hosters zusätzlich
   gleich mitkonfigurieren.
3. **bintafeln holen:** `git clone https://github.com/bintafeln/bintafeln.git /opt/bintafeln && cd
   /opt/bintafeln`.
4. **Installieren:** `./betrieb installieren` (installiert bei Bedarf Docker, legt die `.env` an,
   fragt Domain und Zeitzone ab und startet) – oder die Schritte 1–4 der
   [Installation](#installation-auf-debian-13-trixie-mit-docker) von Hand. Für den Produktionsmodus
   die **Domain** per DNS auf den Server zeigen lassen und die **Ports 80 und 443** freigeben
   (siehe [Entwicklungs- und Produktionsmodus](#entwicklungs--und-produktionsmodus)).
5. **Daten vom alten System holen:** Dort frisch sichern (`./betrieb sichern`, Name per
   `./betrieb status`), dann den Sicherungsordner (z. B. `2026-11-04_020000`) nach `sicherungen/`
   auf dem neuen Server kopieren, etwa mit `scp -r`. Dazu den **privaten age-Schlüssel der alten
   Installation** (`AGE-SECRET-KEY-…`) bereithalten – ohne ihn lässt sich die Sicherung nicht
   öffnen.
6. **Zurückspielen:** den privaten Schlüssel in eine Datei legen und
   [wiederherstellen](#wiederherstellen):

   ```bash
   cd /opt/bintafeln
   nano schluessel.txt      # die Zeile AGE-SECRET-KEY-… einfügen
   ./betrieb wiederherstellen 2026-11-04_020000 --schluessel schluessel.txt
   rm schluessel.txt
   ```

   Datenbank und hochgeladene Dateien werden vollständig ersetzt, Migrationen laufen automatisch.
   Danach ist der komplette Bestand auf dem neuen Server. `DJANGO_SECRET_KEY` kommt dabei aus der
   gesicherten `.env` mit. Liegt in der Sicherung keine `einstellungen.env.age` (ältere Version),
   **vorher** die Zeile `DJANGO_SECRET_KEY=…` aus der alten `.env` in die neue übernehmen – sonst
   bleiben Dokumente und gespeicherte Zugangsdaten unlesbar. `POSTGRES_PASSWORD` nicht übernehmen.
7. **Sicherungen für die Zukunft:** `./betrieb schluessel` erzeugt ein **neues** Schlüsselpaar für
   den neuen Server (den privaten Schlüssel wieder getrennt aufbewahren). Dann unter
   [„Einstellungen → Systemsteuerung → Sicherungen“](#sicherungsaufträge) den Zeitplan einstellen und die
   verschlüsselten Sicherungen regelmäßig
   [auf einen anderen Rechner kopieren](#sicherungen-auf-einen-anderen-rechner-kopieren).

Der „Notfallkoffer“ für einen späteren Totalausfall ist damit: der **private
Sicherungsschlüssel** und, getrennt davon, eine **Kopie von `sicherungen/`** außerhalb des Servers
(bei Sicherungen älterer Versionen zusätzlich die **`.env`**). Mit diesen
Dingen lässt sich bintafeln auf einem frischen Debian jederzeit über die Schritte 3–6 neu
aufsetzen.

### Aktualisieren

**Am einfachsten in bintafeln selbst:** „Einstellungen → Systemsteuerung → Update“ (Recht „Programm aktualisieren“,
Vorgabe nur Admin). Die Seite zeigt die installierte Version, die verfügbaren Versionen mit ihren
Änderungen („Was ist neu?“: je Pull Request der Titel und darunter die Stichpunkte „- …“ aus den
Commit-Beschreibungen; bleibt während und nach dem Update stehen, gemerkt in `vorher.txt`) und
startet das Update auf Knopfdruck, auf Wunsch auch zurück auf eine ältere Version.
Dahinter läuft genau `./betrieb update VERSION` (also mit Sicherung vorher). bintafeln ist dabei
ein bis zwei Minuten nicht erreichbar; danach zeigt die Seite das Ergebnis und das Protokoll.

Das erledigt der Dienst `updater` (ADR 0043). Er ist als einziger Dienst mit Docker verbunden,
von außen nicht erreichbar und nimmt von bintafeln nur den Namen einer vorhandenen Version an.
Er sucht alle 10 Minuten nach neuen Versionen (`git fetch`); solange das Repository privat ist,
braucht der Server dafür Zugangsdaten für GitHub. `git fetch` und das Update laufen dabei als
die Person, der der Projektordner gehört, mit deren Konto und Home-Ordner (nur lesend): Es gelten
also dieselben SSH-Schlüssel, `known_hosts` und git-Einstellungen wie beim `./betrieb update`
auf der Kommandozeile. **Einmalig** kommt der Dienst mit dem ersten
`./betrieb update` auf der Kommandozeile dazu; danach geht jedes Update in der Oberfläche.

Bei Installationen mit `sudo` aus der Zeit vor Version 2027.1.16 (auch in der VM oder vom USB-Stick)
scheitert das Update in der Oberfläche, im Protokoll steht `.env: Permission denied`. Dann einmal auf
dem Server `cd /opt/bintafeln && sudo ./betrieb update` ausführen; danach geht es in der Oberfläche.

Neue Versionen vergibt `.github/workflows/version.yml` nach jedem Merge auf `main`. Hat GitHub
nach einem Merge ausnahmsweise keinen Lauf gestartet (unter „Actions“ fehlt „Version“), lässt er
sich dort mit „Run workflow“ von Hand starten; hat der Stand schon eine Version, passiert nichts.

**Warnung bei wichtigen Updates (ADR 0084).** Jede Version hat eine Stufe, die aus dem Label des
Pull Requests kommt (`sicherheit`, `wichtig`, `neue-funktion`, sonst „klein“); `version.yml`
schreibt sie als `stufe=…` in das annotierte Versions-Tag und legt die Labels an, falls sie
fehlen. Wer das Recht „Programm aktualisieren“ hat, sieht auf der Startseite:

| Stufe | Warnung |
|---|---|
| Sicherheitsupdate | sofort, rot, nicht ausblendbar; dazu einmal eine Mail an alle mit dem Recht |
| Wichtige Korrektur | gelb, wenn sie seit 7 Tagen bereitsteht |
| Neue Funktionen | blau nach 30 Tagen, „In 30 Tagen erinnern“ blendet sie 30 Tage aus |
| klein | nie, auch nicht nach langer Zeit |

Dazu ein gelber Hinweis, wenn seit 14 Tagen keine Versionen mehr abgerufen werden konnten. Wird
eine Lücke erst später bekannt, trägt man sie in `docs/sicherheitshinweise.txt` auf `main` ein
(„VERSION Text“, VERSION = erste Version ohne die Lücke): Der Dienst liest die Datei bei jedem
Abruf, auch auf Installationen mit alter Version, und die Startseite warnt mit diesem Text.

Auf der Kommandozeile:

```bash
cd /opt/bintafeln
./betrieb update
```

Das Werkzeug zeigt die letzten Versionen mit Nummern:

```
Welche Version installieren?
  1) 2026.10.8  (neueste)
  2) 2026.10.7  (installiert)
  3) 2026.10.6
  m) Entwicklungsstand (main, zum Testen)
Auswahl [1, nach 3 Sekunden automatisch]:
```

Ohne Eingabe nimmt es nach **3 Sekunden die neueste Version**. Dann sichert es, holt den Stand,
aktualisiert die Images und startet neu; Migrationen laufen beim Start automatisch. Direkt geht
es auch mit `./betrieb update 2026.10.6` oder `./betrieb update main`.

Nach dem Neustart räumt das Update die durch den Neubau ersetzten Images auf
(`docker image prune`), damit die Platte nicht nach und nach volläuft. Alte Images braucht man
nicht: Jede ältere Version baut `./betrieb update VERSION` bei Bedarf neu aus dem Repository.

**Zurück auf eine ältere Version:** einfach deren Nummer wählen. Nach einer Rückfrage wird
gesichert, dann setzt das noch laufende neuere Programm die Datenbank auf den Stand der älteren
Version zurück (Migrationen rückwärts), erst danach wird die ältere Version gebaut. Was nur die
neuere Version speichert, geht dabei verloren; alles andere bleibt. Klappt das Zurücksetzen nicht,
bleibt alles beim bisherigen Stand, und die Sicherung von eben lässt sich wiederherstellen.

**Versionen** heißen nach dem Kalender `JAHR.MONAT.NUMMER`, z. B. `2026.10.1`, `2026.10.2` …;
im nächsten Monat beginnt die Nummer wieder bei 1 (`2026.11.1`). Nach jedem Merge auf `main`
legt GitHub die nächste Version samt Release mit den Änderungen automatisch an (ADR 0023).
Die installierte Version zeigt `./betrieb status`, Admins sehen sie unten auf jeder Seite.

> **Einmalig beim Wechsel auf diese Version:** Das Werkzeug `./betrieb` gibt es erst ab hier.
> Deshalb dieses eine Mal `git pull && docker compose up -d --build` ausführen, danach
> `./betrieb schluessel`. Ab dann genügt `./betrieb update`.

## Hinter einem fremden Reverse Proxy (z. B. Synology)

Laufen die Ports 80 und 443 der Tafel schon auf ein anderes Gerät, etwa eine Synology mit
Reverse Proxy, gibt dieses Gerät `bintafeln` weiter, statt dass Caddy selbst das Zertifikat
holt (ADR 0069):

1. Auf dem fremden Proxy eine Regel anlegen: Quelle `HTTPS`, Hostname `tafel.example.org`,
   Port `443` → Ziel `HTTP`, IP der bintafeln-VM, Port `80`. Das Zertifikat für die Domain holt
   der fremde Proxy (Synology: „Sicherheit → Zertifikat → Hinzufügen → Let's Encrypt“, dann unter
   „Einstellungen“ der Regel zuordnen). Er muss die Kopfzeilen `Host`, `X-Forwarded-Proto` und
   `X-Forwarded-For` mitschicken; die Synology tut das von sich aus.
   Für Aufrufe ohne `https://` eine zweite Regel: Quelle `HTTP`, gleicher Hostname, Port `80` →
   dasselbe Ziel. bintafeln leitet sie dann selbst auf https um.
2. In der `.env` von bintafeln:

   ```
   BINTAFELN_DOMAIN=tafel.example.org
   BINTAFELN_HEIMNETZ_ADRESSE=
   COMPOSE_FILE=docker-compose.yml:docker/hinter-fremdem-proxy.yml
   ```

3. `docker compose up -d`.

Caddy antwortet dann nur auf Port 80, holt kein Zertifikat und leitet nicht um. Dass der
Besucher https benutzt hat, übernimmt er nur von Geräten im lokalen Netz. bintafeln läuft im
Produktionsmodus (sichere Cookies, nur die eingetragene Domain). Die VM selbst sollte von außen
nicht direkt erreichbar sein, sondern nur über den Proxy.

## Mehrere Installationen auf einem Server

Auf einem Server können mehrere bintafeln laufen, z. B. `tafel.example.org` und eine Demo unter
`demo.example.org`, dazu eine einfache Webseite unter `example.org` (ADR 0022). Ein
**gemeinsamer Proxy** belegt die Ports 80 und 443 und holt für jede Domain das Zertifikat; jede
Installation hat ihren eigenen Ordner, ihre eigene Datenbank und ihre eigenen Sicherungen.

1. Bei jeder Domain per DNS-Eintrag (A-Record) auf die IP des Servers zeigen.
2. Den gemeinsamen Proxy einrichten (einmal):

   ```bash
   cd /opt/bintafeln/docker/gemeinsamer-proxy     # aus einer der Installationen
   cp Caddyfile.beispiel Caddyfile                 # Domains und Namen eintragen
   docker compose up -d
   ```

   Die Webseite liegt im Ordner `webseite/` daneben.
3. Jede Installation wie oben in einen **eigenen Ordner** klonen (z. B. `/opt/bintafeln-demo`)
   und in ihrer `.env` zusätzlich setzen:

   ```
   BINTAFELN_DOMAIN=demo.example.org
   COMPOSE_PROJECT_NAME=demo
   COMPOSE_FILE=docker-compose.yml:docker/hinter-proxy.yml
   ```

   `COMPOSE_PROJECT_NAME` ist der Name, unter dem der gemeinsame Proxy sie erreicht
   (`reverse_proxy demo:80` in seinem Caddyfile). Danach `docker compose up -d`; `./betrieb`
   funktioniert in jedem Ordner wie gewohnt.

Eine bestehende einzelne Installation lässt sich später so umstellen: Proxy einrichten, in ihrer
`.env` die drei Zeilen ergänzen (Name z. B. `tafel`) und `docker compose up -d`.

### Öffentliche Demo

**Schritt für Schritt:** [docs/demo-einrichten.md](docs/demo-einrichten.md) – zum Ausprobieren
neben der Dummy-Tafel (`http://IP:8080`) oder öffentlich unter einer eigenen Domain.

Kurzfassung: Für eine Demo mit erfundenen Daten in deren `.env` zusätzlich:

```
BINTAFELN_DEMO=true
BINTAFELN_DEMO_PASSWORT=ein-eigenes-passwort   # steht öffentlich auf der Anmeldeseite
```

Dann einmal und danach jede Nacht (Cronjob auf dem Server, z. B. `crontab -e`) zurücksetzen:

```bash
cd /opt/bintafeln-demo && docker compose exec -T app python manage.py demo_zuruecksetzen
# Cronjob, täglich 3:15 Uhr:
# 15 3 * * * cd /opt/bintafeln-demo && docker compose exec -T app python manage.py demo_zuruecksetzen
```

Das **löscht alle Daten** der Demo und legt die Beispieldaten aus `docs/beispiele/import` sowie
die Konten `demo-admin`, `demo-buero`, `demo-ausgabe`, `demo-personal` und `demo-fest` an. Jede
Seite zeigt einen Hinweis „Demoversion“; Passwort ändern, Zwei-Faktor und Mailserver sind
gesperrt, damit niemand andere Besucher aussperrt. Der Befehl läuft nur mit
`BINTAFELN_DEMO=true` und bricht ab, wenn es Konten gibt, die nicht mit `demo-` beginnen
(Schutz vor dem Aufruf im Ordner einer echten Installation). Für die Demo keine Sicherung einrichten.

## Entwicklung

Voraussetzungen: Python 3.12+, eine erreichbare PostgreSQL-Datenbank.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# Tests (erwartet PostgreSQL auf localhost, Benutzer "bintafeln" mit Recht CREATEDB;
# Passwort über POSTGRES_PASSWORD, Standard in bintafeln/settings_test.py)
.venv/bin/pytest

# Linter
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Einen passenden Datenbank-Container für die Tests startet z. B.:

```bash
docker run -d --name bintafeln-testdb -p 5432:5432 \
  -e POSTGRES_USER=bintafeln -e POSTGRES_PASSWORD=nur-lokal-test postgres:17-alpine
```

Browser-Tests (ADR 0066) steuern einen echten Chromium durch die wichtigsten Abläufe (Anmeldung,
Einlass, Kamera, Kundenliste, Antrag). Sie laufen nicht im normalen `pytest`, sondern so:

```bash
.venv/bin/pip install -r requirements-e2e.txt
.venv/bin/python -m playwright install --with-deps chromium
.venv/bin/pytest -m e2e tests/e2e
```

Ein Test geht alle Adressen des Programms durch und prüft, dass ohne Anmeldung nur die bewusst
öffentlichen Seiten erreichbar sind und ein Konto ohne Rechte überall gesperrt ist
(`tests/test_zugriffsschutz.py`, ADR 0065). Neue öffentliche Seiten dort eintragen.

GitHub Actions führt bei jedem Pull Request ruff, shellcheck und pytest aus und spielt mit
`tests/sicherung_e2e.sh` eine echte Sicherung und Wiederherstellung im Docker-Aufbau durch.
Dieses Skript überschreibt `.env`, lokal also nur in einer Wegwerf-Kopie starten.

### Verzeichnisstruktur

```
bintafeln/          Django-Projekt (Einstellungen, URLs)
apps/core/          Tafel-Einstellungen, Einrichtung, Startseite, Änderungsprotokoll
apps/konten/        Benutzer, Rollen, Anmeldung, Zwei-Faktor
apps/kunden/        Kundenstamm: Haushalte, Personen, Zusatzfelder, Einstellungen
apps/aufruf/        Modul Aufruf (Monitor, Handy, Kiosk); Module beschreibt apps/core/module.py
apps/warteliste/    Modul Warteliste (Einladungen zu Terminen, Streichungen)
apps/wochenuebersicht/ Modul Wochenübersicht (Soll/Ist der Ausgabestellen je Wochentag)
apps/links/         Modul Links (Kacheln auf der Startseite)
apps/abrechnung/    Modul Abrechnung (Monatsabrechnung je Ausgabestelle mit Quittungen)
apps/listen/        Modul Listen (Katalog fertiger Listen, Spalten, Gliederung, Export)
apps/wetter/        Modul Wetter (Außentemperatur der Ausgabestelle in der Kopfzeile)
templates/          Django-Templates
static/             CSS und HTMX
docker/             Caddyfile und Start-Skript des App-Containers
docker/backup/      Dienst "backup" (Sicherungsskript)
betrieb             Betriebswerkzeug: Update, Sicherung, Wiederherstellung
docs/adr/           Architekturentscheidungen (warum bintafeln so gebaut ist)
docs/               fachkonzept.md (kommende Module), importformat.md (Import des
                    Kundenstamms), beispiele/ mit erfundenen Beispieldateien
tests/              pytest-Tests und Ende-zu-Ende-Test der Sicherung
```

## Grundsätze

- Keine echten Daten, Passwörter oder Schlüssel im Repository – `.env` ist ausgeschlossen.
- Keine festen IP-Adressen, Pfade oder Tafel-Namen im Code; alles kommt aus `.env` oder der
  Datenbank.

## Sicherheitslücken melden

Bitte vertraulich über „Security → Report a vulnerability“ in diesem Repository, nicht als
öffentliches Issue. Einzelheiten in [SECURITY.md](SECURITY.md).

## Lizenz

bintafeln ist freie Software unter der [GNU AGPL v3.0](LICENSE). Wer eine veränderte Version
als Netzdienst betreibt, muss den Nutzerinnen und Nutzern den Quelltext zugänglich machen.

## Gewährleistung und Haftung

bintafeln wird unentgeltlich und **ohne Gewährleistung** bereitgestellt – so, wie es ist. Eine
Haftung für Schäden aus der Nutzung ist ausgeschlossen, soweit das Gesetz es zulässt; es gelten
die Abschnitte 15 und 16 der [Lizenz](LICENSE). Unberührt bleibt die Haftung für Vorsatz und für
arglistig verschwiegene Mängel.

Jede Tafel betreibt ihre Installation in eigener Verantwortung. Dazu gehören insbesondere:

- **eigene Sicherungen** und die Prüfung, dass sie sich zurückspielen lassen
  (siehe [Betrieb](#betrieb)),
- das **Einspielen von Updates**, vor allem von Sicherheitsupdates,
- der **Datenschutz**: Verantwortlich im Sinne der DSGVO für die gespeicherten Daten ist die
  Tafel, die die Installation betreibt – nicht das Projekt bintafeln.

Vor dem Einsatz mit echten Daten empfiehlt sich ein Probebetrieb, zum Beispiel mit der
[Demoversion](https://demo.bintafeln.de) oder einer eigenen Testinstallation.
