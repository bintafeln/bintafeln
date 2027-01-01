"""Die .env in der Sicherung (ADR 0295): Aus ihr kommt nur DJANGO_SECRET_KEY zurück, unverändert.
Ausgeführt werden die Funktionen aus dem Werkzeug ``betrieb``; der ganze Ablauf mit Docker steht in
``tests/sicherung_e2e.sh``."""

import shutil
import subprocess
from pathlib import Path

import pytest

BETRIEB = Path(__file__).resolve().parent.parent / "betrieb"
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="braucht bash")


def _bash(ordner: Path, aufruf: str) -> subprocess.CompletedProcess:
    funktionen = BETRIEB.read_text().rsplit('\nmain "$@"', 1)[0]
    return subprocess.run(  # noqa: S603
        [shutil.which("bash"), "-c", f"{funktionen}\n{aufruf}"],
        cwd=ordner, env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=30,
    )  # fmt: skip


def test_geheimschluessel_kommt_unveraendert_und_sonst_nichts(tmp_path):
    zeile = r"DJANGO_SECRET_KEY='a|b&c\1$x=y\n'"
    (tmp_path / "alt").write_text(f"POSTGRES_PASSWORD=alt\nDJANGO_SECRET_KEY=frueher\n{zeile}\n")
    (tmp_path / ".env").write_text("A=1\nDJANGO_SECRET_KEY=neu\nPOSTGRES_PASSWORD=neu\n")
    lauf = _bash(tmp_path, 'geheimschluessel_setzen "$(geheimschluessel_zeile < alt)"')
    assert lauf.returncode == 0, lauf.stderr
    assert (tmp_path / ".env").read_text() == f"A=1\n{zeile}\nPOSTGRES_PASSWORD=neu\n"


def test_leerer_geheimschluessel_zaehlt_nicht(tmp_path):
    (tmp_path / "alt").write_text("DJANGO_SECRET_KEY=\n")
    assert _bash(tmp_path, "geheimschluessel_zeile < alt").stdout == ""


@pytest.mark.parametrize(
    ("info", "env", "vollstaendig"),
    [
        ("", None, True),  # Sicherung einer älteren Version
        ("groesse_einstellungen=3\n", "abc", True),
        ("groesse_einstellungen=3\n", "a", False),
        ("groesse_einstellungen=3\n", None, False),
    ],
)
def test_vollstaendig_nur_mit_ganzer_env(tmp_path, info, env, vollstaendig):
    stand = tmp_path / "2031-03-10_023000"
    stand.mkdir()
    (stand / "datenbank.dump.age").write_text("db")
    (stand / "medien.tar.age").write_text("m")
    (stand / "info.txt").write_text(f"groesse_datenbank=2\ngroesse_medien=1\n{info}")
    if env is not None:
        (stand / "einstellungen.env.age").write_text(env)
    lauf = _bash(tmp_path, f"sicherung_vollstaendig . {stand.name}")
    assert (lauf.returncode == 0) is vollstaendig
