"""Sicherung im Browser einrichten und herunterladen (ADR 0297). Alle Daten sind erfunden."""

import base64
import io
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from django.contrib.sessions.models import Session
from django.urls import reverse
from django.utils import timezone

from apps.core import sicherung, sicherungsschluessel, update
from apps.core.models import SicherungsDienst

URL = reverse("core:sicherung_einrichten")
# Aus den Bytes 0 bis 31, mit age-keygen -y verglichen
OEFFENTLICH = "age13aqvttdk3ujkyjh9kg2w5an6dmy5mq5a84a4uxk3hfhnugfc9p0sy5p2wh"
BETRIEB = Path(__file__).resolve().parent.parent / "betrieb"


@pytest.fixture
def ordner(settings, tmp_path):
    settings.BETRIEB_ORDNER = tmp_path / "betrieb"
    settings.BETRIEB_ORDNER.mkdir()
    jetzt = timezone.localtime().strftime("%Y-%m-%dT%H:%M:%S%z")
    (settings.BETRIEB_ORDNER / "lebenszeichen.txt").write_text(f"zeit={jetzt}\n")
    settings.SICHERUNG_STATUSDATEI = tmp_path / "sicherungen" / "status.txt"
    (tmp_path / "sicherungen").mkdir()
    return tmp_path


def test_schluesselpaar_im_format_von_age():
    privat, oeffentlich = sicherungsschluessel.paar(
        X25519PrivateKey.from_private_bytes(bytes(range(32)))
    )
    assert oeffentlich == OEFFENTLICH
    assert re.fullmatch(r"AGE-SECRET-KEY-1[02-9AC-HJ-NP-Z]{58}", privat)
    assert sicherungsschluessel.erzeugen() != sicherungsschluessel.erzeugen()


@pytest.mark.django_db
def test_ganzer_weg(admin_client, ordner):
    assert "Schlüssel erzeugen" in admin_client.get(URL).content.decode()
    antwort = admin_client.post(URL, {"erzeugen": "1"})
    seite = antwort.content.decode()
    privat = re.search(r"AGE-SECRET-KEY-1[0-9A-Z]{58}", seite)[0]
    assert "no-store" in antwort["Cache-Control"]
    texte = [base64.b64decode(t) for t in re.findall(r";base64,([^\"]+)\"", seite)]
    assert texte[0].startswith(b"%PDF") and texte[1].decode() == f"{privat}\n"
    # Der private Schlüssel ist nirgends gespeichert und danach nicht mehr abrufbar
    assert all(privat not in str(s.get_decoded()) for s in Session.objects.all())
    pruefen = admin_client.get(URL, {"pruefen": "1"}).content.decode()
    assert "letzten" in pruefen and privat not in pruefen
    auftrag = ordner / "betrieb" / "dienst_auftrag.txt"
    falsch = admin_client.post(URL, {"ende": "0000"}).content.decode()
    assert "passen nicht" in falsch and not auftrag.exists()
    antwort = admin_client.post(URL, {"ende": privat[-4:].lower()}, follow=True)
    assert "wird eingetragen" in antwort.content.decode()
    zeilen = auftrag.read_text().splitlines()
    assert zeilen[:2] == ["dienst=schluessel", "aktion=an"]
    assert re.fullmatch(r"wert=age1[02-9ac-hj-np-z]{58}", zeilen[3])
    assert "every 5s" in admin_client.get(reverse("core:sicherungen")).content.decode()
    # solange der Auftrag läuft, entsteht kein zweiter Schlüssel
    assert admin_client.post(URL, {"erzeugen": "1"}).status_code == 302


@pytest.mark.django_db
def test_neuer_schluessel_ersetzt_den_angezeigten(admin_client, ordner):
    admin_client.post(URL, {"erzeugen": "1"})
    seite = admin_client.post(URL, {"erzeugen": "1"}).content.decode()
    privat = re.search(r"AGE-SECRET-KEY-1[0-9A-Z]{58}", seite)[0]
    assert admin_client.post(URL, {"ende": privat[-4:]}).status_code == 302


@pytest.mark.django_db
def test_nicht_wenn_schon_eingerichtet_oder_dienst_fehlt(admin_client, ordner):
    (ordner / "betrieb" / "lebenszeichen.txt").unlink()
    seite = admin_client.get(URL).content.decode()
    assert "Update-Dienst läuft nicht" in seite and 'name="erzeugen"' not in seite
    dienst = SicherungsDienst.laden()
    dienst.letzter_kontakt, dienst.schluessel_ok = timezone.now(), True
    dienst.save()
    assert admin_client.post(URL, {"erzeugen": "1"}).status_code == 302


def _stand(ordner, name, **dateien):
    stand = ordner / "sicherungen" / name
    stand.mkdir()
    for datei, inhalt in dateien.items():
        (stand / datei.replace("_", ".")).write_bytes(inhalt)
    return stand


@pytest.mark.django_db
def test_herunterladen(admin_client, ordner, monkeypatch):
    monkeypatch.setattr(sicherung, "STUECK", 4)
    _stand(ordner, "2031-03-10_023000", info_txt=b"x=1\n", datenbank_dump_age=b"geheim" * 50)
    _stand(ordner, "2031-03-11_023000", info_txt=b"x=2\n")
    _stand(ordner, "2031-03-12_023000", datenbank_dump_age=b"unfertig")
    _stand(ordner, ".2031-03-13_023000.unvollstaendig", info_txt=b"x")
    assert [s.name for s in sicherung.staende()] == ["2031-03-11_023000", "2031-03-10_023000"]
    seite = admin_client.get(reverse("core:sicherungen")).content.decode()
    adresse = reverse("core:sicherung_herunterladen", args=["2031-03-10_023000"])
    assert adresse in seite and "10.03.2031 02:30 Uhr" in seite
    antwort = admin_client.get(adresse)
    assert "bintafeln-sicherung-2031-03-10_023000.zip" in antwort["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(b"".join(antwort.streaming_content))) as archiv:
        assert archiv.testzip() is None
        assert archiv.read("2031-03-10_023000/datenbank.dump.age") == b"geheim" * 50
        assert len(archiv.namelist()) == 2
    for name in ("2031-03-12_023000", "2031-01-01_000000", "..", "status.txt"):
        fremd = adresse.replace("2031-03-10_023000", name)
        assert admin_client.get(fremd).status_code == 404


@pytest.fixture
def server(tmp_path):
    """Projektordner mit ``betrieb`` und einem Docker, das nur mitschreibt."""
    shutil.copy(BETRIEB, tmp_path / "betrieb")
    (tmp_path / "bin").mkdir()
    docker = tmp_path / "bin" / "docker"
    docker.write_text('#!/bin/sh\necho "$@" >> "$(dirname "$0")/../docker.txt"\n')
    docker.chmod(0o755)

    def aufrufen(*angaben):
        return subprocess.run(  # noqa: S603
            [str(tmp_path / "betrieb"), "schluessel", *angaben], cwd=tmp_path,
            env=os.environ | {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"},
            capture_output=True, text=True, check=False,
        )  # fmt: skip

    return aufrufen


def test_betrieb_traegt_nur_den_ersten_schluessel_ein(server, tmp_path):
    env = tmp_path / ".env"
    env.write_text("A=1\nBINTAFELN_SICHERUNG_SCHLUESSEL=\n")
    for falsch in ("age1kurz", OEFFENTLICH + "\nA=2", OEFFENTLICH.upper()):
        assert server(falsch).returncode != 0
    assert env.read_text() == "A=1\nBINTAFELN_SICHERUNG_SCHLUESSEL=\n"
    lauf = server(OEFFENTLICH)
    assert lauf.returncode == 0, lauf.stderr
    assert env.read_text() == f"A=1\nBINTAFELN_SICHERUNG_SCHLUESSEL={OEFFENTLICH}\n"
    befehle = (tmp_path / "docker.txt").read_text().splitlines()
    assert befehle[0] == "compose up -d --no-deps backup" and befehle[1].endswith("backup jetzt")
    zweiter = server(OEFFENTLICH.replace("age13", "age14"))
    assert zweiter.returncode != 0 and "bleibt unverändert" in zweiter.stderr
    assert OEFFENTLICH in env.read_text()


def test_updater_prueft_den_schluessel(tmp_path):
    """dienst_auftrag_annehmen() im Dienst: nur ein gültiger Schlüssel, nur „an“."""
    skript = Path("docker/updater/updater.sh").read_text(encoding="utf-8")
    teile = [skript[skript.index(f"{n}() {{") :] for n in
             ("zeit", "schreiben", "dienst_status", "dienst_auftrag_annehmen")]  # fmt: skip
    funktionen = "\n".join(t[: t.index("\n}\n") + 3] for t in teile)
    listen = "\n".join(re.findall(r"^(?:ZUSATZDIENSTE|SCHLUESSELMUSTER)=.*$", skript, re.M))
    kopf = (
        f'BETRIEB="{tmp_path}"\n{listen}\nlog() {{ :; }}\neigenes() {{ echo x; }}\n'
        "lauf_aktiv() { false; }\nschalten_aktiv() { false; }\nschalt_name() { echo t; }\n"
        'docker() { :; }\nals_besitzer() { echo "$@" > "$BETRIEB/gestartet.txt"; }\n'
    )

    def annehmen(text):
        (tmp_path / "dienst_auftrag.txt").write_text(text)
        (tmp_path / "gestartet.txt").unlink(missing_ok=True)
        subprocess.run([shutil.which("sh"), "-c", f"{kopf}{funktionen}\ndienst_auftrag_annehmen"],  # noqa: S603
                       check=True, capture_output=True)  # fmt: skip
        gestartet = tmp_path / "gestartet.txt"
        return gestartet.read_text() if gestartet.exists() else ""

    an = "dienst=schluessel\naktion=an\nvon=x\n"
    assert f"SCHALT_WERT={OEFFENTLICH} " in annehmen(f"{an}wert={OEFFENTLICH}\n")
    assert annehmen(an) == ""
    assert annehmen(f"{an}wert={OEFFENTLICH}; rm -rf /\n") == ""
    assert annehmen(f"dienst=schluessel\naktion=aus\nvon=x\nwert={OEFFENTLICH}\n") == ""
    # Bei anderen Diensten zählt die Angabe nicht
    assert "SCHALT_WERT= " in annehmen(f"dienst=bank\naktion=an\nvon=x\nwert={OEFFENTLICH}\n")


def test_stand_des_auftrags(ordner):
    update.dienst_schalten("schluessel", True, "chefin", OEFFENTLICH)
    assert update.dienst_stand("schluessel").beschaeftigt
    assert not update.dienst_stand("bank").beschaeftigt
