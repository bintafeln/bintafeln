"""Update aus der Oberfläche (ADR 0043). Der Dienst „updater“ wird durch Dateien nachgestellt."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import update
from apps.konten import rollen

pytestmark = pytest.mark.django_db
URL = reverse("core:update")


def _zeit(t):
    return timezone.localtime(t).strftime("%Y-%m-%dT%H:%M:%S%z")


@pytest.fixture
def ordner(settings, tmp_path):
    settings.BETRIEB_ORDNER = tmp_path
    (tmp_path / "lebenszeichen.txt").write_text(f"zeit={_zeit(timezone.now())}\n")
    (tmp_path / "versionen.txt").write_text(
        f"abgerufen={_zeit(timezone.now())}\ninstalliert=2026.10.2\nfehler=\n"
        "version=2026.9.1|2026-09-30|Erste Version\t\n"
        "version=2026.10.2|2026-10-20|Statistik\tHandbuch\t\n"
        "version=2026.10.10|2026-10-25|Suche im Seitenkopf\tEinlass klarer\t\n"
        "version=kaputt|x|y\n"
    )
    return tmp_path


def test_stand_lesen(ordner):
    s = update.stand()
    assert s.erreichbar and s.installiert == "2026.10.2" and not s.beschaeftigt
    assert [v.name for v in s.versionen] == ["2026.10.10", "2026.10.2", "2026.9.1"]  # numerisch
    assert s.versionen[0].aenderungen == ["Suche im Seitenkopf", "Einlass klarer"]
    assert s.ist_neuer(s.versionen[0]) and not s.ist_neuer(s.versionen[2])
    spaeter = timezone.now() + dt.timedelta(minutes=5)
    assert not update.stand(spaeter).erreichbar


def test_anfordern(ordner):
    with pytest.raises(update.UpdateFehler, match="nicht verfügbar"):
        update.anfordern("2026.10.99", "chefin")
    update.anfordern("2026.10.10", "chefin\nversion=2020.1.1")
    auftrag = (ordner / "auftrag.txt").read_text()
    assert auftrag.splitlines()[0] == "version=2026.10.10" and "\nversion=2020" not in auftrag
    assert update.stand().beschaeftigt
    with pytest.raises(update.UpdateFehler, match="läuft schon"):
        update.anfordern("2026.10.10", "chefin")
    (ordner / "lebenszeichen.txt").unlink()
    (ordner / "auftrag.txt").unlink()
    with pytest.raises(update.UpdateFehler, match="läuft nicht"):
        update.anfordern("2026.10.10", "chefin")


def test_seite(admin_client, ordner):
    seite = admin_client.get(URL).content.decode()
    assert "Update</a>" in seite and "2026.10.2" in seite and "Neue Version verfügbar" in seite
    assert "2026.10.10 vom 2026-10-25 (neueste)" in seite and "Suche im Seitenkopf" in seite
    assert "2026.9.1 vom 2026-09-30 – älter, zurückgehen" in seite and "every 5s" not in seite
    assert "Neue Version 2026.10.10 verfügbar." in seite
    v = (
        (ordner / "versionen.txt")
        .read_text()
        .replace("installiert=2026.10.2", "installiert=2026.10.10")
    )
    (ordner / "versionen.txt").write_text(v)
    seite = admin_client.get(URL).content.decode()
    assert (
        "bintafeln ist aktuell (Version 2026.10.10)" in seite and "Neue Version 2026" not in seite
    )
    (ordner / "versionen.txt").write_text(
        v.replace("installiert=2026.10.10", "installiert=2026.10.2")
    )
    # ohne Bestätigung kein Auftrag
    antwort = admin_client.post(reverse("core:update_starten"), {"version": "2026.10.10"},
                                follow=True)  # fmt: skip
    assert "ausdrücklich bestätigen" in antwort.content.decode()
    assert not (ordner / "auftrag.txt").exists()
    daten = {"version": "2026.10.10", "bestaetigt": "ja"}
    antwort = admin_client.post(reverse("core:update_starten"), daten, follow=True)
    inhalt = antwort.content.decode()
    assert "angefordert" in inhalt and "every 5s" in inhalt
    assert (ordner / "auftrag.txt").read_text().startswith("version=2026.10.10\nvon=chefin")
    # Der Dienst übernimmt: läuft, dann fertig
    (ordner / "auftrag.txt").unlink()
    (ordner / "status.txt").write_text(
        f"zustand=laeuft\nversion=2026.10.10\nbeginn={_zeit(timezone.now())}\nende=\nmeldung=\n"
    )
    (ordner / "protokoll.txt").write_text("==> Sicherung vor dem Update\n")
    liste = admin_client.get(URL, HTTP_HX_REQUEST="true").content.decode()
    assert "<html" not in liste and "Update auf 2026.10.10 läuft" in liste
    assert "Sicherung vor dem Update" in liste
    (ordner / "status.txt").write_text(
        "zustand=fehler\nversion=2026.10.10\nbeginn=\nende=\n"
        "meldung=Das Update ist fehlgeschlagen.\n"
    )
    seite = admin_client.get(URL).content.decode()
    assert (
        "Das Update ist fehlgeschlagen." in seite
        and '<details id="update-protokoll" open>' in seite
    )
    assert "update_seite.js" in seite  # hält das Protokoll beim Nachladen offen
    antwort = admin_client.post(reverse("core:update_abrufen"))
    assert (ordner / "abrufen.txt").exists()
    seite = admin_client.get(antwort.url).content.decode()
    assert "Suche nach neuen Versionen läuft" in seite and 'hx-trigger="every 2s"' in seite
    assert "Es wird nach neuen Versionen gesucht" not in seite


def _jetzt(stunde, minute=0):
    heute = timezone.localdate()
    return timezone.make_aware(dt.datetime.combine(heute, dt.time(stunde, minute)))


def test_auto_update_pruefen(ordner):
    from apps.core.models import TafelEinstellungen

    e = TafelEinstellungen.laden()
    e.auto_update = True
    e.auto_update_zeit = dt.time(3, 0)
    e.save()

    # Vor der Uhrzeit: nichts
    assert update.auto_update_pruefen(_jetzt(2, 30)) is None
    assert not (ordner / "auftrag.txt").exists()
    # Mehr als eine Stunde nach der Uhrzeit (z. B. nach einem Neustart am Tag): nichts
    assert update.auto_update_pruefen(_jetzt(5, 0)) is None
    assert not (ordner / "auftrag.txt").exists()
    # Im Zeitfenster: Update auf die neueste Version
    assert update.auto_update_pruefen(_jetzt(3, 20)) == "2026.10.10"
    assert (ordner / "auftrag.txt").read_text().startswith("version=2026.10.10\nvon=automatisch")
    e.refresh_from_db()
    assert e.auto_update_zuletzt == timezone.localdate()
    # Am selben Tag nicht noch einmal (auch wenn der Auftrag weg wäre)
    (ordner / "auftrag.txt").unlink()
    assert update.auto_update_pruefen(_jetzt(3, 25)) is None
    assert not (ordner / "auftrag.txt").exists()


def test_auto_update_aus_und_aktuell(ordner):
    from apps.core.models import TafelEinstellungen

    e = TafelEinstellungen.laden()
    # Ausgeschaltet: nichts
    assert update.auto_update_pruefen(_jetzt(3, 20)) is None
    # Eingeschaltet, aber schon aktuell: Tag wird vermerkt, aber kein Auftrag
    v = (ordner / "versionen.txt").read_text().replace("installiert=2026.10.2",
                                                       "installiert=2026.10.10")  # fmt: skip
    (ordner / "versionen.txt").write_text(v)
    TafelEinstellungen.objects.update(auto_update=True, auto_update_zeit=dt.time(3, 0))
    assert update.auto_update_pruefen(_jetzt(3, 20)) is None
    assert not (ordner / "auftrag.txt").exists()
    e.refresh_from_db()
    assert e.auto_update_zuletzt == timezone.localdate()


def test_auto_update_einstellen(admin_client):
    from apps.core.models import TafelEinstellungen

    admin_client.post(reverse("core:update_automatik"),
                      {"auto_update": "on", "auto_update_zeit": "02:30"})  # fmt: skip
    e = TafelEinstellungen.laden()
    assert e.auto_update and e.auto_update_zeit == dt.time(2, 30)
    admin_client.post(reverse("core:update_automatik"), {"auto_update_zeit": "02:30"})
    e.refresh_from_db()
    assert not e.auto_update


def test_ohne_dienst(admin_client, settings, tmp_path):
    settings.BETRIEB_ORDNER = tmp_path / "leer"
    seite = admin_client.get(URL).content.decode()
    assert "Der Update-Dienst läuft noch nicht" in seite and "./betrieb update" in seite


def test_rechte_und_demo(client, admin_client, benutzer_mit_rolle, anmelden, settings, ordner):
    settings.DEMO = True
    admin_client.post(reverse("core:update_starten"), {"version": "2026.10.10", "bestaetigt": "ja"})
    assert not (ordner / "auftrag.txt").exists()
    settings.DEMO = False
    admin_client.logout()
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    assert client.get(URL).status_code == 403
    assert client.post(reverse("core:update_starten")).status_code == 403


def test_dienst_loescht_suchauftrag_erst_nach_dem_abruf():
    """Sonst meldet die Seite die Suche als fertig, bevor die neuen Versionen da sind."""
    from pathlib import Path

    skript = Path("docker/updater/updater.sh").read_text(encoding="utf-8")
    schleife = skript[skript.index("while true; do") :]
    assert schleife.index("versionen_abrufen ||") < schleife.index('rm -f "$BETRIEB/abrufen.txt"')


def test_was_ist_neu_bleibt_waehrend_und_nach_dem_update(admin_client, ordner):
    """Während des Updates gilt das Ziel schon als installiert; die Änderungen bleiben stehen,
    mit den Stichpunkten („· “) eingerückt."""
    v = (ordner / "versionen.txt").read_text()
    v = v.replace("Suche im Seitenkopf\tEinlass klarer", "Suche im Seitenkopf\t· Kürzel wie k\t"
                  "Einlass klarer")  # fmt: skip
    (ordner / "versionen.txt").write_text(v)
    admin_client.post(reverse("core:update_starten"), {"version": "2026.10.10",
                                                        "bestaetigt": "ja"})  # fmt: skip
    assert (ordner / "vorher.txt").read_text() == "von=2026.10.2\nziel=2026.10.10\n"
    (ordner / "auftrag.txt").unlink()
    (ordner / "versionen.txt").write_text(v.replace("installiert=2026.10.2",
                                                    "installiert=2026.10.10"))  # fmt: skip
    for zustand in ("laeuft", "ok"):
        (ordner / "status.txt").write_text(f"zustand={zustand}\nversion=2026.10.10\nbeginn=\n"
                                           "ende=\nmeldung=Update abgeschlossen.\n")  # fmt: skip
        seite = admin_client.get(URL).content.decode()
        assert "Neu mit dem Update auf 2026.10.10" in seite
        assert '<li class="neu-titel">Suche im Seitenkopf</li>' in seite
        assert '<li class="neu-detail">Kürzel wie k</li>' in seite
        assert "Statistik</li>" not in seite  # war schon vorher installiert
    (ordner / "status.txt").write_text("zustand=fehler\nversion=2026.10.10\nbeginn=\nende=\n"
                                       "meldung=kaputt\n")  # fmt: skip
    assert "Neu mit dem Update" not in admin_client.get(URL).content.decode()
    # Unbekannte Ausgangsversion (z. B. Entwicklungsstand): nur die Zielversion
    (ordner / "vorher.txt").write_text("von=Entwicklungsstand\nziel=2026.10.2\n")
    assert [x.name for x in update.stand().neu_seit_auftrag()] == ["2026.10.2"]
    (ordner / "vorher.txt").write_text("von=2026.9.1\nziel=gibtsnicht\n")
    assert update.stand().neu_seit_auftrag() == []


def test_dienst_liest_stichpunkte_aus_den_commits(tmp_path):
    """aenderungen() im Dienst: Titel des Pull Requests, darunter seine Stichpunkte."""
    import shutil
    import subprocess
    from pathlib import Path

    git_pfad, sh_pfad = shutil.which("git"), shutil.which("sh")
    if not git_pfad or not sh_pfad:
        pytest.skip("git oder sh fehlt")
    skript = Path("docker/updater/updater.sh").read_text(encoding="utf-8")
    teile = [skript[skript.index(f"{n}() {{") :] for n in ("stichpunkte", "aenderungen")]
    funktionen = "\n".join(t[: t.index("\n}\n") + 3] for t in teile)

    def git(*a):
        subprocess.run([git_pfad, "-c", "user.name=Test", "-c", "user.email=t@example.org", *a],  # noqa: S603 – feste Testbefehle
                       cwd=tmp_path, check=True, capture_output=True)  # fmt: skip

    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "Anfang")
    git("tag", "v1")
    git("checkout", "-q", "-b", "zweig")
    git("commit", "-q", "--allow-empty", "-m",
        "Listen schneller\n\n- Filter sofort, auch\n  in der Statistik\n- Spalten | wählbar\n\n"
        "Co-Authored-By: Jemand <x@example.org>")  # fmt: skip
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "zweig", "-m",
        "Merge pull request #1 from x/zweig\n\nListen schneller und bequemer")  # fmt: skip
    ergebnis = subprocess.run(  # noqa: S603 – Funktionen aus dem eigenen Skript
        [sh_pfad, "-c", f"PROJEKT=.\n{funktionen}\naenderungen v1..HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert ergebnis.split("\t") == ["Listen schneller und bequemer",
                                    "· Filter sofort, auch in der Statistik",
                                    "· Spalten / wählbar", ""]  # fmt: skip


def test_fernsicherung_block_nur_mit_ziel_in_der_ferne():
    """Der selbst eingefügte rclone-Block: genau ein Abschnitt [fern], kein Ziel auf dem Server
    selbst und nichts, was ein Programm startet."""
    from apps.core import rclone

    rclone.block_pruefen("[fern]\ntype = webdav\nurl = https://example.org/dav\nuser = tafel\n")
    for schlecht in (
        "[fern]\ntype = local\n",
        "[fern]\ntype = sftp\nhost = example.org\nssh = irgendwas\n",
        "[fern]\ntype = sftp\nkey_file = /etc/passwd\n",
        "[fern]\ntype = webdav\n[zwei]\ntype = webdav\n",
        "[anders]\ntype = webdav\n",
        "[fern]\nurl = https://example.org\n",
    ):
        with pytest.raises(ValueError):
            rclone.block_pruefen(schlecht)


# --- Zusatzdienste ein- und ausschalten (z. B. der Bank-Dienst, ADR 0186) ------------------------


def test_zusatzdienst_schalten_und_stand(ordner):
    with pytest.raises(update.UpdateFehler, match="gibt es nicht"):
        update.dienst_schalten("proxy", True, "chefin")
    update.dienst_schalten("bank", True, "chefin\naktion=aus")
    auftrag = (ordner / "dienst_auftrag.txt").read_text()
    assert (
        auftrag.splitlines()[:2] == ["dienst=bank", "aktion=an"] and "\naktion=aus" not in auftrag
    )
    s = update.dienst_stand("bank")
    assert s.beschaeftigt and s.angefordert == "an"
    with pytest.raises(update.UpdateFehler, match="anderer Auftrag"):
        update.dienst_schalten("bank", False, "chefin")
    # der Dienst hat angenommen und meldet einen Fehler mit Protokoll
    (ordner / "dienst_auftrag.txt").unlink()
    (ordner / "dienst_status.txt").write_text(
        "zustand=fehler\ndienst=bank\naktion=an\nbeginn=\nende=\nmeldung=Das hat nicht geklappt.\n"
    )
    (ordner / "dienst_protokoll.txt").write_text("Zeile 1\nFEHLER: kein Netz\n")
    s = update.dienst_stand("bank")
    assert not s.beschaeftigt and s.zustand == "fehler" and "kein Netz" in s.protokoll
    assert update.dienst_stand("abruf").zustand == ""  # der Stand eines anderen Dienstes
    # während eines Updates wird nicht geschaltet; ohne Update-Dienst gar nicht
    (ordner / "status.txt").write_text("zustand=laeuft\nversion=2026.10.10\n")
    with pytest.raises(update.UpdateFehler, match="Update"):
        update.dienst_schalten("bank", True, "chefin")
    (ordner / "status.txt").unlink()
    (ordner / "lebenszeichen.txt").unlink()
    with pytest.raises(update.UpdateFehler, match="läuft nicht"):
        update.dienst_schalten("bank", True, "chefin")


def test_dienst_nimmt_nur_bekannte_schaltauftraege_an(tmp_path):
    """dienst_auftrag_annehmen() im Dienst: nur „bank“ mit „an“/„aus“ startet einen Lauf."""
    import shutil
    import subprocess
    from pathlib import Path

    sh_pfad = shutil.which("sh")
    if not sh_pfad:
        pytest.skip("sh fehlt")
    skript = Path("docker/updater/updater.sh").read_text(encoding="utf-8")
    namen = ("zeit", "schreiben", "dienst_status", "dienst_auftrag_annehmen")
    teile = [skript[skript.index(f"{n}() {{") :] for n in namen]
    funktionen = "\n".join(t[: t.index("\n}\n") + 3] for t in teile)
    kopf = (
        f'BETRIEB="{tmp_path}"\nZUSATZDIENSTE="bank"\nlog() {{ :; }}\n'
        'eigenes() { echo x; }\nlauf_aktiv() { [ -f "$BETRIEB/update" ]; }\n'
        "schalten_aktiv() { false; }\nschalt_name() { echo test-dienst; }\n"
        'docker() { :; }\nals_besitzer() { echo "$@" >> "$BETRIEB/gestartet.txt"; }\n'
    )

    def annehmen(text):
        (tmp_path / "dienst_auftrag.txt").write_text(text)
        (tmp_path / "gestartet.txt").unlink(missing_ok=True)
        subprocess.run([sh_pfad, "-c", f"{kopf}{funktionen}\ndienst_auftrag_annehmen"],  # noqa: S603 – Funktionen aus dem eigenen Skript
                       check=True, capture_output=True)  # fmt: skip
        status = dict(z.split("=", 1) for z in
                      (tmp_path / "dienst_status.txt").read_text().splitlines())  # fmt: skip
        gestartet = tmp_path / "gestartet.txt"
        return status, gestartet.read_text() if gestartet.exists() else ""

    status, gestartet = annehmen("dienst=bank\naktion=an\nvon=chefin\n")
    assert status["zustand"] == "laeuft" and status["dienst"] == "bank"
    assert "SCHALT_DIENST=bank" in gestartet and "SCHALT_AKTION=an" in gestartet
    assert gestartet.rstrip().endswith("schalten")
    assert not (tmp_path / "dienst_auftrag.txt").exists()
    # fremde Dienste und andere Aktionen: nichts wird gestartet, die Angabe steht nicht im Stand
    for text in ("dienst=db\naktion=aus\n", "dienst=bank\naktion=aus; rm -rf /\n",
                 "dienst=bank update main\naktion=an\n"):  # fmt: skip
        status, gestartet = annehmen(text)
        assert status["zustand"] == "fehler" and status["dienst"] == "" and gestartet == ""
    # während eines Updates nicht
    (tmp_path / "update").touch()
    status, gestartet = annehmen("dienst=bank\naktion=aus\n")
    assert status["zustand"] == "fehler" and "Update" in status["meldung"] and gestartet == ""
