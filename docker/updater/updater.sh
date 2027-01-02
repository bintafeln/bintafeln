#!/bin/sh
# Dienst "updater" von bintafeln (ADR 0043): Update aus der Oberfläche.
#
#   updater dienst    Standard: Versionen abrufen, Aufträge aus bintafeln annehmen
#   updater lauf      (intern) ein Update ausführen; läuft in einem eigenen Container
#
# bintafeln selbst bekommt keinen Zugriff auf Docker. Es legt nur die Datei auftrag.txt mit der
# gewünschten Version in den gemeinsamen Ordner /betrieb. Dieser Dienst prüft die Version (nur
# vorhandene Versions-Tags) und startet dafür einen eigenen Container, der im Projektordner
# "./betrieb update VERSION" ausführt (mit Sicherung vorher). Der eigene Container ist nötig,
# weil das Update auch diesen Dienst neu startet.
#
# git (Versionen abrufen) und das Update laufen als Besitzer des Projektordners, mit dessen
# Benutzerkonto und Heimatordner vom Server (nur lesend): So gelten dieselben SSH-Schlüssel,
# bekannten Server und Zugangsdaten wie bei "./betrieb update" von Hand, und alle Dateien behalten
# ihren Besitzer.
#
# Dateien in /betrieb (Schlüssel=Wert, liest bintafeln):
#   lebenszeichen.txt  zeit=…                    alle 5 Sekunden
#   versionen.txt      installiert, abgerufen, erfolgreich, fehler, je Version eine Zeile
#                      version=NAME|DATUM|ÄNDERUNGEN, dazu stufe=NAME|STUFE und
#                      sicherheit=VERSION|TEXT (ADR 0084)
#   status.txt         zustand (laeuft|ok|fehler), version, beginn, ende, meldung
#   protokoll.txt      Ausgabe des letzten Updates
#   auftrag.txt        von bintafeln: version=…, von=…
#   abrufen.txt        von bintafeln: sofort nach neuen Versionen suchen
#   dienst_auftrag.txt von bintafeln: dienst=bank, aktion=an|aus, von=… (Zusatzdienst schalten);
#                      beim Sicherungsschlüssel dazu wert=ÖFFENTLICHER SCHLÜSSEL (ADR 0297)
#   dienst_status.txt  zustand (laeuft|ok|fehler), dienst, aktion, beginn, ende, meldung
#   dienst_protokoll.txt Ausgabe des letzten Schaltens
#   spiegel_tag.txt    Tag des letzten nächtlichen Einlesens der Notfall-Kopie (ADR 0270)
#   spiegel_protokoll.txt Ausgabe des letzten Einlesens
set -eu

PROJEKT=/projekt
BETRIEB=/betrieb
VERSIONSMUSTER='^[0-9]{4}\.[0-9]{1,2}\.[0-9]+$'
ABRUF_ALLE=600
# git im Projektordner, der einem anderen Benutzer gehört
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0='*'

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') $*"
}

zeit() {
    date '+%Y-%m-%dT%H:%M:%S%z'
}

# schreiben DATEI: stdin vollständig ersetzen (erst schreiben, dann umbenennen)
# In den Ordner schreibt auch bintafeln selbst. Deshalb nie einer vorhandenen Datei oder einer
# Verknüpfung folgen: erst entfernen, dann nur neu anlegen (set -C), dann umbenennen.
schreiben() {
    tmp="$BETRIEB/.$1.tmp"
    rm -f "$tmp"
    ( set -C; cat > "$tmp" ) || return 1
    chmod 644 "$tmp"
    mv -f "$tmp" "$BETRIEB/$1"
}

# Die Datei dem Besitzer des Projektordners geben: Der Lauf arbeitet als dieser Benutzer und könnte
# eine von root geschriebene in $BETRIEB (Modus 1777) sonst nicht ersetzen.
uebergeben() {
    chown "$(stat -c %u:%g "$PROJEKT")" "$BETRIEB/$1"
}

status_setzen() {
    {
        echo "zustand=$1"
        echo "version=$2"
        echo "beginn=$3"
        echo "ende=$4"
        echo "meldung=$5"
    } | schreiben status.txt
}

status_wert() {
    sed -n "s/^$1=//p" "$BETRIEB/status.txt" 2>/dev/null | head -n 1
}

# Angaben über den eigenen Container (Docker vergibt den Namen des Rechners = Container-ID)
eigenes() {
    docker inspect -f "$1" "$(hostname)"
}

# Titel der Änderungen in BEREICH (Pull-Request-Titel aus Merge-Commits), getrennt durch Tab
# Stichpunkte („- …“, eingerückte Folgezeilen gehören dazu) aus den Beschreibungen der Commits
stichpunkte() {
    git -C "$PROJEKT" log --no-merges --reverse --format='%b' "$@" 2>/dev/null \
        | awk '/^- / { if (p != "") print p; p = substr($0, 3); next }
               /^  +[^ ]/ && p != "" { sub(/^ +/, ""); p = p " " $0; next }
               { if (p != "") print p; p = "" }
               END { if (p != "") print p }' | head -n 20
}

# Änderungen einer Version: je Pull Request der Titel, darunter seine Stichpunkte mit „· “
# (die Update-Seite zeigt sie eingerückt). Tab trennt die Einträge, „|“ ist Feldtrenner.
aenderungen() {
    git -C "$PROJEKT" log --first-parent --format='%H' "$1" 2>/dev/null | head -n 15 \
        | while read -r commit; do
            titel=$(git -C "$PROJEKT" log -1 --format='%s' "$commit")
            case "$titel" in
                "Merge pull request"*)
                    titel=$(git -C "$PROJEKT" log -1 --format='%b' "$commit" | sed -n '/./{p;q}')
                    details=$(stichpunkte "$commit^1..$commit^2")
                    ;;
                *)
                    details=$(stichpunkte -1 "$commit")
                    ;;
            esac
            [ -n "$titel" ] && printf '%s\t' "$(printf '%s' "$titel" | tr '|' '/')"
            printf '%s\n' "$details" | while IFS= read -r zeile; do
                [ -n "$zeile" ] && printf '· %s\t' "$(printf '%s' "$zeile" | tr '|\t' '/ ')"
            done
        done
}

# Heimatordner des Besitzers laut /etc/passwd des Servers (eingebunden als /host-passwd)
heimatordner() {
    awk -F: -v u="$1" '$3 == u { print $6; exit }' /host-passwd 2>/dev/null
}

# Nach "sudo ./betrieb …" gehören .env (nur für ihren Besitzer lesbar), VERSION, Dateien in .git und
# was git neu geholt hat root, der Projektordner aber dem Benutzer. Dann könnte der Besitzer des
# Ordners weder Updates holen noch Docker Compose aufrufen. Anderes im Ordner (z. B. die
# Sicherungen) bleibt, wie es ist.
besitz_richten() {
    eigner=$(stat -c %u:%g "$PROJEKT")
    [ "${eigner%%:*}" != 0 ] || return 0
    for pfad in "$PROJEKT/.env" "$PROJEKT/VERSION" "$PROJEKT/.git"; do
        if [ -e "$pfad" ]; then find "$pfad" -user 0 -exec chown -h "$eigner" {} +; fi
    done
    git -C "$PROJEKT" ls-tree -r -t -z --name-only HEAD \
        | (cd "$PROJEKT" && xargs -0 stat -c '%u %n' 2>/dev/null) | sed -n 's/^0 //p' \
        | while IFS= read -r pfad; do chown -h "$eigner" "$PROJEKT/$pfad"; done
}

# als_besitzer [docker-run-Optionen …] -- BEFEHL …: im Projektordner als dessen Besitzer
als_besitzer() {
    besitz_richten || log "Besitzer der Dateien im Projektordner ließen sich nicht anpassen."
    uid=$(stat -c %u "$PROJEKT")
    gid=$(stat -c %g "$PROJEKT")
    host_pfad=$(eigenes '{{range .Mounts}}{{if eq .Destination "/projekt"}}{{.Source}}{{end}}{{end}}')
    heim=$(heimatordner "$uid")
    set -- --user "$uid:$gid" --group-add "$(stat -c %g /var/run/docker.sock)" \
        -v /etc/passwd:/etc/passwd:ro -v /etc/group:/etc/group:ro \
        -v /var/run/docker.sock:/var/run/docker.sock \
        -v "$host_pfad:$host_pfad" -w "$host_pfad" \
        -e DOCKER_CONFIG=/tmp/docker -e "HOME=${heim:-/tmp}" \
        -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*' "$@"
    if [ -n "$heim" ] && [ "$heim" != / ]; then
        set -- -v "$heim:$heim:ro" "$@"
    fi
    docker run "$@"
}

# Stufe einer Version (ADR 0084): steht als „stufe=…“ im annotierten Tag (version.yml)
stufe() {
    [ "$(git -C "$PROJEKT" cat-file -t "refs/tags/$1" 2>/dev/null)" = tag ] || return 0
    git -C "$PROJEKT" tag --list --format='%(contents)' "$1" \
        | sed -n 's/^stufe=\([a-z]*\)$/\1/p' | head -n 1
}

# Sicherheitshinweise aus docs/sicherheitshinweise.txt auf main (auch für alte Versionen):
# Zeilen „VERSION Text“ = Versionen vor VERSION sind betroffen
sicherheitshinweise() {
    git -C "$PROJEKT" show origin/main:docs/sicherheitshinweise.txt 2>/dev/null \
        | grep -E '^[0-9]{4}\.[0-9]{1,2}\.[0-9]+ ' | head -n 20 \
        | while read -r v text; do
            echo "sicherheit=$v|$(printf '%s' "$text" | tr '|' '/')"
        done
}

versionen_abrufen() {
    fehler=""
    # Zeitpunkt des letzten gelungenen Abrufs; bleibt bei einem Fehler stehen
    erfolgreich=$(sed -n 's/^erfolgreich=//p' "$BETRIEB/versionen.txt" 2>/dev/null | head -n 1)
    if ! ausgabe=$(als_besitzer --rm --entrypoint git "$(eigenes '{{.Config.Image}}')" \
        fetch --quiet --tags --force origin 2>&1); then
        fehler="Neue Versionen konnten nicht abgerufen werden: $(echo "$ausgabe" | head -n 1)"
        log "$fehler"
    else
        erfolgreich=$(zeit)
    fi
    installiert=$(cat "$PROJEKT/VERSION" 2>/dev/null || true)
    {
        echo "abgerufen=$(zeit)"
        echo "erfolgreich=$erfolgreich"
        echo "installiert=$installiert"
        echo "fehler=$fehler"
        vorher=""
        for v in $(git -C "$PROJEKT" tag --list | grep -E "$VERSIONSMUSTER" | sort -V | tail -n 20); do
            datum=$(git -C "$PROJEKT" log -1 --format=%cs "$v")
            if [ -n "$vorher" ]; then bereich="$vorher..$v"; else bereich="$v"; fi
            echo "version=$v|$datum|$(aenderungen "$bereich")"
            s=$(stufe "$v")
            if [ -n "$s" ]; then echo "stufe=$v|$s"; fi
            vorher="$v"
        done
        sicherheitshinweise
    } | schreiben versionen.txt
}

lauf_name() {
    echo "$(eigenes '{{index .Config.Labels "com.docker.compose.project"}}')-update"
}

lauf_aktiv() {
    [ "$(docker inspect -f '{{.State.Running}}' "$(lauf_name)" 2>/dev/null)" = true ]
}

# Ein Update in einem eigenen Container starten: Projektordner unter demselben Pfad wie auf dem
# Server, damit docker compose dort alle Pfade so auflöst wie bei "./betrieb update" von Hand.
update_starten() {
    version="$1"
    volume=$(eigenes '{{range .Mounts}}{{if eq .Destination "/betrieb"}}{{.Name}}{{end}}{{end}}')
    image=$(eigenes '{{.Config.Image}}')
    docker rm -f "$(lauf_name)" > /dev/null 2>&1 || true
    status_setzen laeuft "$version" "$(zeit)" "" "Update auf $version läuft …"
    uebergeben status.txt
    rm -f "$BETRIEB/protokoll.txt"  # schreibt der Lauf als Besitzer neu
    als_besitzer -d --name "$(lauf_name)" -v "$volume:/betrieb" \
        -e "ZIEL_VERSION=$version" -e "BEGINN=$(zeit)" \
        "$image" lauf > /dev/null
    log "Update auf $version gestartet."
}

auftrag_annehmen() {
    datei="$BETRIEB/auftrag.txt"
    [ -f "$datei" ] || return 0
    version=$(sed -n 's/^version=//p' "$datei" | head -n 1)
    von=$(sed -n 's/^von=//p' "$datei" | head -n 1)
    rm -f "$datei"
    if lauf_aktiv; then
        log "Auftrag für $version verworfen: Es läuft schon ein Update."
        return 0
    fi
    if ! echo "$version" | grep -Eq "$VERSIONSMUSTER"; then
        # sieht nicht wie eine Version aus: die Angabe nicht in den Stand schreiben
        status_setzen fehler "" "$(zeit)" "$(zeit)" "Die angeforderte Version gibt es nicht."
        return 0
    fi
    if ! git -C "$PROJEKT" rev-parse --quiet --verify "refs/tags/$version" > /dev/null; then
        status_setzen fehler "$version" "$(zeit)" "$(zeit)" "Die Version $version gibt es nicht."
        return 0
    fi
    log "Update auf $version angefordert von $von."
    update_starten "$version"
}

# Zusatzdienste, die sich aus bintafeln ein- und ausschalten lassen. Der Auftrag nennt nur einen
# dieser Namen und „an“ oder „aus“; ausgeführt wird der feste Befehl ./betrieb NAME [aus].
# „spiegel“ ist kein Dienst, sondern die Notfall-Kopie (ADR 0270): an = wieder Kopie
# (./betrieb spiegel an), aus = zur echten Installation machen (./betrieb spiegel aus).
# „schluessel“ trägt den öffentlichen Sicherungsschlüssel ein (ADR 0297), nur solange keiner
# eingetragen ist (./betrieb schluessel age1…); nur hier zählt die Angabe „wert“.
ZUSATZDIENSTE="bank spiegel schluessel"
SCHLUESSELMUSTER='^age1[02-9ac-hj-np-z]{58}$'

dienst_status() {
    {
        echo "zustand=$1"
        echo "dienst=$2"
        echo "aktion=$3"
        echo "beginn=$4"
        echo "ende=$5"
        echo "meldung=$6"
    } | schreiben dienst_status.txt
}

schalt_name() {
    echo "$(eigenes '{{index .Config.Labels "com.docker.compose.project"}}')-dienst"
}

schalten_aktiv() {
    [ -n "$(docker ps -q -f "name=^$(schalt_name)$")" ]
}

dienst_auftrag_annehmen() {
    datei="$BETRIEB/dienst_auftrag.txt"
    [ -f "$datei" ] || return 0
    name=$(sed -n 's/^dienst=//p' "$datei" | head -n 1)
    aktion=$(sed -n 's/^aktion=//p' "$datei" | head -n 1)
    von=$(sed -n 's/^von=//p' "$datei" | head -n 1)
    wert=$(sed -n 's/^wert=//p' "$datei" | head -n 1)
    rm -f "$datei"
    erlaubt=""
    for d in $ZUSATZDIENSTE; do [ "$d" = "$name" ] && erlaubt=1; done
    if [ "$name" = schluessel ]; then
        if [ "$aktion" != an ] || ! echo "$wert" | grep -Eq "$SCHLUESSELMUSTER"; then erlaubt=""; fi
    else
        wert=""
    fi
    if [ -z "$erlaubt" ] || { [ "$aktion" != an ] && [ "$aktion" != aus ]; }; then
        # unbekannter Auftrag: die Angaben nicht in den Stand schreiben
        dienst_status fehler "" "" "$(zeit)" "$(zeit)" "Diesen Auftrag gibt es nicht."
        return 0
    fi
    if lauf_aktiv || schalten_aktiv; then
        dienst_status fehler "$name" "$aktion" "$(zeit)" "$(zeit)" \
            "Gerade läuft ein Update oder ein anderer Auftrag. Bitte später noch einmal."
        return 0
    fi
    volume=$(eigenes '{{range .Mounts}}{{if eq .Destination "/betrieb"}}{{.Name}}{{end}}{{end}}')
    image=$(eigenes '{{.Config.Image}}')
    docker rm -f "$(schalt_name)" > /dev/null 2>&1 || true
    dienst_status laeuft "$name" "$aktion" "$(zeit)" "" "Der Dienst wird geschaltet …"
    uebergeben dienst_status.txt
    rm -f "$BETRIEB/dienst_protokoll.txt"  # schreibt der Lauf als Besitzer neu
    als_besitzer -d --name "$(schalt_name)" -v "$volume:/betrieb" \
        -e "SCHALT_DIENST=$name" -e "SCHALT_AKTION=$aktion" -e "SCHALT_WERT=$wert" -e "BEGINN=$(zeit)" \
        "$image" schalten > /dev/null
    log "Dienst $name: $aktion, angefordert von $von."
}

# Läuft im eigenen Container im Projektordner (wie das Update): ./betrieb bank [aus]
schalten() {
    if [ "$SCHALT_AKTION" = aus ]; then set -- "$SCHALT_DIENST" aus; else set -- "$SCHALT_DIENST"; fi
    if [ "$SCHALT_DIENST" = spiegel ]; then set -- spiegel "$SCHALT_AKTION"; fi
    if [ "$SCHALT_DIENST" = schluessel ]; then set -- schluessel "$SCHALT_WERT"; fi
    if BINTAFELN_JA=1 ./betrieb "$@" > /betrieb/dienst_protokoll.txt 2>&1; then
        dienst_status ok "$SCHALT_DIENST" "$SCHALT_AKTION" "$BEGINN" "$(zeit)" "Erledigt."
    else
        dienst_status fehler "$SCHALT_DIENST" "$SCHALT_AKTION" "$BEGINN" "$(zeit)" \
            "Das hat nicht geklappt. Details im Protokoll."
    fi
}

# --- Notfall-Kopie (ADR 0270): jede Nacht die neueste angekommene Sicherung einlesen ----------
spiegel_name() {
    echo "$(eigenes '{{index .Config.Labels "com.docker.compose.project"}}')-spiegel"
}

spiegel_aktiv() {
    [ -n "$(docker ps -q -f "name=^$(spiegel_name)$")" ]
}

# Einmal am Tag ab der eingestellten Uhrzeit; der Tag steht in spiegel_tag.txt
spiegel_faellig() {
    [ "${SPIEGEL:-false}" = true ] || return 1
    [ "$(date +%H%M)" -ge "$(echo "${SPIEGEL_UHRZEIT:-04:00}" | tr -d ':')" ] || return 1
    [ "$(cat "$BETRIEB/spiegel_tag.txt" 2>/dev/null || true)" != "$(date +%F)" ]
}

spiegel_starten() {
    spiegel_faellig || return 0
    if lauf_aktiv || schalten_aktiv || spiegel_aktiv; then return 0; fi
    date +%F | schreiben spiegel_tag.txt
    volume=$(eigenes '{{range .Mounts}}{{if eq .Destination "/betrieb"}}{{.Name}}{{end}}{{end}}')
    image=$(eigenes '{{.Config.Image}}')
    docker rm -f "$(spiegel_name)" > /dev/null 2>&1 || true
    rm -f "$BETRIEB/spiegel_protokoll.txt"  # schreibt der Lauf als Besitzer neu
    # Der Lauf sieht nur den Projektordner und den Heimatordner des Besitzers. Liegen der Ordner
    # mit den angekommenen Sicherungen oder die Schlüsseldatei woanders, kommen sie eigens dazu.
    # --mount (nicht -v): ein fehlender Pfad wird so nicht stillschweigend als Ordner angelegt.
    set --
    case "${SPIEGEL_ORDNER:-}" in
        /*) set -- "$@" --mount "type=bind,source=$SPIEGEL_ORDNER,target=$SPIEGEL_ORDNER" ;;
    esac
    case "${SPIEGEL_SCHLUESSEL:-}" in
        /*) set -- "$@" --mount "type=bind,source=$SPIEGEL_SCHLUESSEL,target=$SPIEGEL_SCHLUESSEL,readonly" ;;
    esac
    if als_besitzer -d --name "$(spiegel_name)" -v "$volume:/betrieb" "$@" "$image" spiegel \
        > /dev/null 2> "$BETRIEB/spiegel_start.txt"; then
        log "Notfall-Kopie: Einlesen der neuesten Sicherung gestartet."
    else
        log "Notfall-Kopie: Der Lauf konnte nicht starten: $(tr '\n' ' ' < "$BETRIEB/spiegel_start.txt")"
        cp "$BETRIEB/spiegel_start.txt" "$BETRIEB/spiegel_protokoll.txt" 2>/dev/null || true
    fi
}

# Läuft im eigenen Container im Projektordner (wie das Update)
spiegel() {
    BINTAFELN_JA=1 ./betrieb spiegel einlesen > /betrieb/spiegel_protokoll.txt 2>&1 || true
}

dienst() {
    mkdir -p "$BETRIEB"
    chmod 1777 "$BETRIEB"
    log "Dienst läuft: nimmt Updates aus bintafeln an (Einstellungen → Update)."
    # Ein Update, das bei einem Neustart des Servers abgebrochen wurde
    if [ "$(status_wert zustand)" = laeuft ] && ! lauf_aktiv; then
        status_setzen fehler "$(status_wert version)" "$(status_wert beginn)" "$(zeit)" \
            "Das Update wurde unterbrochen. Bitte erneut starten oder auf dem Server ./betrieb update ausführen."
    fi
    letzter_abruf=0
    while true; do
        echo "zeit=$(zeit)" | schreiben lebenszeichen.txt
        jetzt=$(date +%s)
        if [ -f "$BETRIEB/abrufen.txt" ] || [ $((jetzt - letzter_abruf)) -ge "$ABRUF_ALLE" ]; then
            # Auftrag erst nach dem Abruf löschen: solange er da ist, zeigt die Seite „Suche
            # läuft …“ und lädt danach das Ergebnis (sonst sähe man erst beim zweiten Klick etwas)
            versionen_abrufen || log "Versionen konnten nicht gelesen werden."
            rm -f "$BETRIEB/abrufen.txt"
            letzter_abruf=$jetzt
        fi
        auftrag_annehmen || log "Auftrag konnte nicht angenommen werden."
        dienst_auftrag_annehmen || log "Dienst-Auftrag konnte nicht angenommen werden."
        spiegel_starten || log "Notfall-Kopie: Einlesen konnte nicht gestartet werden."
        sleep 5
    done
}

# Läuft im eigenen Container im Projektordner (siehe update_starten)
lauf() {
    if BINTAFELN_JA=1 ./betrieb update "$ZIEL_VERSION" > /betrieb/protokoll.txt 2>&1; then
        status_setzen ok "$ZIEL_VERSION" "$BEGINN" "$(zeit)" "Update auf $ZIEL_VERSION abgeschlossen."
    else
        status_setzen fehler "$ZIEL_VERSION" "$BEGINN" "$(zeit)" \
            "Das Update auf $ZIEL_VERSION ist fehlgeschlagen. Details im Protokoll."
    fi
}

case "${1:-dienst}" in
    dienst) dienst ;;
    lauf) lauf ;;
    schalten) schalten ;;
    spiegel) spiegel ;;
    *) echo "Unbekannter Befehl '$1'." >&2; exit 2 ;;
esac
