#!/usr/bin/env bash
# Baut aus dem Installationsmedium die fertigen Abbilder für virtuelle Maschinen (ADR 0295):
#
#   installationsmedium/vm_bauen.sh bintafeln-installation.iso [ZIELORDNER]
#
#   bintafeln-vm.ova      VirtualBox, VMware (Doppelklick)
#   bintafeln-vm.qcow2    Proxmox, andere mit KVM
#   bintafeln-vm.vhdx     Hyper-V (Generation 1)
#
# Die Installation läuft dafür einmal unbeaufsichtigt in QEMU. bintafeln selbst ist noch nicht
# darin: Es kommt beim ersten Start in der neuesten Version, mit eigenen Schlüsseln je VM.
# Braucht qemu-system-x86, qemu-utils, xorriso, cpio, socat und Zugriff auf /dev/kvm.
set -euo pipefail

ISO=${1:?Aufruf: vm_bauen.sh ABBILD.iso [ZIELORDNER]}
ZIEL=${2:-dist}
PLATTE_GB=40
HIER=$(cd "$(dirname "$0")" && pwd)

fehler() { printf 'FEHLER: %s\n' "$*" >&2; exit 1; }

mkdir -p "$ZIEL"
ZIEL=$(cd "$ZIEL" && pwd)
ARBEIT=$(mktemp -d)
trap 'rm -rf "$ARBEIT"' EXIT

echo "==> Startsystem mit allen Antworten vorbereiten"
xorriso -osirrox on -indev "$ISO" -extract /install.amd/vmlinuz "$ARBEIT/vmlinuz" \
    -extract /install.amd/initrd.gz "$ARBEIT/initrd.gz" 2> /dev/null || fehler "$ISO nicht lesbar."
chmod u+w "$ARBEIT/initrd.gz"
# Nur hier, auf der leeren Platte der VM, wird ohne Nachfrage geschrieben
{
    grep -v 'preseed/late_command' "$HIER/preseed.cfg"
    cat <<'ENDE'
d-i partman-auto/method string regular
d-i partman-auto/disk string /dev/vda
d-i partman-partitioning/confirm_write_new_label boolean true
d-i partman/choose_partition select finish
d-i partman/confirm boolean true
d-i partman/confirm_nooverwrite boolean true
d-i grub-installer/bootdev string /dev/vda
# gesperrt, bis der erste Start nach dem Passwort fragt
d-i passwd/user-password-crypted password !
d-i preseed/late_command string sh /cdrom/bintafeln/einrichten.sh vm
d-i finish-install/reboot_in_progress note
d-i debian-installer/exit/poweroff boolean true
ENDE
} > "$ARBEIT/preseed.cfg"
( cd "$ARBEIT" && echo preseed.cfg | cpio --quiet -o -H newc | gzip -9n ) >> "$ARBEIT/initrd.gz"

echo "==> Debian in der VM installieren (etwa 5 bis 15 Minuten)"
platte="$ARBEIT/platte.qcow2"
qemu-img create -q -f qcow2 "$platte" "${PLATTE_GB}G"
timeout 3600 qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 2048 \
    -drive file="$platte",if=virtio,format=qcow2,discard=unmap \
    -cdrom "$ISO" -nic user,model=virtio-net-pci \
    -kernel "$ARBEIT/vmlinuz" -initrd "$ARBEIT/initrd.gz" \
    -append "auto=true priority=critical net.ifnames=0 --- net.ifnames=0 quiet" \
    -display none -vga std -monitor "unix:$ARBEIT/monitor,server,nowait" -no-reboot &
qemu=$!
# Bleibt der Installer an einer Frage hängen, zeigt das letzte Bild, an welcher
while kill -0 "$qemu" 2>/dev/null; do
    sleep 20
    echo "screendump $ZIEL/vm-bau.ppm" | socat - "UNIX-CONNECT:$ARBEIT/monitor" > /dev/null 2>&1 || true
done
wait "$qemu" || fehler "Installation in der VM nicht beendet, siehe $ZIEL/vm-bau.ppm"
rm -f "$ZIEL/vm-bau.ppm"

echo "==> Abbilder schreiben"
qemu-img convert -c -O qcow2 "$platte" "$ZIEL/bintafeln-vm.qcow2"
qemu-img convert -O vhdx -o subformat=dynamic "$platte" "$ZIEL/bintafeln-vm.vhdx"
qemu-img convert -O vmdk -o subformat=streamOptimized "$platte" "$ARBEIT/bintafeln-vm-disk1.vmdk"
groesse=$(stat -c %s "$ARBEIT/bintafeln-vm-disk1.vmdk")
sed -e "s/@GROESSE@/$groesse/" -e "s/@PLATTE@/$(( PLATTE_GB * 1024 * 1024 * 1024 ))/" \
    "$HIER/vm.ovf" > "$ARBEIT/bintafeln-vm.ovf"
tar --format=ustar -C "$ARBEIT" -cf "$ZIEL/bintafeln-vm.ova" bintafeln-vm.ovf bintafeln-vm-disk1.vmdk
ls -lh "$ZIEL"
