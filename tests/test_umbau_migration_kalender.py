"""Die Migrationen kalender.0003–0005 (Zugänge, ADR 0251) übernehmen vorhandene Kalender mit
CalDAV und lassen sich zurückdrehen – wie beim Update einer Tafel, die das Modul schon nutzt.

Der Name beginnt mit Absicht wie ``test_umbau_migration.py`` (läuft nach ``test_demo.py``).
"""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)


def _migriere(ziele):
    executor = MigrationExecutor(connection)
    executor.migrate(ziele)
    executor.loader.build_graph()


def _ziele(kalender):
    blaetter = MigrationExecutor(connection).loader.graph.leaf_nodes()
    return [(app, kalender if app == "kalender" else name) for app, name in blaetter]


def test_vorhandene_kalender_bekommen_zugaenge():
    try:
        _umbau()
    finally:
        _migriere(MigrationExecutor(connection).loader.graph.leaf_nodes())


def _umbau():
    vorher = _ziele("0002_rechte")
    _migriere(vorher)
    apps = MigrationExecutor(connection).loader.project_state(vorher).apps
    Kalender = apps.get_model("kalender", "Kalender")
    for name, adresse, wer in [
        ("Vorstand", "https://caldav.gmx.net/dav/1/vorstand/", "erika@gmx.example"),
        ("Lager", "https://caldav.gmx.net/dav/1/lager/", "erika@gmx.example"),
        ("Team", "https://cloud.example.org/remote.php/dav/calendars/max/team/", "max"),
    ]:
        Kalender.objects.create(name=name, caldav_adresse=adresse, caldav_benutzer=wer,
                                caldav_passwort="verschluesselt-erfunden")  # fmt: skip
    Kalender.objects.create(name="Allgemein")

    nachher = _ziele("0005_alte_zugangsfelder")
    _migriere(nachher)
    apps = MigrationExecutor(connection).loader.project_state(nachher).apps
    Zugang = apps.get_model("kalender", "Zugang")
    Kalender = apps.get_model("kalender", "Kalender")
    gmx = Zugang.objects.get(anbieter="gmx")
    assert gmx.server == "https://caldav.gmx.net" and gmx.benutzer == "erika@gmx.example"
    assert gmx.passwort == "verschluesselt-erfunden"
    assert sorted(Kalender.objects.filter(zugang=gmx).values_list("name", flat=True)) == [
        "Lager", "Vorstand"]  # fmt: skip
    andere = Zugang.objects.get(anbieter="andere")
    assert andere.server == "https://cloud.example.org" and andere.benutzer == "max"
    assert Kalender.objects.get(name="Allgemein").zugang_id is None
    assert all(Kalender.objects.values_list("zeigen", flat=True))

    _migriere(vorher)
    apps = MigrationExecutor(connection).loader.project_state(vorher).apps
    Kalender = apps.get_model("kalender", "Kalender")
    team = Kalender.objects.get(name="Team")
    assert team.caldav_benutzer == "max" and team.caldav_passwort == "verschluesselt-erfunden"
    assert Kalender.objects.count() == 4
