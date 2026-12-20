"""Aufbewahrung der Sicherungen im Dienst „backup“ (ADR 0042, Nachtrag): Sicherungen vor einem
Update zählen für sich. Die Regel steht im Shell-Skript; der Test führt nur dessen Funktionen
aus."""

import shutil
import subprocess
from pathlib import Path

import pytest

SKRIPT = Path(__file__).resolve().parent.parent / "docker" / "backup" / "sicherung.sh"


def _aufraeumen(ziel: Path, anzahl: int, updates: int = 2, tage: int = 0) -> list[str]:
    """Führt ``aufraeumen`` aus dem Skript aus und liefert die Stände, die danach noch da sind."""
    text = SKRIPT.read_text()
    funktionen = text[: text.index('case "${1:-zeitplan}" in')]
    aufruf = f'\nZIEL="{ziel}"; ANZAHL={anzahl}; TAGE={tage}; aufraeumen\n'
    lauf = subprocess.run(  # noqa: S603
        [shutil.which("bash"), "-c", funktionen + aufruf],
        env={"PATH": "/usr/bin:/bin", "SICHERUNG_UPDATE_ANZAHL": str(updates)},
        capture_output=True, text=True, timeout=30,
    )  # fmt: skip
    assert lauf.returncode == 0, lauf.stderr
    return sorted(p.name for p in ziel.iterdir() if p.is_dir())


def _stand(ziel: Path, name: str, update: bool = False):
    (ziel / name).mkdir()
    (ziel / name / "info.txt").write_text("x")
    if update:
        (ziel / name / ".vor_update").write_text("")


@pytest.mark.skipif(shutil.which("bash") is None, reason="braucht bash")
def test_sicherungen_vor_einem_update_zaehlen_fuer_sich(tmp_path):
    for tag in ("10", "11", "12", "13"):
        _stand(tmp_path, f"2031-03-{tag}_023000")
    for zeit in ("090000", "100000", "110000", "120000"):
        _stand(tmp_path, f"2031-03-13_{zeit}", update=True)
    # drei regelmäßige bleiben – die vier vom Update verdrängen sie nicht; davon die letzten zwei
    assert _aufraeumen(tmp_path, anzahl=3) == [
        "2031-03-11_023000", "2031-03-12_023000", "2031-03-13_023000",
        "2031-03-13_110000", "2031-03-13_120000",
    ]  # fmt: skip


@pytest.mark.skipif(shutil.which("bash") is None, reason="braucht bash")
def test_die_neueste_sicherung_bleibt_immer(tmp_path):
    _stand(tmp_path, "2031-03-10_023000")
    _stand(tmp_path, "2031-03-13_090000", update=True)
    # auch wenn von den Update-Sicherungen keine bleiben soll: die neueste fällt nie weg
    assert _aufraeumen(tmp_path, anzahl=1, updates=0) == ["2031-03-10_023000", "2031-03-13_090000"]


@pytest.mark.skipif(shutil.which("bash") is None, reason="braucht bash")
def test_ohne_marke_gilt_die_bisherige_anzahl(tmp_path):
    for tag in ("10", "11", "12"):
        _stand(tmp_path, f"2031-03-{tag}_023000")
    (tmp_path / "status.txt").write_text("x")
    assert _aufraeumen(tmp_path, anzahl=2) == ["2031-03-11_023000", "2031-03-12_023000"]
    assert (tmp_path / "status.txt").exists()
