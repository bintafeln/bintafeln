"""Installationsmedium (ADR 0295): Löschen und Passwort entscheidet immer ein Mensch."""

import re
from pathlib import Path

ORDNER = Path(__file__).resolve().parent.parent / "installationsmedium"


def _antworten() -> set[str]:
    zeilen = (ORDNER / "preseed.cfg").read_text(encoding="utf-8").splitlines()
    return {z.split()[1] for z in zeilen if z.strip() and not z.startswith("#")}


def test_usb_stick_loescht_nie_ohne_nachfrage():
    verboten = re.compile(
        r"partman-auto/(disk|method)|partman.*/confirm|partman/choose_partition"
        r"|passwd/(user|root)-password|grub-installer/bootdev"
    )
    assert not [frage for frage in _antworten() if verboten.search(frage)]


def test_erster_start_nutzt_die_gewoehnliche_installation():
    assert "preseed/late_command" in _antworten()
    skript = (ORDNER / "medium" / "erster-start.sh").read_text(encoding="utf-8")
    assert "main/installieren.sh" in skript


def test_windows_ersetzt_keine_vorhandene_maschine():
    skript = (ORDNER / "windows" / "vm-einrichten.ps1").read_text(encoding="utf-8-sig")
    assert "if (-not $vorhanden)" in skript
    assert "unregistervm" not in skript and "--delete" not in skript
