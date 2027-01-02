# Für wen diese Anleitung ist

Diese Anleitung ist für die Person geschrieben, die eine bintafeln-Installation betreut oder eines Tages übernimmt – auch dann, wenn sie bisher nichts damit zu tun hatte. Sie erklärt, woraus die Installation besteht, wie man sie einrichtet, sichert, aktualisiert und was zu tun ist, wenn etwas nicht geht.

Wie man mit dem Programm arbeitet (Einlass, Kunden, Spenden und so weiter), steht nicht hier, sondern im Handbuch im Programm unter „Hilfe“. Dort sieht jede Person nur die Kapitel zu dem, was sie darf.

Die Anleitung hat drei Teile:

- **Teil A** gilt für jede Tafel. Er wird mit jedem Update des Programms mitgepflegt.
- **Teil B** nennt, was in dieser Installation eingerichtet ist. bintafeln trägt ihn beim Erzeugen des PDFs selbst zusammen.
- **Teil C** sind die Übergabe-Notizen der Tafel: was nur die Tafel selbst wissen kann.

**Passwörter, PINs und Schlüssel stehen in keinem der drei Teile.** Sie gehören in einen Passwortmanager oder in einen Tresor. Wo sie liegen, sollte in den Übergabe-Notizen stehen – nicht, wie sie lauten.

# Woraus eine Installation besteht

bintafeln läuft auf einem eigenen Server der Tafel, meist einem kleinen gemieteten Server mit dem Betriebssystem Debian 13. Auf dem Server laufen mehrere Dienste nebeneinander, die Docker startet und überwacht:

- **app**: das Programm selbst.
- **db**: die Datenbank (PostgreSQL) mit allen Daten.
- **proxy**: nimmt die Anfragen aus dem Internet an und sorgt für die verschlüsselte Verbindung (https). Das Zertifikat holt und erneuert er selbst.
- **backup**: schreibt die verschlüsselten Sicherungen.
- **updater**: spielt Updates ein, wenn jemand es in der Oberfläche auslöst.
- **bank** (nur wenn eingeschaltet): holt Kontoumsätze bei der Bank und bei PayPal ab.
- **abruf** (nur wenn eingeschaltet): holt Spendenbelege aus WISO MeinVerein ab.

Alles liegt in einem Ordner auf dem Server, üblicherweise `/opt/bintafeln`. Die wichtigsten Dinge darin:

- `.env`: die Einstellungen dieser Installation (Domain, Zeitzone, zufällige Schlüssel). Diese Datei gibt es nur auf dem Server; sie ist geheim.
- `sicherungen/`: die verschlüsselten Sicherungen (Datenbank, Dateien und `.env`).
- `betrieb`: das Werkzeug für alle Arbeiten auf dem Server (siehe „Arbeiten auf dem Server“).

Der Quelltext ist frei und öffentlich: https://github.com/bintafeln/bintafeln. Dort steht auch die ausführliche technische Beschreibung (Datei README).

# Was man für die Übernahme braucht

Wer die Installation übernimmt, braucht Zugang zu diesen Dingen. Die Übergabe-Liste am Ende dieser Anleitung hilft beim Abhaken.

- **Server beim Hoster**: Kundenkonto beim Hoster (Vertrag, Rechnungen, Neustart im Notfall) und die Anmeldung auf dem Server selbst (SSH).
- **Domain**: Wo die Domain verwaltet wird und wer dort Zugang hat. Die Domain muss auf die IP-Adresse des Servers zeigen.
- **Admin-Konto in bintafeln**: mindestens zwei Personen sollten Admin sein, damit bei Ausfall einer Person niemand ausgesperrt ist.
- **Der private Sicherungsschlüssel**: eine Zeile, die mit `AGE-SECRET-KEY-` beginnt. Ohne sie lässt sich keine Sicherung öffnen. Sie liegt nicht auf dem Server.
- **Die Datei `.env`** des Servers. Sie steckt verschlüsselt in jeder Sicherung; eine Kopie im Passwortmanager schadet nicht.
- **Mailpostfach der Tafel**, über das bintafeln Mails verschickt (Anbieter und Zugang).
- **Je nach Nutzung**: Online-Banking-Zugang der Person, die Kontoumsätze abruft; PayPal-Konto der Tafel; Zugang zu WISO MeinVerein; Zugang zu Home Assistant.

Wichtig zu verstehen: Bankzugang, PayPal-Zugang und die Anmeldung bei WISO MeinVerein sind **persönlich**. Sie gehören zu dem Konto der Person, die sie eingetragen hat. Niemand sonst sieht oder benutzt sie, auch kein Admin. Scheidet die Person aus, richtet die Nachfolge ihren eigenen Zugang ein; schon abgeholte Umsätze und Belege bleiben.

# Arbeiten auf dem Server

Die meisten Aufgaben gehen in der Oberfläche von bintafeln. Für wenige braucht man die Konsole des Servers. Man meldet sich vom eigenen Rechner aus an:

    ssh benutzer@adresse-des-servers

und wechselt in den Ordner der Installation:

    cd /opt/bintafeln

Dort erledigt das Werkzeug `./betrieb` alles Nötige. Wo ein Befehl „keine Berechtigung“ meldet, `sudo` davorsetzen.

    ./betrieb status                  Dienste, Version, letzte Sicherung
    ./betrieb update                  sichern, neue Version holen, neu starten
    ./betrieb sichern                 sofort sichern
    ./betrieb schluessel              Schlüsselpaar für die Sicherungen erzeugen
    ./betrieb wiederherstellen NAME   eine Sicherung zurückspielen
    ./betrieb bank                    den Bank-Dienst einschalten

Zum Nachsehen bei Störungen:

    docker compose ps                 laufen alle Dienste?
    docker compose logs -f app        Protokoll des Programms
    docker compose logs backup        Protokoll der Sicherungen

# Neu installieren

Ohne Linux-Kenntnisse geht es mit dem fertigen Installationsmedium: ein Abbild für den USB-Stick, das einen leeren PC mit Debian und bintafeln einrichtet, ein Programm für Windows (`bintafeln-setup.exe`) oder fertige virtuelle Maschinen für VirtualBox, Proxmox, Hyper-V und VMware. Die Anleitung Schritt für Schritt steht ganz oben auf der Projektseite https://github.com/bintafeln/bintafeln. Das Ergebnis ist dieselbe Installation wie auf dem Weg hier.

Auf einem frischen Server mit Debian 13 genügt eine Zeile:

    curl -fsSL https://raw.githubusercontent.com/bintafeln/bintafeln/main/installieren.sh | sudo bash

Das Skript prüft den Server (Arbeitsspeicher, Plattenplatz, freie Ports 80 und 443, zeigt die Domain schon auf den Server?), installiert Docker, legt die `.env` mit zufälligen Schlüsseln an, fragt nach Domain und Zeitzone, startet alles und nennt am Ende die Adresse für den Browser. Ein zweiter Aufruf macht dort weiter, wo der erste aufgehört hat; überschrieben wird nichts.

Voraussetzungen:

- Server mit mindestens 2 GB Arbeitsspeicher und 5 GB freiem Plattenplatz. Bei nur 2 GB zusätzlich eine Swap-Datei einrichten; wie, steht in der README unter „Servergröße und Swap“.
- Eine Domain, die auf die IP-Adresse des Servers zeigt. Ohne Domain läuft bintafeln nur unverschlüsselt über die IP-Adresse – das ist zum Ausprobieren gedacht, nicht für echte Daten.
- Die Ports 80 und 443 müssen von außen erreichbar sein (Firewall des Hosters beachten).

Einen gemieteten Server sollte man vorher absichern: eigener Benutzer statt `root`, Anmeldung nur mit SSH-Schlüssel, Firewall, automatische Sicherheitsupdates. Die einzelnen Schritte stehen in der README unter „Umzug auf einen eigenen Server“.

# Erste Einrichtung in der Oberfläche

Nach der Installation öffnet man die genannte Adresse im Browser. Die Einrichtungsseite erscheint von selbst.

1. **Name der Tafel und erstes Admin-Konto** eintragen.
2. **Zwei-Faktor-Anmeldung** einrichten: bintafeln zeigt einen QR-Code, den man mit einer Authenticator-App auf dem Handy einliest. Die Notfallcodes ausdrucken und sicher aufbewahren – sie helfen, wenn das Handy verloren geht.
3. **Tafel und Module**: Einstellungen → Systemsteuerung → Tafel und Module. Anschrift, Logo, Farbe und welche zusätzlichen Module die Tafel nutzt.
4. **E-Mail**: Post und Formulare → Einstellungen → E-Mail. Den Mailserver der Tafel eintragen (Server zum Senden, „SMTP“), dann „Verbindung prüfen“ und eine Testmail senden. Ohne Mailserver gibt es keine Einladungen per Mail und kein „Passwort vergessen?“. Sollen die Mails auch beim Anbieter unter „Gesendet“ stehen, „Kopie in den Ordner ‚Gesendet‘ beim Anbieter ablegen“ einschalten und den Server zum Abholen („IMAP“) eintragen.
5. **Sicherung**: Einstellungen → Systemsteuerung → Sicherungen, Knopf „Sicherung einrichten“ (siehe „Sichern und Wiederherstellen“). Ohne diesen Schritt wird nicht gesichert.
6. **Zweites Admin-Konto** für eine weitere Person anlegen.

Ein Werkzeug, das Testdaten auf einen Schlag löscht oder Musterdaten einspielt, gibt es nicht. Zum Ausprobieren dient eine eigene Installation (zum Beispiel die Demo), nie die echte.

# Menschen, Rollen und Rechte

Was eine Person im Programm sieht und darf, hängt allein an ihren **Rollen**. Eine Rolle ist eine Sammlung von Rechten.

- **Rollen pflegen**: Verein → Einstellungen → Rollen und Rechte. bintafeln bringt einige Rollen mit; die Tafel kann eigene anlegen (zum Beispiel „Vorstand“) und jeder Rolle einzeln Rechte geben. Die Rolle „Admin“ hat immer alle Rechte.
- **Wer darf was?**: Verein → Einstellungen → Wer darf was? zeigt umgekehrt je Recht, welche Rollen und Personen es haben. Gut zum Nachprüfen.
- **Konten anlegen**: Verein → Team → Ehrenamtliche und Verein → Team → Angestellte. Die Person bekommt eine Einladung per Mail und setzt ihr Passwort selbst.
- **Ausscheiden**: Konten werden nie gelöscht, nur gesperrt. Die Person bleibt als Adresse und in der Historie erhalten.
- **Konten der Ausgabestellen**: Ausgabestelle → Einstellungen → Ausgabestellen-Konten. Das sind gemeinsame Konten für die Tablets einer Ausgabestelle, nicht für einzelne Personen.
- **Anmeldung und Zwei-Faktor**: Einstellungen → Systemsteuerung → Anmeldung und Zwei-Faktor. Für welche Rollen der zweite Faktor Pflicht ist und nach wie vielen Fehlversuchen ein Konto vorübergehend gesperrt wird.

Neue Rechte kommen mit Updates dazu und sind zunächst nur beim Admin. Nach einem Update mit neuen Funktionen lohnt ein Blick auf „Rollen und Rechte“.

# Sichern und Wiederherstellen

Die Sicherung ist das Wichtigste an der ganzen Installation. Dafür müssen zwei Dinge außerhalb des Servers vorhanden sein, getrennt voneinander:

- die **Sicherungen** selbst (Ordner `sicherungen/`),
- der **private Sicherungsschlüssel** (eine Zeile, beginnt mit `AGE-SECRET-KEY-`).

Mit diesen beiden Dingen lässt sich bintafeln auf jedem frischen Server wieder aufbauen. Fehlt der private Schlüssel, sind alle Sicherungen wertlos. Wer beides hat, kann alles lesen, auch Dokumente und gespeicherte Zugangsdaten; deshalb nie zusammen aufbewahren.

In jeder Sicherung stecken, verschlüsselt: die Datenbank, alle hochgeladenen Dateien und die Datei `.env` mit dem Wert DJANGO_SECRET_KEY, ohne den Dokumente und gespeicherte Zugangsdaten unlesbar wären. Sicherungen älterer Versionen enthalten die `.env` nicht (es fehlt die Datei `einstellungen.env.age`); für sie muss die `.env` getrennt aufbewahrt werden. Nicht enthalten sind selbst angepasste Dateien, etwa ein eigener Proxy, und die Verbindung zur Bank; sie wird auf einem neuen Server neu eingerichtet.

**Einrichten (einmalig)**: Einstellungen → Systemsteuerung → Sicherungen, Knopf „Sicherung einrichten“. bintafeln erzeugt den Schlüssel, zeigt ihn einmal an (auch als PDF zum Ausdrucken), fragt zur Kontrolle die letzten Zeichen ab und startet dann die erste Sicherung. Der private Schlüssel gehört in den Passwortmanager und ausgedruckt in den Tresor – am besten an zwei Orte, nie auf den Server.

Auf dem Server geht es auch mit einem Befehl. Nur so lässt sich ein vorhandener Schlüssel durch einen neuen ersetzen, etwa wenn er verloren ging:

    ./betrieb schluessel

**Zeitplan**: Einstellungen → Systemsteuerung → Sicherungen. Dort stehen die Sicherungsaufträge (wann, wohin, wie viele Stände aufbewahrt werden) und der Knopf „Jetzt sichern“. Ziel kann auch eine angeschlossene Platte oder ein eingehängter Netzwerkspeicher sein. Jede Sicherung enthält alle Daten und Dateien noch einmal; wie viel Platz die Sicherungen auf dem Server belegen, zeigt Einstellungen → Systemsteuerung → Speicher und Fotos. Von den Sicherungen, die ein Update vorher anlegt, bleiben nur die letzten zwei; sie zählen bei der Aufbewahrung der regelmäßigen Sicherungen nicht mit. Nach jedem Update räumt bintafeln außerdem den Zwischenspeicher auf, den Docker beim Bauen anlegt.

**Stand prüfen**: Die Startseite zeigt allen Admins, wann zuletzt gesichert wurde: bis 5 Tage grün, bis 10 Tage gelb, darüber rot. Eine rote Anzeige ist ein Notfall.

**Außer Haus kopieren**: Eine Sicherung auf demselben Server schützt nicht vor dem Verlust des Servers. Am einfachsten lädt man auf derselben Seite unter „Sicherungen herunterladen“ regelmäßig eine als ZIP-Datei herunter und legt sie auf eine USB-Platte. Von selbst geht es mit einer Fernablage („Sicherung außer Haus“) oder indem ein anderer Rechner den Ordner `sicherungen/` kopiert. Weil die Dateien verschlüsselt sind, darf das auch fremder Speicher sein.

**Wiederherstellen:**

0. Nur bei einer heruntergeladenen Sicherung: die ZIP-Datei auf den Server bringen und in den Ordner `sicherungen/` entpacken.
1. Den privaten Schlüssel in eine Datei auf dem Server schreiben, zum Beispiel `schluessel.txt`.
2. Mit `./betrieb status` die gewünschte Sicherung heraussuchen.
3. Zurückspielen und die Schlüsseldatei wieder löschen:

    ./betrieb wiederherstellen 2026-01-31_023000 --schluessel schluessel.txt
    rm schluessel.txt

Das Werkzeug sichert vorher den aktuellen Stand und ersetzt dann Datenbank und Dateien vollständig. Aus der gesicherten `.env` übernimmt es nur DJANGO_SECRET_KEY, falls hier ein anderer steht; danach melden sich alle neu an. Domain, Datenbankpasswort und alles Weitere bleiben, wie sie auf diesem Server sind. Die damalige `.env` zum Nachsehen anzeigen (enthält Geheimnisse):

    ./betrieb einstellungen 2026-01-31_023000 --schluessel schluessel.txt

**Einmal im Jahr üben**: Eine Sicherung, die nie zurückgespielt wurde, ist eine Hoffnung. Am besten auf einem zweiten, kleinen Server ausprobieren (siehe „Umziehen“).

Unabhängig davon gibt es Einstellungen → Systemsteuerung → Export und Zurücklesen: ein Export einzelner Bereiche mit eigenem Passwort, zum Beispiel um Daten in eine Testinstallation zu bringen. Er ersetzt die Sicherung nicht.

# Notfall-Kopie auf einem zweiten Server

Eine zweite Installation kann jede Nacht von selbst die neueste Sicherung der Hauptinstallation einlesen. Fällt der Hauptserver aus, steht dort ein Stand bereit, der höchstens einen Tag alt ist. Was am Tag des Ausfalls eingetragen wurde, fehlt.

Dafür braucht es zwei verschiedene Schlüssel:

- **SFTP-Schlüssel**: Mit ihm darf die Hauptinstallation Dateien auf den zweiten Server legen. Er wird neu erzeugt (Schritt 2). Der private Teil kommt in die Hauptinstallation, der öffentliche Teil (Endung .pub) auf den zweiten Server.
- **Sicherungsschlüssel**: Mit ihm werden die Sicherungen gelesen. Es ist die Zeile, die `./betrieb schluessel` auf dem Hauptserver einmal angezeigt hat und die getrennt aufbewahrt wird (siehe „Sicherung“). Die Kopie braucht sie als Datei.

Einrichten, einmalig:

1. Auf dem zweiten Server bintafeln installieren (siehe „Neu installieren“). Läuft dort schon etwas auf den Ports 80 und 443, die Installation hinter dem vorhandenen Proxy betreiben.
2. Auf dem eigenen Rechner ein Schlüsselpaar für SFTP erzeugen, ohne Passphrase, und den öffentlichen Teil auf den zweiten Server kopieren:

    ssh-keygen -t ed25519 -f tafelsicherung -N ""

3. Auf dem zweiten Server die Ablage anlegen. Der Befehl legt ein Konto an, das nur Dateien übertragen kann (keine Konsole, kein Passwort) und nur seinen Ordner sieht, und sagt am Ende, was wo einzutragen ist:

    sudo ./betrieb spiegel ablage --oeffentlich tafelsicherung.pub

4. Der SSH-Zugang des zweiten Servers muss von der Hauptinstallation aus erreichbar sein. Steht er in einem Heimnetz, im Router den SSH-Port an ihn weiterleiten.
5. Auf der Hauptinstallation unter Einstellungen → Systemsteuerung → Sicherungen die Fernablage eintragen: Art SFTP, Adresse des zweiten Servers, das Konto aus Schritt 3, als Schlüsseldatei den privaten Teil aus Schritt 2, Ordner „bintafeln“. Dann einen Sicherungsauftrag mit diesem Ziel anlegen, der kurz nach der nächtlichen Sicherung läuft, und einmal sofort ausführen. Auf dem zweiten Server liegt danach unter /srv/tafelsicherung/bintafeln ein Ordner mit dem Datum.
6. Auf dem zweiten Server den Sicherungsschlüssel der Hauptinstallation in eine Datei legen, die nur der Betreiber lesen kann. Diese Datei bleibt dort liegen; die Kopie braucht sie jede Nacht.
7. Die Kopie einrichten, als das Konto, dem die Installation gehört (ohne sudo). Die Frage nach DJANGO_SECRET_KEY mit der Eingabetaste übergehen: Der Wert kommt mit der Sicherung. Nur wenn die Sicherungen der Hauptinstallation noch keine .env enthalten (ältere Version), ihn von dort eintragen; ohne ihn kann die Kopie verschlüsselte Angaben und Dokumente nicht lesen:

    ./betrieb spiegel einrichten --schluessel /pfad/zur/schluesseldatei --ordner /srv/tafelsicherung/bintafeln

8. Ausprobieren und den Stand ansehen:

    ./betrieb spiegel einlesen
    ./betrieb spiegel status

Einfacher, wenn die Hauptinstallation schon auf eine Fernablage sichert, zum Beispiel auf eine Nextcloud: Dann holt sich die Kopie die neueste Sicherung selbst von dort. Der SFTP-Schlüssel, die Ablage und die Weiterleitung im Router (Schritte 2 bis 5) entfallen, und die Hauptinstallation behält ihre Fernablage. bintafeln kennt nur eine Fernablage je Installation; der Weg über SFTP würde sie ersetzen.

1. Auf dem zweiten Server bintafeln installieren, wie oben.
2. In der Nextcloud ein eigenes App-Passwort nur für die Kopie anlegen (Persönliche Einstellungen → Sicherheit → Neues App-Passwort). Es lässt sich dort jederzeit widerrufen.
3. Den Sicherungsschlüssel der Hauptinstallation in eine Datei legen, wie in Schritt 6 oben.
4. Die Kopie einrichten. Gefragt wird nach dem Wert DJANGO_SECRET_KEY (wie in Schritt 7 oben), nach der WebDAV-Adresse, dem Anmeldenamen, dem App-Passwort und dem Ordner der Sicherungen auf der Fernablage. Die Uhrzeit so wählen, dass die Sicherung der Hauptinstallation dann sicher fertig ist:

    ./betrieb spiegel einrichten --schluessel /pfad/zur/schluesseldatei --von-fernablage --uhrzeit 23:00

5. Ausprobieren wie in Schritt 8 oben.

Die WebDAV-Adresse einer Nextcloud lautet https://ADRESSE-DER-NEXTCLOUD/remote.php/dav/files/ANMELDENAME/ und steht dort unter Dateien → Einstellungen. Der Befehl meldet am Ende, wie viele Sicherungen er im Ordner gefunden hat; bei 0 stimmt der Ordner nicht. Die Zugangsdaten liegen danach nur auf dem zweiten Server in der Datei .spiegel-fernablage.conf im Ordner der Installation, lesbar nur für deren Besitzer.

Die Kopie liest auf der Fernablage nur, sie löscht und ändert dort nichts. Eine Sicherung, deren Hochladen abgebrochen ist, überspringt sie und nimmt die davor. Auf dem zweiten Server bleiben die zwei zuletzt geholten Sicherungen liegen. Für eine andere Art von Fernablage statt der Fragen eine fertige rclone-Konfiguration angeben, deren Abschnitt [fern] heißt: --fernablage-konfig DATEI.

Die Sicherungen sind verschlüsselt. Wer den SFTP-Schlüssel hat, kann in der Ablage Dateien ablegen und löschen, aber nichts lesen und den zweiten Server sonst nicht erreichen.

Was die Kopie tut und lässt:

- Über jeder Seite steht „Notfall-Kopie – Stand: …“. Schlägt das Einlesen fehl, steht der Grund daneben; die genaue Ursache zeigt ein Lauf von Hand mit `./betrieb spiegel einlesen`.
- Sie verschickt keine Mails, Push- und Telegram-Nachrichten, ruft keine Bank und keinen Kalender ab, reicht keine Lastschriften ein und sichert sich nicht selbst.
- Vor dem Einlesen aktualisiert sie sich auf die neueste Version. Sie ist damit nie älter als die Hauptinstallation.
- Was auf der Kopie geändert wird, ist in der nächsten Nacht wieder weg.

**Im Notfall**: Ein Admin meldet sich auf der Kopie an und wählt Einstellungen → Systemsteuerung → Notfall-Kopie → „Diese Kopie zur echten Installation machen …“. Auf dem Server geht dasselbe mit `./betrieb spiegel aus`. Danach arbeitet die Installation normal und sichert sich selbst. Die Domain auf den zweiten Server zeigen lassen oder dessen eigene Adresse bekannt geben. Bankzugang und PayPal müssen dort neu verbunden werden (siehe „Bank und PayPal“). Die Hauptinstallation nicht weiter benutzen.

**Zurück**: Zuerst den Stand der Kopie auf den Hauptserver bringen (auf der Kopie sichern, auf dem Hauptserver wiederherstellen, siehe „Umziehen“). Danach auf der Kopie am selben Ort „Wieder zur Notfall-Kopie machen …“ oder `./betrieb spiegel an`. Eingelesen wird dann nur, was ab diesem Zeitpunkt von der Hauptinstallation ankommt.

# Umziehen auf einen anderen Server

1. Auf dem alten Server frisch sichern: `./betrieb sichern`. Den Namen der Sicherung zeigt `./betrieb status`.
2. Auf dem neuen Server bintafeln installieren (siehe „Neu installieren“).
3. Den Ordner der Sicherung vom alten in den Ordner `sicherungen/` des neuen Servers kopieren.
4. Mit dem privaten Schlüssel **der alten Installation** wiederherstellen (siehe oben). Dabei kommt DJANGO_SECRET_KEY aus der gesicherten `.env` mit. Enthält die Sicherung keine `.env` (ältere Version, das Werkzeug sagt es), vorher die Zeile DJANGO_SECRET_KEY=… aus der alten `.env` von Hand in die neue übernehmen, sonst bleiben Dokumente und gespeicherte Zugangsdaten unlesbar. Weitere eigene Werte der alten `.env` bei Bedarf übertragen, aber nicht POSTGRES_PASSWORD.
5. Auf dem neuen Server ein neues Schlüsselpaar erzeugen (`./betrieb schluessel`), den Zeitplan der Sicherungen einstellen und die Domain auf den neuen Server zeigen lassen.
6. Zugänge, die an den Server gebunden sind, neu verbinden: Bankzugang und PayPal (siehe „Bank und PayPal“), bei Home Assistant ändert sich nur etwas, wenn sich die Adresse von bintafeln ändert.

# Updates

Neue Versionen erscheinen oft, manchmal mehrmals am Tag. Die Nummer folgt dem Kalender: `2026.12.3` ist die dritte Version im Dezember 2026.

**Einspielen**: Einstellungen → Systemsteuerung → Update. Die Seite zeigt die installierte und die verfügbaren Versionen mit dem, was neu ist, und startet das Update auf Knopfdruck. Vorher wird gesichert. bintafeln ist dabei ein bis zwei Minuten nicht erreichbar.

**Wie dringend?** Die Startseite warnt, wer aktualisieren darf:

- **Sicherheitsupdate**: rot, sofort einspielen.
- **Wichtige Korrektur**: gelb, wenn sie seit einer Woche bereitsteht.
- **Neue Funktionen**: blau nach 30 Tagen.

**Zurück auf eine ältere Version** geht auf derselben Seite. Was nur die neuere Version gespeichert hat, geht dabei verloren.

**Wenn das Update hängt oder die Seite danach nicht kommt**: auf dem Server `./betrieb status` und `docker compose logs -f app` ansehen. Das Update lässt sich mit `./betrieb update` auf der Konsole wiederholen. Hilft das nicht, die vor dem Update angelegte Sicherung zurückspielen.

**Wenn im Protokoll „.env: Permission denied“ steht oder die .env einem anderen Benutzer gehört**: einmal im Projektordner auf dem Server `sudo ./betrieb update` ausführen. Danach gehen Updates wieder in der Oberfläche.

Das Betriebssystem des Servers aktualisiert sich nicht mit. Dafür sind die automatischen Sicherheitsupdates von Debian zuständig; gelegentlich (etwa monatlich) von Hand `sudo apt update && sudo apt full-upgrade` ausführen und bei Bedarf neu starten.

# Bank und PayPal

Mit dem Modul „Kontoumsätze“ holt bintafeln die Umsätze der Tafelkonten ab, um Spenden daraus zu übernehmen und Ausgaben in Kategorien zu ordnen. bintafeln kann dabei nur lesen; einzige Ausnahme sind die Lastschriften, die ein eigenes Recht haben. Abgerufene Umsätze werden nie von selbst gelöscht (Aufbewahrung für Buchhaltung und Steuerbüro).

**Einmalig einrichten:**

1. Modul einschalten: Einstellungen → Systemsteuerung → Tafel und Module, „Kontoumsätze“.
2. Bank-Dienst einschalten: Finanzen → Einstellungen → Kontoumsätze, Knopf „Bank-Dienst einrichten“ – oder auf dem Server `sudo ./betrieb bank`. Das dauert beim ersten Mal einige Minuten.
3. Rechte vergeben: Wer abrufen soll, braucht „Eigenen Bankzugang einrichten und abrufen“; wer die Umsätze bearbeitet, „Kontoumsätze sehen und bearbeiten“.

**Bankzugang einer Person (Online-Banking mit FinTS):**

1. Mein Konto (oben rechts auf den Namen), Kachel „Bankzugang für Kontoumsätze“.
2. Bankleitzahl, FinTS-Adresse der Bank, Anmeldename und PIN eintragen. Die FinTS-Adresse („FinTS-/HBCI-Adresse PIN/TAN“) nennt die Bank auf ihren Seiten oder am Telefon; sie beginnt mit https://.
3. Das Freigabe-Verfahren mit der Banking-App wählen (pushTAN, SecureGo plus oder ähnlich). Die App bittet um eine Freigabe: erst dort freigeben, dann in bintafeln bestätigen.
4. Die Konten der Tafel anhaken. Andere Konten, die über denselben Zugang laufen, speichert bintafeln nicht.

Die PIN wird nur gespeichert, wenn die Person das anhakt, und dann verschlüsselt. Mit gespeicherter PIN lässt sich „Jede Nacht automatisch abrufen“ einschalten.

**Alle etwa 90 Tage** verlangt die Bank eine neue Freigabe in der App. Der automatische Abruf ruht dann; die Person bekommt eine Nachricht, ruft einmal von Hand ab und gibt frei.

**PayPal**: ebenfalls unter Mein Konto, „PayPal-Zugang einrichten“. Nötig sind „Client-ID“ und „Secret“ einer App, die man einmal auf developer.paypal.com unter „Apps & Credentials“ anlegt; in der App muss „Transaction Search“ eingeschaltet sein. Erst mit einer Sandbox-App testen, dann die Live-App eintragen. PayPal liefert neue Buchungen mit einigen Stunden Verzögerung.

**Konto ohne Bank (Barkasse)**: Finanzen → Einstellungen → Konten ohne Bank. Buchungen trägt man von Hand ein; dazu gibt es Belege, Kassensturz und das Einlesen eines alten Kassenbuchs.

**Arbeiten mit den Umsätzen**: Finanzen → Konten → Kontoumsätze. Alles Weitere steht im Handbuch im Kapitel „Kontoumsätze“.

**Ältere Umsätze aus einer Datei**: Finanzen → Konten → Umsätze aus Datei einlesen. Das Konto wird dort gewählt; schon vorhandene Umsätze werden erkannt und übersprungen, jedes Einlesen lässt sich als Ganzes zurücknehmen (Papierkorb).

**DATEV-Export für das Steuerbüro**: Finanzen → Konten → DATEV-Export; Berater- und Mandantennummer, Kontenrahmen und Kontonummern unter Finanzen → Einstellungen → DATEV-Export; die Kontenliste des Steuerbüros und Vorschläge zur Zuordnung unter Finanzen → Einstellungen → DATEV-Konten.

**Wenn der Abruf nicht geht**: Die Seite des Zugangs zeigt Schritt für Schritt, was passiert ist. Häufige Ursachen: Freigabe in der App nicht rechtzeitig gegeben, PIN geändert, Bank-Dienst nicht eingeschaltet. Bei „PayPal erlaubt dieser App den Abruf der Umsätze nicht“ fehlt „Transaction Search“ in der App.

# WISO MeinVerein

Für Tafeln, die Spendenbescheinigungen weiter in WISO MeinVerein ausstellen. Mit dem Modul liest bintafeln die Belege von dort in die Spendenliste ein.

- **Von Hand**: Finanzen → Spenden → Aus WISO MeinVerein einlesen. Finanzexport (ZIP) und die Liste „Spender mit E-Mail“ hochladen. Welche Spalten der Export braucht, steht im Handbuch.
- **Automatisch**: Dafür läuft der zusätzliche Dienst „abruf“ mit einem eigenen Browser. Er wird in der `.env` eingeschaltet; die Schritte stehen in der README unter „Spendenbelege aus WISO MeinVerein“. Die Adressen der Seiten stehen unter Finanzen → Einstellungen → WISO MeinVerein.
- Die Anmeldung bei WISO MeinVerein ist persönlich und wird unter Mein Konto eingetragen. Den Code der Zwei-Faktor-Anmeldung gibt nur die Person ein, die den Abruf gestartet hat.

Der automatische Abruf bedient die Seiten wie ein Mensch und kann scheitern, wenn der Anbieter sie ändert. Das Hochladen von Hand geht immer.

# Home Assistant

Mit dem Modul „Gebäude“ zeigt bintafeln ausgewählte Geräte aus Home Assistant: offene Fenster und Türen, Heizung, Licht, Stromverbrauch. Wer darf, stellt die Heizung und schaltet Licht. Fenster und Türen stehen zusätzlich als Bilder auf einer eigenen Seite (grün zu, rot offen); die Heizkörper haben eine eigene Seite zum Stellen mit Temperatureingabe und festen Vorgaben, dazu Schalter wie eine Komfortschaltung (in Home Assistant auch als Helfer „Schalter“, `input_boolean`). Schalter wie die der Kundenmonitore stehen auf der Seite „Kundenmonitore“, auf Wunsch mit dem echten Kundenmonitor als kleinem Bild daneben (Recht „Kundenmonitore als kleine Vorschau sehen“). Dazu kommen der Ladestand von Batterien, die Schranke am Hof auf einer eigenen Seite mit Knopf zum Öffnen (beim Schrankenöffner „Auch auf Seite: Schranke“ wählen), weitere Tasten und – wo es das gibt – die Rufnummern einer Türfreigabe per Anruf. Fällt eine Batterie unter die Warngrenze (Vorgabe 20 %, also ab 10 %), meldet das eine Eule in der Kopfzeile – bei allen mit dem Recht „Batteriewarnungen bekommen“, bis sie gewechselt ist.

Die Verbindung geht immer von Home Assistant aus: Es meldet sich alle 30 Sekunden bei bintafeln und holt dabei ab, was zu schalten ist. In dem Netz, in dem Home Assistant steht, muss dafür nichts nach außen geöffnet werden.

**Einrichten:**

1. Modul einschalten: Einstellungen → Systemsteuerung → Tafel und Module, „Gebäude“.
2. In bintafeln auf der Einstellungsseite des Moduls einen Schlüssel erzeugen. Er wird nur einmal gezeigt.
3. Die Konfiguration für Home Assistant dort herunterladen und in die Datei `configuration.yaml` von Home Assistant einfügen. Den Schlüssel in die Datei `secrets.yaml` eintragen.
4. In der Konfiguration unter „geraete“ die Kennungen der Geräte eintragen, die bintafeln sehen soll, und Home Assistant neu starten. Home Assistant führt nur Aufträge für Geräte aus dieser Liste aus.
5. In bintafeln die gemeldeten Geräte benennen, „Zeigen“ anhaken und nur dort „Schaltbar“, wo geschaltet werden soll.
6. Rechte vergeben: Wer nur offene Fenster sehen soll, wer alles sehen und wer schalten darf.

**Wer Home Assistant nicht selbst eingerichtet hat**, braucht von der Vorgängerin oder dem Vorgänger: die Adresse von Home Assistant im Netz der Tafel, ein eigenes Benutzerkonto dort und den Hinweis, auf welchem Gerät es läuft. Die beiden Dateien `configuration.yaml` und `secrets.yaml` bearbeitet man in Home Assistant am einfachsten mit dem Zusatzprogramm „File editor“.

**Türfreigabe per Anruf**: Öffnet Home Assistant eine Tür, wenn eine gespeicherte Rufnummer anruft, lassen sich die Rufnummern in bintafeln pflegen. Dazu die Geräte der Türfreigabe in Home Assistant in die Geräteliste aufnehmen und in bintafeln unter Gebäude → Einstellungen → Home Assistant und Geräte, Abschnitt „Türfreigabe per Anruf“, den Aufgaben zuordnen. Danach gibt es die Seite Gebäude → Einstellungen → Rufnummern der Türfreigabe. Wer sie bedienen darf, vergibt Zutritt zum Gelände – das Recht „Home Assistant verbinden und Geräte einrichten“ deshalb nur wenigen geben. Die Rufnummern liegen in Home Assistant und als Kopie in bintafeln, also auch in dessen Sicherung.

**Stromzähler (Seite „Energie“)**: Meldet ein Stromzähler seine Werte an Home Assistant, zeigt bintafeln sie auf der Seite Gebäude → Energie: Leistung jetzt, Verbrauch heute, im Monat und im Jahr, die drei Phasen L1 bis L3 und den Verlauf als Grafik. Dazu die Sensoren des Zählers (Energie in kWh oder Wh, Leistung in W oder kW, gesamt und auf Wunsch je Phase) in Home Assistant in die Geräteliste aufnehmen und in bintafeln unter Gebäude → Einstellungen → Home Assistant und Geräte, Abschnitt „Energie (Stromzähler)“, zuordnen. Den Verbrauch je Tag rechnet bintafeln selbst aus den Zählerständen; er beginnt mit dem Tag der Zuordnung. Die Leistung über den Tag bleibt acht Tage gespeichert, der Verbrauch je Tag dauerhaft. Wird der Zähler getauscht, zählt der Sprung auf den neuen Stand nicht als Verbrauch.

**Gerät entfernen**: Ein Gerät, das bintafeln nicht mehr zeigen soll, zuerst in Home Assistant aus der Liste „geraete“ streichen und Home Assistant neu starten, danach in bintafeln unter Gebäude → Einstellungen → Home Assistant und Geräte in seiner Zeile auf „Entfernen“ klicken. Es landet im Papierkorb. Wer es nur in bintafeln entfernt, sieht es bei der nächsten Meldung von Home Assistant wieder in der Liste.

**Nach einem Update von bintafeln**: Steht in den Neuerungen, dass sich die Konfiguration für Home Assistant geändert hat, sie in bintafeln neu herunterladen und in Home Assistant ersetzen. Die eigene Geräteliste dabei übernehmen.

**Wenn nichts mehr ankommt**: bintafeln zeigt „Keine Verbindung zu Home Assistant“, sobald fünf Minuten keine Meldung kam. Dann in Home Assistant nachsehen, ob die Automation „bintafeln: Zustände melden und Schaltaufträge holen“ läuft, und ob der Schlüssel in bintafeln inzwischen ersetzt oder gesperrt wurde.

# Module, Monitore und Tablets

**Module** schaltet die Tafel unter Einstellungen → Systemsteuerung → Tafel und Module ein und aus. Ein ausgeschaltetes Modul ist nicht erreichbar; seine Daten bleiben erhalten. Jedes Modul hat ein eigenes Kapitel im Handbuch.

**Monitore** (Aufruf der Nummern, Aushang von Dienst- und Fahrerplan) laufen ohne Anmeldung über einen Link mit Schlüssel: Einstellungen → Monitore → Aufruf, Monitor und Kiosk und Einstellungen → Monitore → Aushang-Monitore. Wer den Link kennt, sieht den Monitor; bei Verdacht den Schlüssel dort erneuern.

**Tablets der Ausgabestellen** melden sich mit dem Konto ihrer Ausgabestelle an. Auf dem iPad legt man bintafeln als Symbol auf den Home-Bildschirm; PDFs erscheinen dort in einer eigenen Druckansicht mit „Drucken“ und „Per E-Mail“.

# Datenschutz

bintafeln verarbeitet besonders schützenswerte Daten. Die Betreuung der Installation umfasst deshalb auch:

- **Löschfristen** je Datenart einstellen und gelegentlich prüfen. Sie stehen bei den Einstellungen des jeweiligen Bereichs, zum Beispiel Verein → Einstellungen → Fristen und Dokumente; welche es gibt, nennt das Handbuch im Kapitel zu den Einstellungen. bintafeln löscht oder anonymisiert dann von selbst.
- **Auskunft**: Zu jedem Haushalt, jeder Adresse und jedem Konto lässt sich auf der jeweiligen Seite ein PDF mit allen gespeicherten Daten erzeugen.
- **Protokolle**: Einstellungen → Protokolle → Änderungsprotokoll zeigt, wer wann was geändert hat; Einstellungen → Protokolle → Anmeldeprotokoll die Anmeldungen.
- **Gesendete Mails**: Post und Formulare → Einstellungen → Gesendete Mails.
- **Papierkorb**: Gelöschtes liegt eine Zeit lang im Papierkorb (Menü links) und lässt sich wiederherstellen.
- **Rechte sparsam vergeben**: Wer etwas nicht braucht, bekommt es nicht.

Wer als Admin ausscheidet, wird gesperrt; vorher sollte eine zweite Person Admin sein.

# Wenn etwas nicht geht

**Die Seite ist nicht erreichbar.** Beim Hoster nachsehen, ob der Server läuft. Auf dem Server `./betrieb status`: Laufen alle Dienste? Wenn nicht: `docker compose up -d`. Kommt die Seite, aber mit Zertifikatswarnung: Zeigt die Domain noch auf den Server, sind die Ports 80 und 443 offen?

**Der Server reagiert gar nicht mehr.** Häufig ist der Arbeitsspeicher voll. Im Kundenbereich des Hosters neu starten, danach eine Swap-Datei einrichten (README, „Servergröße und Swap“).

**Die Platte ist voll.** Einstellungen → Systemsteuerung → Speicher und Fotos zeigt den freien Platz. Alte Sicherungsstände über die Aufbewahrung der Sicherungsaufträge begrenzen.

**Jemand kommt nicht mehr hinein.** Passwort vergessen: „Passwort vergessen?“ auf der Anmeldeseite (braucht den Mailserver). Handy mit dem zweiten Faktor verloren: ein Notfallcode, sonst setzt ein Admin auf der Seite der Person (Verein → Team) die Zwei-Faktor-Anmeldung zurück. Zu viele Fehlversuche: Die Sperre endet von selbst; ein Admin hebt sie sofort auf.

**Der einzige Admin ist ausgesperrt.** Auf dem Server lässt sich ein neues Konto mit allen Rechten anlegen:

    docker compose exec app python manage.py createsuperuser

Damit anmelden, die Zwei-Faktor-Anmeldung einrichten und unter Verein → Team dem eigentlichen Konto wieder helfen (Passwort-Link senden, Zwei-Faktor zurücksetzen).

**Mails kommen nicht an.** Post und Formulare → Einstellungen → E-Mail, „Verbindung prüfen“. Meist hat sich das Passwort des Postfachs geändert.

**Die Sicherung ist rot.** Einstellungen → Systemsteuerung → Sicherungen zeigt den Fehler je Auftrag. Häufig: Ziel nicht erreichbar (Platte abgezogen) oder Platte voll. Auf dem Server hilft `docker compose logs backup`.

**Ein Fehler im Programm.** Unter https://github.com/bintafeln/bintafeln/issues melden – ohne Personendaten und ohne Bildschirmfotos mit echten Namen.

# Übergabe-Liste

Diese Liste geht die bisherige mit der neuen Person gemeinsam durch.

- Kundenkonto beim Hoster: Zugang übergeben, Vertragsinhaber und Rechnungsadresse geklärt.
- Anmeldung auf dem Server (SSH): Zugang für die neue Person eingerichtet, der alte entfernt.
- Domain: Zugang zur Verwaltung übergeben.
- Admin-Konto in bintafeln für die neue Person, Zwei-Faktor eingerichtet, Notfallcodes ausgedruckt.
- Privater Sicherungsschlüssel: Die neue Person weiß, wo er liegt, und hat ihn gesehen.
- Kopie der Sicherungen außer Haus: Wo liegt sie, wie kommt sie dorthin?
- Eine Sicherung gemeinsam zur Probe zurückgespielt.
- Ein Update gemeinsam eingespielt.
- Mailpostfach der Tafel: Zugang übergeben.
- Bank: Die neue Person hat einen eigenen Online-Banking-Zugang zum Konto der Tafel und hat ihn in bintafeln eingetragen.
- PayPal, WISO MeinVerein, Home Assistant: Zugänge übergeben oder neu eingerichtet, soweit genutzt.
- Übergabe-Notizen in bintafeln durchgesehen und auf den neuesten Stand gebracht.
- Das ausscheidende Konto gesperrt, sobald alles läuft.
