# ADR 0296: Installationsmedium für USB-Stick und virtuelle Maschinen

## Problem

Viele Tafeln haben niemanden, der Debian installiert und eine Befehlszeile bedient. Die Installation
mit einer Zeile (`installieren.sh`) setzt genau das voraus. Ein Installationsprogramm für Windows
würde einen zweiten Betriebsweg schaffen: bintafeln, der Dienst `updater` und `./betrieb` bauen auf
Linux und Docker auf.

## Entscheidung

- **Abbild für den USB-Stick:** das amtliche Debian-Abbild „netinst“ (feste Version mit Prüfsumme),
  ergänzt um eine Antwortdatei (preseed). Gefragt wird nur, was niemand vorwegnehmen darf: welche
  Festplatte, ob sie wirklich gelöscht wird, und das Passwort; dazu bei Bedarf das WLAN.
- **Abbilder für virtuelle Maschinen** (VirtualBox/VMware, Proxmox, Hyper-V) aus demselben Medium. Sie
  enthalten kein Passwort und keine Schlüssel; beides entsteht beim ersten Start.
- **`bintafeln-setup.exe` für Windows** (Inno Setup) lädt VirtualBox und das VM-Abbild, jeweils mit fester
  Prüfsumme, richtet beides ein und legt ein Symbol auf den Desktop. Es ist kein zweiter Betriebsweg:
  Darin läuft dieselbe Installation unter Debian. Eine vorhandene Maschine wird nie ersetzt.
- **Der erste Start** fragt nach der Domain und ruft das gewöhnliche `installieren.sh` auf. Schlägt das
  fehl, versucht es der nächste Start erneut.
- **Ein festes Release `installationsmedium`**, das ein eigener Ablauf nur dann neu baut, wenn sich am
  Medium etwas ändert. Die Versionsvergabe (ADR 0023) wartet nicht darauf.

## Begründung

- Das Ergebnis ist dieselbe Installation wie bisher: gleicher Ordner, gleiche Updates, gleiche
  Anleitung. Bestehende Installationen und der Weg mit einer Zeile bleiben unverändert.
- bintafeln selbst steckt nicht im Abbild. So installiert auch ein altes Abbild den neuesten Stand,
  und nicht jede Version braucht neue Abbilder von mehreren Gigabyte.

## Grenzen

- Ohne Internet keine Installation. Nur 64-Bit-PCs, kein Raspberry Pi.
- Die exe ist nicht signiert, Windows warnt deshalb beim Start. Ein Zertifikat wäre ein eigener Schritt.
- Unter Windows läuft bintafeln nur, solange der PC an und jemand angemeldet ist.
- Domain mit https und Sicherung bleiben eigene Schritte vor dem echten Betrieb.
- Die Auswahl der Festplatte am Bildschirm prüft der automatische Probelauf nicht; nach einer neuen
  Debian-Version einmal von Hand ausprobieren.
