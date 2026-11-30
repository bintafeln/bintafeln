"""``./betrieb bank`` (ADR 0186): trägt Schlüssel und Profil in die ``.env`` ein, ohne Vorhandenes
zu überschreiben. Docker ist hier durch ein Skript ersetzt, das nur mitschreibt."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

BETRIEB = Path(__file__).resolve().parents[1] / "betrieb"


@pytest.fixture
def ordner(tmp_path):
    shutil.copy(BETRIEB, tmp_path / "betrieb")
    werkzeug = tmp_path / "bin"
    werkzeug.mkdir()
    (werkzeug / "docker").write_text('#!/bin/sh\necho "$@" >> "$(dirname "$0")/../docker.txt"\n')
    (werkzeug / "docker").chmod(0o755)
    return tmp_path


def _bank(ordner):
    umgebung = os.environ | {"PATH": f"{ordner / 'bin'}:{os.environ['PATH']}"}
    return subprocess.run(  # noqa: S603
        [str(ordner / "betrieb"), "bank"], cwd=ordner, env=umgebung, capture_output=True,
        text=True, check=False,
    )  # fmt: skip


def _env(ordner) -> dict:
    zeilen = (ordner / ".env").read_text().splitlines()
    return dict(z.split("=", 1) for z in zeilen if "=" in z and not z.startswith("#"))


def test_traegt_schluessel_und_profil_ein_und_startet(ordner):
    (ordner / ".env").write_text("POSTGRES_PASSWORD=x\nBINTAFELN_BANK_SCHLUESSEL=\n")
    lauf = _bank(ordner)
    assert lauf.returncode == 0, lauf.stderr
    env = _env(ordner)
    assert len(env["BINTAFELN_BANK_SCHLUESSEL"]) == 64 and env["COMPOSE_PROFILES"] == "bank"
    assert env["POSTGRES_PASSWORD"] == "x"
    assert env["BINTAFELN_BANK_SCHLUESSEL"] not in lauf.stdout  # der Schlüssel wird nicht gezeigt
    assert (ordner / "docker.txt").read_text().splitlines() == [
        "info", "compose build bank", "compose up -d --wait"]  # fmt: skip
    assert "Mein Konto" in lauf.stdout


def test_vorhandenes_bleibt(ordner):
    schluessel = "a" * 40
    (ordner / ".env").write_text(
        f"COMPOSE_PROFILES=abruf\nBINTAFELN_BANK_SCHLUESSEL={schluessel}\n"
    )
    assert _bank(ordner).returncode == 0
    assert _bank(ordner).returncode == 0  # ein zweiter Lauf ändert nichts
    env = _env(ordner)
    assert env["COMPOSE_PROFILES"] == "abruf,bank"
    assert env["BINTAFELN_BANK_SCHLUESSEL"] == schluessel


def test_ohne_env_bricht_ab(ordner):
    lauf = _bank(ordner)
    assert lauf.returncode != 0 and "Keine .env" in lauf.stderr


def test_ohne_zugriff_auf_docker_aendert_nichts_und_nennt_sudo(ordner):
    (ordner / ".env").write_text("POSTGRES_PASSWORD=x\n")
    (ordner / "bin" / "docker").write_text("#!/bin/sh\nexit 1\n")
    lauf = _bank(ordner)
    assert lauf.returncode != 0 and "sudo ./betrieb bank" in lauf.stderr
    assert (ordner / ".env").read_text() == "POSTGRES_PASSWORD=x\n"


def test_aus_nimmt_profil_und_schluessel_wieder_heraus(ordner):
    (ordner / ".env").write_text(
        "COMPOSE_PROFILES=abruf,bank\nBINTAFELN_BANK_SCHLUESSEL=" + "a" * 40 + "\n"
    )
    umgebung = os.environ | {"PATH": f"{ordner / 'bin'}:{os.environ['PATH']}"}
    lauf = subprocess.run(  # noqa: S603
        [str(ordner / "betrieb"), "bank", "aus"], cwd=ordner, env=umgebung,
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert lauf.returncode == 0, lauf.stderr
    env = _env(ordner)
    assert env["COMPOSE_PROFILES"] == "abruf" and env["BINTAFELN_BANK_SCHLUESSEL"] == ""
    assert (ordner / "docker.txt").read_text().splitlines() == [
        "info",
        "compose --profile bank rm --stop --force bank",
        "compose up -d --wait",
    ]


def test_ohne_openssl_wuerfelt_der_befehl_trotzdem(ordner):
    """Im Dienst updater gibt es kein openssl; der Schlüssel entsteht dann aus /dev/urandom."""
    (ordner / ".env").write_text("POSTGRES_PASSWORD=x\n")
    for name in ("bash", "grep", "sed", "cut", "tail", "head", "od", "tr", "date", "dirname",
                 "readlink", "cat"):  # fmt: skip
        ziel = shutil.which(name)
        if ziel:
            (ordner / "bin" / name).symlink_to(ziel)
    lauf = subprocess.run(  # noqa: S603
        [str(ordner / "betrieb"), "bank"], cwd=ordner, env={"PATH": str(ordner / "bin")},
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert lauf.returncode == 0, lauf.stderr
    assert len(_env(ordner)["BINTAFELN_BANK_SCHLUESSEL"]) == 64
