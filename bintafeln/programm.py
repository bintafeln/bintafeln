"""Name des Programms für Kopfzeile, Fußzeile und Fenstertitel – nur hier ändern.

Das Programm heißt „bintafeln“, wie die Adresse. Code, URLs und Dateinamen heißen ebenso;
dies ist die Anzeige.
"""

NAME = "bintafeln"
UNTERTITEL = "freie Tafelsoftware von Bernd Jungk"

# Wo Quelltext und Anleitung liegen; die öffentliche Demo verlinkt dorthin (Kopfzeile, Hinweis).
QUELLTEXT_URL = "https://github.com/bintafeln/bintafeln"

# Empfänger der freiwilligen Meldung im bintafeln-Verzeichnis (ADR 0089); in der .env mit
# BINTAFELN_VERZEICHNIS_URL änderbar.
VERZEICHNIS_URL = "https://bintafeln.de/verzeichnis/melden/"

# Gemeinfreie Länderliste der Internetadressen (PDDL) für das Antragsformular, ADR 0281
LAENDERLISTE_V4 = (
    "https://github.com/sapics/ip-location-db/releases/download/latest/user-country-ipv4.csv"
)
LAENDERLISTE_V6 = (
    "https://github.com/sapics/ip-location-db/releases/download/latest/user-country-ipv6.csv"
)
