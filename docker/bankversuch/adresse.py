#!/usr/bin/env python3
"""Sucht zu einer Bankleitzahl die FinTS-Adresse (PIN/TAN) im Bankenverzeichnis von AqBanking.

Aufruf: adresse.py <Bankleitzahl> – gibt die Adresse aus oder nichts, wenn keine bekannt ist.
"""

import re
import sys
from pathlib import Path
from urllib.parse import unquote

ORDNER = Path("/usr/share/aqbanking/bankinfo/de")
# Das Verzeichnis nennt für Volks- und Raiffeisenbanken oft noch die Rechner der früheren
# Rechenzentren; sie heißen heute anders.
UMGEZOGEN = {
    "hbci-pintan.gad.de": "fints2.atruvia.de",
    "hbci11.fiducia.de": "fints1.atruvia.de",
}


def aktuell(adresse: str) -> str:
    for alt, neu in UMGEZOGEN.items():
        adresse = adresse.replace(f"//{alt}/", f"//{neu}/")
    return adresse


def adresse(blz: str) -> str:
    try:
        index = (ORDNER / "blz.idx").read_text(encoding="latin-1")
        daten = (ORDNER / "banks.data").read_bytes()
    except OSError:
        return ""
    for zeile in index.splitlines():
        teile = zeile.split("\t")
        if len(teile) != 2 or teile[0] != blz:
            continue
        # der Eintrag beginnt an dieser Stelle und reicht bis zur nächsten Bank
        stueck = daten[int(teile[1], 16) :][:8000].decode("latin-1")
        naechste = stueck.find("bankId=", stueck.find("bankId=") + 8)
        stueck = stueck[:naechste] if naechste > 0 else stueck
        for dienst in re.findall(r"element\s*\{([^}]*)\}", stueck):
            if 'mode="PINTAN"' in dienst:
                treffer = re.search(r'address="([^"]+)"', dienst)
                if treffer:
                    return aktuell(unquote(treffer.group(1)))
    return ""


if __name__ == "__main__":
    print(adresse(sys.argv[1].strip()) if len(sys.argv) > 1 else "")
