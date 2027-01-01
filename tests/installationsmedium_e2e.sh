#!/usr/bin/env bash
# Probelauf des VM-Abbilds: startet eine Kopie, lässt den ersten Start bintafeln einrichten und
# wartet auf die Einrichtungsseite im Browser. Läuft in .github/workflows/installationsmedium.yml.
#
#   tests/installationsmedium_e2e.sh dist/bintafeln-vm.qcow2
set -euo pipefail

ABBILD=$(realpath "${1:?Aufruf: installationsmedium_e2e.sh ABBILD.qcow2}")
ORDNER=$(dirname "$ABBILD")
ARBEIT=$(mktemp -d)
qemu=""
# shellcheck disable=SC2317,SC2329  # läuft über trap
aufraeumen() {
    [[ -n "$qemu" ]] && kill "$qemu" 2>/dev/null
    rm -rf "$ARBEIT"
}
trap aufraeumen EXIT

qemu-img create -q -f qcow2 -b "$ABBILD" -F qcow2 "$ARBEIT/kopie.qcow2"
# Antworten statt Tastatur: Zufallspasswort, keine Domain. Andere Netzwerkkarte und anderer
# Festplattenanschluss als beim Bau – so wie nachher in VirtualBox.
qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 4096 \
    -drive file="$ARBEIT/kopie.qcow2",if=none,id=platte,format=qcow2 \
    -device ide-hd,drive=platte \
    -nic user,model=e1000,hostfwd=tcp:127.0.0.1:8080-:80 \
    -smbios "type=11,value=io.systemd.credential:bintafeln.passwort=$(openssl rand -hex 12)" \
    -smbios "type=11,value=io.systemd.credential:bintafeln.domain=" \
    -display none -vga std -monitor "unix:$ARBEIT/monitor,server,nowait" &
qemu=$!

for (( i = 0; i < 160; i++ )); do
    kill -0 "$qemu" 2>/dev/null || { echo "Die VM ist abgestürzt." >&2; exit 1; }
    # Die Einrichtungsseite nennt das Feld für den Namen der Tafel
    if seite=$(curl -fsSL --max-time 10 http://127.0.0.1:8080/ 2>/dev/null) && grep -qi 'tafel' <<< "$seite"; then
        echo "bintafeln antwortet nach etwa $(( i * 15 / 60 )) Minuten."
        exit 0
    fi
    sleep 15
done
echo "screendump $ORDNER/erster-start.ppm" | socat - "UNIX-CONNECT:$ARBEIT/monitor" > /dev/null || true
echo "bintafeln antwortet nach 40 Minuten nicht, siehe erster-start.ppm." >&2
exit 1
