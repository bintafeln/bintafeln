#!/bin/bash
# Versuch: Holt die Umsätze der letzten Tage mit AqBanking (FinTS/HBCI, PIN/TAN) bei der Bank ab.
# Läuft im eigenen Container, getrennt von bintafeln. Zugangsdaten werden nur hier eingegeben und
# liegen im Container; mit dem Ende des Containers (--rm) sind sie weg. Es werden keine Inhalte
# der Umsätze gezeigt, nur ob der Abruf geklappt hat und wie viele Buchungen kamen.
set -u

ZEILE="------------------------------------------------------------"
schritt() { printf '\n%s\n== %s\n%s\n' "$ZEILE" "$1" "$ZEILE"; }
# Längere Ziffernfolgen (Kontonummern, Kennungen) für die Zusammenfassung unkenntlich machen
ohne_nummern() { sed -E 's/[0-9]{6,}/…/g'; }

BERICHT=$(mktemp)
melden() { printf '%s\n' "$1" | ohne_nummern >> "$BERICHT"; }
# ausfuehren NAME BEFEHL …: Befehl zeigen lassen, Ergebnis in den Bericht
ausfuehren() {
    local name=$1
    shift
    "$@"
    local ergebnis=$?
    melden "$name: $([ "$ergebnis" -eq 0 ] && echo ok || echo "FEHLER ($ergebnis)")"
    return "$ergebnis"
}

schritt "Programmversion"
VERSION=$(aqbanking-cli versions 2>/dev/null | tr '\n' ' ')
echo "$VERSION"
melden "Version: $VERSION"

schritt "Angaben zur Bank"
read -r -p "Bankleitzahl: " BLZ
VORSCHLAG=$(adresse.py "$BLZ")
echo "FinTS-Adresse (PIN/TAN) der Bank. Vorschlag aus dem Verzeichnis von AqBanking:"
echo "  ${VORSCHLAG:-(keiner gefunden)}"
echo "Die Adresse kann veraltet sein – die gültige nennt die Bank (\"FinTS-/HBCI-Adresse\")."
read -r -p "Adresse [Eingabe = Vorschlag übernehmen]: " ADRESSE
ADRESSE=${ADRESSE:-$VORSCHLAG}
if [ -z "$ADRESSE" ]; then
    echo "Ohne Adresse geht es nicht."
    exit 1
fi
read -r -p "Anmeldename fürs Online-Banking: " ANMELDENAME
read -r -p "Kundennummer (meist leer lassen): " KUNDE
melden "Bankleitzahl: ${BLZ:0:3}… Adresse: $(printf '%s' "$ADRESSE" | sed -E 's#^(https?://[^/]+).*#\1#')"

schritt "Zugang anlegen"
if [ -n "$KUNDE" ]; then
    ausfuehren "Zugang anlegen" aqhbci-tool4 adduser -t pintan --context=1 -b "$BLZ" \
        -u "$ANMELDENAME" -c "$KUNDE" -N "Versuch" --hbciversion=300 -s "$ADRESSE"
else
    ausfuehren "Zugang anlegen" aqhbci-tool4 adduser -t pintan --context=1 -b "$BLZ" \
        -u "$ANMELDENAME" -N "Versuch" --hbciversion=300 -s "$ADRESSE"
fi
NUMMER=$(aqhbci-tool4 listusers 2>/dev/null | sed -n 's/.*Unique Id: *\([0-9]*\).*/\1/p' | head -n 1)
if [ -z "$NUMMER" ]; then
    echo "Der Zugang ließ sich nicht anlegen."
    melden "Abbruch: kein Zugang angelegt"
    cat "$BERICHT"
    exit 1
fi

schritt "Erste Verbindung zur Bank (fragt nach der PIN)"
echo "Jetzt fragt das Programm nach Ihrer Online-Banking-PIN. Sie wird nicht angezeigt."
if ! ausfuehren "Bankdaten holen" aqhbci-tool4 getbankinfo -u "$NUMMER"; then
    echo
    echo "Die Bank hat nicht geantwortet oder die Anmeldung abgelehnt. Bitte Adresse, Anmeldename"
    echo "und PIN prüfen und den Versuch neu starten."
    schritt "Zusammenfassung (bitte diesen Teil zurückmelden)"
    cat "$BERICHT"
    rm -f "$BERICHT"
    exit 1
fi
ausfuehren "TAN-Verfahren holen" aqhbci-tool4 getitanmodes -u "$NUMMER"

schritt "TAN-Verfahren wählen"
VERFAHREN=$(aqhbci-tool4 listitanmodes -u "$NUMMER" 2>/dev/null)
echo "$VERFAHREN"
melden "Angebotene TAN-Verfahren:"
melden "$VERFAHREN"
echo
echo "Bitte die Nummer des Verfahrens mit pushTAN / App-Freigabe eingeben (die Zahl am"
echo "Zeilenanfang, z. B. 6923 oder 7923)."
read -r -p "Nummer: " MODUS
ausfuehren "TAN-Verfahren $MODUS setzen" aqhbci-tool4 setitanmode -u "$NUMMER" -m "$MODUS"

schritt "Anmelden (hier kann die Freigabe in der Banking-App nötig sein)"
ausfuehren "System-Kennung holen" aqhbci-tool4 getsysid -u "$NUMMER"
ausfuehren "Konten holen" aqhbci-tool4 getaccounts -u "$NUMMER"
aqbanking-cli listaccs 2> /dev/null
KONTEN=$(aqbanking-cli listaccs 2>/dev/null | grep -c .)
echo "Gefundene Konten: $KONTEN"
melden "Gefundene Konten: $KONTEN"
echo
echo "Laufen über diesen Zugang mehrere Konten, wird nur das eine abgerufen, das Sie hier nennen."
read -r -p "Kontonummer des Kontos für den Abruf [leer = alle Konten]: " KONTO
KONTOWAHL=()
if [ -n "$KONTO" ]; then
    KONTOWAHL=(-a "$KONTO")
    melden "Abruf nur für ein gewähltes Konto"
else
    melden "Abruf für alle Konten"
fi

schritt "Umsätze der letzten 14 Tage abholen"
AB=$(date -d '14 days ago' +%Y%m%d)
UMSAETZE=$(mktemp)
MELDUNGEN=$(mktemp)
# abholen ZIELDATEI: Umsätze holen; Meldungen zusätzlich in $MELDUNGEN
abholen() {
    aqbanking-cli request --transactions --ignoreUnsupported "${KONTOWAHL[@]}" \
        --fromdate="$AB" -c "$1" 2> >(tee "$MELDUNGEN" >&2)
}
ausfuehren "Umsätze abholen" abholen "$UMSAETZE"
sleep 1  # bis die Meldungen vollständig in der Datei stehen
if grep -q "not supported" "$MELDUNGEN"; then
    # Manche Banken (z. B. Volks- und Raiffeisenbanken) liefern Umsätze nur noch im neueren
    # Format CAMT. AqBanking fragt von sich aus das ältere an und hält den Abruf dann für nicht
    # möglich; das neuere Format wird je Konto eingeschaltet.
    echo
    echo "Abruf im älteren Format nicht möglich – zweiter Anlauf im neueren Format (CAMT)."
    ausfuehren "IBAN der Konten holen" aqhbci-tool4 getaccsepa -u "$NUMMER"
    mapfile -t OHNE < <(sed -n 's/.* for \([0-9]*\), not supported.*/\1/p' "$MELDUNGEN" | sort -u)
    for konto in "${OHNE[@]}"; do
        ausfuehren "Neueres Format für ein Konto einschalten" \
            aqhbci-tool4 addaccountflags -a "$konto" -f preferCamtDownload
    done
    ausfuehren "Konten erneut holen" aqhbci-tool4 getaccounts -u "$NUMMER"
    ausfuehren "Umsätze abholen (zweiter Anlauf)" abholen "$UMSAETZE"
fi
ANZAHL=$(aqbanking-cli listtrans -c "$UMSAETZE" 2>/dev/null | grep -c .)
echo "Abgeholte Buchungen: $ANZAHL"
melden "Abgeholte Buchungen (14 Tage): $ANZAHL"
for format in camt csv; do
    datei=$(mktemp)
    if aqbanking-cli export --exporter="$format" -c "$UMSAETZE" -o "$datei" > /dev/null 2>&1; then
        melden "Ausgabe als $format: ok ($(wc -c < "$datei") Zeichen)"
    else
        melden "Ausgabe als $format: FEHLER"
    fi
    rm -f "$datei"
done

schritt "Zweiter Abruf ohne Rückfragen (so liefe es später jede Nacht)"
echo "Für diesen Abruf bitte die PIN noch einmal eingeben; sie wird nur für diesen einen Lauf in"
echo "einer Datei im Container abgelegt und danach gelöscht."
read -r -s -p "PIN: " PIN
echo
PINDATEI=$(mktemp)
chmod 600 "$PINDATEI"
aqhbci-tool4 mkpinlist -o "$PINDATEI" > /dev/null 2>&1
# In der Vorlage steht je Zugang eine Zeile „PIN_… = ""“ – dort die PIN eintragen
# Sonderzeichen so schreiben, wie AqBanking sie in seinen Dateien erwartet (%XX)
PIN_SICHER=$(printf '%s' "$PIN" | python3 -c \
    'import sys, urllib.parse; print(urllib.parse.quote(sys.stdin.read(), safe=""), end="")')
sed -i -E "s|^(PIN_[^=]*=[[:space:]]*)\"\"|\\1\"$PIN_SICHER\"|" "$PINDATEI"
ZWEITER=$(mktemp)
echo "Falls die Bank eine Freigabe verlangt: bitte jetzt in der Banking-App bestätigen."
if timeout 180 aqbanking-cli -n -A -P "$PINDATEI" request --transactions --ignoreUnsupported \
    "${KONTOWAHL[@]}" --fromdate="$AB" -c "$ZWEITER" 2> "$ZWEITER.log"; then
    melden "Abruf ohne Rückfragen: ok, $(aqbanking-cli listtrans -c "$ZWEITER" 2>/dev/null | grep -c .) Buchungen"
else
    melden "Abruf ohne Rückfragen: FEHLER"
    melden "Letzte Meldungen dazu:"
    melden "$(tail -n 8 "$ZWEITER.log")"
fi
rm -f "$PINDATEI" "$MELDUNGEN" "$UMSAETZE" "$ZWEITER" "$ZWEITER.log"
unset PIN PIN_SICHER

schritt "Zusammenfassung (bitte diesen Teil zurückmelden)"
cat "$BERICHT"
echo
echo "Kontonummern und längere Ziffernfolgen sind durch … ersetzt. Bitte trotzdem kurz"
echo "durchsehen, bevor Sie den Text weitergeben."
rm -f "$BERICHT"
