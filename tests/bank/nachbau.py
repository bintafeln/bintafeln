#!/usr/bin/env python3
"""Nachgebautes AqBanking für die Tests des Dienstes „bank“: versteht die Befehle, die der Dienst
benutzt, und antwortet mit erfundenen Daten. Verhalten steuert die Datei ``nachbau.json`` im
Einstellungsordner (``-D``)."""

import json
import sys
from pathlib import Path

PIN = "geheim%201"  # „geheim 1“, so wie AqBanking Sonderzeichen in seinen Dateien schreibt


def frage(titel: str, text: str) -> bool:
    sys.stdout.write(
        f"===== {titel} =====\n{text}\n(1) Approved  (2) Abort\nPlease enter your choice: "
    )
    sys.stdout.flush()
    return sys.stdin.readline().strip() == "1"


def main() -> int:
    args, ordner, pinfile = sys.argv[1:], None, None
    while args and args[0].startswith("-"):
        if args[0] == "-D":
            ordner = Path(args[1])
            args = args[2:]
        elif args[0] == "-P":
            pinfile = Path(args[1])
            args = args[2:]
        else:
            args = args[1:]
    befehl, rest = args[0], args[1:]
    stand_datei = ordner / "nachbau.json"
    stand = json.loads(stand_datei.read_text()) if stand_datei.exists() else {}
    protokoll = ordner / "befehle.txt"

    def merken():
        stand_datei.write_text(json.dumps(stand))

    with protokoll.open("a") as p:
        p.write(" ".join([befehl, *rest]) + "\n")

    def pin_pruefen() -> bool:
        if pinfile and f'"{PIN}"' in pinfile.read_text():
            return True
        print("HBCI: 9931 - Anmeldung gesperrt oder PIN falsch, Konto 1234567890")
        return False

    def wert(name: str) -> str:
        for a in rest:
            if a.startswith(name + "="):
                return a.split("=", 1)[1]
        return rest[rest.index(name) + 1] if name in rest else ""

    if befehl == "adduser":
        stand["nutzer"] = True
        merken()
    elif befehl == "listusers":
        if stand.get("nutzer"):
            print("User 0: Bank: de/12345678 User Id: muster  Customer Id: muster Unique Id: 1")
    elif befehl == "mkpinlist":
        Path(wert("-o")).write_text('# PIN-Liste\nPIN_12345678_muster = ""\n')
    elif befehl in ("getbankinfo", "getitanmodes", "getaccounts"):
        if befehl == "getbankinfo" and not stand.get("zertifikat"):
            # erste Verbindung: Zertifikat zeigen und fragen, wie das echte Programm
            gueltig = not (ordner.parent / "zertifikat-ungueltig").exists()
            status = "The certificate is valid" if gueltig else "Certificate has expired"
            sys.stdout.write(
                "===== Certificate Received =====\nName : bank.example\n"
                f"Status : {status}\nDo you wish to accept this certificate?\n"
                "(1) Yes  (2) No\nPlease enter your choice: "
            )
            sys.stdout.flush()
            if sys.stdin.readline().strip() != "1":
                print("Certificate rejected.")
                return 7
            stand["zertifikat"] = True
            merken()
        if not pin_pruefen():
            return 3
    elif befehl == "listitanmodes":
        print(
            "TAN Methods\n"
            "- 6942 (F942/V6/P2): MTAN2 (mobile TAN) ZKA-ID=mobileTAN [not available]\n"
            "- 7946 (F946/V7/P2): DECOUPLED (App-Freigabe) ZKA-ID=Decoupled [available]"
        )
    elif befehl == "setitanmode":
        stand["verfahren"] = wert("-m")
        merken()
    elif befehl == "getsysid":
        if not pin_pruefen():
            return 3
        if not frage("Decoupled Mode: Waiting for Approval", "Your approval is required."):
            print("Aborted by user.")
            return 5
    elif befehl == "getaccsepa":
        return 4  # bietet diese Bank nicht an
    elif befehl == "addaccountflags":
        stand.setdefault("camt", []).append(wert("-a"))
        merken()
    elif befehl == "listaccs":
        if stand.get("nutzer"):
            print("Konto\t2\t12345678\t1111111\tDE02120300000000202051\tbank")
            print("Konto\t3\t12345678\t2222222\tDE02500105170137075030\tsavings")
    elif befehl == "request":
        if not pin_pruefen():
            return 3
        if (ordner / "freigabe").exists() and not frage(
            "Decoupled Mode: Waiting for Approval", "Your approval is required."
        ):
            return 5
        if (ordner / "endlos").exists():
            # wie eine Bank, die immer weiter „wartet“: Ausgabe ohne Ende, nie fertig
            import time

            for _ in range(3000):
                print("Waiting for response to job 1234567890 ...", flush=True)
                time.sleep(0.1)
            return 0
        if (ordner / "rueckfrage").exists():
            frage("Something else", "An unknown question.")
            return 6
        if "--balance" in rest:
            if (ordner / "ohne_saldo").exists():
                print("Job not supported by this bank")
                return 7
            Path(wert("-c")).write_text("saldo|" + wert("--aid"))
        else:
            Path(wert("-c")).write_text(wert("--aid") + "|" + wert("--fromdate"))
    elif befehl == "listbal":
        if Path(wert("-c")).read_text() == "saldo|2":
            print("11.11.2026\t900.00")
            print("30.11.2026\t1234.56")
    elif befehl == "listtrans" and wert("-tt") == "debitnote":
        for stand_auftrag in Path(wert("-c")).read_text().split("|")[1:]:
            print(f"Auftrag\t{stand_auftrag}")
    elif befehl == "listtrans":
        konto, ab = Path(wert("-c")).read_text().split("|")
        if konto == "2":
            print(f"12.11.2026\t50.00\tErika Beispiel\tDE89370400440532013000\tSpende ab {ab}")
            print("13.11.2026\t-12.50\tStadtwerke Musterstadt\t\tAbschlag November")
            if wert("-tt") != "statement":  # ohne Filter kommen auch vorgemerkte Umsätze
                print("14.11.2026\t99.00\tVorgemerkt\t\tnoch nicht gebucht")
    elif befehl == "sepadebitnotes":
        if not pin_pruefen():
            return 3
        if (ordner / "vorlauf_zu_kurz").exists():
            # AqBanking verwirft den Auftrag vor dem Senden: keine Verbindung, keine Freigabe,
            # leere Ergebnisdatei – und das Programm endet trotzdem ohne Fehler
            print(
                "2026/12/07 20-59-01:aqbanking-cli(42):banking_transaction.c:  355: Minimum "
                "setup time violated (given 0 but required min=1 for sequence type=following)"
            )
            print(
                "Minimum setup time violated. Dated transactions need to be at least 1 days "
                "away but 0 days are requested"
            )
            Path(wert("-c")).write_text("lastschrift")
            return 0
        if not frage("Decoupled Mode: Waiting for Approval", "Your approval is required."):
            print("Aborted by user.")
            return 5
        if (ordner / "lastschrift_abgelehnt").exists():
            print("HBCI: 9210 - Lastschrift abgelehnt")
            return 3
        # was eingereicht wurde, für die Tests aufheben
        (ordner / "lastschriften.csv").write_text(Path(wert("-f")).read_text())
        # die Antwort der Bank: AqBanking endet auch bei Ablehnung ohne Fehler
        if (ordner / "nicht_moeglich").exists():
            print("ERROR: Job not supported with this account.")
        elif (ordner / "bank_lehnt_ab").exists():
            print("HBCI: 9050 - Die Nachricht enthält Fehler.")
            print("HBCI: 9210 - Keine Inkasso-Vereinbarung für Konto 1234567890.")
            Path(wert("-c")).write_text("lastschrift|rejected")
        elif (ordner / "bank_schweigt").exists():
            print("HBCI: 9800 - Dialog abgebrochen")
        else:
            print("HBCI: 0020 - Auftrag ausgeführt.")
            Path(wert("-c")).write_text("lastschrift|accepted")
    else:
        print(f"unbekannter Befehl {befehl}")
        return 9
    return 0


if __name__ == "__main__":
    sys.exit(main())
