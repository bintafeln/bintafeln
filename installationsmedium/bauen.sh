#!/usr/bin/env bash
# Baut das Installationsmedium für den USB-Stick (ADR 0296): das amtliche Debian-Abbild
# „netinst“, ergänzt um unsere Antwortdatei und den ersten Start von bintafeln.
#
#   installationsmedium/bauen.sh [ZIELORDNER]      (Vorgabe: dist)
#
# Braucht curl, xorriso, cpio, gzip. Neue Debian-Version: DEBIAN und PRUEFSUMME anpassen
# (https://cdimage.debian.org/debian-cd/current/amd64/iso-cd/SHA256SUMS).
set -euo pipefail

DEBIAN=13.8.0
PRUEFSUMME=3770c7a54890f7574a68a8b402e553806a81d6bccfb379554caad3a9a857931e
DATEI="debian-$DEBIAN-amd64-netinst.iso"

HIER=$(cd "$(dirname "$0")" && pwd)
ZIEL=${1:-dist}

fehler() { printf 'FEHLER: %s\n' "$*" >&2; exit 1; }

for programm in curl xorriso cpio gzip sha256sum; do
    command -v "$programm" > /dev/null || fehler "$programm fehlt (apt install curl xorriso cpio gzip)."
done

mkdir -p "$ZIEL"
ZIEL=$(cd "$ZIEL" && pwd)
ARBEIT=$(mktemp -d)
trap 'rm -rf "$ARBEIT"' EXIT

echo "==> $DATEI holen"
if ! echo "$PRUEFSUMME  $ZIEL/$DATEI" | sha256sum --check --status 2>/dev/null; then
    # Sobald Debian eine neuere Version hat, zieht die alte ins Archiv um
    curl -fL --retry 3 -o "$ZIEL/$DATEI" "https://cdimage.debian.org/debian-cd/$DEBIAN/amd64/iso-cd/$DATEI" \
        || curl -fL --retry 3 -o "$ZIEL/$DATEI" "https://cdimage.debian.org/cdimage/archive/$DEBIAN/amd64/iso-cd/$DATEI"
    echo "$PRUEFSUMME  $ZIEL/$DATEI" | sha256sum --check --quiet || fehler "Prüfsumme von $DATEI stimmt nicht."
fi

echo "==> Inhalt anpassen"
mkdir -p "$ARBEIT/iso"
GEAENDERT=(install.amd/initrd.gz install.amd/gtk/initrd.gz boot/grub/grub.cfg isolinux/gtk.cfg)
entnehmen=()
for datei in "${GEAENDERT[@]}" md5sum.txt; do
    mkdir -p "$ARBEIT/iso/$(dirname "$datei")"
    entnehmen+=(-extract "/$datei" "$ARBEIT/iso/$datei")
done
xorriso -osirrox on -indev "$ZIEL/$DATEI" "${entnehmen[@]}" 2> "$ARBEIT/xorriso.log" \
    || { cat "$ARBEIT/xorriso.log" >&2; fehler "Abbild nicht lesbar."; }
chmod -R u+w "$ARBEIT/iso"

# Antwortdatei in beide Startsysteme (Text und Grafik): Ein angehängtes cpio-Archiv gilt zusätzlich
cp "$HIER/preseed.cfg" "$ARBEIT/preseed.cfg"
( cd "$ARBEIT" && echo preseed.cfg | cpio --quiet -o -H newc | gzip -9n ) > "$ARBEIT/antworten.gz"
cat "$ARBEIT/antworten.gz" >> "$ARBEIT/iso/install.amd/initrd.gz"
cat "$ARBEIT/antworten.gz" >> "$ARBEIT/iso/install.amd/gtk/initrd.gz"

# Der vorausgewählte Menüpunkt heißt nach uns (UEFI: grub, ältere Rechner: isolinux)
sed -i "s/Graphical install'/bintafeln installieren'/" "$ARBEIT/iso/boot/grub/grub.cfg"
sed -i 's/Graphical install$/bintafeln installieren/' "$ARBEIT/iso/isolinux/gtk.cfg"
for datei in boot/grub/grub.cfg isolinux/gtk.cfg; do
    grep -q 'bintafeln installieren' "$ARBEIT/iso/$datei" \
        || fehler "Startmenü $datei sieht anders aus als erwartet – hat Debian es geändert?"
done

mkdir -p "$ARBEIT/iso/bintafeln"
install -m 755 "$HIER"/medium/*.sh "$ARBEIT/iso/bintafeln/"
install -m 644 "$HIER"/medium/*.service "$ARBEIT/iso/bintafeln/"

# Prüfsummen auf dem Medium nachführen („Integrität des Mediums prüfen“ im Installer)
for datei in "${GEAENDERT[@]}"; do
    summe=$(md5sum "$ARBEIT/iso/$datei" | cut -d' ' -f1)
    sed -i "s|^[0-9a-f]*  \./$datei\$|$summe  ./$datei|" "$ARBEIT/iso/md5sum.txt"
done

echo "==> Abbild schreiben"
ausgabe="$ZIEL/bintafeln-installation.iso"
rm -f "$ausgabe"
ersetzen=(-map "$ARBEIT/iso/bintafeln" /bintafeln)
for datei in "${GEAENDERT[@]}" md5sum.txt; do
    ersetzen+=(-map "$ARBEIT/iso/$datei" "/$datei")
done
xorriso -indev "$ZIEL/$DATEI" -outdev "$ausgabe" -overwrite on "${ersetzen[@]}" \
    -boot_image any replay 2> "$ARBEIT/xorriso.log" \
    || { cat "$ARBEIT/xorriso.log" >&2; fehler "Abbild nicht geschrieben."; }

# Muss auf alten (BIOS) und neuen Rechnern (UEFI) starten
start=$(xorriso -indev "$ausgabe" -report_el_torito plain 2>/dev/null)
for art in BIOS UEFI; do
    grep -q "$art" <<< "$start" || fehler "Das Abbild startet nicht auf Rechnern mit $art."
done
echo "Fertig: $ausgabe"
