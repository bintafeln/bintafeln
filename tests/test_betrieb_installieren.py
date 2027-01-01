"""``./betrieb installieren``: Die Meldung am Ende nennt genau eine, richtige Adresse. Docker ist
durch ein Skript ersetzt, das sofort „healthy“ meldet."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

BETRIEB = Path(__file__).resolve().parents[1] / "betrieb"


@pytest.mark.parametrize(
    ("env", "adresse"),
    [
        ("BINTAFELN_DOMAIN=tafel.example.org\n", "https://tafel.example.org"),
        ("BINTAFELN_DOMAIN=\n", "http://192.0.2.7"),
        ("BINTAFELN_DOMAIN=\nHTTP_PORT=8080\n", "http://192.0.2.7:8080"),
    ],
)
def test_meldung_am_ende_nennt_die_adresse_einmal(tmp_path, env, adresse):
    shutil.copy(BETRIEB, tmp_path / "betrieb")
    (tmp_path / ".env").write_text(env)
    werkzeug = tmp_path / "bin"
    werkzeug.mkdir()
    for name, ausgabe in (("docker", "app Up (healthy)"), ("hostname", "192.0.2.7 ")):
        (werkzeug / name).write_text(f'#!/bin/sh\necho "{ausgabe}"\n')
        (werkzeug / name).chmod(0o755)
    (werkzeug / "getent").write_text("#!/bin/sh\nexit 2\n")  # keine Abfrage im Internet
    (werkzeug / "getent").chmod(0o755)
    lauf = subprocess.run(  # noqa: S603
        [str(tmp_path / "betrieb"), "installieren"], cwd=tmp_path,
        env=os.environ | {"PATH": f"{werkzeug}:{os.environ['PATH']}", "BINTAFELN_JA": "1"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert lauf.returncode == 0, lauf.stderr
    zeile = next(z for z in lauf.stdout.splitlines() if "im Browser öffnen" in z)
    assert zeile.split("öffnen:")[1].strip() == adresse
