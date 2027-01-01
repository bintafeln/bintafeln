#!/usr/bin/env bash
# Erster Start nach der Installation vom USB-Stick oder aus dem VM-Abbild (ADR 0296).
#
# Fragt nach der Domain (im VM-Abbild auch nach dem Passwort) und ruft dann das gewöhnliche
# installieren.sh auf – dieselbe Installation wie mit der einen Zeile aus der README. Klappt
# etwas nicht, versucht es der nächste Start erneut; ist alles fertig, läuft das Skript nie wieder.
set -uo pipefail

KONTO=tafel
STAND=/var/lib/bintafeln
PROTOKOLL=/var/log/bintafeln-installation.log
SKRIPT=https://raw.githubusercontent.com/bintafeln/bintafeln/main/installieren.sh
DOMAINMUSTER='^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$'

hinweis() { printf '\n==> %s\n' "$*"; }

vorgabe() {
    # Antwort, die ohne Tastatur mitgegeben wurde (siehe ImportCredential im Dienst)
    local datei="${CREDENTIALS_DIRECTORY:-/nichts}/bintafeln.$1"
    [[ -r "$datei" ]] && cat "$datei"
}

passwort_festlegen() {
    [[ -e "$STAND/vm-abbild" ]] || return 0
    ssh-keygen -A > /dev/null
    systemctl --no-block restart ssh.service
    local passwort
    if passwort=$(vorgabe passwort); then
        printf '%s:%s\n' "$KONTO" "$passwort" | chpasswd || return 1
    else
        hinweis "Passwort für diesen Rechner festlegen (Anmeldename: $KONTO)"
        echo "Beim Tippen erscheint nichts auf dem Bildschirm, das ist richtig so."
        until passwd "$KONTO"; do echo "Bitte noch einmal."; done
    fi
    rm -f "$STAND/vm-abbild"
}

domain_erfragen() {
    # Ergebnis in DOMAIN; ohne Antwort geht es nach drei Minuten ohne Domain weiter
    DOMAIN=""
    [[ -e /opt/bintafeln/.env ]] && return 0
    if DOMAIN=$(vorgabe domain); then return 0; fi
    hinweis "Hat diese Installation eine eigene Internetadresse (Domain)?"
    echo "Zum Ausprobieren im eigenen Netz: einfach Enter drücken."
    echo "Für echte Kundendaten ist eine Domain nötig (https); sie muss schon hierher zeigen."
    while true; do
        read -r -t 180 -p "Domain, z. B. tafel.example.org [keine]: " DOMAIN || { DOMAIN=""; echo; }
        DOMAIN=${DOMAIN,,}
        DOMAIN=${DOMAIN// /}
        [[ -z "$DOMAIN" || "$DOMAIN" =~ $DOMAINMUSTER ]] && return 0
        echo "Das ist keine gültige Domain (ohne https:// und ohne Schrägstrich eingeben)."
    done
}

internet_abwarten() {
    local i
    for (( i = 0; i < 24; i++ )); do
        curl -fsS --max-time 10 -o /dev/null "$SKRIPT" 2>/dev/null && return 0
        (( i == 0 )) && hinweis "Warte auf die Internetverbindung (Netzwerkkabel eingesteckt?)"
        sleep 5
    done
    echo "Keine Verbindung zu GitHub. Bitte Netzwerkkabel bzw. WLAN und Router prüfen."
    return 1
}

installieren() {
    internet_abwarten || return 1
    local skript
    skript=$(mktemp) || return 1
    curl -fsSL "$SKRIPT" -o "$skript" || { rm -f "$skript"; return 1; }
    # SUDO_USER: Der Ordner /opt/bintafeln gehört danach dem Konto, wie bei "… | sudo bash"
    local umgebung=(SUDO_USER="$KONTO" BINTAFELN_JA=1)
    # Nur mitgeben, wenn es eine gibt: Eine leere Angabe ginge bei Docker Compose der .env vor
    [[ -n "$DOMAIN" ]] && umgebung+=(BINTAFELN_DOMAIN="$DOMAIN")
    env "${umgebung[@]}" bash "$skript" 2>&1 \
        | tee -a "$PROTOKOLL"
    local ergebnis=${PIPESTATUS[0]}
    rm -f "$skript"
    (( ergebnis == 0 )) || return 1
    [[ "$(docker inspect --format '{{.State.Health.Status}}' \
        "$(cd /opt/bintafeln && docker compose ps -q app)" 2>/dev/null)" == healthy ]]
}

adresse_anzeigen() {
    # Über der Anmeldung am Bildschirm steht künftig immer die aktuelle Adresse
    local domain karte
    domain=$(sed -n 's/^BINTAFELN_DOMAIN=//p' /opt/bintafeln/.env | tail -n 1)
    karte=$(ip route show default | awk '{ for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit } }')
    # bintafeln.local nur auf der echten Netzwerkkarte bekannt geben, nicht in den Docker-Netzen
    sed -i "s/^#\?allow-interfaces=.*/allow-interfaces=$karte/" /etc/avahi/avahi-daemon.conf
    systemctl --no-block restart avahi-daemon.service
    mkdir -p /etc/issue.d
    if [[ -n "$domain" ]]; then
        printf 'bintafeln im Browser öffnen:  https://%s\n\n' "$domain"
    else
        printf 'bintafeln im Browser öffnen:  http://\\4{%s}\n\n' "$karte"
    fi > /etc/issue.d/bintafeln.issue
    # Im Fenster von VirtualBox ist die Maus gefangen; wie man herauskommt, weiß sonst niemand
    if [[ "$(systemd-detect-virt)" == oracle ]]; then
        printf 'Maus gefangen? Die Tasten drücken, die unten rechts am Fenster stehen.\nDieses Fenster danach einfach minimieren.\n\n' \
            >> /etc/issue.d/bintafeln.issue
    fi
}

main() {
    mkdir -p "$STAND"
    clear 2>/dev/null || true
    echo "bintafeln wird eingerichtet"
    echo "==========================="
    passwort_festlegen || return 1
    domain_erfragen
    hinweis "Jetzt geht es von selbst weiter. Das dauert etwa 10 bis 30 Minuten."
    local versuch
    for versuch in 1 2 3; do
        if installieren; then
            adresse_anzeigen
            touch "$STAND/fertig"
            return 0
        fi
        (( versuch == 3 )) && break
        hinweis "Das hat nicht geklappt. Nächster Versuch in einer Minute (sofort: Enter drücken)."
        read -r -t 60 || true
    done
    hinweis "bintafeln ließ sich nicht einrichten."
    echo "Bitte den Rechner neu starten, dann wird es erneut versucht."
    echo "Was passiert ist, steht in $PROTOKOLL."
    return 1
}

main "$@"
