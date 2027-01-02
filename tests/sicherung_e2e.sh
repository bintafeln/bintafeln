#!/usr/bin/env bash
# Ende-zu-Ende-Test für Sicherung und Wiederherstellung mit dem echten Docker-Compose-Aufbau.
# Läuft in GitHub Actions; lokal nur in einer Wegwerf-Umgebung ausführen, er überschreibt .env
# und löscht am Ende alle Container und Volumes dieses Projekts.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."

export COMPOSE_PROJECT_NAME=bintafeln-e2e
SCHLUESSELDATEI=$(mktemp)

EXTERN=/mnt/bintafeln-e2e-ziel
FERNZIEL=/mnt/bintafeln-e2e-fern
mnt_rm() { docker run --rm -v /mnt:/mnt alpine:3 rm -rf "$1" > /dev/null 2>&1 || true; }

aufraeumen() {
    docker compose down -v --remove-orphans > /dev/null 2>&1 || true
    rm -f "$SCHLUESSELDATEI"
    mnt_rm "$EXTERN"
    mnt_rm "$FERNZIEL"
}
trap aufraeumen EXIT

pruefe() { echo "PRÜFE: $1"; }
python_in_app() { docker compose exec -T app python manage.py shell -c "$1" 2> /dev/null | tail -n 1; }
# warte SEKUNDEN PYTHON: bis der Python-Ausdruck in der App "ja" ausgibt
warte() {
    local _
    for _ in $(seq 1 "$1"); do
        [[ "$(python_in_app "$2")" == ja ]] && return 0
        sleep 1
    done
    echo "Zeitüberschreitung beim Warten auf: $2"
    return 1
}
AUFTRAG="from apps.core.models import SicherungsAuftrag as A"

cp .env.example .env
sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=nur-fuer-den-test-$RANDOM$RANDOM|" .env
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=nur-fuer-den-test|" .env
sed -i "s|^HTTP_PORT=.*|HTTP_PORT=${E2E_HTTP_PORT:-8080}|; s|^HTTPS_PORT=.*|HTTPS_PORT=${E2E_HTTPS_PORT:-8443}|" .env
sed -i "s|^BINTAFELN_SICHERUNG_PFAD=.*|BINTAFELN_SICHERUNG_PFAD=./sicherungen-e2e|" .env
# Auch in der .env: Der Dienst updater startet ./betrieb ohne die Umgebung dieses Skripts
echo "COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME" >> .env
sudo_rm() { docker run --rm -v "$PWD:/w" alpine:3 rm -rf "/w/$1" 2> /dev/null || rm -rf "$1"; }
sudo_rm sicherungen-e2e

${E2E_BAUEN:-true} && docker compose build
docker compose up -d --wait

pruefe "Ohne Schlüssel meldet der Dienst 'nicht eingerichtet'"
for _ in $(seq 1 20); do [[ -f sicherungen-e2e/status.txt ]] && break; sleep 1; done
grep -q '^ergebnis=nicht_eingerichtet' sicherungen-e2e/status.txt
if ./betrieb sichern > /dev/null 2>&1; then echo "Sichern ohne Schlüssel hätte scheitern müssen"; exit 1; fi

pruefe "Im Browser erzeugten Schlüssel über den Dienst updater eintragen, erste Sicherung (ADR 0297)"
if ./betrieb schluessel 'age1falsch' > /dev/null 2>&1; then echo "Ungültiger Schlüssel angenommen"; exit 1; fi
app=$(docker compose ps -q app)
warte 60 "from apps.core import update; print('ja' if update.stand().erreichbar else 'nein')"
python_in_app "from apps.core import sicherungsschluessel as s, update; p, o = s.erzeugen(); update.dienst_schalten('schluessel', True, 'e2e', o); print(p)" \
    > "$SCHLUESSELDATEI"
# Wie nach einer Installation mit sudo: Die .env gehört root, der Ordner nicht
docker run --rm -v "$PWD:/w" alpine:3 sh -c 'chown 0:0 /w/.env /w/README.md /w/docs && chmod 600 /w/.env'
for _ in $(seq 1 120); do
    docker exec "$app" cat /app/data/betrieb/dienst_status.txt 2> /dev/null | grep -Eq '^zustand=(ok|fehler)' && break
    sleep 1
done
docker exec "$app" cat /app/data/betrieb/dienst_status.txt
docker exec "$app" cat /app/data/betrieb/dienst_protokoll.txt
docker exec "$app" grep -q '^zustand=ok' /app/data/betrieb/dienst_status.txt
grep -q '^BINTAFELN_SICHERUNG_SCHLUESSEL=age1' .env
[[ -O .env && -O README.md && -O docs ]] || { echo "Dateien von root nicht übernommen"; exit 1; }
grep -q '^ergebnis=ok' sicherungen-e2e/status.txt
name=$(find sicherungen-e2e -mindepth 1 -maxdepth 1 -type d -printf '%f\n')
docker compose run --rm --no-deps -T -v "$SCHLUESSELDATEI:/schluessel:ro" backup pruefen "$name"
[[ "$(python_in_app "from apps.core import sicherung as s; print('ja' if [x.name for x in s.staende()] == ['$name'] and len(b''.join(s.als_zip('$name'))) > 1000 else 'nein')")" == ja ]]
vorher=$(grep '^BINTAFELN_SICHERUNG_SCHLUESSEL=' .env)
if ./betrieb schluessel "${vorher#*=}" > /dev/null 2>&1; then echo "Vorhandener Schlüssel ersetzt"; exit 1; fi
sudo_rm "sicherungen-e2e/$name"

pruefe "Schlüssel auf dem Server erzeugen"
ausgabe=$(BINTAFELN_JA=1 ./betrieb schluessel)
grep '^AGE-SECRET-KEY-' <<< "$ausgabe" > "$SCHLUESSELDATEI"
grep -q '^BINTAFELN_SICHERUNG_SCHLUESSEL=age1' .env
docker compose up -d --wait

pruefe "Testdaten anlegen und sichern"
python_in_app "from apps.core.models import TafelEinstellungen as T; t=T.laden(); t.name='Vorher-Tafel'; t.save()"
docker compose exec -T app sh -c 'mkdir -p /app/data/media/oeffentlich && echo probe > /app/data/media/oeffentlich/probe.txt'
./betrieb sichern
name=$(find sicherungen-e2e -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort | tail -n 1)
echo "Sicherung: $name"
grep -q '^ergebnis=ok' sicherungen-e2e/status.txt

pruefe "Sicherung ist verschlüsselt"
head -c 21 "sicherungen-e2e/$name/datenbank.dump.age" | grep -q 'age-encryption.org/v1'
head -c 21 "sicherungen-e2e/$name/medien.tar.age" | grep -q 'age-encryption.org/v1'
head -c 21 "sicherungen-e2e/$name/einstellungen.env.age" | grep -q 'age-encryption.org/v1'
grep -q '^groesse_einstellungen=[1-9]' "sicherungen-e2e/$name/info.txt"
if grep -q 'Vorher-Tafel' "sicherungen-e2e/$name/datenbank.dump.age"; then echo "Klartext in der Sicherung"; exit 1; fi

pruefe "Die gesicherte .env lässt sich anzeigen und entspricht der echten (ADR 0295)"
[[ "$(./betrieb einstellungen "$name" --schluessel "$SCHLUESSELDATEI" 2> /dev/null)" == "$(cat .env)" ]]

pruefe "Daten verändern"
python_in_app "from apps.core.models import TafelEinstellungen as T; t=T.laden(); t.name='Nachher-Tafel'; t.save()"
docker compose exec -T app sh -c 'rm /app/data/media/oeffentlich/probe.txt && echo neu > /app/data/media/neu.txt'

pruefe "Falscher Schlüssel wird abgelehnt, ohne etwas zu verändern"
falsch=$(mktemp)
docker compose run --rm --no-deps -T backup schluessel 2> /dev/null | grep '^AGE-SECRET-KEY-' > "$falsch"
if ./betrieb wiederherstellen "$name" --schluessel "$falsch" --ja > /dev/null 2>&1; then
    echo "Wiederherstellen mit falschem Schlüssel hätte scheitern müssen"; exit 1
fi
rm -f "$falsch"
[[ "$(python_in_app "from apps.core.models import TafelEinstellungen as T; print(T.laden().name)")" == "Nachher-Tafel" ]]

pruefe "Wiederherstellen wie auf einem neuen Server: nur DJANGO_SECRET_KEY kommt aus der Sicherung mit"
geheim_alt=$(grep '^DJANGO_SECRET_KEY=' .env)
sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=anderer-server|; s|^BINTAFELN_WORKER=.*|BINTAFELN_WORKER=2|" .env
./betrieb wiederherstellen "$name" --schluessel "$SCHLUESSELDATEI" --ja
[[ "$(grep '^DJANGO_SECRET_KEY=' .env)" == "$geheim_alt" ]]
grep -q '^BINTAFELN_WORKER=2' .env
[[ "DJANGO_SECRET_KEY=$(python_in_app "from django.conf import settings; print(settings.SECRET_KEY)")" == "$geheim_alt" ]]
[[ "$(python_in_app "from apps.core.models import TafelEinstellungen as T; print(T.laden().name)")" == "Vorher-Tafel" ]]
docker compose exec -T app test -f /app/data/media/oeffentlich/probe.txt
if docker compose exec -T app test -e /app/data/media/neu.txt; then echo "neu.txt hätte weg sein müssen"; exit 1; fi

pruefe "Vor dem Wiederherstellen wurde der damalige Stand gesichert"
[[ $(find sicherungen-e2e -mindepth 1 -maxdepth 1 -type d | wc -l) -eq 2 ]]

pruefe "Anwendung läuft wieder"
curl -fsS "http://localhost:${E2E_HTTP_PORT:-8080}/healthz/" | grep -q ok

pruefe "Aufbewahrung: nur so viele Stände wie im Standard-Auftrag eingestellt"
python_in_app "$AUFTRAG; A.objects.filter(standard=True).update(anzahl=2)"
sleep 1
./betrieb sichern > /dev/null
[[ $(find sicherungen-e2e -mindepth 1 -maxdepth 1 -type d | wc -l) -eq 2 ]]
[[ ! -d "sicherungen-e2e/$name" ]]

pruefe "Der Dienst meldet sich und führt eine Sofort-Sicherung aus (Einstellungen → Sicherungen)"
DIENST="from apps.core.models import SicherungsDienst as D; from django.utils import timezone as tz"
warte 60 "$DIENST; d=D.objects.first(); print('ja' if d and d.schluessel_ok and tz.now()-d.letzter_kontakt<tz.timedelta(minutes=1) else 'nein')"
python_in_app "$AUFTRAG; from django.utils import timezone as tz; A.objects.filter(standard=True).update(angefordert_am=tz.now(), ergebnis='')"
warte 90 "$AUFTRAG; a=A.objects.get(standard=True); print('ja' if a.ergebnis=='ok' and not a.angefordert_am and a.staende else 'nein')"

pruefe "Externes Ziel unter /mnt: erscheint zur Auswahl, Zeitplan sichert dorthin"
docker run --rm -v /mnt:/mnt alpine:3 mkdir -p "$EXTERN"
warte 60 "$DIENST; print('ja' if '$EXTERN|' in D.objects.first().ziele else 'nein')"
python_in_app "$AUFTRAG; import datetime as dt; A.objects.create(name='Extern', ziel='$EXTERN', uhrzeit=dt.time(0, 0), tage=7)"
warte 90 "$AUFTRAG; a=A.objects.get(name='Extern'); print('ja' if a.ergebnis=='ok' and a.geplant_am else 'nein')"
docker run --rm -v /mnt:/mnt alpine:3 sh -c "ls $EXTERN/bintafeln/*/datenbank.dump.age" > /dev/null

pruefe "Fernablage (rclone) als Ziel: lädt verschlüsselt hoch (ADR 0106)"
docker run --rm -v /mnt:/mnt alpine:3 mkdir -p "$FERNZIEL"
# „local“-Remote: rclone schreibt in den Pfad im backup-Dienst (hier /mnt, auch im Host sichtbar)
python_in_app "from apps.core.models import Fernsicherung as F; from apps.core import fernsicherung; f=F.laden(); f.konfig_setzen('[fern]\ntype = local\n'); f.save(); fernsicherung.schreiben()"
python_in_app "$AUFTRAG; import datetime as dt; A.objects.create(name='Fern', ziel='fern:$FERNZIEL/bintafeln', uhrzeit=dt.time(0, 0), tage=7)"
warte 90 "$AUFTRAG; a=A.objects.get(name='Fern'); print('ja' if a.ergebnis=='ok' and a.staende else 'nein')"
docker run --rm -v /mnt:/mnt alpine:3 sh -c "ls $FERNZIEL/bintafeln/*/datenbank.dump.age" > /dev/null
docker run --rm -v /mnt:/mnt alpine:3 sh -c "head -c 21 $FERNZIEL/bintafeln/*/datenbank.dump.age | grep -q age-encryption.org/v1"

pruefe "Nicht erreichbares Ziel ergibt eine verständliche Meldung"
python_in_app "$AUFTRAG; from django.utils import timezone as tz; import datetime as dt; A.objects.create(name='Weg', ziel='/mnt/gibt-es-nicht', uhrzeit=dt.time(23, 59), wochentage='', anzahl=1, angefordert_am=tz.now())"
warte 60 "$AUFTRAG; a=A.objects.get(name='Weg'); print('ja' if a.ergebnis=='fehler' and 'nicht erreichbar' in a.meldung else 'nein')"

pruefe "Update-Dienst: meldet sich, liest Versionen, lehnt unbekannte Versionen ab (ADR 0043)"
betrieb_datei() { docker compose exec -T app cat "/app/data/betrieb/$1" 2> /dev/null || true; }
for _ in $(seq 1 30); do [[ -n "$(betrieb_datei versionen.txt)" ]] && break; sleep 1; done
betrieb_datei lebenszeichen.txt | grep -q '^zeit='
betrieb_datei versionen.txt | grep -q '^abgerufen='
docker compose exec -T app sh -c 'printf "version=2099.1.1\nvon=e2e\n" > /app/data/betrieb/auftrag.txt'
for _ in $(seq 1 30); do betrieb_datei status.txt | grep -q '^zustand=fehler' && break; sleep 1; done
betrieb_datei status.txt | grep -q '^meldung=Die Version 2099.1.1 gibt es nicht.'

pruefe "Notfall-Kopie: liest die neueste Sicherung ein und lässt sich umstellen (ADR 0270)"
TAFEL="from apps.core.models import TafelEinstellungen as T"
SPIEGEL="from apps.core import spiegel"
python_in_app "$TAFEL; t=T.laden(); t.name='Haupt-Tafel'; t.save()"
sleep 1
./betrieb sichern > /dev/null
python_in_app "$TAFEL; t=T.laden(); t.name='Alter-Stand'; t.save()"
# Späte Uhrzeit: Sonst startet der Update-Dienst mitten im Test selbst das nächtliche Einlesen
# und hält dabei Anwendung und Proxy an (der Port ist dann für den Test noch belegt).
BINTAFELN_JA=1 ./betrieb spiegel einrichten --schluessel "$SCHLUESSELDATEI" --uhrzeit 23:59 < /dev/null
grep -q '^BINTAFELN_SPIEGEL=true' .env
[[ "$(python_in_app "$SPIEGEL; print('ja' if spiegel.aktiv() and spiegel.bereit() else 'nein')")" == ja ]]
./betrieb spiegel einlesen --ohne-update
[[ "$(python_in_app "$TAFEL; print(T.laden().name)")" == "Haupt-Tafel" ]]
[[ "$(python_in_app "$SPIEGEL; s=spiegel.stand(); print('ja' if s.sicherung and not s.fehler else 'nein')")" == ja ]]
anzahl=$(find sicherungen-e2e -mindepth 1 -maxdepth 1 -type d | wc -l)
ausgabe=$(./betrieb spiegel einlesen --ohne-update)
grep -q 'schon eingelesen' <<< "$ausgabe"
# Die Kopie legt selbst keine Sicherungen an (auch nicht vor dem Einlesen)
[[ $(find sicherungen-e2e -mindepth 1 -maxdepth 1 -type d | wc -l) -eq "$anzahl" ]]

pruefe "Notfall-Kopie: zur echten Installation machen und zurück"
BINTAFELN_JA=1 ./betrieb spiegel aus > /dev/null
grep -q '^BINTAFELN_SPIEGEL=false' .env
[[ "$(python_in_app "$SPIEGEL; print('ja' if not spiegel.aktiv() and spiegel.bereit() else 'nein')")" == ja ]]
if ./betrieb spiegel einlesen --ohne-update > /dev/null 2>&1; then echo "Einlesen ohne Kopie hätte scheitern müssen"; exit 1; fi
sleep 1
./betrieb sichern > /dev/null
BINTAFELN_JA=1 ./betrieb spiegel an > /dev/null
grep -q '^BINTAFELN_SPIEGEL=true' .env
# Die eigene Sicherung aus der Zeit als echte Installation wird nie eingelesen
if ./betrieb spiegel einlesen --ohne-update > /dev/null 2>&1; then echo "Eigene Sicherung hätte nicht eingelesen werden dürfen"; exit 1; fi
[[ "$(python_in_app "$SPIEGEL; print('ja' if 'keine vollständige' in spiegel.stand().fehler else 'nein')")" == ja ]]
BINTAFELN_JA=1 ./betrieb spiegel aus > /dev/null

pruefe "Notfall-Kopie: holt die neueste vollständige Sicherung von der Fernablage (ADR 0270)"
# Die „Fernablage“ ist hier ein Ordner, den nur rclone sieht: eine vollständige Sicherung und
# eine neuere, deren Hochladen abgebrochen ist.
python_in_app "$TAFEL; t=T.laden(); t.name='Von-der-Fernablage'; t.save()"
sleep 1
./betrieb sichern > /dev/null
geholt=$(find sicherungen-e2e -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | grep -E '^[0-9]{4}-' | sort | tail -n 1)
docker run --rm -v "$PWD/sicherungen-e2e:/s" alpine:3 sh -c "
    mkdir -p /s/quelle/bintafeln/2099-01-01_000000 && mv /s/$geholt /s/quelle/bintafeln/ \
    && echo abgebrochen > /s/quelle/bintafeln/2099-01-01_000000/datenbank.dump.age"
python_in_app "$TAFEL; t=T.laden(); t.name='Stand-der-Kopie'; t.save()"
printf '[fern]\ntype = alias\nremote = /sicherungen/quelle\n' > holen-e2e.conf
BINTAFELN_JA=1 ./betrieb spiegel einrichten --schluessel "$SCHLUESSELDATEI" --uhrzeit 23:59 \
    --fernablage-konfig holen-e2e.conf < /dev/null
./betrieb spiegel einlesen --ohne-update | tee holen-e2e.txt
grep -q '2099-01-01_000000 ist auf der Fernablage unvollständig' holen-e2e.txt
grep -q "Sicherung $geholt wird geholt" holen-e2e.txt
[[ "$(python_in_app "$TAFEL; print(T.laden().name)")" == "Von-der-Fernablage" ]]
[[ -f "sicherungen-e2e/$geholt/.geholt" ]]
# Auf der Fernablage ändert die Kopie nichts
[[ -f "sicherungen-e2e/quelle/bintafeln/$geholt/info.txt" && -d sicherungen-e2e/quelle/bintafeln/2099-01-01_000000 ]]
ausgabe=$(./betrieb spiegel einlesen --ohne-update)
grep -q 'nichts Neueres' <<< "$ausgabe"
BINTAFELN_JA=1 ./betrieb spiegel aus > /dev/null
rm -f holen-e2e.conf holen-e2e.txt .spiegel-fernablage.conf

sudo_rm sicherungen-e2e
echo "Alle Prüfungen bestanden."
