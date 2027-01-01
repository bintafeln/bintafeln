#!/bin/sh
# Läuft am Ende der Debian-Installation im Installer (busybox) und legt auf dem neuen System
# den ersten Start von bintafeln ab.
#
#   einrichten.sh        Installation vom USB-Stick
#   einrichten.sh vm     Bau des VM-Abbilds: nichts Eindeutiges im Abbild lassen
set -eu

QUELLE=$(dirname "$0")
ZIEL=/target

mkdir -p "$ZIEL/usr/local/lib/bintafeln" "$ZIEL/etc/systemd/logind.conf.d" "$ZIEL/var/lib/bintafeln"
cp "$QUELLE/erster-start.sh" "$ZIEL/usr/local/lib/bintafeln/erster-start.sh"
chmod 755 "$ZIEL/usr/local/lib/bintafeln/erster-start.sh"
cp "$QUELLE/bintafeln-erster-start.service" "$ZIEL/etc/systemd/system/"
chmod 644 "$ZIEL/etc/systemd/system/bintafeln-erster-start.service"

# Ausgedienter Laptop als Server: beim Zuklappen nicht schlafen legen
printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\n' \
    > "$ZIEL/etc/systemd/logind.conf.d/bintafeln.conf"

in-target systemctl enable bintafeln-erster-start.service

if [ "${1:-}" = vm ]; then
    # Das Passwort fragt der erste Start, jede VM bekommt eigene Schlüssel und Kennung
    touch "$ZIEL/var/lib/bintafeln/vm-abbild"
    rm -f "$ZIEL"/etc/ssh/ssh_host_*
    : > "$ZIEL/etc/machine-id"
    rm -f "$ZIEL/var/lib/dbus/machine-id"
    ln -s /etc/machine-id "$ZIEL/var/lib/dbus/machine-id"
    # Die Netzwerkkarte heißt je Virtualisierung anders; mit net.ifnames=0 immer eth0
    printf 'source /etc/network/interfaces.d/*\n\nauto lo\niface lo inet loopback\n\nallow-hotplug eth0\niface eth0 inet dhcp\n' \
        > "$ZIEL/etc/network/interfaces"
fi
