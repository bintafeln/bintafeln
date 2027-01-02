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


def _git(ordner, *befehl):
    subprocess.run(  # noqa: S603
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *befehl],  # noqa: S607
        cwd=ordner, check=True, capture_output=True,
    )  # fmt: skip


def _repository(ordner):
    """Projektordner mit betrieb unter der Version 2026.10.3, Docker ist ersetzt."""
    projekt, werkzeug = ordner / "projekt", ordner / "bin"
    projekt.mkdir()
    werkzeug.mkdir()
    shutil.copy(BETRIEB, projekt / "betrieb")
    (projekt / ".gitignore").write_text(".env\nVERSION\n")
    (projekt / ".env").write_text("BINTAFELN_DOMAIN=\n")
    for name, ausgabe in (("docker", "app Up (healthy)"), ("hostname", "192.0.2.7 ")):
        (werkzeug / name).write_text(f'#!/bin/sh\necho "{ausgabe}"\n')
        (werkzeug / name).chmod(0o755)
    _git(projekt, "init", "-q", "-b", "main")
    _git(projekt, "add", "-A")
    _git(projekt, "commit", "-q", "-m", "Erster Stand")
    _git(projekt, "tag", "-a", "2026.10.3", "-m", "2026.10.3")
    return projekt, os.environ | {"PATH": f"{werkzeug}:{os.environ['PATH']}", "BINTAFELN_JA": "1"}


def _betrieb(projekt, umgebung, *befehl):
    return subprocess.run(  # noqa: S603
        [str(projekt / "betrieb"), *befehl], cwd=projekt, env=umgebung,
        capture_output=True, text=True, check=False,
    )  # fmt: skip


def test_installation_merkt_sich_die_version(tmp_path):
    projekt, umgebung = _repository(tmp_path)
    lauf = _betrieb(projekt, umgebung, "installieren")
    assert lauf.returncode == 0, lauf.stderr
    assert (projekt / "VERSION").read_text() == "2026.10.3\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="root darf jede Datei lesen")
def test_update_bricht_ab_bevor_es_etwas_aendert_wenn_die_env_nicht_lesbar_ist(tmp_path):
    projekt, umgebung = _repository(tmp_path)
    (projekt / ".env").chmod(0)
    lauf = _betrieb(projekt, umgebung, "update", "2026.10.3")
    assert lauf.returncode == 1
    assert "sudo ./betrieb update" in lauf.stderr
    assert "Versionen abrufen" not in lauf.stdout
